"""A chave do Exporta Dados não pode ir para as mensagens de erro (chave e endereço inventados)."""
import traceback
from types import SimpleNamespace
from unittest.mock import patch

import requests
from django.test import SimpleTestCase

from .soc_cliente import SocCliente, SocErro

CHAVE = "chave-inventada-123"
MODULO = SimpleNamespace(codigo="999", chave=CHAVE, tipo_saida="json", parametros_fixos={})


def resposta(status, texto=""):
    r = requests.models.Response()
    r.status_code, r.reason, r._content = status, "Erro", texto.encode()
    r.url = requests.Request("GET", "https://exemplo.invalid/WebSoc/exportadados",
                             params={"parametro": '{"chave": "%s"}' % CHAVE}).prepare().url
    return r


class ChaveNosErrosTests(SimpleTestCase):
    def erro(self, tipo, **get):
        with patch("core.soc_cliente.requests.get", **get), self.assertRaises(tipo) as pego:
            SocCliente().consultar(MODULO)
        rastro = "".join(traceback.format_exception(pego.exception))
        self.assertNotIn(CHAVE, rastro)
        return str(pego.exception)

    def test_erro_http_fica_sem_a_chave(self):
        texto = self.erro(requests.HTTPError, return_value=resposta(500))
        self.assertIn("500", texto)
        self.assertIn("parametro=(oculto)", texto)

    def test_falha_de_conexao_fica_sem_a_chave(self):
        original = f"Max retries exceeded with url: /exportadados?parametro=%7B{CHAVE}%7D (Caused by X)"
        texto = self.erro(requests.ConnectionError, side_effect=requests.ConnectionError(original))
        self.assertEqual(texto, "Max retries exceeded with url: /exportadados?parametro=(oculto) (Caused by X)")

    def test_resposta_do_soc_que_repete_a_chave(self):
        for conteudo in (f"Chave {CHAVE} inválida", '{"erro": "chave %s"}' % CHAVE):
            self.assertIn("(oculto)", self.erro(SocErro, return_value=resposta(200, conteudo)))
