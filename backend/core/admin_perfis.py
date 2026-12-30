"""
Perfis de acesso (PerfilPermissoes) na Administração: as telas separadas pelas áreas do menu e, em cada uma, o que o
perfil pode fazer. Nada marcado numa tela = sem acesso. "Acesso total" marca tudo o que existe naquela tela.
As mesmas caixas aparecem no cadastro do usuário, para quem não usa perfil (admin_usuarios.py).
"""
from django import forms
from django.contrib import admin
from django.db.models import Count

from .acesso import ACOES, TELAS, acoes_da_tela, limpar_permissoes
from .models import PerfilPermissoes

TOTAL = "total"

# Mesmas áreas do menu do site (frontend/src/App.vue)
AREAS = [
    ("Início", ["inicio"]),
    ("Homologação", ["adocao", "relatorio", "ficha_unidade"]),
    ("Enfermagem do trabalho", ["exames", "convocacao", "envio_convocacao", "in_company", "atestados"]),
    ("Suporte de sistemas", ["usuarios", "vidas", "implantacao", "registro_treinamento", "consulta_treinamentos"]),
    ("Contatos", ["contatos"]),
    ("Análise NR1", ["questionarios", "gestao_questionarios"]),
    ("Segurança do Trabalho", ["epi", "riscos", "treinamentos"]),
    ("Certificação Geral", ["certificacao", "presenca_painel", "presenca_relatorio"]),
]


def campo(tela):
    return f"tela_{tela}"


def _campo_da_tela(tela, rotulo):
    nomes = dict(ACOES)
    escolhas = [(acao, nomes[acao]) for acao in acoes_da_tela(tela)]
    if len(escolhas) > 1:
        escolhas.insert(0, (TOTAL, "Acesso total"))
    return forms.MultipleChoiceField(label=rotulo, choices=escolhas, required=False, widget=forms.CheckboxSelectMultiple)


def campos_das_telas():
    """Um grupo de caixas para cada tela de core/acesso.py (tela nova aparece sozinha; falta só a área em AREAS)."""
    return {campo(tela): _campo_da_tela(tela, rotulo) for tela, rotulo in TELAS}


def fieldsets_das_telas(*classes):
    return [(area, {"classes": list(classes), "fields": [campo(t) for t in telas]}) for area, telas in AREAS]


def ler_marcadas(dados):
    """As caixas marcadas no formulário viram {tela: [ações]}."""
    marcadas = {}
    for tela, _ in TELAS:
        escolhidas = dados.get(campo(tela)) or []
        marcadas[tela] = acoes_da_tela(tela) if TOTAL in escolhidas else escolhidas
    return limpar_permissoes(marcadas)


class PerfilPermissoesBase(forms.ModelForm):
    class Meta:
        model = PerfilPermissoes
        fields = ["nome", "area"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for tela, acoes in (self.instance.permissoes or {}).items():
            if campo(tela) in self.fields:
                self.initial[campo(tela)] = acoes

    def clean(self):
        dados = super().clean()
        self.instance.permissoes = ler_marcadas(dados)
        if not self.instance.permissoes:
            raise forms.ValidationError("Marque ao menos uma tela: sem nada marcado o perfil não dá acesso a nada.")
        return dados


PerfilPermissoesForm = type("PerfilPermissoesForm", (PerfilPermissoesBase,), campos_das_telas())


@admin.register(PerfilPermissoes)
class PerfilPermissoesAdmin(admin.ModelAdmin):
    form = PerfilPermissoesForm
    fieldsets = [(None, {"fields": ["nome", "area"]})] + fieldsets_das_telas()
    list_display = ("nome", "area", "telas_com_acesso", "usuarios_ligados")
    search_fields = ("nome",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(total_usuarios=Count("usuarios"))

    @admin.display(description="Telas com acesso")
    def telas_com_acesso(self, perfil):
        return f"{len(perfil.permissoes)} de {len(TELAS)}"

    @admin.display(description="Usuários", ordering="total_usuarios")
    def usuarios_ligados(self, perfil):
        return perfil.total_usuarios
