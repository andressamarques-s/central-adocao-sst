"""
Modelos de declaração (vários por curso, nos dois formatos de PDF) e leitura das colunas da planilha.
Tudo roda numa pasta temporária com PDFs de teste: o cursos.json e os modelos reais não são tocados.
"""
import json
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pymupdf
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from certificacao import store
from certificacao.declaracao import TEXTO_BRIGADA, gerar_declaracao
from certificacao.planilha import ler_planilha

PARAGRAFO = ("A Instituição DECLARA que o colégio formou os colaboradores abaixo.\n"
             "Texto de exemplo na segunda linha do parágrafo.")
DATA = "Cidade Exemplo - UF 01 de Janeiro de 2026"


def _pagina(doc, paragrafo=True, data=False):
    pagina = doc.new_page(width=595, height=842)
    if paragrafo:
        pagina.insert_textbox(pymupdf.Rect(70, 120, 525, 180), PARAGRAFO, fontsize=10)
    if data:
        pagina.insert_text((320, 700), DATA, fontsize=10)
    return pagina


def _tabela_pontilhada(pagina, linhas):
    """Tabela como a dos modelos reais: cada coluna é um desenho preenchido feito de muitos pontos."""
    for x0, x1 in ((95, 297), (298, 500)):
        forma = pagina.new_shape()
        for k in range(linhas + 1):
            y = 254 + k * 36
            for i in range(60):
                x = x0 + i * (x1 - x0 - 1) / 59
                forma.draw_rect(pymupdf.Rect(x, y, x + 1, y + 0.5))
        forma.finish(fill=(0, 0, 0), color=None)
        forma.commit()


def pdf_pagina_unica(paginas_extras=2):
    """Declaração pronta usada como modelo: parágrafo e data na 1ª página, e sobras nas seguintes."""
    doc = pymupdf.open()
    _pagina(doc, data=True)
    for _ in range(paginas_extras):
        _pagina(doc, data=True)
    return doc.tobytes()


def pdf_com_assinaturas(linhas_tabela=3):
    """1ª página com parágrafo e tabela (cabeçalho + 2 pessoas, por padrão); 2ª com a data e as assinaturas."""
    doc = pymupdf.open()
    _tabela_pontilhada(_pagina(doc), linhas_tabela)
    _pagina(doc, data=True).insert_text((100, 760), "ASSINATURA DE TESTE", fontsize=10)
    return doc.tobytes()


def envio(conteudo, nome="modelo.pdf"):
    return SimpleUploadedFile(nome, conteudo, content_type="application/pdf")


class PastaTemporaria:
    """Aponta o cadastro de cursos e os modelos para uma pasta descartável."""

    def setUp(self):
        super().setUp()
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.dados = Path(pasta.name)
        self.layouts = self.dados / "layouts"
        for alvo, valor in (("certificacao.store.DADOS_DIR", self.dados), ("certificacao.store.ARQ", self.dados / "cursos.json"),
                            ("certificacao.store.LAYOUTS_DIR", self.layouts), ("certificacao.declaracao.LAYOUTS_DIR", self.layouts),
                            ("core.views_certificacao.LAYOUTS_DIR", self.layouts)):
            remendo = patch(alvo, valor)
            remendo.start()
            self.addCleanup(remendo.stop)
        self.chave = store.criar_curso("Curso de teste", "padrao")

    def salvar(self, nome, conteudo, did=None):
        return store.salvar_declaracao(self.chave, did, nome, TEXTO_BRIGADA, "CURSO", "o",
                                       envio(conteudo) if conteudo else None)

    def modelos(self):
        return store.carregar()[self.chave]["declaracoes"]

    def pdfs(self):
        return sorted(p.name for p in self.layouts.glob("*.pdf"))

    def gerar(self, modelo, quantas):
        pessoas = [(f"Pessoa {i:02d} Teste", "000.000.000-00") for i in range(quantas)]
        pdf = gerar_declaracao(modelo, pessoas, "Escola", "a", "CURSO", date(2026, 11, 1), date(2026, 11, 1), 8,
                               date(2026, 11, 26))
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            textos = [p.get_text() for p in doc]
        for nome, _ in pessoas:
            self.assertEqual(sum(t.count(nome) for t in textos), 1, nome)
        return textos


