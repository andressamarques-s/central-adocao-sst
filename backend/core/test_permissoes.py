"""Perfis e permissões: tela de perfis, o que a API deixa fazer, envio de e-mail e os cadastros de antes dos perfis."""
from django.contrib.auth.models import Group, User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import get_resolver
from rest_framework.test import APIClient, APIRequestFactory

from core.acesso import (ACOES, CHAVES, ENVIAR_EMAIL, GRUPO_ADMIN, GRUPO_EDITOR, acao_do_pedido, acoes_da_tela,
                         permissoes_do_usuario, pode_enviar_email)
from core.admin_perfis import AREAS
from core.models import Empresa, PerfilAcesso, PerfilPermissoes
from core.views_contatos import nivel_contatos

PERIODO = "?inicio=2026-01-01&fim=2026-09-30"
ENVIOS = ("/api/envio-convocacao/enviar/", "/api/vidas/conciliacao/email/enviar/")


def pessoa(login, permissoes=None, **campos):
    usuario = User.objects.create_user(login, password="x")
    PerfilAcesso.objects.create(usuario=usuario, todas_empresas=campos.pop("todas_empresas", True),
                                permissoes=permissoes or {}, **campos)
    return usuario


def cliente_de(usuario):
    cli = APIClient()
    cli.force_login(User.objects.get(pk=usuario.pk))
    return cli


class CatalogoTests(TestCase):
    def test_toda_tela_esta_em_uma_area_do_admin(self):
        self.assertEqual(sorted(t for _, telas in AREAS for t in telas), sorted(CHAVES))

    def test_toda_acao_exigida_pela_api_existe_na_tela(self):
        """Ação que a tela não oferece ficaria bloqueada para todo mundo, até para o administrador."""
        fabrica, nomes = APIRequestFactory(), {a for a, _ in ACOES} | {ENVIAR_EMAIL}
        api = next(p for p in get_resolver().url_patterns if str(p.pattern) == "api/")
        conferidas = 0
        for rota in api.url_patterns:
            classe = rota.callback.view_class
            view, tela = classe(), getattr(classe, "tela", None)
            if tela is None:
                continue
            for metodo in ("get", "post", "put", "patch", "delete"):
                if not hasattr(view, metodo):
                    continue
                for sufixo in ("", "?formato=x"):
                    pedido = getattr(fabrica, metodo)("/" + sufixo)
                    pedido.query_params = pedido.GET
                    acao = acao_do_pedido(pedido, view)
                    self.assertIn(acao, nomes, rota.pattern)
                    if acao != ENVIAR_EMAIL:
                        self.assertIn(acao, acoes_da_tela(tela), f"{rota.pattern} {metodo}")
                    conferidas += 1
        self.assertGreater(conferidas, 100)


class TelaDePerfisTests(TestCase):
    url = "/admin/core/perfilpermissoes/"

    def setUp(self):
        self.client.force_login(User.objects.create_superuser("chefe", password="x"))

    def test_criar_editar_listar_e_proteger(self):
        resposta = self.client.post(self.url + "add/", {"nome": "Enfermagem", "tela_exames": ["consulta"],
                                                        "tela_certificacao": ["total"], "tela_convocacao": ["inclusao"]})
        self.assertEqual(resposta.status_code, 302)
        perfil = PerfilPermissoes.objects.get()
        self.assertEqual(perfil.permissoes, {"exames": ["consulta"], "convocacao": ["consulta", "inclusao"],
                                             "certificacao": acoes_da_tela("certificacao")})
        self.client.post(f"{self.url}{perfil.pk}/change/", {"nome": "Enfermagem", "tela_epi": ["consulta"]})
        perfil.refresh_from_db()
        self.assertEqual(perfil.permissoes, {"epi": ["consulta"]})
        PerfilAcesso.objects.create(usuario=User.objects.create_user("a"), perfil_permissoes=perfil)
        self.assertContains(self.client.get(self.url), f"1 de {len(CHAVES)}")
        self.assertContains(self.client.get(f"{self.url}{perfil.pk}/delete/"), "protegid")

    def test_recusa_perfil_vazio_e_nome_repetido(self):
        self.assertContains(self.client.post(self.url + "add/", {"nome": "Vazio"}), "Marque ao menos uma tela")
        PerfilPermissoes.objects.create(nome="X", permissoes={"epi": ["consulta"]})
        self.assertEqual(self.client.post(self.url + "add/", {"nome": "X", "tela_epi": ["consulta"]}).status_code, 200)
        self.assertEqual(PerfilPermissoes.objects.count(), 1)


