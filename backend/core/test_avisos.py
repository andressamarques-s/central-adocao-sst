"""Sino de notificações: quem envia, quem recebe, o que já foi lido e a faixa de manutenção."""
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from .models import Aviso, AvisoLido, Empresa
from .test_homologacao import cliente, pessoa

URL = "/api/notificacoes/"


@patch("core.views_avisos.copia_atrasada", return_value=None)
@patch("core.views_avisos.captcha_pendente", return_value=None)
@patch("core.views_avisos.atrasos", return_value=[])
class AvisoTests(TestCase):
    def setUp(self):
        Empresa.objects.create(codigo="1", nome="Associação Exemplo")
        quem = pessoa("envia")
        quem.perfil_acesso.pode_enviar_avisos = True
        quem.perfil_acesso.save()
        self.envia = cliente(quem)
        self.equipe = cliente(pessoa("equipe"))
        self.de_fora = cliente(pessoa("fora", todas_empresas=False))

    def enviar(self, cli=None, **dados):
        return (cli or self.envia).post(URL, {"titulo": "Aviso de teste", "texto": "Mensagem", **dados}, format="json")

    def titulos(self, cli):
        return [i["titulo"] for i in cli.get(URL).json()["itens"]]

    def datas(self, comeca, termina):
        agora = timezone.localtime()
        return {"manutencao": True, "inicio": f"{agora + timedelta(hours=comeca):%Y-%m-%dT%H:%M}",
                "fim": f"{agora + timedelta(hours=termina):%Y-%m-%dT%H:%M}"}

    def test_so_quem_foi_liberado_envia_e_retira(self, *_):
        self.assertEqual(self.enviar(self.equipe).status_code, 403)
        self.assertEqual(self.enviar(self.de_fora).status_code, 403)
        numero = self.enviar().json()["id"]
        self.assertEqual(self.equipe.delete(f"{URL}{numero}/").status_code, 403)
        self.assertEqual(self.envia.delete(f"{URL}{numero}/").status_code, 204)
        self.assertEqual(self.titulos(self.equipe), [])
        self.assertEqual(Aviso.objects.get().retirado_por.username, "envia")  # nada é apagado

    def test_cliente_so_recebe_o_que_e_para_todos(self, *_):
        self.enviar(titulo="Interno")
        self.enviar(titulo="Geral", publico="todos")
        self.assertEqual(self.titulos(self.equipe), ["Geral", "Interno"])
        self.assertEqual(self.titulos(self.de_fora), ["Geral"])

    def test_cada_pessoa_marca_o_que_leu(self, *_):
        chave = f"aviso:{self.enviar().json()['id']}"
        self.assertEqual(self.envia.get(URL).json()["nao_lidos"], 0)  # quem escreveu já leu
        self.assertEqual(self.equipe.get(URL).json()["nao_lidos"], 1)
        for _vez in range(2):
            self.assertEqual(self.equipe.post(URL + "lidas/", {"chaves": [chave]}, format="json").status_code, 204)
        self.assertEqual(self.equipe.get(URL).json()["nao_lidos"], 0)
        self.assertEqual(AvisoLido.objects.count(), 2)

    def test_manutencao_vai_para_a_faixa_e_some_no_fim(self, *_):
        self.enviar(publico="todos", **self.datas(1, 3))
        self.assertEqual(len(self.de_fora.get(URL).json()["manutencao"]), 1)
        Aviso.objects.update(fim=timezone.now() - timedelta(minutes=1))
        dados = self.de_fora.get(URL).json()
        self.assertEqual((dados["manutencao"], dados["itens"]), ([], []))

    def test_recusa_aviso_incompleto(self, *_):
        for erro in ({"titulo": " "}, {"publico": "x"}, {"manutencao": True}, self.datas(3, 1), self.datas(-3, -1),
                     {"texto": "a" * 1001}):
            self.assertEqual(self.enviar(**erro).status_code, 400, erro)
        self.assertFalse(Aviso.objects.exists())

    def test_o_aviso_automatico_e_so_para_a_equipe(self, atrasos, captcha, _copia):
        atrasos.return_value = [{"origem": "Robô", "ultima": timezone.now() - timedelta(days=3)}]
        captcha.return_value = {"desde": "2026-12-22T10:00:00"}
        self.assertEqual(self.titulos(self.equipe), ["O robô precisa de você", "Dados atrasados: Robô"])
        self.assertEqual(self.titulos(self.de_fora), [])