class ModelosDeDeclaracaoTests(PastaTemporaria, SimpleTestCase):

    def test_curso_aceita_varios_modelos(self):
        self.salvar("Assinatura 1", pdf_pagina_unica())
        self.salvar("Assinatura 2", pdf_pagina_unica())
        self.assertEqual([m["nome"] for m in self.modelos()], ["Assinatura 1", "Assinatura 2"])
        self.assertEqual(len(self.pdfs()), 2)

    def test_editar_sem_pdf_mantem_o_arquivo(self):
        modelo = self.salvar("Antigo", pdf_pagina_unica())
        self.salvar("Novo nome", None, did=modelo["id"])
        self.assertEqual([(m["nome"], m["arquivo"]) for m in self.modelos()], [("Novo nome", modelo["arquivo"])])

    def test_trocar_o_pdf_apaga_o_arquivo_anterior(self):
        modelo = self.salvar("Modelo", pdf_pagina_unica())
        novo = self.salvar("Modelo", pdf_com_assinaturas(), did=modelo["id"])
        self.assertEqual(self.pdfs(), [novo["arquivo"]])

    def test_excluir_um_modelo_mantem_os_outros(self):
        primeiro = self.salvar("Um", pdf_pagina_unica())
        segundo = self.salvar("Dois", pdf_pagina_unica())
        store.excluir_declaracao(self.chave, primeiro["id"])
        self.assertEqual([m["id"] for m in self.modelos()], [segundo["id"]])
        self.assertEqual(self.pdfs(), [segundo["arquivo"]])

    def test_criar_sem_pdf_e_recusado(self):
        with self.assertRaisesMessage(ValueError, "Envie o PDF"):
            self.salvar("Sem arquivo", None)

    def test_pdf_sem_a_palavra_declara_e_recusado_e_nao_deixa_arquivo(self):
        doc = pymupdf.open()
        _pagina(doc, paragrafo=False, data=True)
        with self.assertRaisesMessage(ValueError, "DECLARA"):
            self.salvar("Ruim", doc.tobytes())
        self.assertEqual((self.pdfs(), self.modelos()), ([], []))

    def test_pagina_unica_guarda_so_a_primeira_pagina_e_repete_conforme_as_pessoas(self):
        modelo = self.salvar("Única", pdf_pagina_unica(paginas_extras=2))
        with pymupdf.open(self.layouts / modelo["arquivo"]) as doc:
            self.assertEqual(len(doc), 1)
        paginas = self.gerar(modelo, 25)  # 10 por página
        self.assertEqual(len(paginas), 3)
        self.assertTrue(all("Cidade Exemplo - UF 26 de Novembro de 2026" in t for t in paginas))

    def test_assinaturas_em_outra_pagina_vao_uma_vez_no_fim(self):
        modelo = self.salvar("Com assinaturas", pdf_com_assinaturas(linhas_tabela=3))
        paginas = self.gerar(modelo, 5)  # 2 por página
        self.assertEqual(len(paginas), 4)
        self.assertEqual(["ASSINATURA DE TESTE" in t for t in paginas], [False, False, False, True])
        self.assertIn("Cidade Exemplo - UF 26 de Novembro de 2026", paginas[-1])

    def test_cadastro_antigo_de_um_modelo_vira_lista(self):
        antigo = {"arquivo": "velho.pdf", "texto": "t", "nome_curso": "c", "artigo": "o"}
        store.ARQ.write_text(json.dumps({"x": {"titulo": "X", "tipo": "padrao", "layouts": [], "declaracao": antigo}}), encoding="utf-8")
        curso = store.carregar()["x"]
        self.assertNotIn("declaracao", curso)
        self.assertEqual(curso["declaracoes"], [{"id": "d1", "nome": "Padrão", **antigo}])


class ApiDeclaracoesTests(PastaTemporaria, TestCase):
    def setUp(self):
        super().setUp()
        self.cli = APIClient()
        self.cli.force_authenticate(User.objects.create_superuser("adm", password="x"))
        self.url = f"/api/certificacao/cursos/{self.chave}/declaracoes/"

    def criar(self, nome):
        return self.cli.post(self.url, {"nome": nome, "texto": TEXTO_BRIGADA, "artigo": "o",
                                        "arquivo": envio(pdf_pagina_unica())}, format="multipart")

    def test_cria_altera_mostra_previa_e_remove(self):
        resposta = self.criar("A")
        self.assertEqual(resposta.status_code, 201)
        um = f"{self.url}{resposta.json()['id']}/"
        self.assertEqual(self.cli.post(um, {"nome": "B", "texto": TEXTO_BRIGADA, "artigo": "a"}, format="multipart").status_code, 200)
        self.assertEqual(self.cli.get(f"{um}previa/")["Content-Type"], "image/png")
        self.assertEqual(self.cli.delete(um).status_code, 200)
        self.assertEqual(self.modelos(), [])

    def test_modelo_inexistente_e_404(self):
        self.assertEqual(self.cli.delete(f"{self.url}nao-existe/").status_code, 404)

    def test_emissao_usa_o_modelo_escolhido(self):
        self.criar("A")
        escolhido = self.criar("B").json()
        with patch("core.views_certificacao.gerar_declaracao", return_value=b"%PDF-1.4") as gerar:
            resposta = self.cli.post("/api/certificacao/declaracao/", {
                "curso": self.chave, "modelo": escolhido["id"], "nome": ["Ana"], "cpf": [""],
                "data_inicio": "2026-11-01", "horas": "8"}, format="multipart")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(gerar.call_args.args[0]["id"], escolhido["id"])


class ColunasDaPlanilhaTests(SimpleTestCase):
    def ler(self, texto):
        return ler_planilha(SimpleUploadedFile("lista.csv", texto.encode("utf-8")), unicos=False)

    def test_aceita_complemento_no_titulo_e_ignora_acento_e_pontuacao(self):
        linhas = self.ler("NOME COMPLETO - FUNCIONÁRIO;CPF - FUNCIONÁRIO;Data de Finalização.\nAna Lima;123;01/11/2026\n")
        self.assertEqual((linhas[0]["nome"], linhas[0]["cpf"], linhas[0]["fin"]), ("Ana Lima", "123", "01/11/2026"))

    def test_coluna_chamada_so_nome_vale_mais_que_outra_que_comeca_com_nome(self):
        linhas = self.ler("Nome da empresa;Nome;CPF\nEscola;Ana Lima;123\n")
        self.assertEqual(linhas[0]["nome"], "Ana Lima")

    def test_titulo_exato_vale_mesmo_vindo_depois_de_um_parecido(self):
        linhas = self.ler("Nome;CPF do responsável;CPF\nAna Lima;999;123\n")
        self.assertEqual(linhas[0]["cpf"], "123")
