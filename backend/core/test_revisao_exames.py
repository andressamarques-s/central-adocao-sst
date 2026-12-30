"""Revisão semanal: os exames (201173) voltam 12 meses; a data do exame pode ser lançada meses depois da ficha."""
from datetime import date
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from core.models import Empresa, Modulo

COMANDO = "core.management.commands.sincronizar_registros"


class RevisaoDeExamesTests(TestCase):

    def setUp(self):
        Empresa.objects.create(codigo="1", nome="Cliente A", ativo=True)
        Modulo.objects.create(nome="Exames", codigo="201173", chave="x")

    def janelas(self, *opcoes):
        with mock.patch(f"{COMANDO}.SocCliente") as cliente, mock.patch(f"{COMANDO}.time.sleep"), \
                mock.patch(f"{COMANDO}.timezone.localdate", return_value=date(2026, 12, 11)):
            cliente.return_value.consultar.return_value = []
            call_command("sincronizar_registros", "--fonte", "exames", *opcoes, stdout=StringIO())
            return [c.args[1]["dataInicio"] for c in cliente.return_value.consultar.call_args_list]

    def test_dia_a_dia_continua_curto(self):
        self.assertEqual(self.janelas("--dias", "7"), ["05/12/2026"])
        self.assertEqual(self.janelas("--dias", "90"), ["13/09/2026", "01/10/2026", "01/11/2026", "01/12/2026"])

    def test_revisao_rele_12_meses_de_exames(self):
        janelas = self.janelas("--dias", "90", "--revisao")
        self.assertEqual(len(janelas), 13)  # uma chamada por mês, todas as empresas juntas
        self.assertEqual((janelas[0], janelas[-1]), ("12/12/2025", "01/12/2026"))
