"""
API da tela Exames in company (só a equipe, com a tela "in_company" liberada no perfil). Erros de preenchimento
voltam como {"erro": "..."} (400), no mesmo formato do resto da API. Ver core/incompany.py.

Todas as consultas aceitam ?empresa= e ?unidade= (código): a tela filtra por empresa e unidade em todas as seções.
"""
from datetime import date

from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import incompany, sincronizacao_incompany
from .acesso import EXPORTAR, TelaPermitida
from .carteira import na_carteira
from .exportacao import cpfs_da_empresa
from .models import AtendimentoInCompany, ConvocacaoExame, Empresa, Prestador
from .views import _convocacao_permitida, _so_equipe, empresas_do_usuario, unidades_restritas


def _erro(mensagem, codigo=status.HTTP_400_BAD_REQUEST):
    return Response({"erro": mensagem}, status=codigo)


def _data(texto, rotulo):
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        raise ValueError(f"{rotulo} no formato AAAA-MM-DD")


def _periodo(dados, obrigatorio=True, rotulo="dos vencimentos"):
    """(início, fim) de ?inicio= &fim=. Na lista de unidades o período é sempre escolhido por quem usa (sem padrão)."""
    inicio, fim = dados.get("inicio"), dados.get("fim")
    if not inicio and not fim:
        if obrigatorio:
            raise ValueError(f"Escolha o período {rotulo}")
        return None, None
    inicio, fim = (_data(inicio, "Início") if inicio else None), (_data(fim, "Fim") if fim else None)
    if inicio and fim and inicio > fim:
        raise ValueError("O início do período é depois do fim")
    return inicio, fim


class InCompanyBase(APIView):
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "in_company"

    def empresa_liberada(self, codigo):
        _so_equipe(self.request)
        if not codigo:
            raise ValueError("Escolha a empresa")
        _convocacao_permitida(self.request, codigo)
        empresa = Empresa.objects.filter(codigo=codigo).values("codigo", "nome").first()
        if not empresa:
            raise Http404
        return empresa

    def empresas_do_pedido(self, codigo):
        """[código] da empresa pedida ou, sem ela, de todas as empresas do usuário."""
        if codigo:
            self.empresa_liberada(codigo)
            return [codigo]
        # unidades_restritas: com "Minha carteira", empresas de que só algumas unidades estão nela
        return list(empresas_do_usuario(self.request.user).values_list("codigo", flat=True)) + list(unidades_restritas(self.request.user))

    def atendimentos_do_pedido(self, q, obrigatorio_periodo=False):
        """Atendimentos marcados que passam nos filtros empresa, unidade, clínica e datas (e só de empresas liberadas)."""
        inicio, fim = _periodo(q, obrigatorio=obrigatorio_periodo, rotulo="dos atendimentos")
        liberadas = set(self.empresas_do_pedido(q.get("empresa")))
        return [a for a in incompany.atendimentos(q.get("empresa"), q.get("unidade"), q.get("prestador"), inicio, fim)
                if a.empresa_codigo in liberadas and na_carteira(self.request.user, a.empresa_codigo, a.unidade_codigo)]

    def cpfs(self, empresa):
        try:
            return cpfs_da_empresa(empresa["codigo"])
        except Exception:
            raise ValueError("Não foi possível buscar os CPFs no SOC agora. Tente de novo em alguns minutos.")


