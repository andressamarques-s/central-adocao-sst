"""Troca obrigatória da senha temporária: cadastro, função de troca e bloqueio no servidor."""
import re

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import PerfilAcesso
from core.acesso import CHAVES as _TELAS, SOB_LIBERACAO as _SOB

TELAS_ANTIGAS = [t for t in _TELAS if t not in _SOB]  # o que um cadastro antigo via

TEMPORARIA, NOVA = "Temp-9182-abcd", "Nova-Senha-7351"


def redefinicao(senha, confirmacao=None):
    return {"usable_password": "true", "password1": senha, "password2": senha if confirmacao is None else confirmacao}


class MarcaNoCadastroTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("chefe", password="x"))

    def marcado(self, url):
        campo = re.search(r'<input[^>]*name="perfil_acesso-0-trocar_senha"[^>]*>', self.client.get(url).content.decode())
        self.assertIsNotNone(campo, "a opção não aparece na tela")
        return "checked" in campo.group(0)

    def criar(self, login, marcar):
        dados = {"username": login, "first_name": "Pessoa", **redefinicao(TEMPORARIA),
                 "perfil_acesso-TOTAL_FORMS": "1", "perfil_acesso-INITIAL_FORMS": "0", "perfil_acesso-MIN_NUM_FORMS": "1",
                 "perfil_acesso-MAX_NUM_FORMS": "1", "perfil_acesso-0-tipo": "equipe", "perfil_acesso-0-tela_inicio": "consulta"}
        if marcar:
            dados["perfil_acesso-0-trocar_senha"] = "on"
        self.assertEqual(self.client.post("/admin/auth/user/add/", dados).status_code, 302)
        return PerfilAcesso.objects.get(usuario__username=login)

    def test_usuario_novo_vem_marcado_e_da_para_desmarcar(self):
        self.assertTrue(self.marcado("/admin/auth/user/add/"))
        self.assertTrue(self.criar("marcado", True).trocar_senha)
        self.assertFalse(self.criar("desmarcado", False).trocar_senha)

    def test_quem_ja_existe_nao_vem_marcado(self):
        usuario = User.objects.create_user("antigo", password="x")
        PerfilAcesso.objects.create(usuario=usuario, todas_empresas=True, telas=TELAS_ANTIGAS)
        self.assertFalse(self.marcado(f"/admin/auth/user/{usuario.pk}/change/"))

    def test_redefinir_a_senha_marca_somente_quando_da_certo(self):
        usuario = User.objects.create_user("antigo", password="x")
        perfil = PerfilAcesso.objects.create(usuario=usuario, todas_empresas=True, telas=TELAS_ANTIGAS)
        url = f"/admin/auth/user/{usuario.pk}/password/"
        self.client.post(url, redefinicao(TEMPORARIA, "outra"))
        perfil.refresh_from_db()
        self.assertFalse(perfil.trocar_senha)
        self.assertEqual(self.client.post(url, redefinicao(TEMPORARIA)).status_code, 302)
        perfil.refresh_from_db()
        self.assertTrue(perfil.trocar_senha)

    def test_redefinir_senha_de_quem_nao_tem_perfil_nao_quebra(self):
        usuario = User.objects.create_user("sem.perfil", password="x")
        resposta = self.client.post(f"/admin/auth/user/{usuario.pk}/password/", redefinicao(TEMPORARIA))
        self.assertEqual(resposta.status_code, 302)


class TrocaEBloqueioTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user("pessoa.ficticia", password=TEMPORARIA, is_staff=True, is_superuser=True)
        self.perfil = PerfilAcesso.objects.create(usuario=self.usuario, todas_empresas=True, trocar_senha=True, telas=TELAS_ANTIGAS)
        self.cli = APIClient()
        self.assertIs(self.entrar().json()["trocar_senha"], True)

    def entrar(self, senha=TEMPORARIA):
        return self.cli.post("/api/login/", {"usuario": "pessoa.ficticia", "senha": senha}, format="json")

    def trocar(self, nova, confirmacao=None):
        return self.cli.post("/api/trocar-senha/", {"nova_senha": nova, "confirmacao": nova if confirmacao is None else confirmacao},
                             format="json")

    def test_senhas_recusadas_com_mensagem_em_portugues_sem_mudar_nada(self):
        for nova, confirmacao, trecho in ((NOVA, "outra", "não são iguais"), (TEMPORARIA, None, "diferente da temporária"),
                                          ("teste123", None, "comum"), ("", None, "curta"), ("12345678901", None, "numérica")):
            resposta = self.trocar(nova, confirmacao)
            self.assertEqual(resposta.status_code, 400, nova)
            self.assertIn(trecho, resposta.json()["erro"])
        self.usuario.refresh_from_db()
        self.perfil.refresh_from_db()
        self.assertTrue(self.usuario.check_password(TEMPORARIA) and self.perfil.trocar_senha)

    def test_troca_desmarca_mantem_logado_e_a_senha_antiga_deixa_de_valer(self):
        resposta = self.trocar(NOVA)
        self.assertEqual((resposta.status_code, resposta.json()["trocar_senha"]), (200, False))
        self.assertIs(self.cli.get("/api/sessao/").json()["autenticado"], True)
        self.assertEqual(self.cli.get("/api/inicio/").status_code, 200)
        self.assertEqual(self.trocar("Mais-Uma-8264").status_code, 400)  # não há mais troca pendente
        self.cli.post("/api/logout/")
        self.assertEqual(self.entrar().status_code, 400)
        self.assertEqual(self.entrar(NOVA).status_code, 200)

    def test_troca_exige_login_e_token_csrf(self):
        self.assertEqual(APIClient().post("/api/trocar-senha/", {}, format="json").status_code, 403)
        sem_token = APIClient(enforce_csrf_checks=True)
        sem_token.force_login(User.objects.get(username="pessoa.ficticia"))
        self.assertEqual(sem_token.post("/api/trocar-senha/", {"nova_senha": NOVA}, format="json").status_code, 403)

    def test_com_troca_pendente_nao_ha_dados_nem_administracao(self):
        periodo = "?inicio=2026-01-01&fim=2026-09-30"
        for url in ("/api/inicio/", "/api/empresas/", "/api/exames/" + periodo, "/api/exames/pendencias/exportar/" + periodo,
                    "/api/questionarios/exportar/" + periodo, "/api/atualizacao/"):
            resposta = self.cli.get(url)
            self.assertEqual((resposta.status_code, resposta.json()["trocar_senha"]), (423, True), url)
        for url in ("/admin/", "/admin/auth/user/", "/admin/password_change/"):
            resposta = self.cli.get(url)
            self.assertEqual((resposta.status_code, resposta["Location"]), (302, "/trocar-senha"), url)

    def test_com_troca_pendente_da_para_ver_a_sessao_e_sair(self):
        self.assertEqual(self.cli.get("/api/sessao/").status_code, 200)
        self.assertEqual(self.cli.post("/api/logout/").status_code, 200)
        self.assertIs(self.cli.get("/api/sessao/").json()["autenticado"], False)

    def test_marca_feita_com_a_pessoa_ja_dentro_bloqueia_no_pedido_seguinte(self):
        self.assertEqual(self.trocar(NOVA).status_code, 200)
        PerfilAcesso.objects.update(trocar_senha=True)
        self.assertEqual(self.cli.get("/api/inicio/").status_code, 423)