class BloqueioDasAcoesTests(TestCase):
    def setUp(self):
        Empresa.objects.create(codigo="1", nome="Empresa exemplo")

    def recusado(self, resposta, trecho):
        self.assertEqual((resposta.status_code, resposta.json().get("sem_permissao")), (403, "True"), resposta.content)
        self.assertIn(trecho, resposta.json()["erro"])

    def test_so_consulta_ve_a_tela_mas_nao_exporta_nem_grava(self):
        cli = cliente_de(pessoa("leitora", {t: ["consulta"] for t in CHAVES}))
        self.assertEqual(cli.get("/api/exames/" + PERIODO).status_code, 200)
        self.recusado(cli.get("/api/exames/pendencias/exportar/" + PERIODO), "Exportar")
        self.recusado(cli.get("/api/questionarios/exportar/" + PERIODO), "Exportar")
        self.recusado(cli.post("/api/convocacao/ajustes/", {}, format="json"), "Inclusão")
        self.recusado(cli.delete("/api/convocacao/ajustes/1/"), "Exclusão")
        self.recusado(cli.patch("/api/empresas/1/configuracao/", {}, format="json"), "Alteração")
        self.recusado(cli.post("/api/certificacao/cursos/", {}, format="json"), "Inclusão")
        self.recusado(cli.post("/api/certificacao/emitir/", {}), "Exportar")
        self.recusado(cli.post("/api/vidas/conciliacao/?formato=zip", {}), "Exportar")
        self.recusado(cli.post("/api/duplicidades/descartar/", {}, format="json"), "Inclusão")
        # conferir uma planilha na tela, sem baixar nada, é consulta
        self.assertEqual(cli.post("/api/vidas/conciliacao/", {}).status_code, 400)

    def test_cada_acao_marcada_libera_so_a_dela(self):
        cli = cliente_de(pessoa("ajusta", {"convocacao": ["consulta", "inclusao"]}))
        self.assertEqual(cli.post("/api/convocacao/ajustes/", {}, format="json").status_code, 404)  # passou; não há exame
        self.recusado(cli.delete("/api/convocacao/ajustes/1/"), "Exclusão")
        self.assertEqual(cli.get("/api/exames/" + PERIODO).status_code, 403)  # tela não marcada

    def test_envio_de_email_e_por_pessoa_e_o_perfil_nao_libera(self):
        perfil = PerfilPermissoes.objects.create(nome="Tudo", permissoes={t: acoes_da_tela(t) for t in CHAVES})
        usuario = pessoa("sem.envio", perfil_permissoes=perfil)
        for url in ENVIOS:
            self.recusado(cliente_de(usuario).post(url, {}, format="json"), "enviar e-mails")
        PerfilAcesso.objects.filter(usuario=usuario).update(pode_enviar_email=True)
        for url in ENVIOS:
            self.assertNotEqual(cliente_de(usuario).post(url, {}, format="json").status_code, 403, url)
        self.assertFalse(pode_enviar_email(pessoa("de.fora", todas_empresas=False, pode_enviar_email=True)))

    def test_a_sessao_leva_as_permissoes_para_o_site_esconder_os_botoes(self):
        usuario = pessoa("do.site", {"exames": ["consulta"]}, pode_enviar_email=True)
        sessao = cliente_de(usuario).get("/api/sessao/").json()
        self.assertEqual((sessao["permissoes"], sessao["enviar_email"]), ({"exames": ["consulta"]}, True))

    def test_cadastro_antigo_continua_com_o_que_ja_fazia(self):
        antiga = pessoa("antiga", telas=[t for t in CHAVES if t not in ("registro_treinamento", "consulta_treinamentos",
                                                                       "ficha_unidade", "gestao_questionarios")])
        self.assertEqual(permissoes_do_usuario(antiga)["certificacao"], acoes_da_tela("certificacao"))
        self.assertEqual((nivel_contatos(antiga), permissoes_do_usuario(antiga)["contatos"]), ("leitor", ["consulta", "exportar"]))
        for grupo, nivel in ((GRUPO_EDITOR, "editor"), (GRUPO_ADMIN, "admin")):
            usuario = pessoa(nivel, telas=["contatos"])
            usuario.groups.add(Group.objects.get_or_create(name=grupo)[0])
            self.assertEqual((nivel_contatos(usuario), permissoes_do_usuario(usuario)["contatos"]),
                             (nivel, acoes_da_tela("contatos")))

    def test_nas_marcacoes_o_nivel_de_contatos_vem_das_caixas(self):
        self.assertEqual(nivel_contatos(pessoa("le", {"contatos": ["consulta"]})), "leitor")
        self.assertEqual(nivel_contatos(pessoa("edita", {"contatos": ["alteracao"]})), "editor")


class QuemJaEnviavaTests(TransactionTestCase):
    """A migração que cria a liberação de envio marca quem já podia enviar."""

    def migrar(self, nome):
        MigrationExecutor(connection).migrate([("core", nome)])
        return MigrationExecutor(connection).loader.project_state([("core", nome)]).apps

    def test_equipe_com_as_telas_de_envio_continua_enviando(self):
        ultima = MigrationExecutor(connection).loader.graph.leaf_nodes("core")[0][1]
        self.addCleanup(self.migrar, ultima)
        apps = self.migrar("0039_permissoes_individuais")
        Usuario, Acesso = apps.get_model("auth", "User"), apps.get_model("core", "PerfilAcesso")
        casos = {"todas": (True, []), "vidas": (True, ["vidas"]), "outra": (True, ["exames"]), "cliente": (False, [])}
        for login, (equipe, telas) in casos.items():
            Acesso.objects.create(usuario=Usuario.objects.create(username=login), todas_empresas=equipe, telas=telas)
        Acesso = self.migrar("0040_envio_de_email_por_pessoa").get_model("core", "PerfilAcesso")
        self.assertEqual(sorted(Acesso.objects.filter(pode_enviar_email=True).values_list("usuario__username", flat=True)),
                         ["todas", "vidas"])
