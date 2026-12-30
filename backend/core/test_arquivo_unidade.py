import io
from datetime import date

from django.test import SimpleTestCase
from openpyxl import load_workbook

from . import exportacao
from .exportacao import gerar_excel_conciliacao


def divergente(codigo, nome, exame=None):
    return {"empresa": "Empresa", "empresa_codigo": "1", "funcionario_codigo": str(codigo), "unidade": "Unidade A", "nome": nome,
            "admissao": date(2020, 1, 1), "ultimo_exame": date(2026, 9, 1), "tipo_ultimo_exame": "Periódico",
            "exame_competencia": exame, "tipo_exame_competencia": "Demissional" if exame else ""}


def textos(arquivo):
    livro = load_workbook(io.BytesIO(arquivo))
    return livro, [linha[0] for aba in livro.worksheets[1:] for linha in aba.iter_rows(values_only=True) if linha and isinstance(linha[0], str)]


class ArquivoDaUnidadeTest(SimpleTestCase):
    def test_exame_avulso_entra_junto_com_quem_sera_inativado(self):
        arquivo = gerar_excel_conciliacao("Empresa", [divergente(1, "Ana Sem Exame"), divergente(2, "Bia Com Exame", exame=date(2026, 9, 10))], {}, "competência 09/2026")
        livro, linhas = textos(arquivo)
        self.assertTrue(any(t.startswith("Serão inativadas (2)") for t in linhas))
        self.assertFalse(any(t.startswith("Exames avulso") for t in linhas))
        nomes = [l[2] for l in livro["Unidade A"].iter_rows(values_only=True) if l and l[0] == "Empresa" and l[2] != "Nome do colaborador"]
        self.assertEqual(nomes, ["Ana Sem Exame", "Bia Com Exame"])
        resumo = [list(l) for l in livro["Resumo"].iter_rows(min_row=3, values_only=True)]
        self.assertEqual(resumo[0], ["Unidade", "Serão inativadas", "Inativados com exame", "Total"])
        self.assertEqual(resumo[-1], ["Total", 2, 0, 2])

    def test_quando_a_regra_do_avulso_for_implantada_a_secao_volta(self):
        exportacao.EXAME_AVULSO_SEPARADO = True
        try:
            arquivo = gerar_excel_conciliacao("Empresa", [divergente(1, "Ana Sem Exame"), divergente(2, "Bia Com Exame", exame=date(2026, 9, 10))], {}, "competência 09/2026")
        finally:
            exportacao.EXAME_AVULSO_SEPARADO = False
        _, linhas = textos(arquivo)
        self.assertTrue(any(t.startswith("Serão inativadas (1)") for t in linhas))
        self.assertTrue(any(t.startswith("Exames avulso (1)") for t in linhas))