class InCompanyView(InCompanyBase):
    """
    Resumo por empresa e unidade: ?inicio= &fim= (obrigatórios) &empresa= &unidade= (opcionais; sem empresa, todas as
    empresas com convocação). Mais o limite que a enfermeira costuma usar (30).
    """

    def get(self, request):
        _so_equipe(request)
        try:
            inicio, fim = _periodo(request.query_params)
            empresas = self.empresas_do_pedido(request.query_params.get("empresa"))
            if not request.query_params.get("empresa"):
                com_convocacao = set(ConvocacaoExame.objects.filter(substituido_em__isnull=True)
                                     .values_list("empresa_codigo", flat=True).distinct())
                empresas = [c for c in empresas if c in com_convocacao]
        except ValueError as erro:
            return _erro(str(erro))
        lista = incompany.resumo(empresas, inicio, fim)
        unidade = request.query_params.get("unidade")
        if unidade or lista:  # filtro por unidade (ou pela carteira): refaz os totais só com o que sobrar
            for e in lista:
                e["unidades"] = [u for u in e["unidades"] if (not unidade or u["codigo"] == unidade)
                                 and na_carteira(request.user, e["codigo"], u["codigo"])]
                e["clinicos"], e["so_clinico"] = sum(u["clinicos"] for u in e["unidades"]), sum(u["so_clinico"] for u in e["unidades"])
            lista = [e for e in lista if e["unidades"]]
        return Response({"inicio": inicio, "fim": fim, "limite": incompany.LIMITE_SUGERIDO, "empresas": lista,
                         "totais": {"clinicos": sum(e["clinicos"] for e in lista), "so_clinico": sum(e["so_clinico"] for e in lista),
                                    "unidades": sum(len(e["unidades"]) for e in lista)}})


class UnidadesView(InCompanyBase):
    """
    Unidades da empresa com exame clínico pendente e os números de hoje: ?empresa= (obrigatória) e, se a tela já tem
    período dos vencimentos, ?inicio= &fim= (os números ficam iguais aos da tabela; sem período, vale qualquer data).
    """

    def get(self, request):
        _so_equipe(request)
        try:
            self.empresa_liberada(request.query_params.get("empresa"))
            inicio, fim = _periodo(request.query_params, obrigatorio=False)
        except ValueError as erro:
            return _erro(str(erro))
        lista = incompany.resumo([request.query_params["empresa"]], inicio, fim)
        unidades = lista[0]["unidades"] if lista else []
        empresa = request.query_params["empresa"]
        return Response({"unidades": [u for u in unidades if na_carteira(request.user, empresa, u["codigo"])]})


class PrestadoresView(InCompanyBase):
    """Clínicas cadastradas no SOC (222802) para escolher no atendimento."""

    def get(self, request):
        _so_equipe(request)
        return Response({"prestadores": list(Prestador.objects.values("codigo", "nome", "cidade", "uf"))})


class PainelView(InCompanyBase):
    """Painel geral dos atendimentos marcados: ?empresa= &unidade= &prestador= &inicio= &fim= (datas dos atendimentos)."""

    def get(self, request):
        _so_equipe(request)
        try:
            lista = self.atendimentos_do_pedido(request.query_params)
        except ValueError as erro:
            return _erro(str(erro))
        return Response(incompany.painel(lista))


