from django import forms
from django.contrib import admin
from django.db.models import Count

from . import admin_bloqueios, admin_instituicoes, admin_perfis, admin_usuarios  # noqa: F401 (registram telas da Administração)
from .contatos import normalizar, texto
from .models import (Carteira, DispensaTreinamento, Empresa, EnvioConciliacao, EnvioConvocacao, ExecucaoSincronizacao, Foto, Modulo,
                     Treinamento, Uniao, Unidade, UsuarioSoc, CampoInstitucional, EnvioPresenca, PessoaAsana)

class SemExcluir:
    """Histórico: ninguém apaga pela Administração."""

    def has_delete_permission(self, request, obj=None):
        return False


class VemDoSoc(SemExcluir):
    """Cadastro lido do SOC: não se cria nem se apaga aqui (a próxima leitura desfaria)."""

    def has_add_permission(self, request):
        return False


class ModuloForm(forms.ModelForm):
    # A chave do SOC nunca volta para a tela: em branco mantém a que está gravada
    chave = forms.CharField(label="Chave", required=False, max_length=255,
                            widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
                            help_text="Fica escondida. Deixe em branco para manter a atual.")

    class Meta:
        model = Modulo
        fields = "__all__"

    def clean_chave(self):
        chave = self.cleaned_data["chave"] or self.instance.chave
        if not chave:
            raise forms.ValidationError("Informe a chave.")
        return chave


@admin.register(Modulo)
class ModuloAdmin(admin.ModelAdmin):
    form = ModuloForm
    list_display = ('nome', 'codigo', 'tipo_saida', 'campo_data_inicio', 'campo_data_fim', 'ativo')
    search_fields = ('nome', 'codigo')

@admin.register(Empresa)
class EmpresaAdmin(VemDoSoc, admin.ModelAdmin):
    list_display = ('codigo', 'nome', 'cnpj', 'uf', 'ativo', 'atualizado_em')
    list_filter = ('ativo', 'uf')
    search_fields = ('codigo', 'nome', 'razao_social', 'cnpj')


class UniaoForm(forms.ModelForm):
    class Meta:
        model = Uniao
        fields = ['nome']

    def clean_nome(self):
        nome = texto(self.cleaned_data['nome']).upper()  # em MAIÚSCULAS, como nas outras entradas de união
        if Uniao.objects.filter(nome_busca=normalizar(nome)).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Já existe uma união com esse nome.')
        self.instance.nome_busca = normalizar(nome)
        return nome


@admin.register(Uniao)
class UniaoAdmin(admin.ModelAdmin):
    form = UniaoForm
    list_display = ('nome', 'total_de_campos', 'total_de_unidades')
    search_fields = ('nome',)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n_campos=Count('campos_presenca', distinct=True),
                                                      n_unidades=Count('unidades', distinct=True))

    @admin.display(description='Campos institucionais')
    def total_de_campos(self, uniao):
        return uniao.n_campos

    @admin.display(description='Unidades com união própria')
    def total_de_unidades(self, uniao):
        return uniao.n_unidades

    def has_delete_permission(self, request, obj=None):
        return False  # apagar deixaria campos, empresas e unidades sem união sem avisar: para trocar, renomeie

# Fotos e execuções são gravadas só pela sincronização - no admin ficam apenas para consulta
@admin.register(Foto)
class FotoAdmin(SemExcluir, admin.ModelAdmin):
    list_display = ('modulo', 'empresa_codigo', 'escopo', 'chave', 'visto_desde', 'visto_ate', 'substituido_em')
    list_filter = ('modulo', 'empresa_codigo')
    search_fields = ('empresa_codigo', 'chave')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

@admin.register(ExecucaoSincronizacao)
class ExecucaoSincronizacaoAdmin(SemExcluir, admin.ModelAdmin):
    list_display = ('modulo', 'empresa_codigo', 'iniciado_em', 'finalizado_em', 'status', 'chamadas', 'registros', 'novos', 'alterados', 'removidos')
    list_filter = ('status', 'modulo')
    search_fields = ('empresa_codigo', 'mensagem')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

@admin.register(Unidade)
class UnidadeAdmin(VemDoSoc, admin.ModelAdmin):
    list_display = ('nome', 'empresa_codigo', 'codigo', 'cnpj', 'cidade', 'uf', 'ativa')
    list_filter = ('ativa', 'uf')
    search_fields = ('nome', 'empresa_codigo', 'codigo', 'cnpj', 'cidade')


@admin.register(UsuarioSoc)
class UsuarioSocAdmin(VemDoSoc, admin.ModelAdmin):
    list_display = ('login', 'nome', 'codigo', 'ultimo_acesso', 'todas_empresas', 'login_automatico', 'lido_em')
    list_filter = ('todas_empresas', 'login_automatico', 'usuario_ativo')
    search_fields = ('login', 'nome', 'email', 'codigo')


