"""
Administração: a lista de instituições acompanhadas (quem conta no painel de 2027), a importação da planilha e a tela
"Classificar unidades", para o que entrou no SOC e ainda não está na lista, com o que já foi decidido e o desfazer.
"""
from collections import Counter

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path

from .instituicoes import (PlanilhaInvalida, a_classificar, chave_de, classificar, digitos, do_soc, importar, ligar)
from .models import Empresa, Instituicao, Unidade, UnidadeClassificada

LIMITE_DA_PLANILHA = 1024 * 1024


def _decididas():
    """O que alguém classificou à mão, com os nomes para a tela."""
    escolhas = list(UnidadeClassificada.objects.select_related("instituicao", "por"))
    empresas = dict(Empresa.objects.values_list("codigo", "nome"))
    unidades = {(e, c): n for e, c, n in Unidade.objects.values_list("empresa_codigo", "codigo", "nome")}
    return [{"id": c.pk, "empresa": empresas.get(c.empresa_codigo, c.empresa_codigo),
             "unidade": unidades.get((c.empresa_codigo, c.unidade_codigo), c.unidade_codigo),
             "ficou_em": str(c.instituicao) if c.instituicao else "Não acompanhar",
             "por": (c.por.get_full_name() or c.por.username) if c.por else "", "em": c.em} for c in escolhas]


class InstituicaoForm(forms.ModelForm):
    class Meta:
        model = Instituicao
        fields = ["nome", "associacao", "cnpjs", "igrejas", "acompanhar"]

    def clean_associacao(self):
        return self.cleaned_data["associacao"].strip().upper()

    def clean_cnpjs(self):
        outras = Instituicao.objects.exclude(pk=self.instance.pk)
        dono = {c: i for i in outras for c in i.lista_de_cnpjs()}
        cnpjs = []
        for linha in self.cleaned_data["cnpjs"].splitlines():
            if not linha.strip():
                continue
            cnpj = digitos(linha)
            if len(cnpj) != 14:
                raise forms.ValidationError(f"CNPJ incompleto: {linha.strip()}. São 14 números.")
            if cnpj in dono:
                raise forms.ValidationError(f"O CNPJ {linha.strip()} já está em: {dono[cnpj]}.")
            if cnpj not in cnpjs:
                cnpjs.append(cnpj)
        return "\n".join(cnpjs)

    def clean(self):
        dados = super().clean()
        if dados.get("igrejas") and not dados.get("associacao"):
            self.add_error("associacao", "Informe a Associação do grupo de igrejas.")
        if dados.get("nome"):
            chave = chave_de(dados.get("associacao"), dados["nome"])
            if Instituicao.objects.exclude(pk=self.instance.pk).filter(chave=chave).exists():
                raise forms.ValidationError("Já existe uma instituição com esse nome nessa Associação.")
            self.instance.chave = chave
        return dados


@admin.register(Instituicao)
class InstituicaoAdmin(admin.ModelAdmin):
    form = InstituicaoForm
    list_filter = ("acompanhar", "igrejas", "associacao")
    search_fields = ("nome", "associacao", "cnpjs")
    list_per_page = 300
    change_list_template = "admin/core/instituicao/change_list.html"

    def get_list_display(self, request):
        empresas, unidades = do_soc()
        contagem = Counter(i.id for i in ligar(empresas, unidades).values() if isinstance(i, Instituicao))

        @admin.display(description="Unidades no SOC")
        def unidades_no_soc(instituicao):
            return contagem.get(instituicao.id) or "sem cadastro no SOC"

        @admin.display(description="CNPJs")
        def total_de_cnpjs(instituicao):
            return len(instituicao.lista_de_cnpjs())

        return ("nome", "associacao", total_de_cnpjs, unidades_no_soc, "acompanhar")

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {"para_classificar": len(a_classificar()), **(extra_context or {})})

    def get_urls(self):
        return [
            path("importar/", self.admin_site.admin_view(self.importar_view), name="core_instituicao_importar"),
            path("classificar/", self.admin_site.admin_view(self.classificar_view), name="core_instituicao_classificar"),
            *super().get_urls(),
        ]

    def _contexto(self, request, titulo, **dados):
        return {**self.admin_site.each_context(request), "title": titulo, "opts": self.model._meta, **dados}

    def importar_view(self, request):
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            arquivo = request.FILES.get("planilha")
            try:
                if not arquivo:
                    raise PlanilhaInvalida("Escolha o arquivo.")
                if arquivo.size > LIMITE_DA_PLANILHA:
                    raise PlanilhaInvalida("Arquivo grande demais (até 1 MB).")
                resultado = importar(arquivo.read())
            except PlanilhaInvalida as erro:
                messages.error(request, str(erro))
            else:
                messages.success(request, f"Importado: {resultado['novas']} instituições novas e "
                                          f"{resultado['cnpjs']} CNPJs incluídos.")
                for problema in resultado["problemas"][:20]:
                    messages.warning(request, problema)
                return redirect("admin:core_instituicao_changelist")
        return TemplateResponse(request, "admin/core/instituicao/importar.html",
                                self._contexto(request, "Importar planilha de instituições"))

    def classificar_view(self, request):
        if not request.user.has_perm("core.add_unidadeclassificada"):
            raise PermissionDenied
        if request.method == "POST" and "desfazer" in request.POST:
            if not request.user.has_perm("core.delete_unidadeclassificada"):
                raise PermissionDenied
            escolhida = request.POST["desfazer"]
            if escolhida.isdigit() and UnidadeClassificada.objects.filter(pk=escolhida).delete()[0]:
                messages.success(request, "Desfeito.")
            return redirect("admin:core_instituicao_classificar")
        pendentes = a_classificar()
        if request.method == "POST":
            feitas = sum(classificar(u, e, request.POST.get(f"u:{u.empresa_codigo}:{u.codigo}", ""), request.user)
                         for u, e in pendentes)
            if feitas:
                messages.success(request, f"{feitas} classificada(s).")
            else:
                messages.warning(request, "Nenhuma escolha feita.")
            return redirect("admin:core_instituicao_classificar")
        linhas = [{"campo": f"u:{u.empresa_codigo}:{u.codigo}", "empresa": e.nome, "unidade": u.nome, "cnpj": u.cnpj,
                   "cidade": u.cidade} for u, e in sorted(pendentes, key=lambda p: (p[1].nome, p[0].nome))]
        return TemplateResponse(request, "admin/core/instituicao/classificar.html", self._contexto(
            request, "Classificar unidades", linhas=linhas, instituicoes=Instituicao.objects.all(),
            lista_vazia=not Instituicao.objects.exists(), decididas=_decididas()))
