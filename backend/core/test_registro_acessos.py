"""Registro de acessos: o que grava (e o que nunca pode gravar), a imutabilidade, a retenção e a tela só do superusuário."""
from datetime import timedelta
from io import BytesIO
from unittest import mock

from django.contrib.admin.models import CHANGE, DELETION, LogEntry
from django.contrib.auth.models import User
from django.db import models
from django.test import Client, TestCase
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from core.models import Empresa, PerfilAcesso, RegistroAcesso
from core.registro_acessos import RETENCAO_DIAS, apagar_vencidos
from core.acesso import CHAVES as _TELAS, SOB_LIBERACAO as _SOB

TELAS_ANTIGAS = [t for t in _TELAS if t not in _SOB]  # o que um cadastro antigo via


def limpar():
    models.QuerySet.delete(RegistroAcesso.objects.all())  # o login do teste também grava; começa do zero


def superusuario(login="ana"):
    return User.objects.create_superuser(login, password="x")


def cliente(usuario):
    cli = APIClient()
    cli.force_login(usuario)
    limpar()
    return cli


class GravacaoTests(TestCase):
    def test_login_certo_login_recusado_e_saida(self):
        User.objects.create_user("bia", password="senha-certa-123")
        cli = APIClient()
        cli.post("/api/login/", {"usuario": "bia", "senha": "errada"}, format="json")
        cli.post("/api/login/", {"usuario": "bia", "senha": "senha-certa-123"}, format="json")
        cli.post("/api/logout/")
        acoes = list(RegistroAcesso.objects.order_by("id").values_list("acao", "usuario", "o_que"))
        self.assertEqual(acoes, [("recusado", "bia", "Login"), ("entrou", "bia", "Login"), ("saiu", "bia", "Logout")])
        recusado = RegistroAcesso.objects.get(acao="recusado")
        self.assertEqual(recusado.detalhe, "Usuário ou senha inválidos")
        self.assertEqual(recusado.endereco, "127.0.0.1")

    def test_a_senha_nunca_vai_para_o_registro(self):
        User.objects.create_user("bia", password="senha-certa-123")
        APIClient().post("/api/login/", {"usuario": "bia", "senha": "palavra-secreta-xyz"}, format="json")
        texto = " ".join(str(v) for r in RegistroAcesso.objects.all() for v in (r.usuario, r.o_que, r.detalhe))
        self.assertNotIn("palavra-secreta-xyz", texto)

    def test_exportacao_grava_formato_filtros_permitidos_e_nunca_o_texto_digitado(self):
        cli = cliente(superusuario())
        resposta = cli.get("/api/usuarios-soc/exportar/?dias=60&busca=Maria+da+Silva&cpf=12345678900")
        self.assertEqual(resposta.status_code, 200)
        linha = RegistroAcesso.objects.get(acao="exportou")
        self.assertEqual(linha.usuario, "ana")
        self.assertEqual(linha.o_que, "Usuários do SOC (planilha)")
        self.assertIn("dias=60", linha.detalhe)
        self.assertRegex(linha.detalhe, r"\d+ KB")
        for proibido in ("Maria", "Silva", "12345678900", "busca", "cpf"):
            self.assertNotIn(proibido, linha.detalhe)

    def test_abrir_tela_com_nome_grava_uma_vez_por_janela(self):
        cli = cliente(superusuario())
        for _ in range(3):
            cli.get("/api/usuarios-soc/")
        self.assertEqual(RegistroAcesso.objects.filter(acao="abriu", o_que="Usuários do SOC").count(), 1)

    def test_depois_da_janela_grava_de_novo(self):
        cli = cliente(superusuario())
        cli.get("/api/usuarios-soc/")
        RegistroAcesso.objects.filter(acao="abriu")  # só para deixar claro que não há atalho
        models.QuerySet.update(RegistroAcesso.objects.all(), criado_em=timezone.now() - timedelta(minutes=10))
        cli.get("/api/usuarios-soc/")
        self.assertEqual(RegistroAcesso.objects.filter(acao="abriu").count(), 2)

    def test_tela_de_saude_agrupa_por_empresa(self):
        Empresa.objects.create(codigo="1", nome="Empresa Um")
        Empresa.objects.create(codigo="2", nome="Empresa Dois")
        cli = cliente(superusuario())
        for empresa in ("1", "1", "2"):
            cli.get(f"/api/atestados/?empresa={empresa}&inicio=2026-01-01&fim=2026-09-30")
        linhas = RegistroAcesso.objects.filter(acao="abriu", o_que="Atestados")
        self.assertEqual(sorted(linhas.values_list("empresa_codigo", flat=True)), ["1", "2"])

    def test_tela_que_nao_e_acompanhada_nao_grava(self):
        cli = cliente(superusuario())
        cli.get("/api/inicio/")
        cli.get("/api/sessao/")
        self.assertEqual(RegistroAcesso.objects.count(), 0)

    def test_resposta_com_erro_e_pedido_sem_login_nao_gravam(self):
        cliente(superusuario())
        APIClient().get("/api/usuarios-soc/exportar/")
        APIClient().get("/api/usuarios-soc/")
        self.assertEqual(RegistroAcesso.objects.count(), 0)

    def test_mudanca_de_acesso_na_administracao(self):
        quem = superusuario()
        alvo = User.objects.create_user("carla", password="x")
        limpar()
        LogEntry.objects.log_actions(quem.pk, User.objects.filter(pk=alvo.pk), CHANGE,
                                     [{"changed": {"fields": ["Perfil de permissões"]}}], single_object=True)
        linha = RegistroAcesso.objects.get(acao="alterou_acesso")
        self.assertEqual((linha.usuario, linha.o_que), ("ana", "Usuário: carla"))
        self.assertIn("Perfil de permissões", linha.detalhe)

    def test_acao_em_lote_da_administracao_grava_uma_linha_por_usuario(self):
        quem = superusuario()
        User.objects.create_user("carla", password="x")
        User.objects.create_user("davi", password="x")
        limpar()
        alvos = User.objects.filter(username__in=["carla", "davi"])
        LogEntry.objects.log_actions(quem.pk, alvos, DELETION, "")
        linhas = RegistroAcesso.objects.filter(acao="alterou_acesso")
        self.assertEqual(sorted(linhas.values_list("o_que", flat=True)), ["Usuário: carla", "Usuário: davi"])
        self.assertEqual(set(linhas.values_list("detalhe", flat=True)), {"Excluído."})

    def test_outras_mudancas_da_administracao_nao_entram(self):
        quem = superusuario()
        empresa = Empresa.objects.create(codigo="9", nome="Empresa Nove")
        limpar()
        LogEntry.objects.log_actions(quem.pk, Empresa.objects.filter(pk=empresa.pk), CHANGE, "", single_object=True)
        self.assertEqual(RegistroAcesso.objects.count(), 0)

    def test_falha_ao_gravar_nao_derruba_o_pedido(self):
        cli = cliente(superusuario())
        with mock.patch.object(RegistroAcesso.objects, "create", side_effect=RuntimeError("banco indisponível")):
            with self.assertLogs("core.registro_acessos", level="ERROR"):
                resposta = cli.get("/api/usuarios-soc/exportar/")
        self.assertEqual(resposta.status_code, 200)


