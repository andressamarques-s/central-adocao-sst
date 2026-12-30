"""
Riscos por unidade: os cargos ativos, quantos têm risco, quais ainda estão sem risco (para corrigir no SOC) e se a empresa
usa GHE e quantos tem cadastrados.
Usa o que a leitura diária já guarda (sincronizar_riscos), sem dado de pessoas. Acesso próprio: tela "riscos".
"""
from collections import Counter

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.response import Response

from .acesso import CONSULTA, EXPORTAR, permissoes_do_usuario
from .carteira import na_carteira
from .exportacao import gerar_excel_riscos
from .homologacao import nomes_das_unidades
from .models import CoberturaRisco
from .vidas import cadastros, situacao
from .views import empresas_do_usuario, unidades_restritas
from .views_homologacao import Base


def chave_do_cargo(empresa, dados):
    return (empresa, *(str(dados.get(c) or "").strip() for c in ("CODIGOUNIDADE", "CODIGOSETOR", "CODIGOCARGO")))


def pessoas_por_cargo(empresas):
    """({(empresa, unidade, setor, cargo): [nomes dos não inativos]}, {empresas com cadastro lido})."""
    pessoas, lidas = {}, set()
    for empresa, dados in cadastros(empresas):
        lidas.add(empresa)
        if situacao(dados) != "Inativo":
            pessoas.setdefault(chave_do_cargo(empresa, dados), []).append(str(dados.get("NOME") or "").strip())
    return pessoas, lidas


def leituras_do_usuario(usuario):
    empresas = set(empresas_do_usuario(usuario).values_list("codigo", flat=True)) | set(unidades_restritas(usuario))
    return [c for c in CoberturaRisco.objects.filter(empresa_codigo__in=empresas)
            if na_carteira(usuario, c.empresa_codigo, c.unidade_codigo)]


def cargos_sem_risco(leitura, pessoas, lidas):
    """[(cargo sem risco, nomes)]. Nomes None = não dá para saber (cadastro não lido ou leitura antiga, sem código)."""
    for s in leitura.sem_risco:
        sabe = leitura.empresa_codigo in lidas and s.get("cargo_codigo")
        chave = (leitura.empresa_codigo, leitura.unidade_codigo, s.get("setor_codigo"), s.get("cargo_codigo"))
        yield s, pessoas.get(chave, []) if sabe else None


class RiscosView(Base):
    tela = "riscos"

    def get(self, request):
        leituras = leituras_do_usuario(request.user)
        pessoas, lidas = pessoas_por_cargo({c.empresa_codigo for c in leituras})
        nomes = nomes_das_unidades({(c.empresa_codigo, c.unidade_codigo) for c in leituras})
        linhas = []
        for c in leituras:
            empresa, unidade = nomes[(c.empresa_codigo, c.unidade_codigo)]
            # A tela recebe só a quantidade: os nomes saem apenas na planilha (RiscosPlanilhaView)
            sem_risco = [{**s, "funcionarios": None if n is None else len(n)} for s, n in cargos_sem_risco(c, pessoas, lidas)]
            linhas.append({"empresa_codigo": c.empresa_codigo, "empresa": empresa, "unidade_codigo": c.unidade_codigo,
                           "unidade": unidade or c.unidade_nome, "cargos": c.cargos_ativos, "usa_ghe": c.usa_ghe,
                           "ghes": c.ghes_ativos, "com_risco": c.cargos_com_risco, "sem_risco": sem_risco})
        # Quem tem mais a corrigir vem primeiro
        linhas.sort(key=lambda l: (l["com_risco"] - l["cargos"], l["empresa"], l["unidade"]))
        return Response({"linhas": linhas, "lido_em": max((c.lido_em for c in leituras), default=None)})


class RiscosPlanilhaView(Base):
    """
    Excel dos cargos com pessoas e sem risco das unidades que estão na tela. Os nomes só saem para quem tem a ação
    Exportar; o download fica no registro de acessos. É POST só porque a lista de unidades não cabe no endereço.
    """

    tela = "riscos"
    acoes = {"post": CONSULTA}

    def post(self, request):
        pedidas = set(str(request.data.get("unidades") or "").split(","))
        leituras = [c for c in leituras_do_usuario(request.user) if f"{c.empresa_codigo}/{c.unidade_codigo}" in pedidas]
        pessoas, lidas = pessoas_por_cargo({c.empresa_codigo for c in leituras})
        nomes = nomes_das_unidades({(c.empresa_codigo, c.unidade_codigo) for c in leituras})
        cargos = []
        for c in leituras:
            empresa, unidade = nomes[(c.empresa_codigo, c.unidade_codigo)]
            # Cargo vazio (lista vazia) ou não verificado (None) fica de fora
            cargos += [(empresa, unidade or c.unidade_nome, s["setor"], s["cargo"], funcionarios)
                       for s, funcionarios in cargos_sem_risco(c, pessoas, lidas) if funcionarios]
        cargos.sort(key=lambda c: c[:4])
        com_nomes = EXPORTAR in permissoes_do_usuario(request.user).get(self.tela, [])
        hoje = timezone.localdate()
        resposta = HttpResponse(gerar_excel_riscos(f"Cargos com pessoas e sem risco · {hoje:%d/%m/%Y}", cargos, com_nomes),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="cargos-sem-risco-{hoje}.xlsx"'
        return resposta