class AtendimentosView(InCompanyBase):
    """
    GET: atendimentos marcados (?empresa= &unidade= &prestador= código ou nome &inicio= &fim=), com atendíveis, atendidos
    e fichas sem exame. POST: marca atendimentos {empresa, unidades: [..], data, prestador_codigo | prestador_nome,
    observacao}: um atendimento por unidade, todos na mesma data e com a mesma clínica.
    """

    def get(self, request):
        _so_equipe(request)
        try:
            lista = self.atendimentos_do_pedido(request.query_params)
        except ValueError as erro:
            return _erro(str(erro))
        nomes = dict(Empresa.objects.filter(codigo__in={a.empresa_codigo for a in lista}).values_list("codigo", "nome"))
        cache = incompany.Cache()
        return Response({"atendimentos": [{**incompany.dados_do_atendimento(a, cache, completo=True),
                                           "empresa_nome": nomes.get(a.empresa_codigo, a.empresa_codigo)} for a in lista]})

    def post(self, request):
        d = request.data
        try:
            empresa = self.empresa_liberada(d.get("empresa"))
            pedidas = d.get("unidades") or ([d["unidade"]] if d.get("unidade") else [])
            pedidas = list(dict.fromkeys(str(u).strip() for u in pedidas if str(u).strip()))
            if not pedidas:
                raise ValueError("Escolha ao menos uma unidade")
            unidades = {u["codigo"]: u for e in incompany.resumo([empresa["codigo"]], None, None) for u in e["unidades"]
                        if na_carteira(request.user, empresa["codigo"], u["codigo"])}
            if any(u not in unidades for u in pedidas):
                raise ValueError("Escolha unidades da empresa com exame clínico pendente")
            data = _data(d.get("data"), "Data")
            prestador = Prestador.objects.filter(codigo=(d.get("prestador_codigo") or "").strip()).first()
            nome = prestador.nome if prestador else (d.get("prestador_nome") or "").strip()
            if not nome:
                raise ValueError("Escolha o prestador (ou digite o nome da clínica)")
        except ValueError as erro:
            return _erro(str(erro))
        criados = [AtendimentoInCompany.objects.create(
            empresa_codigo=empresa["codigo"], unidade_codigo=u, unidade_nome=unidades[u]["nome"], data=data,
            prestador_codigo=prestador.codigo if prestador else "", prestador_nome=nome[:255],
            observacao=(d.get("observacao") or "").strip(), criado_por=request.user) for u in pedidas]
        return Response({"atendimentos": [incompany.dados_do_atendimento(a) for a in criados]}, status=status.HTTP_201_CREATED)


