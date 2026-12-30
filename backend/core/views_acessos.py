"""
Tela "Registro de acessos" (só superusuário): consulta e exportação do que core/registro_acessos.py grava.
A exportação sai como arquivo, então o próprio middleware a registra como "Exportou".
"""
from datetime import date, datetime, timedelta

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Empresa, RegistroAcesso, Unidade

POR_PAGINA = 50
DIAS_PADRAO = 30
LIMITE_PLANILHA = 50000


class SoSuperusuario(BasePermission):
    message = "O registro de acessos é só para superusuários."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superuser)


def _dia(texto, padrao):
    try:
        return date.fromisoformat(texto) if texto else padrao
    except ValueError:
        return padrao


def _intervalo(dia):
    inicio = timezone.make_aware(datetime.combine(dia, datetime.min.time()))
    return inicio, inicio + timedelta(days=1)


def filtrar(request):
    """Os registros que combinam com ?pessoa=&acao=&empresa=&o_que=&detalhe=&de=&ate= (datas ISO; sem datas, os últimos 30 dias)."""
    hoje = timezone.localdate()
    de, ate = _dia(request.GET.get("de"), hoje - timedelta(days=DIAS_PADRAO - 1)), _dia(request.GET.get("ate"), hoje)
    registros = RegistroAcesso.objects.filter(criado_em__gte=_intervalo(de)[0], criado_em__lt=_intervalo(ate)[1])
    if request.GET.get("pessoa"):
        registros = registros.filter(usuario=request.GET["pessoa"])
    if request.GET.get("acao") in dict(RegistroAcesso.ACOES):
        registros = registros.filter(acao=request.GET["acao"])
    if request.GET.get("empresa"):
        registros = registros.filter(empresa_codigo=request.GET["empresa"])
    if request.GET.get("o_que"):
        registros = registros.filter(o_que=request.GET["o_que"])
    if request.GET.get("detalhe"):
        registros = registros.filter(detalhe__icontains=request.GET["detalhe"].strip())
    return registros, de, ate


def _resumo_de_hoje():
    inicio, fim = _intervalo(timezone.localdate())
    hoje = RegistroAcesso.objects.filter(criado_em__gte=inicio, criado_em__lt=fim)
    return {"acoes": hoje.count(), "exportacoes": hoje.filter(acao=RegistroAcesso.EXPORTOU).count(),
            "recusados": hoje.filter(acao=RegistroAcesso.RECUSADO).count(),
            "pessoas": hoje.exclude(usuario="").order_by().values("usuario").distinct().count()}


def _nomes(registros):
    """({empresa: nome}, {(empresa, unidade): nome}) só do que aparece nas linhas."""
    empresas = {r.empresa_codigo for r in registros if r.empresa_codigo}
    unidades = {(r.empresa_codigo, r.unidade_codigo) for r in registros if r.unidade_codigo}
    nome_empresa = dict(Empresa.objects.filter(codigo__in=empresas).values_list("codigo", "nome"))
    nome_unidade = {(u.empresa_codigo, u.codigo): u.nome for u in Unidade.objects.filter(
        empresa_codigo__in={e for e, _ in unidades}, codigo__in={u for _, u in unidades})}
    return nome_empresa, nome_unidade


class AcessosView(APIView):
    permission_classes = [IsAuthenticated, SoSuperusuario]

    def get(self, request):
        registros, de, ate = filtrar(request)
        total = registros.count()
        paginas = max(1, -(-total // POR_PAGINA))
        try:
            pagina = min(max(int(request.GET.get("pagina", 1)), 1), paginas)
        except ValueError:
            pagina = 1
        linhas = list(registros[(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA])
        nome_empresa, nome_unidade = _nomes(linhas)
        codigos = RegistroAcesso.objects.exclude(empresa_codigo="").order_by().values_list("empresa_codigo", flat=True).distinct()
        return Response({
            "de": de, "ate": ate, "total": total, "pagina": pagina, "paginas": paginas, "por_pagina": POR_PAGINA,
            "resumo": _resumo_de_hoje(),
            "pessoas": sorted(RegistroAcesso.objects.exclude(usuario="").order_by().values_list("usuario", flat=True).distinct(), key=str.lower),
            "telas": sorted(RegistroAcesso.objects.exclude(o_que="").order_by().values_list("o_que", flat=True).distinct(), key=str.lower),
            "acoes": [{"valor": v, "rotulo": r} for v, r in RegistroAcesso.ACOES],
            "empresas": [{"codigo": c, "nome": n} for c, n in
                         sorted(Empresa.objects.filter(codigo__in=list(codigos)).values_list("codigo", "nome"), key=lambda x: x[1])],
            "registros": [{
                "id": r.id, "quando": r.criado_em, "usuario": r.usuario, "acao": r.acao, "acao_rotulo": r.get_acao_display(),
                "o_que": r.o_que, "empresa_codigo": r.empresa_codigo, "empresa_nome": nome_empresa.get(r.empresa_codigo, ""),
                "unidade_codigo": r.unidade_codigo, "unidade_nome": nome_unidade.get((r.empresa_codigo, r.unidade_codigo), ""),
                "detalhe": r.detalhe, "endereco": r.endereco or ""} for r in linhas],
        })


class AcessosExportarView(APIView):
    """A mesma busca da tela, até LIMITE_PLANILHA linhas, em planilha."""
    permission_classes = [IsAuthenticated, SoSuperusuario]

    def get(self, request):
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter

        registros, de, ate = filtrar(request)
        linhas = list(registros[:LIMITE_PLANILHA])
        nome_empresa, nome_unidade = _nomes(linhas)
        livro = Workbook()
        folha = livro.active
        folha.title = "Registro de acessos"
        folha.append(["Quando", "Quem", "Ação", "O quê", "Empresa", "Unidade", "Detalhe", "Endereço"])
        for celula in folha[1]:
            celula.font = Font(bold=True)
        for r in linhas:
            folha.append([timezone.localtime(r.criado_em).strftime("%d/%m/%Y %H:%M:%S"), r.usuario, r.get_acao_display(), r.o_que,
                          nome_empresa.get(r.empresa_codigo, r.empresa_codigo),
                          nome_unidade.get((r.empresa_codigo, r.unidade_codigo), r.unidade_codigo), r.detalhe, r.endereco or ""])
        for i, largura in enumerate([20, 24, 16, 36, 36, 30, 50, 16], 1):
            folha.column_dimensions[get_column_letter(i)].width = largura
        folha.freeze_panes = "A2"
        resposta = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="registro_acessos_{de:%Y%m%d}_{ate:%Y%m%d}.xlsx"'
        livro.save(resposta)
        return resposta
