"""Conferência de vidas: quem já está inativo não entra em "Serão inativadas", mas continua cobrado."""
from io import BytesIO

from django.test import SimpleTestCase
from openpyxl import load_workbook

from .conciliacao import conciliar, inativos_hoje
from .exportacao import gerar_excel_conciliacao, gerar_excel_relatorio
from .test_ativos_fora import JANELA, pessoa, vida


def resultado():
    vidas = [vida(1, "Ativa Sem Retorno"), {**vida(2, "Inativa Na Contagem"), "situacao": "Inativo"},
             vida(3, "Inativada Depois Da Contagem"), vida(4, "Confere Normal")]
    return conciliar([pessoa("Confere Normal")], vidas, competencia=JANELA, ja_inativos={("1", "3")})


def textos(livro, aba):
    return [str(linha[0]) for linha in livro[aba].iter_rows(values_only=True) if linha[0]]


class JaInativasTest(SimpleTestCase):
    def test_separa_quem_ja_esta_inativo_sem_tirar_das_divergencias(self):
        r = resultado()
        self.assertEqual({d["nome"]: d["ja_inativa"] for d in r["avisar"]},
                         {"Ativa Sem Retorno": False, "Inativa Na Contagem": True, "Inativada Depois Da Contagem": True})
        t = r["totais"]
        self.assertEqual((t["avisar"], t["avisar_serao_inativadas"], t["avisar_ja_inativas"]), (3, 1, 2))
        self.assertEqual(t["soc"], t["conferem"] + t["avisar_serao_inativadas"] + t["avisar_ja_inativas"] + t["avulso"])

    def test_inativos_hoje_vem_do_cadastro(self):
        lista = [("1", {"CODIGO": 3, "SITUACAO": "Inativo"}), ("1", {"CODIGO": 4, "SITUACAO": "Ativo"})]
        self.assertEqual(inativos_hoje(lista), {("1", "3")})

    def test_planilha_da_empresa_tem_as_duas_secoes(self):
        r = resultado()
        livro = load_workbook(BytesIO(gerar_excel_conciliacao("Empresa", r["avisar"], {}, "competência 09/2026")))
        linhas = textos(livro, "Unidade")
        self.assertTrue(any(t.startswith("Serão inativadas (1)") for t in linhas), linhas)
        self.assertTrue(any(t.startswith("Já inativas no SOC, ainda cobradas (2)") for t in linhas), linhas)
        resumo = [list(linha) for linha in livro["Resumo"].iter_rows(min_row=3, values_only=True)]
        self.assertEqual(resumo[0][:3], ["Unidade", "Serão inativadas", "Já inativas (cobradas)"])
        self.assertEqual(resumo[-1][:3], ["Total", 1, 2])

    def test_relatorio_geral_separa_as_abas(self):
        r = resultado()
        livro = load_workbook(BytesIO(gerar_excel_relatorio("09/2026", "Contagem do mês", r, [("Contagem do mês", r["totais"])])))
        self.assertEqual(livro["Serão inativadas"].max_row - 2, 1)
        self.assertEqual(livro["Já inativas, ainda cobradas"].max_row - 2, 2)