class AtendimentoView(InCompanyBase):
    def delete(self, request, atendimento_id):
        """Cancela (não apaga): fica quem cancelou e quando."""
        _so_equipe(request)
        a = get_object_or_404(AtendimentoInCompany, id=atendimento_id, cancelado_em__isnull=True)
        _convocacao_permitida(request, a.empresa_codigo)
        a.cancelado_em, a.cancelado_por = timezone.now(), request.user
        a.save(update_fields=["cancelado_em", "cancelado_por"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class SincronizarView(InCompanyBase):
    """
    POST: lê do SOC as fichas, exames e parecer dos atendimentos já realizados e conta uma sincronização em cada um.
    {"atendimento": id} para um; sem corpo (ou {"empresa", "unidade"}) para todos os realizados desse filtro.
    O SOC pode levar alguns minutos: a tela mostra "sincronizando".
    """

    def post(self, request):
        _so_equipe(request)
        d = request.data
        try:
            if d.get("atendimento"):
                a = get_object_or_404(AtendimentoInCompany, id=d["atendimento"], cancelado_em__isnull=True)
                self.empresa_liberada(a.empresa_codigo)
                lista = [a]
            else:
                lista = [a for a in self.atendimentos_do_pedido(d) if a.data <= timezone.localdate()]
            if not lista:
                raise ValueError("Nenhum atendimento já realizado para sincronizar")
        except ValueError as erro:
            return _erro(str(erro))
        resultado = sincronizacao_incompany.sincronizar(lista)
        cache = incompany.Cache()
        return Response({"sincronizados": [incompany.dados_do_atendimento(a, cache, completo=True) for a in resultado["ok"]],
                         "erros": [{"id": a.id, "unidade": a.unidade_nome, "data": a.data, "erro": m} for a, m in resultado["erros"]]})


def _pdf(conteudo, nome):
    resposta = HttpResponse(conteudo, content_type="application/pdf")
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    return resposta


class ListaPdfView(InCompanyBase):
    """
    Lista de atendimento para a clínica: ?empresa= &unidades=a,b (uma por página; &inicio= &fim= dos vencimentos)
    ou ?atendimento=<id> (leva prestador e data no cabeçalho). Só quem tem o clínico pendente e nenhum complementar.
    """
    acoes = {"get": EXPORTAR}

    def get(self, request):
        _so_equipe(request)
        q = request.query_params
        try:
            prestador, data = "", None
            if q.get("atendimento"):
                a = get_object_or_404(AtendimentoInCompany, id=q["atendimento"], cancelado_em__isnull=True)
                empresa, unidades, prestador, data = self.empresa_liberada(a.empresa_codigo), [a.unidade_codigo], a.prestador_nome, a.data
            else:
                empresa = self.empresa_liberada(q.get("empresa"))
                unidades = [u.strip() for u in (q.get("unidades") or q.get("unidade") or "").split(",") if u.strip()]
                if not unidades:
                    raise ValueError("Escolha ao menos uma unidade")
            inicio, fim = _periodo(q, obrigatorio=False)
            por_unidade = incompany.funcionarios_da_empresa(empresa["codigo"], inicio, fim)
            blocos = []
            for u in [u for u in unidades if na_carteira(request.user, empresa["codigo"], u)]:
                funcionarios = sorted((f for f in por_unidade.get(u, []) if f["so_clinico"]), key=lambda f: f["nome"])
                if funcionarios:
                    blocos.append({"unidade": funcionarios[0]["unidade"] or u, "funcionarios": funcionarios})
            if not blocos:
                raise ValueError("Nenhum funcionário com só o exame clínico pendente nas unidades escolhidas no período")
            periodo = " a ".join(p for p in (inicio and inicio.strftime("%d/%m/%Y"), fim and fim.strftime("%d/%m/%Y")) if p)
            pdf = incompany.gerar_pdf_lista(empresa, blocos, self.cpfs(empresa), prestador, data, periodo)
        except ValueError as erro:
            return _erro(str(erro))
        return _pdf(pdf, f"lista_atendimento_{empresa['codigo']}_{date.today():%Y-%m-%d}.pdf")


class RelatorioPdfView(InCompanyBase):
    """
    Relatório dos atendimentos in company. ?atendimento=<id> ou os filtros ?empresa= &unidade= &prestador= &inicio= &fim=
    (datas dos atendimentos, opcionais). `conteudo` = realizados | pendentes | ambos (padrão): quem fez o exame
    (e as fichas abertas sem exame), quem continua com o clínico pendente, ou os dois.
    """
    acoes = {"get": EXPORTAR}

    def get(self, request):
        _so_equipe(request)
        q = request.query_params
        try:
            conteudo = q.get("conteudo") or "ambos"
            if conteudo not in incompany.CONTEUDOS:
                raise ValueError("Conteúdo do relatório: realizados, pendentes ou ambos")
            if q.get("atendimento"):
                a = get_object_or_404(AtendimentoInCompany, id=q["atendimento"], cancelado_em__isnull=True)
                self.empresa_liberada(a.empresa_codigo)
                lista = [a]
            else:
                lista = self.atendimentos_do_pedido(q)
            if not lista:
                raise ValueError("Nenhum atendimento in company marcado para esses filtros")
        except ValueError as erro:
            return _erro(str(erro))
        nomes = dict(Empresa.objects.filter(codigo__in={a.empresa_codigo for a in lista}).values_list("codigo", "nome"))
        cache = incompany.Cache()
        blocos = [incompany.bloco_do_relatorio(a, nomes.get(a.empresa_codigo, a.empresa_codigo), cache)
                  for a in sorted(lista, key=lambda a: (a.data, a.unidade_nome))]
        prestadores = sorted({a.prestador_nome for a in lista})
        datas = sorted(a.data for a in lista)
        subtitulo = (f"Prestador: {', '.join(prestadores)} · {datas[0]:%d/%m/%Y}" + (f" a {datas[-1]:%d/%m/%Y}" if datas[0] != datas[-1] else "")
                     + f" · {len(blocos)} atendimento(s) · {incompany.CONTEUDOS[conteudo]} · gerado em {date.today():%d/%m/%Y}")
        return _pdf(incompany.gerar_pdf_relatorio("Relatório de atendimentos in company", subtitulo, blocos, conteudo),
                    f"relatorio_in_company_{conteudo}_{date.today():%Y-%m-%d}.pdf")
