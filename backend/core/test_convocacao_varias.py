"""Exportação da convocação de várias empresas em um arquivo só, com o resumo."""
import io
from datetime import date
from unittest.mock import patch

import openpyxl
import pymupdf
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import Empresa, PerfilAcesso
from core.acesso import CHAVES as _TELAS, SOB_LIBERACAO as _SOB

TELAS_ANTIGAS = [t for t in _TELAS if t not in _SOB]  # o que um cadastro antigo via


def linha(funcionario, unidade="Colégio A", refazer=date(2026, 11, 10), situacao="NO MES"):
    return {"unidade": unidade, "unidade_codigo": unidade, "cnpj_unidade": "", "cargo": "Professor", "funcionario": funcionario,
            "funcionario_codigo": funcionario, "admissao": date(2020, 1, 1), "exame": "Exame clínico", "ultimo_pedido": None,
            "nunca_realizado": True, "data_resultado": None, "periodicidade": 12, "refazer": refazer,
            "refazer_calculado": False, "situacao": situacao}


class ExportarVariasEmpresasTests(TestCase):
    LINHAS = {"1": [linha("Bia"), linha("Caio", situacao="VENCIDO")], "2": [linha("Ana")], "3": []}

    def setUp(self):
        for codigo, nome in (("1", "Zeta"), ("2", "Alfa"), ("3", "Vazia")):
            Empresa.objects.create(codigo=codigo, nome=nome)
        self.cli = APIClient()
        self.cli.force_authenticate(User.objects.create_superuser("adm", password="x"))

    def baixar(self, cpfs=None, cliente=None, **busca):
        painel = lambda codigo, mes, **_: {"linhas": self.LINHAS[codigo]}
        cpfs = cpfs or (lambda codigo: {})
        with patch("core.views.painel_convocacao", side_effect=painel), patch("core.views.cpfs_da_empresa", side_effect=cpfs):
            return (cliente or self.cli).get("/api/convocacao/exportar/", {"mes": "2026-11", **busca})

    def abas(self, resposta):
        livro = openpyxl.load_workbook(io.BytesIO(resposta.content))
        return {aba.title: [[c for c in l] for l in aba.iter_rows(values_only=True)] for aba in livro}

    def test_sem_escolha_entram_todas_com_resumo_por_empresa(self):
        resposta = self.baixar()
        self.assertEqual(resposta.status_code, 200)
        resumo = [l[:2] for l in self.abas(resposta)["Resumo"][2:]]
        self.assertEqual(resumo, [["Alfa (2)", 1], ["Zeta (1)", 2], ["Total", 3]])

    def test_nome_do_arquivo_traz_so_as_empresas_com_exames(self):
        self.assertIn('filename="convocacao_2-1_2026-11.xlsx"', self.baixar()["Content-Disposition"])

    def test_exporta_so_as_empresas_marcadas(self):
        resumo = [l[0] for l in self.abas(self.baixar(empresas="2"))["Resumo"][2:]]
        self.assertEqual(resumo, ["Alfa (2)", "Total"])

    def test_resumo_respeita_o_filtro_de_situacao(self):
        resumo = [l[:2] for l in self.abas(self.baixar(situacao="VENCIDO"))["Resumo"][2:]]
        self.assertEqual(resumo, [["Zeta (1)", 1], ["Total", 1]])

    def test_pdf_tem_o_resumo_e_a_coluna_empresa(self):
        resposta = self.baixar(formato="pdf")
        self.assertEqual(resposta["Content-Type"], "application/pdf")
        with pymupdf.open(stream=resposta.content, filetype="pdf") as doc:
            texto = " ".join(p.get_text() for p in doc)
        for esperado in ("Resumo", "2 empresas", "Alfa", "Zeta"):
            self.assertIn(esperado, texto)

    def test_soc_fora_do_ar_gera_o_arquivo_e_avisa_quais_ficaram_sem_cpf(self):
        def cpfs(codigo):
            if codigo == "1":
                raise OSError("SOC fora do ar")
            return {}
        resposta = self.baixar(cpfs=cpfs)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta["X-Sem-Cpf"], "1")

    def test_nada_a_convocar_e_400_com_mensagem(self):
        resposta = self.baixar(empresas="3")
        self.assertEqual(resposta.status_code, 400)
        self.assertIn("Nenhum exame", resposta.json()["erro"])

    def test_data_invalida_e_400(self):
        self.assertEqual(self.baixar(de="ontem").status_code, 400)

    def test_empresa_inexistente_e_404(self):
        self.assertEqual(self.baixar(empresas="999").status_code, 404)

    def test_cliente_nao_exporta(self):
        usuario = User.objects.create_user("cliente", password="x")
        PerfilAcesso.objects.create(usuario=usuario, telas=TELAS_ANTIGAS).empresas.set(Empresa.objects.all())
        cliente = APIClient()
        cliente.force_authenticate(usuario)
        self.assertEqual(self.baixar(cliente=cliente).status_code, 403)
