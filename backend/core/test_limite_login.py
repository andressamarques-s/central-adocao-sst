"""Limite de tentativas de login: bloqueio por usuário e computador, aviso no site e desbloqueio pela Administração."""
from django.contrib.auth.models import User
from django.test import TestCase

SENHA = "Senha-certa-123"
TELA = "/admin/axes/accessattempt/"


class LimiteDeLoginTests(TestCase):
    def setUp(self):
        User.objects.create_user("alvo", password=SENHA)

    def entrar(self, senha=SENHA, usuario="alvo", **extra):
        return self.client_class().post("/api/login/", {"usuario": usuario, "senha": senha},
                                        content_type="application/json", **extra)

    def bloquear(self):
        for _ in range(4):
            self.assertEqual(self.entrar("errada").status_code, 400)
        return self.entrar("errada")

    def test_quinta_senha_errada_bloqueia_e_a_certa_nao_entra(self):
        for resposta in (self.bloquear(), self.entrar()):
            self.assertEqual(resposta.status_code, 429)
            self.assertIn("Muitas tentativas", resposta.json()["erro"])

    def test_nao_atinge_outra_pessoa_nem_outro_computador(self):
        User.objects.create_user("colega", password=SENHA)
        self.bloquear()
        self.assertEqual(self.entrar(usuario="colega").status_code, 200)
        self.assertEqual(self.entrar(REMOTE_ADDR="10.0.0.99").status_code, 200)

    def test_entrar_com_a_senha_certa_zera_a_contagem(self):
        for _ in range(2):
            for _ in range(4):
                self.entrar("errada")
            self.assertEqual(self.entrar().status_code, 200)

    def test_administracao_mostra_o_bloqueio_e_remover_libera(self):
        self.bloquear()
        self.client.force_login(User.objects.create_superuser("chefe", password="x"))
        lista = self.client.get(TELA)
        self.assertContains(lista, "Bloqueado")
        pk = lista.context["cl"].result_list[0].pk
        self.assertEqual(self.client.get(f"{TELA}{pk}/change/").status_code, 200)
        self.client.post(TELA, {"action": "delete_selected", "_selected_action": [pk], "post": "yes"})
        self.assertEqual(self.entrar().status_code, 200)
