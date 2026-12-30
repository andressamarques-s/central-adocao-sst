"""Testes do passo 1 (core/contatos.py). Falham até você implementar as funções; quando passarem, o passo 1 está pronto."""
from django.test import SimpleTestCase

from . import contatos as c


class NormalizacaoTests(SimpleTestCase):
    def test_texto(self):
        self.assertEqual(c.texto(None), "")
        self.assertEqual(c.texto("  oi  "), "oi")
        self.assertEqual(c.texto(123), "123")

    def test_so_digitos(self):
        self.assertEqual(c.so_digitos("11.222.333/0001-81"), "11222333000181")
        self.assertEqual(c.so_digitos("(11) 91234-5678"), "11912345678")
        self.assertEqual(c.so_digitos(None), "")

    def test_normalizar(self):
        self.assertEqual(c.normalizar("  Conceição  "), "conceicao")
        self.assertEqual(c.normalizar("UX2"), c.normalizar("Ux2"))

    def test_email_normalizado(self):
        self.assertEqual(c.email_normalizado("  Rh.AX1@Exemplo.org "), "rh.ax1@exemplo.org")
        self.assertEqual(c.email_normalizado(None), "")


class ValidacaoTests(SimpleTestCase):
    def test_email_valido(self):
        self.assertTrue(c.email_valido("a@b.co"))
        for ruim in ["", "a@b", "a b@c.com", "@c.com", "a@.com", "sem-arroba"]:
            self.assertFalse(c.email_valido(ruim), ruim)

    def test_telefone_valido(self):
        self.assertTrue(c.telefone_valido("(11) 91234-5678"))
        self.assertTrue(c.telefone_valido("+55 11 3456-7890"))
        self.assertFalse(c.telefone_valido("3456-7890"))  # sem DDD
        self.assertFalse(c.telefone_valido(""))

    def test_cnpj_valido(self):
        self.assertTrue(c.cnpj_valido("11.222.333/0001-81"))
        self.assertTrue(c.cnpj_valido("11222333000181"))
        self.assertFalse(c.cnpj_valido("11.222.333/0001-82"))  # dígito verificador errado
        self.assertFalse(c.cnpj_valido("00000000000000"))       # sequência repetida
        self.assertFalse(c.cnpj_valido("123"))


class GenericosTests(SimpleTestCase):
    def test_setor_generico(self):
        self.assertEqual(c.setor_generico("rh.ax1@exemplo.org"), "RH")
        self.assertEqual(c.setor_generico("financeiro@exemplo.org"), "Financeiro")
        self.assertEqual(c.setor_generico("RH_UX2@x.org"), "RH")

    def test_pessoa_nao_e_generico(self):
        for pessoal in ["joao.silva@x.org", "tiago@x.org", "patricia.lima@x.org", "rhaissa@x.org"]:
            self.assertIsNone(c.setor_generico(pessoal), pessoal)

    def test_nome_generico(self):
        self.assertEqual(c.nome_generico("RH", "AX1"), "RH – AX1")