class ImutabilidadeTests(TestCase):
    def setUp(self):
        self.linha = RegistroAcesso.objects.create(usuario="ana", acao="entrou", o_que="Login")

    def test_nao_altera_nem_apaga(self):
        self.linha.o_que = "outra coisa"
        with self.assertRaises(PermissionError):
            self.linha.save()
        with self.assertRaises(PermissionError):
            self.linha.delete()
        with self.assertRaises(PermissionError):
            RegistroAcesso.objects.all().delete()
        with self.assertRaises(PermissionError):
            RegistroAcesso.objects.all().update(usuario="x")
        self.assertEqual(RegistroAcesso.objects.get().o_que, "Login")

    def test_nao_aparece_na_administracao(self):
        from django.contrib import admin
        self.assertNotIn(RegistroAcesso, admin.site._registry)

    def test_so_o_vencido_sai_pela_limpeza(self):
        velho = RegistroAcesso.objects.create(usuario="ana", acao="entrou", o_que="Login")
        recente = RegistroAcesso.objects.create(usuario="ana", acao="entrou", o_que="Login")
        models.QuerySet.update(RegistroAcesso.objects.filter(pk=velho.pk), criado_em=timezone.now() - timedelta(days=RETENCAO_DIAS + 1))
        models.QuerySet.update(RegistroAcesso.objects.filter(pk=recente.pk), criado_em=timezone.now() - timedelta(days=RETENCAO_DIAS - 1))
        self.assertEqual(apagar_vencidos(), 1)
        self.assertFalse(RegistroAcesso.objects.filter(pk=velho.pk).exists())
        self.assertTrue(RegistroAcesso.objects.filter(pk=recente.pk).exists())


class TelaDoRegistroTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(codigo="1", nome="Empresa Um")
        self.cli = cliente(superusuario())
        RegistroAcesso.objects.create(usuario="ana", acao="exportou", o_que="Convocação (planilha)", empresa_codigo="1", detalhe="12 KB", endereco="10.0.0.5")
        RegistroAcesso.objects.create(usuario="bia", acao="recusado", o_que="Login", detalhe="Usuário ou senha inválidos")
        RegistroAcesso.objects.create(usuario="bia", acao="abriu", o_que="Atestados", empresa_codigo="1")

    def test_lista_com_resumo_e_filtros(self):
        dados = self.cli.get("/api/acessos/").json()
        self.assertEqual(dados["total"], 3)
        self.assertEqual(dados["resumo"], {"acoes": 3, "exportacoes": 1, "recusados": 1, "pessoas": 2})
        self.assertEqual(dados["pessoas"], ["ana", "bia"])
        self.assertEqual(dados["empresas"], [{"codigo": "1", "nome": "Empresa Um"}])
        self.assertEqual(self.cli.get("/api/acessos/?pessoa=bia").json()["total"], 2)
        self.assertEqual(self.cli.get("/api/acessos/?acao=exportou").json()["total"], 1)
        self.assertEqual(self.cli.get("/api/acessos/?empresa=1&acao=abriu").json()["total"], 1)
        primeiro = self.cli.get("/api/acessos/?acao=exportou").json()["registros"][0]
        self.assertEqual((primeiro["empresa_nome"], primeiro["endereco"], primeiro["acao_rotulo"]), ("Empresa Um", "10.0.0.5", "Exportou"))

    def test_filtros_de_o_que_e_detalhe(self):
        dados = self.cli.get("/api/acessos/").json()
        self.assertEqual(dados["telas"], ["Atestados", "Convocação (planilha)", "Login"])
        self.assertEqual(self.cli.get("/api/acessos/?o_que=Atestados").json()["total"], 1)
        self.assertEqual(self.cli.get("/api/acessos/?detalhe=SENHA").json()["total"], 1)
        self.assertEqual(self.cli.get("/api/acessos/?o_que=Login&detalhe=kb").json()["total"], 0)

    def test_periodo_sem_registros(self):
        self.assertEqual(self.cli.get("/api/acessos/?de=2020-01-01&ate=2020-01-31").json()["total"], 0)

    def test_so_o_superusuario_consulta_e_exporta(self):
        equipe = User.objects.create_user("duda", password="x")
        PerfilAcesso.objects.create(usuario=equipe, todas_empresas=True, telas=TELAS_ANTIGAS)
        for quem in (equipe, None):
            cli = APIClient()
            if quem:
                cli.force_login(quem)
            for rota in ("/api/acessos/", "/api/acessos/exportar/"):
                self.assertIn(cli.get(rota).status_code, (401, 403))

    def test_exportar_gera_planilha_e_a_propria_exportacao_fica_registrada(self):
        resposta = self.cli.get("/api/acessos/exportar/?acao=exportou")
        self.assertEqual(resposta.status_code, 200)
        folha = load_workbook(BytesIO(resposta.content)).active
        self.assertEqual([c.value for c in folha[1]][:4], ["Quando", "Quem", "Ação", "O quê"])
        self.assertEqual(folha.max_row, 2)
        self.assertEqual(folha["E2"].value, "Empresa Um")
        linha = RegistroAcesso.objects.filter(acao="exportou", o_que="Registro de acessos (planilha)").get()
        self.assertEqual(linha.usuario, "ana")

    def test_consultar_a_tela_nao_gera_registro(self):
        antes = RegistroAcesso.objects.count()
        self.cli.get("/api/acessos/")
        self.assertEqual(RegistroAcesso.objects.count(), antes)

    def test_sessao_diz_quem_e_superusuario(self):
        self.assertTrue(self.cli.get("/api/sessao/").json()["superusuario"])
