"""Testes da API de contatos (services, permissões, concorrência, aviso de e-mail, importação). Rode:
python manage.py test core.test_contatos_api"""
import io

import openpyxl
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from . import contatos_planilha as planilha
from .models import ContatoUnidade, Empresa, ImportacaoContatos, LogContato, Pessoa, PerfilAcesso, Uniao, Unidade, Vinculo
from .unidades import nome_busca
from core.acesso import CHAVES as _TELAS, SOB_LIBERACAO as _SOB

TELAS_ANTIGAS = [t for t in _TELAS if t not in _SOB]  # o que um cadastro antigo via


def usuario(nome, grupo=None, equipe=True):
    user = User.objects.create_user(nome, password="x")
    PerfilAcesso.objects.create(usuario=user, todas_empresas=equipe, telas=TELAS_ANTIGAS)
    if grupo:
        user.groups.add(Group.objects.get_or_create(name=grupo)[0])
    return user


class Base(TestCase):
    def setUp(self):
        self.uniao = Uniao.objects.create(nome="UX1", nome_busca="ux1")
        Empresa.objects.create(codigo="1", nome="AX1", uniao=self.uniao)
        self.a = Unidade.objects.create(empresa_codigo="1", codigo="10", nome="Colégio A", nome_busca=nome_busca("Colégio A"))
        self.b = Unidade.objects.create(empresa_codigo="1", codigo="20", nome="Colégio B", nome_busca=nome_busca("Colégio B"))
        self.admin = usuario("admin", "Contatos - Administrador")
        self.editor = usuario("editor", "Contatos - Editor")
        self.leitor = usuario("leitor")
        self.externo = usuario("externo", equipe=False)

    def cliente(self, user):
        cli = APIClient()
        cli.force_authenticate(user)
        return cli

    def novo(self, **extra):
        dados = {"nome": "Maria Souza", "email": "Maria@Exemplo.org", "telefone": "(11) 91234-5678",
                 "unidade_id": self.a.id, "funcao": "Diretora"}
        dados.update(extra)
        return self.cliente(self.editor).post("/api/contatos/", dados, format="json")


class PermissoesTests(Base):
    def test_leitor_consulta_mas_nao_inclui(self):
        self.assertEqual(self.cliente(self.leitor).get("/api/contatos/").status_code, 200)
        r = self.cliente(self.leitor).post("/api/contatos/", {}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_fora_da_equipe_nao_entra(self):
        self.assertEqual(self.cliente(self.externo).get("/api/contatos/").status_code, 403)

    def test_importar_e_so_do_administrador(self):
        r = self.cliente(self.editor).post("/api/contatos/importar/", {}, format="multipart")
        self.assertEqual(r.status_code, 403)

    def test_nao_existe_delete(self):
        pessoa = self.novo().json()["pessoa"]
        r = self.cliente(self.admin).delete(f"/api/contatos/pessoas/{pessoa['id']}/")
        self.assertEqual(r.status_code, 405)
        self.assertEqual(Pessoa.objects.count(), 1)


class InclusaoTests(Base):
    def test_inclui_normaliza_loga_e_liga_ao_envio(self):
        r = self.novo()
        self.assertEqual(r.status_code, 201)
        pessoa = Pessoa.objects.get()
        self.assertEqual(pessoa.email, "maria@exemplo.org")  # normalizado
        self.assertEqual(Vinculo.objects.count(), 1)
        self.assertTrue(LogContato.objects.filter(acao="INCLUSÃO", usuario=self.editor).exists())
        # o e-mail passa a ser destinatário da unidade nas telas de envio
        self.assertTrue(ContatoUnidade.objects.filter(empresa_codigo="1", unidade_codigo="10", email=pessoa.email).exists())

    def test_validacao_no_servidor(self):
        r = self.novo(email="sem-arroba", telefone="123")
        self.assertEqual(r.status_code, 400)
        self.assertIn("E-mail inválido", r.json()["erro"])
        self.assertEqual(Pessoa.objects.count(), 0)

    def test_mesmo_email_acrescenta_unidade_sem_duplicar_pessoa(self):
        self.novo()
        r = self.novo(unidade_id=self.b.id)
        self.assertEqual(r.status_code, 201)
        self.assertEqual((Pessoa.objects.count(), Vinculo.objects.count()), (1, 2))

    def test_similar_pede_decisao(self):
        self.novo()
        r = self.novo(email="outra@exemplo.org")  # mesmo nome e telefone, e-mail diferente
        self.assertEqual(r.status_code, 409)
        self.assertEqual(len(r.json()["similares"]), 1)
        self.assertEqual(Pessoa.objects.count(), 1)
        r = self.novo(email="outra@exemplo.org", ignorar_similares=True)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Pessoa.objects.count(), 2)

    def test_repetir_o_mesmo_vinculo_e_erro(self):
        self.novo()
        self.assertEqual(self.novo().status_code, 400)


