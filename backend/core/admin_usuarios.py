"""
Usuários na Administração: o usuário e o perfil de acesso são cadastrados na mesma tela.

O tipo de acesso é escolhido às claras (equipe ou cliente). O que a pessoa pode fazer vem de um perfil ou, sem perfil,
das caixas marcadas só para ela; salvar sem nenhum dos dois não é aceito.
"""
from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group, User
from django.forms.models import BaseInlineFormSet
from django.contrib.auth.forms import AdminPasswordChangeForm, AdminUserCreationForm

from .acesso import (CHAVES, GRUPO_ADMIN, GRUPO_EDITOR, SOB_LIBERACAO, TELAS, permissoes_do_usuario, pode_enviar_email,
                     telas_do_usuario)
from .admin_perfis import campo, campos_das_telas, fieldsets_das_telas, ler_marcadas
from .models import PerfilAcesso

EQUIPE, CLIENTE = "equipe", "cliente"
PAPEIS_CONTATOS = {"": None, "admin": GRUPO_ADMIN}


class PerfilAcessoBase(forms.ModelForm):
    tipo = forms.ChoiceField(
        label="Tipo de acesso", widget=forms.RadioSelect,
        choices=[(EQUIPE, "Equipe interna: vê todas as empresas"),
                 (CLIENTE, "Cliente: vê só as empresas ou unidades escolhidas abaixo")])
    contatos = forms.ChoiceField(
        label="Administrador de Contatos", required=False,
        choices=[("", "Não"), ("admin", "Sim: também importa planilhas, desfaz alterações e cria uniões")],
        help_text="Quem inclui ou altera contatos é definido pelas permissões. Só para a equipe interna.")

    class Meta:
        model = PerfilAcesso
        fields = ["tipo", "empresas", "unidades", "perfil_permissoes", "area", "contatos", "pode_enviar_email", "pode_enviar_avisos", "trocar_senha"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nome, ajuda in (("empresas", "Só para cliente: empresas liberadas por inteiro."),
                            ("unidades", "Só para cliente: use quando a pessoa vê apenas algumas unidades."),
                            ("perfil_permissoes", "Sem perfil, marque abaixo o que esta pessoa pode fazer.")):
            if nome in self.fields:
                self.fields[nome].help_text = ajuda
        perfil = self.instance
        if perfil.pk:
            self.initial["tipo"] = EQUIPE if perfil.todas_empresas else CLIENTE
            grupos = set(perfil.usuario.groups.values_list("name", flat=True))
            self.initial["contatos"] = "admin" if GRUPO_ADMIN in grupos else ""
            if not perfil.perfil_permissoes_id:
                # Mostra marcado o que a pessoa já acessa (inclusive os cadastros de antes dos perfis)
                for tela, acoes in permissoes_do_usuario(perfil.usuario).items():
                    self.initial[campo(tela)] = acoes
        else:
            self.initial["trocar_senha"] = True  # usuário novo precisa criar senha ao entrar

    def clean(self):
        dados = super().clean()
        tipo = dados.get("tipo")
        if tipo == CLIENTE and not dados.get("empresas") and not dados.get("unidades"):
            self.add_error("empresas", "Escolha ao menos uma empresa ou unidade: sem isso o cliente não vê nada.")
        marcadas = {} if dados.get("perfil_permissoes") else ler_marcadas(dados)
        if not dados.get("perfil_permissoes") and not marcadas:
            self.add_error("perfil_permissoes", "Escolha um perfil, ou marque abaixo ao menos uma tela.")
        self.instance.permissoes = marcadas
        self.instance.telas = []  # lista antiga: deixa de valer quando o cadastro é salvo por aqui
        self.instance.todas_empresas = tipo == EQUIPE
        if tipo == CLIENTE:
            dados["pode_enviar_email"] = False  # envio é só da equipe
            dados["pode_enviar_avisos"] = False
        return dados

    def _save_m2m(self):
        super()._save_m2m()
        # Só mexe nos grupos de Contatos quando o papel (ou o tipo) foi alterado neste formulário
        if self._novo or {"contatos", "tipo"} & set(self.changed_data):
            usuario = self.instance.usuario
            usuario.groups.remove(*Group.objects.filter(name__in=[GRUPO_EDITOR, GRUPO_ADMIN]))
            grupo = PAPEIS_CONTATOS[self.cleaned_data.get("contatos") or ""]
            if grupo and self.cleaned_data["tipo"] == EQUIPE:
                usuario.groups.add(Group.objects.get_or_create(name=grupo)[0])

    def save(self, commit=True):
        self._novo = self.instance.pk is None
        return super().save(commit)


PerfilAcessoForm = type("PerfilAcessoForm", (PerfilAcessoBase,), campos_das_telas())


class PerfilNoUsuarioFormSet(BaseInlineFormSet):
    """No cadastro de um usuário novo o perfil é obrigatório: usuário sem perfil entra e não vê nada."""

    def _construct_form(self, i, **kwargs):
        formulario = super()._construct_form(i, **kwargs)
        if self.instance._state.adding:
            formulario.empty_permitted = False
            formulario.has_changed = lambda: True  # grava mesmo que os campos fiquem como vieram
        return formulario


class PerfilNoUsuario(admin.StackedInline):
    model = PerfilAcesso
    form = PerfilAcessoForm
    formset = PerfilNoUsuarioFormSet
    max_num = 1
    can_delete = False
    verbose_name = verbose_name_plural = "Acesso ao sistema"
    filter_horizontal = ("empresas", "unidades")
    fieldsets = [
        (None, {"fields": ["tipo", "empresas", "unidades", "trocar_senha"]}),
        ("Permissões", {
            "description": "Escolha um perfil, ou marque as telas abaixo só para esta pessoa. "
                           "As telas \"só a equipe\" e a Certificação Geral não abrem para clientes.",
            "fields": ["pode_enviar_email", "pode_enviar_avisos", "contatos", "perfil_permissoes", "area"]}),
    ] + fieldsets_das_telas("permissoes-individuais")

    # No usuário novo o bloco é obrigatório (nem removendo no navegador dá para pular). Na edição é opcional, para um
    # administrador sem perfil conseguir salvar os próprios dados.
    def get_min_num(self, request, obj=None, **kwargs):
        return 1 if obj is None else 0

    def get_extra(self, request, obj=None, **kwargs):
        return 0 if obj is None else 1

    def get_formset(self, request, obj=None, **kwargs):
        return super().get_formset(request, obj, validate_min=obj is None, **kwargs)


class NovoUsuarioForm(AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        fields = ("username", "first_name", "last_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # É o nome que aparece no histórico (quem ajustou, quem enviou); sem ele aparece só o login
        self.fields["first_name"].required = True


class RedefinirSenhaForm(AdminPasswordChangeForm):
    """Senha definida pela Administração é temporária: a pessoa cria a dela ao entrar."""

    def save(self, commit=True):
        usuario = super().save(commit)
        PerfilAcesso.objects.filter(usuario=usuario).update(trocar_senha=True)
        return usuario


class UsuarioAdmin(UserAdmin):
    add_form_template = None  # o texto padrão manda preencher o resto depois; aqui já vai tudo junto
    add_form = NovoUsuarioForm
    change_password_form = RedefinirSenhaForm
    add_fieldsets = (
        ("Dados de acesso", {"fields": ("username", "usable_password", "password1", "password2")}),
        ("Dados pessoais", {"fields": ("first_name", "last_name", "email")}),
    )
    fieldsets = (
        ("Dados de acesso", {"fields": ("username", "password", "is_active")}),
        ("Dados pessoais", {"fields": ("first_name", "last_name", "email")}),
        ("Avançado: permissões da Administração", {
            "classes": ("collapse",),
            "description": "Só para quem administra o sistema. Para usar o site, basta o perfil de acesso.",
            "fields": ("is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Datas", {"classes": ("collapse",), "fields": ("last_login", "date_joined")}),
    )
    inlines = [PerfilNoUsuario]
    list_display = ("username", "nome", "tipo_de_acesso", "telas_liberadas", "envia_email", "is_active", "is_superuser")
    list_filter = ("is_active", "perfil_acesso__todas_empresas", "is_superuser")
    list_select_related = ("perfil_acesso__perfil_permissoes",)

    @admin.display(description="Nome", ordering="first_name")
    def nome(self, usuario):
        return usuario.get_full_name() or "-"

    @admin.display(description="Tipo de acesso")
    def tipo_de_acesso(self, usuario):
        perfil = getattr(usuario, "perfil_acesso", None)
        if usuario.is_superuser:
            return "Administrador geral"
        if not perfil:
            return "Sem perfil (não vê nada)"
        return "Equipe interna" if perfil.todas_empresas else "Cliente"

    @admin.display(description="Envia e-mail", boolean=True)
    def envia_email(self, usuario):
        return pode_enviar_email(usuario)

    @admin.display(description="Permissões")
    def telas_liberadas(self, usuario):
        perfil = getattr(usuario, "perfil_acesso", None)
        if usuario.is_superuser:
            return "Todas"
        if not perfil:
            return "-"
        if perfil.perfil_permissoes:
            return f"Perfil: {perfil.perfil_permissoes}"
        liberadas = set(telas_do_usuario(usuario))
        if not liberadas:
            return "Nenhuma tela"
        if set(CHAVES) - SOB_LIBERACAO <= liberadas:  # as demonstrações não contam para "todas"
            return "Todas as telas"
        return f"Individual: {len(liberadas)} de {len(TELAS)} telas"


admin.site.unregister(User)
admin.site.register(User, UsuarioAdmin)
admin.site.unregister(Group)  # o sistema põe e tira os grupos sozinho ("Administrador de Contatos", no usuário)
