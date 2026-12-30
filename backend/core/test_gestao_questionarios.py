"""Gestão de questionários (core/views_gestao_questionarios.py): anotações da equipe, histórico e anexos."""
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (AcompanhamentoQuestionario, AnexoQuestionario, Carteira, Empresa, PerfilAcesso, Questionario,
                     RegistroQuestionario)

URL = "/api/gestao-questionarios/"


def pdf(nome="a.pdf", tamanho=10):
    return SimpleUploadedFile(nome, b"x" * tamanho)


class Base(TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()  # os anexos dos testes não vão para dados/anexos
        troca = override_settings(ANEXOS_DIR=Path(self.pasta))
        troca.enable()
        self.addCleanup(shutil.rmtree, self.pasta, ignore_errors=True)
        self.addCleanup(troca.disable)
        self.alfa = Empresa.objects.create(codigo="1", nome="Alfa")
        self.questionario("1", "10")
        self.hoje = timezone.localdate().isoformat()
        self.c = self.cliente(User.objects.create_superuser("adm", password="x"))

    def questionario(self, empresa, codigo):
        agora = timezone.now()
        Questionario.objects.create(empresa_codigo=empresa, codigo=codigo, nome="Clima", data_inicio=timezone.localdate(),
                                    links_gerados=20, links_respondidos=5, primeira_vez_visto=agora, atualizado_em=agora)

    def cliente(self, usuario):
        c = APIClient()
        c.force_authenticate(usuario)
        return c

    def equipe(self, nome, acoes=None, telas=None):
        usuario = User.objects.create_user(nome, password="x")
        PerfilAcesso.objects.create(usuario=usuario, todas_empresas=True,
                                    permissoes={"gestao_questionarios": acoes} if acoes else {})
        return usuario

    def novo(self, **extra):
        dados = {"tipo": "E-mail", "data": self.hoje, "resumo": "Cobrei", **extra}
        return self.c.post(URL + "1/10/registros/", dados, format="multipart")


class DetalhesTests(Base):
    def test_le_salva_e_le_de_novo(self):
        linha = self.c.get(URL).json()[0]
        self.assertEqual((linha["enviados"], linha["status"], linha["prazo"], linha["historico"]), (20, "", "", []))
        self.assertEqual((linha["prorrogado"], linha["acompanhado"], linha["prioridade"], linha["alteracoes"]), ("", "", "", []))
        r = self.c.put(URL + "1/10/", {"acompanhado": True, "prazo": "2026-12-20", "reenvio": "", "status": "Em análise",
                                       "motivo": None}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        linha = self.c.get(URL).json()[0]
        self.assertEqual((linha["acompanhado"], linha["prazo"], linha["status"], linha["motivo"]),
                         (True, "2026-12-20", "Em análise", ""))
        self.assertEqual(self.c.put(URL + "1/10/", {"prazo": ""}, format="json").json()["prazo"], "")
        self.assertEqual(self.c.get(URL).json()[0]["status"], "Em análise")  # o que não foi enviado continua

    def test_recusa_valor_desconhecido_e_questionario_que_nao_existe(self):
        self.assertEqual(self.c.put(URL + "1/10/", {"status": "Qualquer"}, format="json").status_code, 400)
        self.assertEqual(self.c.put(URL + "1/10/", {"prazo": "ontem"}, format="json").status_code, 400)
        self.assertEqual(self.c.put(URL + "1/99/", {}, format="json").status_code, 404)
        self.assertEqual(AcompanhamentoQuestionario.objects.count(), 0)

    def test_minha_carteira_ligada_mostra_so_as_empresas_dela(self):
        beta = Empresa.objects.create(codigo="2", nome="Beta")
        self.questionario("2", "20")
        usuario = self.equipe("carteira", ["consulta"])
        Carteira.objects.create(nome="Dupla").usuarios.add(usuario)
        Carteira.objects.get().empresas.add(beta)
        c = APIClient()  # com sessão de verdade: é no pedido que o filtro é ligado
        c.force_login(usuario, backend="django.contrib.auth.backends.ModelBackend")
        self.assertEqual(len(c.get(URL).json()), 2)
        c.cookies["carteira"] = "1"
        self.assertEqual([l["empresa"] for l in c.get(URL).json()], ["Beta"])


class AlteracoesTests(Base):
    def test_cada_mudanca_fica_no_historico_com_quem_mudou(self):
        adm = User.objects.get(username="adm")
        adm.first_name, adm.last_name = "Ana", "Lima"
        adm.save()
        self.c = self.cliente(adm)  # o nome vem do login, sem a pessoa escolher
        self.c.put(URL + "1/10/", {"prioridade": "P1", "prorrogado": True, "status": "", "prazo": "2026-12-20"}, format="json")
        r = self.c.put(URL + "1/10/", {"prioridade": "P2", "prorrogado": "", "status": ""}, format="json")
        alteracoes = r.json()["alteracoes"]
        resumo = [(x["campo"], x["antes"], x["depois"], x["autor"]) for x in alteracoes]
        self.assertEqual(sorted(resumo), sorted([
            ("Prioridade", "P1 – Alta", "P2 – Média", "Ana Lima"), ("Prorrogado", "Sim", "", "Ana Lima"),
            ("Prioridade", "", "P1 – Alta", "Ana Lima"), ("Prorrogado", "", "Sim", "Ana Lima"),
            ("Prazo", "", "20/12/2026", "Ana Lima")]))  # status mandado em branco de novo: não mudou, não entra
        self.assertEqual(self.c.get(URL).json()[0]["alteracoes"][0]["data"], self.hoje)
        self.assertEqual(AcompanhamentoQuestionario.objects.get().prorrogado, None)

    def test_proxima_acao_do_registro_tambem_entra(self):
        self.novo(proximaAcao="Ligar")
        alteracao = self.c.get(URL).json()[0]["alteracoes"][0]
        self.assertEqual((alteracao["campo"], alteracao["antes"], alteracao["depois"]), ("Próxima ação", "", "Ligar"))

    def test_questionario_encerrado_continua_editavel(self):
        Questionario.objects.filter(codigo="10").update(data_fim=timezone.localdate() - timedelta(days=30))
        self.assertEqual(self.c.put(URL + "1/10/", {"validacao": "Validado"}, format="json").status_code, 200)

    def test_migracao_deixa_tudo_em_branco_e_guarda_o_que_era(self):
        import importlib
        from django.apps import apps
        a = AcompanhamentoQuestionario.objects.create(empresa_codigo="1", codigo="10", prorrogado=False, acompanhado=True,
                                                      validacao="Validado", status="Em análise", prioridade="P3", motivo="x")
        importlib.import_module("core.migrations.0047_ficha_automatica_e_historico_questionarios").escolhas_em_branco(apps, None)
        a.refresh_from_db()
        self.assertEqual((a.prorrogado, a.acompanhado, a.validacao, a.status, a.prioridade, a.motivo), (None, None, "", "", "", "x"))
        self.assertEqual(sorted((x.campo, x.antes, x.depois, x.autor) for x in a.alteracoes.all()), [
            ("acompanhado", "Acompanhado", "", "Sistema"), ("prioridade", "P3 – Baixa", "", "Sistema"),
            ("prorrogado", "Não", "", "Sistema"), ("status", "Em análise", "", "Sistema"), ("validacao", "Validado", "", "Sistema")])


class HistoricoTests(Base):
    def arquivos_no_disco(self):
        return [p for p in Path(self.pasta).rglob("*") if p.is_file()]

    def test_registrar_corrigir_apagar_e_baixar(self):
        r = self.novo(com="  Ana  ", anexos=[pdf(), pdf("b.png")], proximaAcao="Ligar", prazo="2026-12-30")
        self.assertEqual(r.status_code, 201, r.content)
        registro = r.json()
        self.assertEqual((registro["com"], registro["autor"], len(registro["anexos"])), ("Ana", "adm", 2))
        linha = self.c.get(URL).json()[0]
        self.assertEqual((linha["proximaAcao"], linha["prazo"], len(linha["historico"])), ("Ligar", "2026-12-30", 1))

        fora = registro["anexos"][0]["id"]
        baixado = self.c.get(f"{URL}anexos/{fora}/")
        self.assertEqual(baixado.status_code, 200)
        self.assertIn("attachment", baixado["Content-Disposition"])
        b"".join(baixado.streaming_content)

        r = self.c.put(f"{URL}registros/{registro['id']}/",
                       {"tipo": "Nota", "data": self.hoje, "resumo": "Corrigido", "remover": [fora]}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["tipo"], r.json()["editado"], len(r.json()["anexos"])), ("Nota", True, 1))
        self.assertEqual(len(self.arquivos_no_disco()), 1)
        self.assertEqual(AcompanhamentoQuestionario.objects.get().proxima_acao, "Ligar")  # em branco não apaga

        resto = r.json()["anexos"][0]["id"]
        self.assertEqual(self.c.delete(f"{URL}registros/{registro['id']}/").status_code, 204)
        self.assertEqual(self.c.get(URL).json()[0]["historico"], [])
        self.assertEqual(self.c.get(f"{URL}anexos/{resto}/").status_code, 404)
        self.assertEqual(self.c.delete(f"{URL}registros/{registro['id']}/").status_code, 404)
        self.assertIsNotNone(RegistroQuestionario.objects.get().cancelado_em)  # continua guardado

    def test_recusas_nao_gravam_nada(self):
        amanha = (timezone.localdate() + timedelta(days=1)).isoformat()
        for extra in ({"tipo": "Carta"}, {"data": "ontem"}, {"data": amanha}, {"resumo": " "}, {"prazo": "x"},
                      {"anexos": [pdf("v.exe")]}, {"anexos": [pdf(tamanho=10 * 1024 * 1024 + 1)]},
                      {"anexos": [pdf(f"{n}.pdf") for n in range(6)]}):
            r = self.novo(**extra)
            self.assertEqual(r.status_code, 400, (extra.keys(), r.content))
        self.assertEqual((RegistroQuestionario.objects.count(), AnexoQuestionario.objects.count()), (0, 0))
        self.assertEqual(self.c.post(URL + "1/99/registros/", {}, format="multipart").status_code, 404)


class PermissaoTests(Base):
    def test_so_a_equipe_com_a_tela_liberada(self):
        cliente = User.objects.create_user("cliente", password="x")
        PerfilAcesso.objects.create(usuario=cliente, telas=["gestao_questionarios"]).empresas.add(self.alfa)
        self.assertEqual(self.cliente(cliente).get(URL).status_code, 403)
        self.assertEqual(self.cliente(self.equipe("sem_tela")).get(URL).status_code, 403)

    def test_cada_acao_pede_a_sua_permissao(self):
        registro = self.novo().json()["id"]
        dados = {"tipo": "Nota", "data": self.hoje, "resumo": "x"}
        so_ve = self.cliente(self.equipe("leitura", ["consulta"]))
        self.assertEqual(so_ve.get(URL).status_code, 200)
        self.assertEqual(so_ve.put(URL + "1/10/", {}, format="json").status_code, 403)
        self.assertEqual(so_ve.post(URL + "1/10/registros/", dados, format="multipart").status_code, 403)
        inclui = self.cliente(self.equipe("inclui", ["consulta", "inclusao"]))
        self.assertEqual(inclui.post(URL + "1/10/registros/", dados, format="multipart").status_code, 201)
        self.assertEqual(inclui.put(f"{URL}registros/{registro}/", dados, format="multipart").status_code, 403)
        self.assertEqual(inclui.delete(f"{URL}registros/{registro}/").status_code, 403)

    def test_com_sessao_de_verdade_exige_o_codigo_de_seguranca(self):
        c = APIClient(enforce_csrf_checks=True)
        c.force_login(User.objects.get(username="adm"), backend="django.contrib.auth.backends.ModelBackend")
        self.assertEqual(c.post(URL + "1/10/registros/", {}, format="multipart").status_code, 403)
