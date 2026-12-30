import io
from datetime import date
from unittest.mock import patch

import openpyxl
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

PENDENCIAS = [
    {"funcionario": "Ana Lima", "codigo": "1", "empresa": "AX1", "unidade": "Colégio A", "setor": "Ensino", "data_ficha": date(2025, 11, 19),
     "tipo": "Periódico", "ficha": "331", "situacao": "Pendente", "pendencia": "Sem ASO anexado"},
    {"funcionario": "Bia Reis", "codigo": "2", "empresa": "AX1", "unidade": "Colégio B", "setor": "RH", "data_ficha": date(2025, 11, 20),
     "tipo": "Admissional", "ficha": "332", "situacao": "Pendente", "pendencia": "ASO anexado, parecer não lançado"},
]
RESUMO = [{"pendencia": "Sem ASO anexado", "qtd": 1}, {"pendencia": "ASO anexado, parecer não lançado", "qtd": 1}]


class ExportarPendenciasTests(TestCase):
    def setUp(self):
        self.cli = APIClient()
        self.cli.force_authenticate(User.objects.create_superuser("adm", password="x"))

    def baixar(self, **busca):
        with patch("core.views.painel_exames", return_value={"pendencias": {"linhas": PENDENCIAS, "resumo": RESUMO, "total": 2}}) as painel:
            r = self.cli.get("/api/exames/pendencias/exportar/", {"inicio": "2025-11-01", "fim": "2025-11-30", **busca})
        return r, painel

    def test_exporta_todas_sem_o_limite_da_tela(self):
        r, painel = self.baixar()
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        self.assertIsNone(painel.call_args.kwargs["limite_pendencias"])  # sem corte nos 500
        aba = openpyxl.load_workbook(io.BytesIO(r.content))["Pendências"]
        self.assertEqual(aba.max_row, 3)
        self.assertEqual([c.value for c in aba[1]][:2], ["Funcionário", "Código SOC"])

    def test_filtra_por_tipo_de_pendencia(self):
        r, _ = self.baixar(pendencia="Sem ASO anexado")
        aba = openpyxl.load_workbook(io.BytesIO(r.content))["Pendências"]
        self.assertEqual([aba.cell(row=2, column=1).value, aba.max_row], ["Ana Lima", 2])

    def test_sem_login_nao_baixa(self):
        r = APIClient().get("/api/exames/pendencias/exportar/", {"inicio": "2025-11-01", "fim": "2025-11-30"})
        self.assertIn(r.status_code, (401, 403))

    def test_periodo_invalido_e_400(self):
        r = self.cli.get("/api/exames/pendencias/exportar/", {"inicio": "x", "fim": "y"})
        self.assertEqual(r.status_code, 400)