@admin.register(EnvioConciliacao)
class EnvioConciliacaoAdmin(SemExcluir, admin.ModelAdmin):
    """Registro dos e-mails da Conciliação de vidas enviados às unidades (só leitura: é auditoria)."""
    list_display = ('enviado_em', 'empresa_codigo', 'unidade_nome', 'competencia', 'lista', 'destinatarios', 'pessoas', 'teste', 'sucesso', 'enviado_por')
    list_filter = ('sucesso', 'teste', 'lista')
    search_fields = ('empresa_codigo', 'unidade_nome', 'destinatarios')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(EnvioConvocacao)
class EnvioConvocacaoAdmin(SemExcluir, admin.ModelAdmin):
    """Registro dos e-mails de convocação enviados às unidades (só leitura: é auditoria)."""
    list_display = ('enviado_em', 'empresa_codigo', 'unidade_nome', 'mes', 'destinatarios', 'funcionarios', 'sucesso', 'enviado_por')
    list_filter = ('sucesso',)
    search_fields = ('empresa_codigo', 'unidade_nome', 'destinatarios')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Treinamento)
class TreinamentoAdmin(admin.ModelAdmin):
    """A exigência e o "ativo" se mudam direto na lista. Treinamento já registrado não se apaga: desative."""
    list_display = ("nome", "modulo", "hospital", "sede", "ativo", "ordem")
    list_editable = ("modulo", "hospital", "sede", "ativo", "ordem")
    fields = ("nome", "modulo", "hospital", "sede", "ativo", "ordem")
    search_fields = ("nome",)


@admin.register(DispensaTreinamento)
class DispensaTreinamentoAdmin(admin.ModelAdmin):
    list_display = ("treinamento", "empresa", "unidade", "criado_em", "cancelado_em")
    list_filter = ("treinamento",)
    search_fields = ("empresa_codigo", "unidade_codigo")

    @admin.display(description="Empresa")
    def empresa(self, dispensa):
        return Empresa.objects.filter(codigo=dispensa.empresa_codigo).values_list("nome", flat=True).first() or dispensa.empresa_codigo

    @admin.display(description="Unidade")
    def unidade(self, dispensa):
        return (Unidade.objects.filter(empresa_codigo=dispensa.empresa_codigo, codigo=dispensa.unidade_codigo)
                .values_list("nome", flat=True).first() or dispensa.unidade_codigo)


@admin.register(Carteira)
class CarteiraAdmin(admin.ModelAdmin):
    """A dupla e os locais que ela acompanha; no site, quem está aqui ganha a opção "Minha carteira"."""
    list_display = ("nome", "pessoas", "locais")
    search_fields = ("nome",)
    filter_horizontal = ("usuarios", "empresas", "unidades")

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("usuarios", "empresas", "unidades")

    def formfield_for_manytomany(self, campo, request, **kwargs):
        formulario = super().formfield_for_manytomany(campo, request, **kwargs)
        if campo.name == "usuarios":
            formulario.queryset = formulario.queryset.order_by("first_name", "username")
            formulario.label_from_instance = lambda u: f"{u.get_full_name()} ({u.username})" if u.get_full_name() else u.username
        return formulario

    @admin.display(description="Pessoas")
    def pessoas(self, carteira):
        return ", ".join(u.get_full_name() or u.username for u in carteira.usuarios.all()) or "-"

    @admin.display(description="Locais")
    def locais(self, carteira):
        return f"{len(carteira.empresas.all())} empresa(s) e {len(carteira.unidades.all())} unidade(s)"

@admin.register(PessoaAsana)
class PessoaAsanaAdmin(admin.ModelAdmin):
    list_display = ("usuario", "email_usado", "projeto")

    @admin.display(description="E-mail no Asana")
    def email_usado(self, pessoa):
        return pessoa.email or pessoa.usuario.email or "-"


@admin.register(CampoInstitucional)
class CampoInstitucionalAdmin(admin.ModelAdmin):
    """Campos da planilha de presença (coluna CAMPO): nome, união e quem recebe o relatório por e-mail."""
    list_display = ('sigla', 'nome', 'uniao', 'emails')
    list_filter = ('uniao',)
    search_fields = ('sigla', 'nome', 'emails')


@admin.register(EnvioPresenca)
class EnvioPresencaAdmin(SemExcluir, admin.ModelAdmin):
    """E-mails de presença enviados aos campos (só leitura: é auditoria)."""
    list_display = ('enviado_em', 'campo', 'inicio', 'fim', 'destinatarios', 'registros', 'teste', 'sucesso', 'enviado_por')
    list_filter = ('sucesso', 'teste')
    search_fields = ('campo', 'destinatarios')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False