"""Cadastro de usuário na Administração: usuário e perfil de acesso na mesma tela."""
from django.contrib.auth.models import Group, User
from django.test import TestCase

from core.acesso import CHAVES, SOB_LIBERACAO, telas_do_usuario
from core.models import Empresa, PerfilAcesso, PerfilPermissoes
from core.acesso import CHAVES as _TELAS, SOB_LIBERACAO as _SOB

TELAS_ANTIGAS = [t for t in _TELAS if t not in _SOB]  # o que um cadastro antigo via

NOVO = "/admin/auth/user/add/"
EDITOR, ADMINISTRADOR = "Contatos - Editor", "Contatos - Administrador"


class CadastroDeUsuarioTests(TestCase):
    def setUp(self):
        self.master = User.objects.create_superuser("adm.suporte", password="x")
        self.client.force_login(self.master)
        self.empresa = Empresa.objects.create(codigo="1", nome="Empresa exemplo")

    def perfil(self, inicial=0, id="", usuario="", **campos):
        dados = {"perfil_acesso-TOTAL_FORMS": "1", "perfil_acesso-INITIAL_FORMS": str(inicial),
                 "perfil_acesso-MIN_NUM_FORMS": "0", "perfil_acesso-MAX_NUM_FORMS": "1",
                 "perfil_acesso-0-id": id, "perfil_acesso-0-usuario": usuario,
                 "perfil_acesso-0-contatos": ""}
        dados.update({f"perfil_acesso-0-{k}": v for k, v in campos.items()})
        return dados

    def criar(self, **campos):
        dados = {"username": "nova.pessoa", "first_name": "Nova", "last_name": "Pessoa", "email": "",
                 "usable_password": "true", "password1": "Senha-Forte-2026!", "password2": "Senha-Forte-2026!"}
        return self.client.post(NOVO, {**dados, **self.perfil(**campos)})

    def assertRecusado(self, resposta, mensagem):
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, mensagem)
        self.assertFalse(User.objects.filter(username="nova.pessoa").exists())

    def test_tela_de_novo_usuario_vem_em_portugues_com_o_perfil(self):
        resposta = self.client.get(NOVO)
        for texto in ("Tipo de acesso", "Permissões", "perfil_acesso-0-perfil_permissoes", "Pode enviar e-mails",
                      "Administrador de Contatos", "Salvar"):
            self.assertContains(resposta, texto)

    def test_cria_pessoa_da_equipe_com_permissoes_individuais_e_papel_em_contatos(self):
        resposta = self.criar(tipo="equipe", tela_inicio=["consulta"], tela_contatos=["total"], contatos="admin",
                              pode_enviar_email="on")
        self.assertEqual(resposta.status_code, 302)
        usuario = User.objects.get(username="nova.pessoa")
        self.assertTrue(usuario.perfil_acesso.todas_empresas)
        self.assertEqual(usuario.perfil_acesso.permissoes,
                         {"inicio": ["consulta"], "contatos": ["consulta", "inclusao", "alteracao", "exportar"]})
        self.assertEqual(telas_do_usuario(usuario), ["inicio", "contatos"])
        self.assertEqual([g.name for g in usuario.groups.all()], [ADMINISTRADOR])
        self.assertTrue(usuario.perfil_acesso.pode_enviar_email)
        self.assertTrue(usuario.check_password("Senha-Forte-2026!"))
        self.assertEqual((usuario.is_staff, usuario.is_superuser), (False, False))

    def test_cria_cliente_com_perfil_e_as_marcacoes_sao_ignoradas(self):
        modelo = PerfilPermissoes.objects.create(nome="Consulta", permissoes={"exames": ["consulta"]})
        resposta = self.criar(tipo="cliente", empresas=[self.empresa.pk], perfil_permissoes=str(modelo.pk),
                              tela_epi=["consulta"], contatos="admin", pode_enviar_email="on")
        self.assertEqual(resposta.status_code, 302)
        usuario = User.objects.get(username="nova.pessoa")
        self.assertEqual((usuario.perfil_acesso.perfil_permissoes, usuario.perfil_acesso.permissoes), (modelo, {}))
        self.assertEqual(telas_do_usuario(usuario), ["exames"])
        self.assertEqual(list(usuario.perfil_acesso.empresas.all()), [self.empresa])
        self.assertFalse(usuario.groups.exists())  # papel em Contatos não vale para cliente
        self.assertFalse(usuario.perfil_acesso.pode_enviar_email)  # nem o envio de e-mail
        # mudar o perfil muda para quem o usa
        modelo.permissoes = {"epi": ["consulta"]}
        modelo.save()
        self.assertEqual(telas_do_usuario(User.objects.get(pk=usuario.pk)), ["epi"])
        self.assertContains(self.client.get("/admin/auth/user/"), "Perfil: Consulta")

    def test_cadastro_antigo_aparece_marcado_e_mantem_o_acesso(self):
        usuario = User.objects.create_user("antiga", password="x")
        perfil = PerfilAcesso.objects.create(usuario=usuario, todas_empresas=True, telas=["exames", "certificacao"])
        self.assertEqual(telas_do_usuario(usuario), ["exames", "certificacao"])
        formulario = self.client.get(f"/admin/auth/user/{usuario.pk}/change/").context["inline_admin_formsets"][0].formset.forms[0]
        self.assertEqual(formulario.initial["tela_certificacao"], ["consulta", "inclusao", "alteracao", "exclusao", "exportar"])
        self.assertEqual(formulario.initial["tela_exames"], ["consulta", "exportar"])
        self.assertNotIn("tela_epi", formulario.initial)
        perfil.telas = []
        perfil.save()
        self.assertEqual(telas_do_usuario(User.objects.get(pk=usuario.pk)), [])  # lista vazia: nenhuma tela
        self.assertContains(self.client.get("/admin/auth/user/"), "Nenhuma tela")

    def test_demonstracao_so_abre_para_quem_for_liberado(self):
        self.assertTrue(SOB_LIBERACAO <= set(telas_do_usuario(self.master)))  # administrador vê tudo
        antiga = User.objects.create_user("sem.lista", password="x")
        PerfilAcesso.objects.create(usuario=antiga, todas_empresas=True, telas=TELAS_ANTIGAS)  # cadastro antigo, que vê "todas"
        self.assertFalse(SOB_LIBERACAO & set(telas_do_usuario(antiga)))
        resposta = self.criar(tipo="equipe", tela_ficha_unidade=["consulta"], tela_gestao_questionarios=["consulta"])
        self.assertEqual(resposta.status_code, 302)
        # quem acompanha os questionários ganha junto a tela Questionários (a caixinha marca sozinha)
        self.assertEqual(telas_do_usuario(User.objects.get(username="nova.pessoa")),
                         ["ficha_unidade", "questionarios", "gestao_questionarios"])

    def test_sem_escolher_o_tipo_de_acesso_nao_cria(self):
        self.assertRecusado(self.criar(), "Este campo é obrigatório")

    def test_remover_o_bloco_do_perfil_nao_permite_criar_sem_perfil(self):
        dados = {"username": "nova.pessoa", "first_name": "Nova", "usable_password": "true",
                 "password1": "Senha-Forte-2026!", "password2": "Senha-Forte-2026!"}
        sem_formulario = {**self.perfil(), "perfil_acesso-TOTAL_FORMS": "0"}
        resposta = self.client.post(NOVO, {**dados, **sem_formulario})
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(User.objects.filter(username="nova.pessoa").exists())

    def test_sem_marcar_tela_nao_libera_tudo_por_engano(self):
        self.assertRecusado(self.criar(tipo="equipe"), "marque abaixo ao menos uma tela")

    def test_cliente_sem_empresa_nem_unidade_e_recusado(self):
        self.assertRecusado(self.criar(tipo="cliente", tela_inicio=["consulta"]), "ao menos uma empresa ou unidade")

    def test_nome_e_obrigatorio_porque_aparece_no_historico(self):
        dados = {"username": "nova.pessoa", "first_name": "", "usable_password": "true",
                 "password1": "Senha-Forte-2026!", "password2": "Senha-Forte-2026!"}
        resposta = self.client.post(NOVO, {**dados, **self.perfil(tipo="equipe", tela_inicio=["consulta"])})
        self.assertRecusado(resposta, "Este campo é obrigatório")

    def editar(self, usuario, perfil):
        return self.client.post(f"/admin/auth/user/{usuario.pk}/change/", {
            "username": usuario.username, "first_name": "Nome", "last_name": "", "email": "", "is_active": "on",
            "is_superuser": "on" if usuario.is_superuser else "", "is_staff": "on" if usuario.is_staff else "",
            "groups": [g.pk for g in usuario.groups.all()], "date_joined_0": "26/11/2026", "date_joined_1": "10:00:00", **perfil})

    def test_administrador_sem_perfil_salva_os_dados_sem_precisar_criar_um(self):
        vazio = self.perfil(usuario=str(self.master.pk), trocar_senha="on")
        self.assertEqual(self.editar(self.master, vazio).status_code, 302)
        self.assertFalse(PerfilAcesso.objects.exists())

    def test_trocar_o_papel_em_contatos_atualiza_o_grupo_e_mantem_os_outros(self):
        usuario = User.objects.create_user("pessoa", password="x")
        perfil = PerfilAcesso.objects.create(usuario=usuario, todas_empresas=True, telas=["contatos"])
        usuario.groups.add(Group.objects.get_or_create(name=EDITOR)[0], Group.objects.create(name="Outro grupo"))
        dados = self.perfil(inicial=1, id=str(perfil.pk), usuario=str(usuario.pk), tipo="equipe", tela_contatos=["consulta"], contatos="admin", trocar_senha="on")
        self.assertEqual(self.editar(usuario, dados).status_code, 302)
        self.assertEqual(sorted(g.name for g in usuario.groups.all()), [ADMINISTRADOR, "Outro grupo"])

    def test_lista_mostra_o_tipo_de_acesso(self):
        User.objects.create_user("sem.perfil", password="x")
        resposta = self.client.get("/admin/auth/user/")
        self.assertContains(resposta, "Sem perfil (não vê nada)")
        self.assertContains(resposta, "Administrador geral")

    def test_pagina_inicial_separada_por_assunto(self):
        resposta = self.client.get("/admin/")
        self.assertEqual([s["name"] for s in resposta.context["app_list"]],
                         ["Do dia a dia", "Vem do SOC", "Histórico", "Técnico"])
        self.assertContains(resposta, "Central de Homologações")

    def test_o_resto_do_sistema_nao_muda_de_idioma(self):
        from django.utils import translation
        self.client.get("/admin/")
        self.assertEqual(self.client.get("/api/sessao/").status_code, 200)
        self.assertNotEqual(translation.get_language(), "pt-br")