class AlteracaoTests(Base):
    def setUp(self):
        super().setUp()
        self.pessoa = self.novo().json()["pessoa"]
        self.cli = self.cliente(self.editor)

    def patch(self, **dados):
        return self.cli.patch(f"/api/contatos/pessoas/{self.pessoa['id']}/", dados, format="json")

    def test_altera_telefone_e_aumenta_versao(self):
        r = self.patch(versao=1, telefone="(11) 98888-7777")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["pessoa"]["versao"], 2)
        log = LogContato.objects.get(campo="telefone")
        self.assertEqual((log.valor_anterior, log.valor_novo), ("(11) 91234-5678", "(11) 98888-7777"))

    def test_versao_antiga_da_409(self):
        self.patch(versao=1, nome="Maria S. Souza")
        r = self.patch(versao=1, telefone="(11) 98888-7777")  # a tela ainda tinha a versão 1
        self.assertEqual(r.status_code, 409)
        self.assertIn("alterado por outra pessoa", r.json()["erro"])

    def test_troca_de_email_avisa_antes_de_gravar(self):
        r = self.patch(versao=1, email="maria.nova@exemplo.org")
        self.assertEqual(r.status_code, 409)
        avisos = r.json()["avisos"]
        self.assertTrue(any("1 unidade" in a for a in avisos))
        self.assertTrue(any("telas de envio" in a for a in avisos))
        self.assertEqual(Pessoa.objects.get().email, "maria@exemplo.org")  # nada mudou

    def test_troca_de_email_confirmada_move_o_destinatario_do_envio(self):
        r = self.patch(versao=1, email="Maria.Nova@exemplo.org", confirmar_troca_email=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Pessoa.objects.get().email, "maria.nova@exemplo.org")
        self.assertEqual(list(ContatoUnidade.objects.values_list("email", flat=True)), ["maria.nova@exemplo.org"])
        self.assertTrue(LogContato.objects.filter(campo="email").exists())

    def test_email_de_outra_pessoa_e_recusado(self):
        self.novo(email="joao@exemplo.org", nome="João Lima", telefone="(11) 97777-6666")
        r = self.patch(versao=1, email="joao@exemplo.org", confirmar_troca_email=True)
        self.assertEqual(r.status_code, 400)

    def test_inativar_vinculo_nao_apaga_e_sai_do_envio(self):
        vinculo = Vinculo.objects.get()
        r = self.cli.patch(f"/api/contatos/vinculos/{vinculo.id}/", {"versao": 1, "status": "INATIVO"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Vinculo.objects.get().status, "INATIVO")
        self.assertEqual(ContatoUnidade.objects.count(), 0)
        self.assertTrue(LogContato.objects.filter(acao="INATIVAÇÃO").exists())

    def test_transferir_contato_para_outra_unidade(self):
        vinculo = Vinculo.objects.get()
        r = self.cli.patch(f"/api/contatos/vinculos/{vinculo.id}/", {"versao": 1, "unidade_id": self.b.id}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Vinculo.objects.get().unidade_id, self.b.id)
        self.assertEqual(Vinculo.objects.count(), 1)  # mudou de lugar, não duplicou
        self.assertEqual(list(ContatoUnidade.objects.values_list("unidade_codigo", flat=True)), [self.b.codigo])
        self.assertTrue(LogContato.objects.filter(acao="TRANSFERÊNCIA", campo="unidade").exists())

    def test_inativar_pessoa_inativa_todos_os_locais(self):
        self.novo(unidade_id=self.b.id)
        r = self.cli.post(f"/api/contatos/pessoas/{self.pessoa['id']}/inativar/", {"versao": 1}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Pessoa.objects.get().ativa)
        self.assertEqual(Vinculo.objects.filter(status="ATIVO").count(), 0)
        self.assertEqual(Vinculo.objects.count(), 2)  # nada foi apagado

    def test_desfazer_so_para_administrador(self):
        self.patch(versao=1, telefone="(11) 98888-7777")
        log = LogContato.objects.get(campo="telefone")
        self.assertEqual(self.cli.post(f"/api/contatos/historico/{log.id}/desfazer/").status_code, 403)
        self.assertEqual(self.cliente(self.admin).post(f"/api/contatos/historico/{log.id}/desfazer/").status_code, 200)
        self.assertEqual(Pessoa.objects.get().telefone, "(11) 91234-5678")

    def test_log_e_imutavel(self):
        log = LogContato.objects.first()
        with self.assertRaises(PermissionError):
            log.delete()
        log.campo = "x"
        with self.assertRaises(PermissionError):
            log.save()


class BuscaTests(Base):
    def test_uma_linha_por_contato_e_unidade_com_o_cluster_da_pessoa(self):
        self.novo()
        self.novo(unidade_id=self.b.id)
        self.novo(email="joao@exemplo.org", nome="João Lima", telefone="(11) 97777-6666")
        dados = self.cliente(self.leitor).get("/api/contatos/").json()
        self.assertEqual(dados["total"], 3)  # Maria em 2 unidades + João em 1
        maria = [l for l in dados["resultados"] if l["pessoa"]["nome"] == "Maria Souza"]
        self.assertEqual([l["unidade_nome"] for l in maria], ["Colégio A", "Colégio B"])
        self.assertEqual({l["pessoa"]["id"] for l in maria}, {maria[0]["pessoa"]["id"]})  # a mesma pessoa
        self.assertEqual(maria[0]["outros_locais"], 1)
        multiplos = self.cliente(self.leitor).get("/api/contatos/?multiplos=1").json()
        self.assertEqual({l["pessoa"]["nome"] for l in multiplos["resultados"]}, {"Maria Souza"})

    def test_busca_sem_acento_e_por_uniao(self):
        self.novo(nome="José Conceição", email="jose@exemplo.org")
        cli = self.cliente(self.leitor)
        self.assertEqual(cli.get("/api/contatos/?q=conceicao").json()["total"], 1)
        self.assertEqual(cli.get(f"/api/contatos/?uniao={self.uniao.id}").json()["total"], 1)
        self.assertEqual(cli.get("/api/contatos/?uniao=999").json()["total"], 0)

    def test_inativo_so_aparece_quando_pedido(self):
        self.novo()
        vinculo = Vinculo.objects.get()
        self.cliente(self.editor).patch(f"/api/contatos/vinculos/{vinculo.id}/", {"versao": 1, "status": "INATIVO"}, format="json")
        cli = self.cliente(self.leitor)
        self.assertEqual(cli.get("/api/contatos/").json()["total"], 0)
        self.assertEqual(cli.get("/api/contatos/?status=TODOS").json()["total"], 1)


def xlsx(linhas):
    livro = openpyxl.Workbook()
    aba = livro.active
    aba.title = planilha.ABA
    aba.append([t for t, _ in planilha.COLUNAS])
    for linha in linhas:
        aba.append(linha)
    saida = io.BytesIO()
    livro.save(saida)
    return SimpleUploadedFile("contatos.xlsx", saida.getvalue(), content_type=planilha.__dict__.get("XLSX", "application/octet-stream"))


class ImportacaoTests(Base):
    def importar(self, linhas):
        return self.cliente(self.admin).post("/api/contatos/importar/", {"arquivo": xlsx(linhas)}, format="multipart")

    def test_modelo_e_exportacao_baixam(self):
        self.novo()
        cli = self.cliente(self.leitor)
        for url in ("/api/contatos/modelo/", "/api/contatos/exportar/"):
            r = cli.get(url)
            self.assertEqual(r.status_code, 200)
            self.assertIn("spreadsheetml", r["Content-Type"])
        livro = openpyxl.load_workbook(io.BytesIO(cli.get("/api/contatos/exportar/").content))
        self.assertEqual(livro[planilha.ABA].max_row, 2)  # cabeçalho + 1 vínculo

    def test_modelo_traz_hierarquia_sem_codigos(self):
        livro = openpyxl.load_workbook(io.BytesIO(self.cliente(self.leitor).get("/api/contatos/modelo/").content))
        self.assertEqual([c.value for c in livro[planilha.ABA][1]][:3], ["União", "Associação", "Unidade"])
        linhas = [[c.value for c in row] for row in livro["Listas"].iter_rows(min_row=2)]
        self.assertIn("UX1|AX1", [l[7] for l in linhas])
        self.assertNotIn("10", [str(c) for l in linhas for c in l])  # nenhum código do SOC aparece

    def test_uniao_errada_nao_acha_a_unidade(self):
        r = self.importar([["UX8", "AX1", "Colégio A", "Ana Lima", "ana@exemplo.org", "", "Tesoureira", "", ""]])
        self.assertFalse(r.json()["pode_confirmar"])

    def test_previa_nao_grava_e_confirmacao_grava(self):
        r = self.importar([["UX1", "AX1", "Colégio A", "Ana Lima", "ana@exemplo.org", "(11) 91111-2222", "Tesoureira", "Pessoa", "Ativo"]])
        self.assertEqual(r.status_code, 201)
        corpo = r.json()
        self.assertEqual(corpo["previa"]["criar"], 1)
        self.assertTrue(corpo["pode_confirmar"])
        self.assertEqual(Pessoa.objects.count(), 0)  # só prévia
        r = self.cliente(self.admin).post(f"/api/contatos/importar/{corpo['importacao']}/confirmar/", {}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((Pessoa.objects.count(), Vinculo.objects.count()), (1, 1))
        self.assertEqual(ImportacaoContatos.objects.get().status, "CONFIRMADA")

    def test_importar_de_novo_nao_duplica(self):
        linha = ["UX1", "AX1", "Colégio A", "Ana Lima", "ana@exemplo.org", "(11) 91111-2222", "Tesoureira", "Pessoa", "Ativo"]
        for _ in range(2):
            job = self.importar([linha]).json()["importacao"]
            self.cliente(self.admin).post(f"/api/contatos/importar/{job}/confirmar/", {}, format="json")
        self.assertEqual((Pessoa.objects.count(), Vinculo.objects.count()), (1, 1))
        self.assertEqual(self.importar([linha]).json()["previa"]["sem_alteracao"], 1)

    def test_erros_por_linha_bloqueiam_a_confirmacao(self):
        r = self.importar([
            ["UX1", "AX1", "Colégio A", "Ana Lima", "ana@exemplo.org", "", "Tesoureira", "", ""],
            ["UX1", "AX1", "Colégio A", "Bia Reis", "email-ruim", "", "Diretora", "", ""],
            ["UX1", "AX1", "Colégio X", "Caio Dias", "caio@exemplo.org", "", "Diretor", "", ""],
        ])
        corpo = r.json()
        self.assertFalse(corpo["pode_confirmar"])
        mensagens = [e["mensagem"] for e in corpo["erros"]]
        self.assertIn("linha 3: E-mail inválido", mensagens)
        self.assertTrue(any(m.startswith("linha 4: Unidade não encontrada") for m in mensagens))
        r = self.cliente(self.admin).post(f"/api/contatos/importar/{corpo['importacao']}/confirmar/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Pessoa.objects.count(), 0)

    def test_arquivo_que_nao_e_a_planilha_modelo(self):
        r = self.cliente(self.admin).post("/api/contatos/importar/", {"arquivo": SimpleUploadedFile("x.xlsx", b"lixo")}, format="multipart")
        self.assertEqual(r.status_code, 400)

    def test_alto_impacto_exige_confirmacao_extra(self):
        # 20 vínculos existentes; a planilha muda o telefone de todos (100% > 20%)
        linhas = []
        for i in range(20):
            self.novo(nome=f"Pessoa {i}", email=f"p{i}@exemplo.org", telefone=f"(11) 9{i:04d}-0000")
            linhas.append(["UX1", "AX1", "Colégio A", f"Pessoa {i}", f"p{i}@exemplo.org", f"(11) 98{i:03d}-1111", "Diretora", "", ""])
        corpo = self.importar(linhas).json()
        self.assertTrue(corpo["previa"]["alto_impacto"])
        url = f"/api/contatos/importar/{corpo['importacao']}/confirmar/"
        r = self.cliente(self.admin).post(url, {}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.cliente(self.admin).post(url, {"confirmar_alto_impacto": True}, format="json").status_code, 200)
