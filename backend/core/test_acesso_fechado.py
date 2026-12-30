"""Sem perfil e sem nada marcado, ninguém vê tela; a migração 0051 grava o que os cadastros antigos viam (D27)."""
from django.contrib.auth.models import Group, User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from core.acesso import CHAVES, GRUPO_EDITOR, SOB_LIBERACAO, acoes_da_tela, permissoes_do_usuario, telas_do_usuario
from core.models import PerfilAcesso, PerfilPermissoes


class AcessoVazioTests(TestCase):
    def test_cadastro_vazio_e_usuario_sem_cadastro_nao_veem_nada(self):
        vazio = User.objects.create_user("vazio", password="x")
        PerfilAcesso.objects.create(usuario=vazio, todas_empresas=True)
        sem_cadastro = User.objects.create_user("sem", password="x")
        for usuario in (vazio, sem_cadastro):
            self.assertEqual(permissoes_do_usuario(usuario), {})
            cliente = APIClient()
            cliente.force_login(usuario)
            self.assertEqual(cliente.get("/api/inicio/").status_code, 403)
            self.assertEqual(cliente.get("/api/sessao/").json()["telas"], [])

    def test_marcacao_so_com_tela_que_nao_existe_nao_libera_tudo(self):
        usuario = User.objects.create_user("velha", password="x")
        PerfilAcesso.objects.create(usuario=usuario, permissoes={"tela_que_saiu": ["consulta"]})
        self.assertEqual(telas_do_usuario(usuario), [])

    def test_superusuario_continua_vendo_tudo(self):
        self.assertEqual(telas_do_usuario(User.objects.create_superuser("chefe", password="x")), CHAVES)


class MigracaoTests(TransactionTestCase):
    def migrar(self, nome):
        MigrationExecutor(connection).migrate([("core", nome)])
        return MigrationExecutor(connection).loader.project_state([("core", nome)]).apps

    def test_quem_via_por_estar_vazio_continua_vendo_o_mesmo(self):
        ultima = MigrationExecutor(connection).loader.graph.leaf_nodes("core")[0][1]
        self.addCleanup(self.migrar, ultima)
        apps = self.migrar("0050_cobertura_de_riscos")
        Usuario, Acesso = apps.get_model("auth", "User"), apps.get_model("core", "PerfilAcesso")
        Grupo, Perfil = apps.get_model("auth", "Group"), apps.get_model("core", "PerfilPermissoes")
        perfil = Perfil.objects.create(nome="Só EPI", permissoes={"epi": ["consulta"]})
        casos = {"antiga": {}, "editora": {}, "com.lista": {"telas": ["exames"]},
                 "marcada": {"permissoes": {"epi": ["consulta"]}}, "de.perfil": {"perfil_permissoes": perfil},
                 "chefe": {}}
        for login, campos in casos.items():
            usuario = Usuario.objects.create(username=login, is_superuser=login == "chefe")
            Acesso.objects.create(usuario=usuario, todas_empresas=True, **campos)
        Usuario.objects.get(username="editora").groups.add(Grupo.objects.get_or_create(name=GRUPO_EDITOR)[0])

        self.migrar(ultima)

        gravado = {a.usuario.username: a.permissoes for a in PerfilAcesso.objects.select_related("usuario")}
        esperadas = {t: acoes_da_tela(t) for t in CHAVES if t not in SOB_LIBERACAO}
        self.assertEqual(gravado["editora"], esperadas)
        self.assertEqual(gravado["antiga"], {**esperadas, "contatos": ["consulta", "exportar"]})
        self.assertEqual((gravado["com.lista"], gravado["marcada"], gravado["de.perfil"], gravado["chefe"]),
                         ({}, {"epi": ["consulta"]}, {}, {}))
        self.assertEqual(telas_do_usuario(User.objects.get(username="com.lista")), ["exames"])
