"""
API da interface (Vue). Login por sessão do Django; cada usuário só enxerga o que o seu
PerfilAcesso libera: todas as empresas ativas (equipe), empresas inteiras (cliente) ou só
algumas unidades (ex.: diretor de unidade - não vê números da empresa toda).
"""
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone, translation
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .acesso import (ALTERACAO, CONSULTA, ENVIAR_EMAIL, EXPORTAR, INCLUSAO, TelaPermitida, area_do_usuario,
                     permissoes_do_usuario, pode_enviar_email, recusa, telas_do_usuario)
from .adocao import (DIAS_ATENCAO, DIAS_ATIVO, MODULOS, TIPOS_EMPRESA, alcance, calcular_adocao, calcular_adocao_unidades,
                     descrever_modulos, hoje, meses_entre, modulos_aplicaveis, modulos_considerados, modulos_do_tipo,
                     tipo_da_empresa, tipo_padrao, _para_data)
from .atestados import painel_atestados
from .atualizacao import avisos as avisos_de_atualizacao, copia_atrasada
from .carteira import carteira_ativa, locais_do_usuario, na_carteira, total_de_unidades
from .epi import painel_epi
from .questionarios import ROTULOS_FILTRO, SITUACOES as SITUACOES_QUESTIONARIOS, filtrar_linhas, painel_questionarios
from .questionarios_planilha import gerar_excel_questionarios
from .robo.controle import captcha_pendente
from .relatorio import montar_relatorio, renderizar_relatorio
from .relatorio_pdf import gerar_pdf_relatorio
from .treinamentos import painel_treinamentos
from .exames_planilha import gerar_excel_pendencias
from .exames import alerta_geral, fim_do_mes, painel_convocacao, painel_convocacao_todas, painel_exames
from .conciliacao import PlanilhaInvalida, _chave, ativos_do_soc, comparar_competencias, comparar_metodos, conciliar, inativos_do_soc, inativos_hoje, janela_do_soc, ler_planilha
from .exportacao import cpfs_da_empresa, gerar_excel, gerar_excel_conciliacao, gerar_excel_competencia, gerar_excel_comparativo, gerar_excel_relatorio,gerar_excel_vidas, gerar_pdf, gerar_zip_conciliacao, montar_linhas
from .convocacao import CODIGO_EXAME_CLINICO, somar_meses
from django.db.models import Max
from .models import AjusteConvocacao, ContagemEmpresa, ContagemVida, EnvioConciliacao, ContatoUnidade, ConvocacaoExame, DuplicidadeDescartada, Empresa, EnvioConvocacao, FotoUsuario, Unidade
from .vidas import SITUACOES as SITUACOES_VIDAS, cadastros, duplicados, exames_no_periodo, funcionarios_ativos, painel_vidas, vidas_da_contagem
from . import envio_conciliacao, envio_convocacao, implantacao, suporte, usuarios_soc
from .models import CorrespondenciaInstituicao

PERIODO_PADRAO_DIAS = 365


def todas_do_usuario(usuario):
    """Empresas inteiras que o usuário vê; com "Minha carteira" ligada, só as que estão nela por inteiro."""
    todas, carteira = _empresas_do_perfil(usuario), carteira_ativa(usuario)
    if carteira is None:
        return todas
    return todas.filter(codigo__in=[empresa for empresa, unidades in carteira.items() if unidades is None])


def _empresas_do_perfil(usuario):
    """Empresas ativas a que o usuário tem acesso inteiro, inclusive as fora das telas gerais (consulta individual). Inativas não aparecem."""
    todas = Empresa.objects.filter(ativo=True).order_by("nome")
    perfil = getattr(usuario, "perfil_acesso", None)
    if usuario.is_superuser or (perfil and perfil.todas_empresas):
        return todas
    if not perfil:
        return todas.none()
    return todas.filter(perfis_acesso=perfil)


def empresas_do_usuario(usuario):
    """Empresas das telas GERAIS (totais, listas, rankings, relatórios): ativas, menos as marcadas como teste/base."""
    return todas_do_usuario(usuario).filter(fora_das_telas_gerais=False)


def unidades_restritas(usuario):
    """
    Empresas vistas só em parte: {empresa: [códigos]}. São as unidades liberadas uma a uma e, com "Minha carteira"
    ligada, as unidades da carteira (sempre dentro do que o perfil já libera).
    """
    restritas, carteira = _unidades_do_perfil(usuario), carteira_ativa(usuario)
    if carteira is None:
        return restritas
    inteiras = set(_empresas_do_perfil(usuario).filter(fora_das_telas_gerais=False).values_list("codigo", flat=True))
    saida = {}
    for empresa, unidades in carteira.items():
        if empresa in inteiras:
            if unidades is not None:
                saida[empresa] = sorted(unidades)
        else:
            liberadas = [u for u in restritas.get(empresa, []) if unidades is None or u in unidades]
            if liberadas:
                saida[empresa] = liberadas
    return saida


def _unidades_do_perfil(usuario):
    """Unidades liberadas uma a uma, nas empresas a que o usuário NÃO tem acesso inteiro: {empresa: [códigos]}."""
    perfil = getattr(usuario, "perfil_acesso", None)
    if not perfil:
        return {}
    inteiras = set(_empresas_do_perfil(usuario).values_list("codigo", flat=True))
    ativas = Empresa.objects.filter(ativo=True, fora_das_telas_gerais=False).values("codigo")
    restritas = {}
    for empresa, codigo in (perfil.unidades.filter(empresa_codigo__in=ativas).exclude(empresa_codigo__in=inteiras)
                            .values_list("empresa_codigo", "codigo")):
        restritas.setdefault(empresa, []).append(codigo)
    return restritas


def acesso_empresa(usuario, codigo):
    """("inteira", None) | ("unidades", [códigos]) | (None, None) para a empresa pedida."""
    if todas_do_usuario(usuario).filter(codigo=codigo).exists():
        return "inteira", None
    unidades = unidades_restritas(usuario).get(codigo)
    return ("unidades", unidades) if unidades else (None, None)


def ler_periodo(request):
    """?inicio=AAAA-MM-DD&fim=AAAA-MM-DD; padrão = últimos 12 meses até hoje."""
    try:
        fim = date.fromisoformat(request.query_params["fim"]) if request.query_params.get("fim") else hoje()
        inicio = (date.fromisoformat(request.query_params["inicio"]) if request.query_params.get("inicio")
                  else fim - timedelta(days=PERIODO_PADRAO_DIAS))
    except ValueError:
        raise ValueError("Datas no formato AAAA-MM-DD")
    if inicio > fim:
        raise ValueError("O início do período é depois do fim")
    return inicio, fim


def tem_tela(request, tela):
    """A tela está liberada no perfil? Dados de uma tela oculta não vão nem dentro de outra tela (Início, empresa...)."""
    return tela in telas_do_usuario(request.user)


def versao_da_foto(usuario):
    """Muda a cada foto enviada (o navegador não mostra a antiga); None = sem foto."""
    quando = FotoUsuario.objects.filter(usuario=usuario).values_list("atualizada_em", flat=True).first()
    return int(quando.timestamp() * 1000) if quando else None


def dados_usuario(usuario):
    perfil = getattr(usuario, "perfil_acesso", None)
    so_unidades = not _empresas_do_perfil(usuario).filter(fora_das_telas_gerais=False).exists() and bool(_unidades_do_perfil(usuario))
    locais = locais_do_usuario(usuario)
    carteiras = list(usuario.carteiras.values_list("nome", flat=True)) if locais else []
    return {"autenticado": True, "usuario": usuario.get_full_name() or usuario.username,
            "equipe": bool(usuario.is_superuser or (perfil and perfil.todas_empresas)), "superusuario": bool(usuario.is_superuser),
            "so_unidades": so_unidades, "carteiras": carteiras, "carteira_unidades": total_de_unidades(locais),
            "telas": telas_do_usuario(usuario),
            "permissoes": permissoes_do_usuario(usuario), "enviar_email": pode_enviar_email(usuario),
            "area": area_do_usuario(usuario), "foto": versao_da_foto(usuario),
            "trocar_senha": bool(perfil and perfil.trocar_senha)}


@method_decorator(ensure_csrf_cookie, name="get")
class SessaoView(APIView):
    """Quem está logado. Também entrega o cookie CSRF que o Vue manda de volta no login."""
    permission_classes = [AllowAny]

    def get(self, request):
        if not request.user.is_authenticated:
            return Response({"autenticado": False})
        return Response(dados_usuario(request.user))


class AtualizacaoView(APIView):
    """
    Avisos do topo do site (core/atualizacao.py): para a equipe, os de dados atrasados e o do robô parado no captcha;
    o da cópia de segurança só para superusuários.
    """

    def get(self, request):
        equipe = eh_equipe(request.user)
        pendente = captcha_pendente() if equipe else None
        return Response({"avisos": avisos_de_atualizacao() if equipe else [],
                         "captcha": {"desde": pendente["desde"]} if pendente else None,
                         "copia": copia_atrasada() if request.user.is_superuser else None})


class TrocarSenhaView(APIView):
    """Troca da senha temporária (primeiro acesso ou senha redefinida pela Administração)."""

    def post(self, request):
        def recusar(mensagem):
            return Response({"erro": mensagem}, status=status.HTTP_400_BAD_REQUEST)

        perfil = getattr(request.user, "perfil_acesso", None)
        if not (perfil and perfil.trocar_senha):
            return recusar("Não há troca de senha pendente")
        nova = str(request.data.get("nova_senha") or "")
        if nova != str(request.data.get("confirmacao") or ""):
            return recusar("As duas senhas não são iguais")
        if request.user.check_password(nova):
            return recusar("A senha nova precisa ser diferente da temporária")
        with translation.override("pt-br"):  # mensagens das regras de senha em português
            try:
                validate_password(nova, request.user)
            except ValidationError as falha:
                return recusar(" ".join(falha.messages))
        request.user.set_password(nova)
        request.user.save(update_fields=["password"])
        perfil.trocar_senha = False
        perfil.save(update_fields=["trocar_senha"])
        update_session_auth_hash(request, request.user)  # a pessoa continua logada
        return Response(dados_usuario(request.user))


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        usuario = authenticate(request, username=request.data.get("usuario", ""), password=request.data.get("senha", ""))
        if usuario is None:
            if getattr(request, "axes_locked_out", False):  # o limite de tentativas marca o pedido quando bloqueia
                return Response({"erro": "Muitas tentativas erradas. Aguarde 15 minutos, sem tentar, e entre de novo."},
                                status=status.HTTP_429_TOO_MANY_REQUESTS)
            return Response({"erro": "Usuário ou senha inválidos"}, status=status.HTTP_400_BAD_REQUEST)
        login(request, usuario)
        return Response(dados_usuario(usuario))


class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response({"autenticado": False})


def _serializar_modulos(modulos):
    return {chave: {**m, "ultima": m["ultima"].isoformat() if m["ultima"] else None} for chave, m in modulos.items()}


class PainelAdocaoView(APIView):
    """Todas as empresas do usuário × módulos, com a situação de cada uma no fim do período."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "adocao"

    def get(self, request):
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        empresas = list(empresas_do_usuario(request.user).values("codigo", "nome", "uf", "tipo"))
        adocao = calcular_adocao([e["codigo"] for e in empresas], inicio, fim)
        restritas = unidades_restritas(request.user)
        nomes_empresa = dict(Empresa.objects.filter(codigo__in=restritas).values_list("codigo", "nome"))
        unidades_liberadas = [
            {"empresa_codigo": u.empresa_codigo, "empresa_nome": nomes_empresa.get(u.empresa_codigo, ""),
             "codigo": u.codigo, "nome": u.nome}
            for empresa, codigos in restritas.items()
            for u in Unidade.objects.filter(empresa_codigo=empresa, codigo__in=codigos).order_by("nome")]
        return Response({
            "inicio": inicio, "fim": fim, "regua": {"ativo": DIAS_ATIVO, "atencao": DIAS_ATENCAO},
            "modulos": descrever_modulos(), "total_modulos": modulos_considerados(),
            "empresas": [{**e, "tipo": tipo_da_empresa(e), "amplitude": adocao[e["codigo"]]["amplitude"],
                          "vitalidade": adocao[e["codigo"]]["vitalidade"], "total_modulos": adocao[e["codigo"]]["total"],
                          "modulos": _serializar_modulos(adocao[e["codigo"]]["modulos"])} for e in empresas],
            "unidades_liberadas": unidades_liberadas,
        })


class EmpresaAdocaoView(APIView):
    """Uma empresa: situação por módulo e quantidade mês a mês no período."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "adocao"

    def get(self, request, codigo):
        # Quem só tem algumas unidades não vê os números da empresa toda
        empresa = (todas_do_usuario(request.user).filter(codigo=codigo)
                   .values("codigo", "nome", "razao_social", "cnpj", "uf", "tipo", "modulos_aplicaveis").first())
        if not empresa:
            raise Http404
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        adocao = calcular_adocao([codigo], inicio, fim, por_mes=True)[codigo]
        return Response({
            "inicio": inicio, "fim": fim, "regua": {"ativo": DIAS_ATIVO, "atencao": DIAS_ATENCAO},
            "empresa": {**empresa, "tipo": tipo_da_empresa(empresa)}, "meses": meses_entre(inicio, fim),
            "modulos": descrever_modulos(), "total_modulos": adocao["total"], "aplicaveis": adocao["aplicaveis"],
            "amplitude": adocao["amplitude"], "vitalidade": adocao["vitalidade"],
            "situacao": _serializar_modulos(adocao["modulos"]),
            "configuracao": _configuracao(empresa) if eh_equipe(request.user) else None,
            "implantacao": implantacao.resumo_empresa(codigo) if tem_tela(request, "implantacao") else None,
            # Chamados do suporte: só para a equipe (informação interna)
            "chamados": (suporte.resumo_empresa(codigo, inicio, fim)
                         if eh_equipe(request.user) and tem_tela(request, "implantacao") else None),
        })


def _configuracao(empresa):
    """O que a equipe ajusta na página da empresa: tipo e módulos que se aplicam."""
    return {"tipo": empresa["tipo"] or "", "tipo_padrao": tipo_padrao(empresa["nome"]), "tipos": TIPOS_EMPRESA,
            "modulos_aplicaveis": empresa["modulos_aplicaveis"],
            "modulos_do_tipo": {t: modulos_do_tipo(t) for t in TIPOS_EMPRESA}}


class EmpresaConfiguracaoView(APIView):
    """Equipe: PATCH {tipo: "hospital"|"sede"|"", modulos_aplicaveis: [chaves] | null (= os do tipo)}."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "adocao"

    def patch(self, request, codigo):
        if not eh_equipe(request.user):
            raise PermissionDenied("Só a equipe ajusta os módulos da empresa")
        empresa = Empresa.objects.filter(codigo=codigo).first()
        if not empresa:
            raise Http404
        campos = []
        if "tipo" in request.data:
            tipo = request.data.get("tipo") or ""
            if tipo and tipo not in TIPOS_EMPRESA:
                return Response({"erro": "Tipo inválido"}, status=status.HTTP_400_BAD_REQUEST)
            empresa.tipo = tipo
            campos.append("tipo")
        if "modulos_aplicaveis" in request.data:
            escolhidos = request.data.get("modulos_aplicaveis")
            if escolhidos is not None:
                validos = {m["chave"] for m in MODULOS if not m.get("pendente")}
                if not isinstance(escolhidos, list) or set(escolhidos) - validos or not escolhidos:
                    return Response({"erro": "Escolha pelo menos um módulo válido"}, status=status.HTTP_400_BAD_REQUEST)
                escolhidos = [m["chave"] for m in MODULOS if m["chave"] in set(escolhidos)]
            empresa.modulos_aplicaveis = escolhidos
            campos.append("modulos_aplicaveis")
        empresa.save(update_fields=campos)
        valores = {"codigo": empresa.codigo, "nome": empresa.nome, "tipo": empresa.tipo,
                   "modulos_aplicaveis": empresa.modulos_aplicaveis}
        return Response({**_configuracao(valores), "aplicaveis": modulos_aplicaveis([codigo])[codigo]})


def _modulos_visiveis(codigo):
    """Nas telas por unidade, só os módulos que se aplicam à empresa."""
    aplicaveis = set(modulos_aplicaveis([codigo])[codigo])
    return [m for m in descrever_modulos() if m["chave"] in aplicaveis]


def _filtrar_modulos(modulos, visiveis):
    chaves = {m["chave"] for m in visiveis}
    return {chave: m for chave, m in _serializar_modulos(modulos).items() if chave in chaves}


class UnidadesAdocaoView(APIView):
    """Unidades da empresa × módulos (todas, ou só as liberadas ao usuário) e o alcance."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "adocao"

    def get(self, request, codigo):
        acesso, liberadas = acesso_empresa(request.user, codigo)
        if not acesso:
            raise Http404
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        unidades = calcular_adocao_unidades(codigo, inicio, fim, unidades=liberadas)
        visiveis = _modulos_visiveis(codigo)
        return Response({
            "inicio": inicio, "fim": fim, "regua": {"ativo": DIAS_ATIVO, "atencao": DIAS_ATENCAO}, "acesso": acesso,
            "empresa": Empresa.objects.filter(codigo=codigo).values("codigo", "nome").first(),
            "modulos": visiveis, "total_modulos": len(visiveis),
            "alcance": alcance(unidades) if acesso == "inteira" else None,
            "unidades": sorted(({**u["unidade"], "amplitude": u["amplitude"], "vitalidade": u["vitalidade"],
                                 "usados_no_periodo": u["usados_no_periodo"],
                                 "modulos": _filtrar_modulos(u["modulos"], visiveis)} for u in unidades.values()),
                               key=lambda u: u["nome"]),
        })


class UnidadeAdocaoView(APIView):
    """Uma unidade: situação por módulo e quantidade mês a mês no período."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "adocao"

    def get(self, request, codigo, unidade):
        acesso, liberadas = acesso_empresa(request.user, codigo)
        if not acesso or (liberadas is not None and unidade not in liberadas):
            raise Http404
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        dados = calcular_adocao_unidades(codigo, inicio, fim, unidades=[unidade], por_mes=True).get(unidade)
        if not dados:
            raise Http404
        visiveis = _modulos_visiveis(codigo)
        return Response({
            "inicio": inicio, "fim": fim, "regua": {"ativo": DIAS_ATIVO, "atencao": DIAS_ATENCAO}, "acesso": acesso,
            "empresa": Empresa.objects.filter(codigo=codigo).values("codigo", "nome").first(),
            "unidade": dados["unidade"], "meses": meses_entre(inicio, fim),
            "modulos": visiveis, "total_modulos": len(visiveis),
            "amplitude": dados["amplitude"], "vitalidade": dados["vitalidade"],
            "situacao": _filtrar_modulos(dados["modulos"], visiveis),
        })


# ----------------------------------------------------------------- Início, Exames e Convocação

def eh_equipe(usuario):
    perfil = getattr(usuario, "perfil_acesso", None)
    return bool(usuario.is_superuser or (perfil and perfil.todas_empresas))


def empresas_para_selecao(usuario):
    """Empresas inteiras + as que o usuário só vê por unidade (para o seletor das telas)."""
    # Teste/base aparecem no seletor (consulta individual), identificadas no nome; ficam de fora dos totais gerais
    inteiras = [{"codigo": e["codigo"], "nome": e["nome"] + (" (fora dos totais)" if e["fora_das_telas_gerais"] else "")}
                for e in sorted(todas_do_usuario(usuario).values("codigo", "nome", "fora_das_telas_gerais"),
                                key=lambda e: (e["fora_das_telas_gerais"], e["nome"]))]
    restritas = unidades_restritas(usuario)
    parciais = list(Empresa.objects.filter(codigo__in=restritas).order_by("nome").values("codigo", "nome"))
    return [{**e, "acesso": "inteira"} for e in inteiras] + [{**e, "acesso": "unidades"} for e in parciais]


def empresas_sem_movimento(empresas):
    """
    Empresas sem nenhum módulo em uso hoje (nada movimentado em DIAS_ATENCAO dias, a mesma régua da Adoção),
    com a data do último movimento em qualquer módulo (None = nunca). As que nunca movimentaram vêm primeiro.
    """
    dia = hoje()
    adocao = calcular_adocao(empresas, dia - timedelta(days=PERIODO_PADRAO_DIAS), dia)
    nomes = dict(Empresa.objects.filter(codigo__in=empresas).values_list("codigo", "nome"))
    lista = []
    for codigo, a in adocao.items():
        if a["vitalidade"]:
            continue
        ultima = max((m["ultima"] for m in a["modulos"].values() if m["ultima"]), default=None)
        lista.append({"codigo": codigo, "nome": nomes.get(codigo, ""), "ultima": ultima,
                      "dias": (dia - ultima).days if ultima else None})
    lista.sort(key=lambda e: (e["ultima"] is not None, e["ultima"] or dia, e["nome"]))
    return {"total": len(lista), "nunca": sum(1 for e in lista if e["ultima"] is None),
            "dias": DIAS_ATENCAO, "itens": lista}


class InicioView(APIView):
    """Cards da tela inicial, o alerta de exames que vencem nesta semana e o de empresas sem movimentação."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "inicio"

    def get(self, request):
        empresas = list(empresas_do_usuario(request.user).values_list("codigo", flat=True))
        restritas = unidades_restritas(request.user)
        # Só quem vê a Adoção recebe o alerta de empresas paradas (e só das empresas inteiras)
        sem_movimento = empresas_sem_movimento(empresas) if empresas and tem_tela(request, "adocao") else None
        # Números da Convocação só para quem tem a tela liberada (quem não tem nem fica sabendo que ela existe)
        if not tem_tela(request, "convocacao"):
            return Response({"empresas": len(empresas) + len(restritas), "vencidos": None, "alerta": None,
                             "sem_movimento": sem_movimento})
        # Igual à tela de Convocação: só o exame clínico
        convocacao = ConvocacaoExame.objects.filter(substituido_em__isnull=True, empresa_codigo__in=empresas,
                                                    codigo_exame=CODIGO_EXAME_CLINICO)
        return Response({
            "empresas": len(empresas) + len(restritas),
            "vencidos": convocacao.filter(refazer__lt=hoje()).count(),
            "alerta": alerta_geral(empresas, restritas),
            "sem_movimento": sem_movimento,
        })


class EmpresasSelecaoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"empresas": empresas_para_selecao(request.user), "equipe": eh_equipe(request.user)})


class ExamesView(APIView):
    """Tela de Exames: ?empresa= (opcional, todas as do usuário) &unidade= (opcional) &inicio= &fim="""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "exames"

    def escopo(self, request):
        """(início, fim, empresas, restrições, filtro) conforme o período e a empresa/unidade pedidos e o acesso do usuário."""
        inicio, fim = ler_periodo(request)  # ValueError = período inválido
        codigo, unidade = request.query_params.get("empresa"), request.query_params.get("unidade")
        filtro = {}
        if codigo:
            acesso, liberadas = acesso_empresa(request.user, codigo)
            if not acesso or (unidade and liberadas is not None and unidade not in liberadas):
                raise Http404
            if unidade:
                empresas, restricoes = [], {codigo: [unidade]}
                filtro["unidade"] = Unidade.objects.filter(empresa_codigo=codigo, codigo=unidade).values("codigo", "nome").first()
            else:
                empresas, restricoes = ([codigo], {}) if acesso == "inteira" else ([], {codigo: liberadas})
            filtro["empresa"] = Empresa.objects.filter(codigo=codigo).values("codigo", "nome").first()
        else:
            empresas = list(empresas_do_usuario(request.user).values_list("codigo", flat=True))
            restricoes = unidades_restritas(request.user)
        return inicio, fim, empresas, restricoes, filtro

    def get(self, request):
        try:
            inicio, fim, empresas, restricoes, filtro = self.escopo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        dados = painel_exames(empresas, inicio, fim, restricoes)
        if not tem_tela(request, "convocacao"):  # "exames em dia" vem da Convocação
            dados["indicadores"].update(em_dia_pct=None, exigidos=None, vencidos=None)
        return Response({**dados, "filtro": filtro})


class ExamesPendenciasExportarView(ExamesView):
    """Excel com TODOS os atendimentos com pendência do filtro da tela: ?empresa= &unidade= &inicio= &fim= &pendencia= (opcional)"""
    acoes = {"get": EXPORTAR}

    def get(self, request):
        try:
            inicio, fim, empresas, restricoes, filtro = self.escopo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        dados = painel_exames(empresas, inicio, fim, restricoes, limite_pendencias=None)["pendencias"]
        tipo = request.query_params.get("pendencia", "")
        linhas = [p for p in dados["linhas"] if not tipo or p["pendencia"] == tipo]
        escopo = " · ".join(filter(None, [(filtro.get("empresa") or {}).get("nome", ""), (filtro.get("unidade") or {}).get("nome", "")]))
        resposta = HttpResponse(gerar_excel_pendencias(linhas, dados["resumo"], inicio, fim, escopo, tipo),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="atendimentos_com_pendencia_{inicio:%Y%m%d}_{fim:%Y%m%d}.xlsx"'
        return resposta


def _mes(request):
    texto = request.query_params.get("mes")
    if not texto:
        return hoje().replace(day=1)
    try:
        return date.fromisoformat(texto + "-01")
    except ValueError:
        raise ValueError("Mês no formato AAAA-MM")


MAXIMO_DIAS_CONVOCACAO = 731  # até 2 anos de vencimentos numa consulta


def _periodo_convocacao(request):
    """(início, fim) da Convocação: ?inicio=&fim= (AAAA-MM-DD); sem eles, ?mes= ou o mês atual inteiro."""
    inicio, fim = request.query_params.get("inicio"), request.query_params.get("fim")
    if not inicio and not fim:
        mes = _mes(request)
        return mes, fim_do_mes(mes)
    try:
        inicio, fim = date.fromisoformat(inicio or ""), date.fromisoformat(fim or "")
    except ValueError:
        raise ValueError("Período no formato AAAA-MM-DD")
    if fim < inicio:
        raise ValueError("O fim do período vem antes do início")
    if (fim - inicio).days > MAXIMO_DIAS_CONVOCACAO:
        raise ValueError("Escolha um período de até 2 anos")
    return inicio, fim


def rotulo_periodo(inicio, fim, arquivo=False):
    """"10/2026" quando é um mês inteiro; senão "01/10/2026 a 15/12/2026" (no nome do arquivo, com hífens)."""
    if inicio.day == 1 and fim == fim_do_mes(inicio):
        return f"{inicio:%Y-%m}" if arquivo else f"{inicio:%m/%Y}"
    return f"{inicio:%Y-%m-%d}_{fim:%Y-%m-%d}" if arquivo else f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}"


def _convocacao_permitida(request, codigo):
    acesso, liberadas = acesso_empresa(request.user, codigo)
    if not acesso:
        raise Http404
    return liberadas


class ConvocacaoView(APIView):
    """Tela de Convocação de exames de uma empresa: ?inicio=&fim= (padrão: o mês atual)."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "convocacao"

    def get(self, request, codigo):
        liberadas = _convocacao_permitida(request, codigo)
        try:
            inicio, fim = _periodo_convocacao(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        dados = painel_convocacao(codigo, inicio, liberadas, corta_no_mes=True, fim=fim)
        ultima = (ConvocacaoExame.objects.filter(empresa_codigo=codigo).order_by("-visto_ate")
                  .values_list("visto_ate", flat=True).first())
        escopo = ([], {codigo: liberadas}) if liberadas is not None else ([codigo], {})
        return Response({**dados, "empresa": Empresa.objects.filter(codigo=codigo).values("codigo", "nome").first(),
                         "atualizado_em": ultima, "pode_exportar": eh_equipe(request.user),
                         **_extras_convocacao(request, *escopo)})


class ConvocacaoTodasView(APIView):
    """Convocação de todas as empresas do usuário (tela aberta pelo menu): ?inicio=&fim=. Exportação só por empresa."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "convocacao"

    def get(self, request):
        try:
            inicio, fim = _periodo_convocacao(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        empresas = list(empresas_do_usuario(request.user).values_list("codigo", flat=True))
        restricoes = unidades_restritas(request.user)
        dados = painel_convocacao_todas(empresas, restricoes, inicio, corta_no_mes=True, fim=fim)
        ultima = (ConvocacaoExame.objects.filter(empresa_codigo__in=empresas + list(restricoes)).order_by("-visto_ate")
                  .values_list("visto_ate", flat=True).first())
        return Response({**dados, "empresa": None, "atualizado_em": ultima, "pode_exportar": False,
                         "pode_exportar_varias": eh_equipe(request.user),
                         **_extras_convocacao(request, empresas, restricoes)})


def _extras_convocacao(request, empresas, restricoes):
    """Alerta de cadastros duplicados e o que a equipe pode fazer na tela (ajustar data, descartar duplicidade)."""
    equipe = eh_equipe(request.user)
    return {"duplicados": duplicados(empresas, restricoes), "pode_ajustar": equipe,
            "motivos_ajuste": [{"valor": v, "rotulo": r} for v, r in AjusteConvocacao.MOTIVOS] if equipe else []}


def _so_equipe(request):
    if not eh_equipe(request.user):
        raise PermissionDenied("Só a equipe pode fazer isso")


def _serializar_ajuste(a):
    def nome(u):
        return (u.get_full_name() or u.username) if u else ""
    return {"id": a.id, "data_soc": a.data_soc, "nova_data": a.nova_data, "motivo": a.get_motivo_display(),
            "observacao": a.observacao, "por": nome(a.criado_por), "em": a.criado_em,
            "encerrado_em": a.encerrado_em, "encerrado_por": nome(a.encerrado_por), "motivo_encerramento": a.motivo_encerramento}


class AjustesConvocacaoView(APIView):
    """
    Ajuste do "refazer em" pela equipe (o SOC não permite corrigir). GET ?empresa=&funcionario=&exame= = histórico;
    POST {empresa, funcionario_codigo, codigo_exame, nova_data, motivo, observacao} = novo ajuste (substitui o anterior).
    """
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "convocacao"

    def get(self, request):
        _so_equipe(request)
        q = request.query_params
        ajustes = (AjusteConvocacao.objects.filter(empresa_codigo=q.get("empresa", ""), funcionario_codigo=q.get("funcionario", ""),
                                                   codigo_exame=q.get("exame", ""))
                   .select_related("criado_por", "encerrado_por").order_by("-criado_em"))
        return Response({"ajustes": [_serializar_ajuste(a) for a in ajustes]})

    def post(self, request):
        _so_equipe(request)
        d = request.data
        convocacao = ConvocacaoExame.objects.filter(empresa_codigo=d.get("empresa"), funcionario_codigo=d.get("funcionario_codigo"),
                                                    codigo_exame=d.get("codigo_exame"), substituido_em__isnull=True).first()
        if not convocacao:
            raise Http404
        try:
            nova_data = date.fromisoformat(d.get("nova_data") or "")
        except ValueError:
            return Response({"erro": "Informe a nova data"}, status=status.HTTP_400_BAD_REQUEST)
        if d.get("motivo") not in dict(AjusteConvocacao.MOTIVOS):
            return Response({"erro": "Escolha o motivo do ajuste"}, status=status.HTTP_400_BAD_REQUEST)
        if d.get("motivo") == "outro" and not (d.get("observacao") or "").strip():
            return Response({"erro": "No motivo \"Outro\", descreva o motivo na observação"}, status=status.HTTP_400_BAD_REQUEST)
        from django.utils import timezone
        agora = timezone.now()
        (AjusteConvocacao.objects.filter(empresa_codigo=convocacao.empresa_codigo, funcionario_codigo=convocacao.funcionario_codigo,
                                         codigo_exame=convocacao.codigo_exame, encerrado_em__isnull=True)
         .update(encerrado_em=agora, encerrado_por=request.user, motivo_encerramento="Substituído por um novo ajuste"))
        ajuste = AjusteConvocacao.objects.create(
            empresa_codigo=convocacao.empresa_codigo, funcionario_codigo=convocacao.funcionario_codigo,
            codigo_exame=convocacao.codigo_exame, nome_funcionario=convocacao.nome_funcionario, nome_exame=convocacao.nome_exame,
            data_soc=convocacao.refazer if not convocacao.refazer_calculado else None, ultimo_pedido_soc=convocacao.ultimo_pedido,
            nova_data=nova_data, motivo=d["motivo"], observacao=(d.get("observacao") or "").strip()[:2000], criado_por=request.user)
        return Response(_serializar_ajuste(ajuste), status=status.HTTP_201_CREATED)


class AjusteConvocacaoView(APIView):
    """DELETE: desfaz o ajuste (volta a valer a data do SOC). Fica no histórico."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "convocacao"

    def delete(self, request, ajuste_id):
        _so_equipe(request)
        from django.utils import timezone
        ajuste = AjusteConvocacao.objects.filter(id=ajuste_id, encerrado_em__isnull=True).first()
        if not ajuste:
            raise Http404
        ajuste.encerrado_em, ajuste.encerrado_por, ajuste.motivo_encerramento = timezone.now(), request.user, "Desfeito pela equipe"
        ajuste.save(update_fields=["encerrado_em", "encerrado_por", "motivo_encerramento"])
        return Response(_serializar_ajuste(ajuste))


class DuplicidadeDescartarView(APIView):
    """POST {empresa, chave, codigos}: a equipe confirma que não é a mesma pessoa (homônimos); o grupo some do alerta."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        _so_equipe(request)
        permissoes = permissoes_do_usuario(request.user)
        if not any(INCLUSAO in permissoes.get(tela, []) for tela in ("vidas", "convocacao")):
            raise PermissionDenied(recusa("Seu acesso não inclui Inclusão em Vidas ativas nem em Convocação."))
        d = request.data
        if not (d.get("empresa") and d.get("chave") and d.get("codigos")):
            return Response({"erro": "Grupo inválido"}, status=status.HTTP_400_BAD_REQUEST)
        DuplicidadeDescartada.objects.get_or_create(empresa_codigo=d["empresa"], chave=d["chave"], codigos=d["codigos"],
                                                    defaults={"criado_por": request.user})
        return Response({"ok": True})


class VidasView(APIView):
    """Tela de Vidas ativas: ?empresa= &unidade= (opcionais) &inicio= &fim= &situacoes=Ativo,Afastado,..."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "vidas"

    def get(self, request):
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        empresas, restricoes, filtro = _escopo(request)
        texto = request.query_params.get("situacoes")
        situacoes = [s for s in texto.split(",") if s in SITUACOES_VIDAS] if texto else None
        dados = painel_vidas(empresas, inicio, fim, restricoes, situacoes)
        mostra_convocacao = tem_tela(request, "convocacao")
        if not mostra_convocacao:  # o alerta de duplicados não cita convocações para quem não tem a tela
            for grupo in dados["alertas"]["duplicados"]:
                for c in grupo["cadastros"]:
                    c["convocacoes"] = None
        return Response({**dados, "filtro": filtro, "pode_descartar": eh_equipe(request.user), "mostra_convocacao": mostra_convocacao})


class VidasExportarView(APIView):
    """Excel dos funcionários nas situações marcadas (?empresa= &situacoes=), só para a equipe: o arquivo leva o CPF."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "vidas"
    acoes = {"get": EXPORTAR}

    def get(self, request):
        if not eh_equipe(request.user):
            raise PermissionDenied("Exportação liberada só para a equipe")
        empresas, restricoes, filtro = _escopo(request)
        texto = request.query_params.get("situacoes")
        situacoes = [s for s in texto.split(",") if s in SITUACOES_VIDAS] if texto else None
        funcionarios = funcionarios_ativos(empresas, restricoes, situacoes)
        cpfs = {}
        # O CPF é buscado no SOC empresa a empresa (minutos para todas): ?cpf=0 gera na hora, sem CPF
        buscar_cpf = request.query_params.get("cpf", "1") != "0"
        for codigo in (dict.fromkeys(f["empresa_codigo"] for f in funcionarios) if buscar_cpf else []):
            try:
                cpfs.update({(codigo, func): cpf for func, cpf in cpfs_da_empresa(codigo).items()})
            except Exception:
                pass  # SOC fora do ar: o arquivo sai sem CPF em vez de não sair
        titulo = f"Vidas ativas - {hoje():%d/%m/%Y}"
        resposta = HttpResponse(gerar_excel_vidas(titulo, funcionarios, cpfs),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="vidas_ativas_{hoje():%Y-%m-%d}.xlsx"'
        return resposta


class VidasConciliacaoView(APIView):
    """
    POST multipart {arquivo}: compara as vidas do SOC com a planilha da Contabilidade (por nome), por dois métodos:
    o cadastro atual e a contagem do mês (?mes=AAAA-MM, a competência). ?metodo=cadastro|contagem escolhe o método
    do ZIP (?formato=zip), que traz um arquivo por associação. Só a equipe (o ZIP leva CPF).
    """
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "vidas"
    CAMPOS = ("empresa", "empresa_codigo", "unidade", "unidade_codigo", "nome", "admissao", "situacao", "ultimo_exame", "tipo_ultimo_exame", "observacao")
    CAMPOS_DIVERGENCIA = CAMPOS + ("exame_competencia", "tipo_exame_competencia", "acao", "grupo", "tipo_desconhecido", "ja_inativa")

    def acao_necessaria(self, request):
        return EXPORTAR if request.query_params.get("formato") else CONSULTA  # sem formato só mostra na tela

    def analisar(self, request, pessoas, competencia):
        """
        O cálculo da tela, no mesmo escopo (empresas do usuário menos ?excluir=): (resultados por método, vidas por método,
        exames da janela, cadastros, início, fim da janela). Também serve ao envio por e-mail, que precisa dos mesmos números.
        """
        empresas, restricoes, _ = _escopo(request)
        excluir = {c for c in request.query_params.get("excluir", "").split(",") if c}
        empresas = [c for c in empresas if c not in excluir]
        restricoes = {c: u for c, u in restricoes.items() if c not in excluir}
        texto = request.query_params.get("situacoes")
        situacoes = [s for s in texto.split(",") if s in SITUACOES_VIDAS] if texto else None
        # A competência do SOC vai do dia 25 do mês anterior ao dia 25 do mês (09/2026 = 25/08 a 25/09)
        inicio, fim = janela_do_soc(competencia)

        todos = cadastros(empresas, restricoes)
        metodos = {"cadastro": funcionarios_ativos(empresas, restricoes, situacoes, inativados_entre=(inicio, fim)),
                   "contagem": vidas_da_contagem(empresas, restricoes, competencia)}
        escopo = {v["empresa_codigo"] for lista in metodos.values() for v in lista}
        exames = exames_no_periodo(escopo, inicio, fim)
        inativos_fora = inativos_do_soc(todos, competencia)
        admitidos_depois = {}
        for _, dados in todos:
            admissao = _para_data(dados.get("DATA_ADMISSAO"))
            if admissao and admissao > fim:
                admitidos_depois[_chave(dados.get("NOME"))] = admissao
        ativos_fora = ativos_do_soc(todos)
        ja_inativos = inativos_hoje(todos)
        resultados = {nome: conciliar(pessoas, vidas, exames, (inicio, fim), inativos_fora, admitidos_depois, ativos_fora, ja_inativos)
                      for nome, vidas in metodos.items() if vidas}
        return resultados, metodos, exames, todos, inicio, fim

    def post(self, request):
        if not eh_equipe(request.user):
            raise PermissionDenied("Conciliação liberada só para a equipe")
        arquivo = request.FILES.get("arquivo")
        if not arquivo:
            return Response({"erro": "Escolha a planilha da Contabilidade"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            pessoas, ignoradas = ler_planilha(arquivo)
            competencia = date.fromisoformat(request.query_params["mes"] + "-01") if request.query_params.get("mes") else hoje().replace(day=1)
        except PlanilhaInvalida as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        except ValueError:
            return Response({"erro": "Competência no formato AAAA-MM"}, status=status.HTTP_400_BAD_REQUEST)
        resultados, metodos, exames, todos, inicio, fim = self.analisar(request, pessoas, competencia)

        if request.query_params.get("formato") == "relatorio":
            nome_metodo = request.query_params.get("metodo", "cadastro")
            escolhido = resultados.get(nome_metodo)
            if not escolhido:
                return Response({"erro": "A contagem desse mês ainda não foi sincronizada"}, status=status.HTTP_400_BAD_REQUEST)
            rotulos = {"cadastro": "Cadastro atual", "contagem": "Contagem do mês"}
            resposta = HttpResponse(gerar_excel_relatorio(f"{competencia:%m/%Y}", rotulos[nome_metodo], escolhido,
                                                          [(rotulos[n], r["totais"]) for n, r in resultados.items()]),
                                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            resposta["Content-Disposition"] = f'attachment; filename="relatorio_conciliacao_{nome_metodo}_{competencia:%Y-%m}.xlsx"'
            return resposta
        if request.query_params.get("formato") == "zip":
            escolhido = resultados.get(request.query_params.get("metodo", "cadastro"))
            if not escolhido:
                return Response({"erro": "A contagem desse mês ainda não foi sincronizada"}, status=status.HTTP_400_BAD_REQUEST)
            divergentes = escolhido["avisar"] + escolhido["avulso"]
            # Inativados que constam na planilha e fizeram exame na janela: cobra-se o exame
            inativados_exame = []
            for f in escolhido["inativados"]:
                exame = exames.get((f["empresa_codigo"], f["funcionario_codigo"]))
                if exame:
                    inativados_exame.append({**f, "exame_competencia": exame[0], "tipo_exame_competencia": exame[1]})
            cpfs, sem_cpf = {}, []
            for codigo in dict.fromkeys(d["empresa_codigo"] for d in divergentes + inativados_exame):
                try:
                    cpfs.update({(codigo, func): cpf for func, cpf in cpfs_da_empresa(codigo).items()})
                except Exception:
                    # SOC fora do ar: os arquivos saem sem CPF em vez de não sair, e o aviso diz quais empresas
                    sem_cpf.append(next(d["empresa"] for d in divergentes + inativados_exame if d["empresa_codigo"] == codigo))
            referencia = f"competência {competencia:%m/%Y}"
            resposta = HttpResponse(gerar_zip_conciliacao(divergentes, escolhido["inversos"], cpfs, referencia, inativados_exame, sem_cpf),
                                    content_type="application/zip")
            resposta["Content-Disposition"] = f'attachment; filename="conciliacao_vidas_{competencia:%Y-%m}.zip"'
            if sem_cpf:
                resposta["X-Aviso"] = quote(f"Sem CPF (o SOC não respondeu) nas empresas: {', '.join(sem_cpf)}")
            return resposta

        def linhas(lista, campos):
            return [{k: d.get(k) for k in campos} for d in lista]

        def inativados_com_exame(lista):
            """Inativados que constam na planilha e fizeram exame na janela do SOC (cobra-se o exame)."""
            saida_lista = []
            for f in lista:
                exame = exames.get((f["empresa_codigo"], f["funcionario_codigo"]))
                if exame:
                    saida_lista.append({**f, "exame_competencia": exame[0], "tipo_exame_competencia": exame[1]})
            return saida_lista

        saida = {}
        for nome, r in resultados.items():
            vidas_emp = Counter(v["empresa"] for v in metodos[nome])
            avisar_emp, avulso_emp = Counter(d["empresa"] for d in r["avisar"]), Counter(d["empresa"] for d in r["avulso"])
            saida[nome] = {"totais": r["totais"], "avisar": linhas(r["avisar"], self.CAMPOS_DIVERGENCIA),
                           "avulso": linhas(r["avulso"], self.CAMPOS_DIVERGENCIA),
                           "inativados": linhas(r["inativados"], self.CAMPOS + ("inativacao",)),
                           "inativados_exame": linhas(inativados_com_exame(r["inativados"]),
                                                      ("empresa", "empresa_codigo", "unidade", "unidade_codigo", "nome", "inativacao", "exame_competencia", "tipo_exame_competencia")),
                           "inversos": [{k: p[k] for k in ("nome", "empresa", "aba", "observacao")} for p in r["inversos"]],
                           "inativos_fora": [{k: p[k] for k in ("nome", "empresa", "aba", "observacao")} for p in r["inativos_fora"]],
                           "fora_janela": [{k: p[k] for k in ("nome", "empresa", "aba", "observacao")} for p in r["fora_janela"]],
                           "ativos_fora_contagem": [{k: p[k] for k in ("nome", "empresa", "aba", "observacao")} for p in r["ativos_fora_contagem"]],
                           "grafia_parecida": [{k: g[k] for k in ("empresa", "unidade", "nome_soc", "nome_contabilidade", "aba", "semelhanca", "situacao")}
                                               for g in r["grafia_parecida"]],
                           "por_empresa": [{"empresa": e, "vidas": n, "avisar": avisar_emp[e], "avulso": avulso_emp[e],
                                            "conferem": n - avisar_emp[e] - avulso_emp[e]} for e, n in sorted(vidas_emp.items())]}
        entre = None
        if metodos["contagem"]:
            cadastro_atual = {(e, str(d.get("CODIGO"))): d for e, d in todos}
            so_cadastro, so_contagem = comparar_metodos(metodos["cadastro"], metodos["contagem"], cadastro_atual)
            entre = {"so_cadastro": linhas(so_cadastro, self.CAMPOS), "so_contagem": linhas(so_contagem, self.CAMPOS + ("inativacao",))}
        return Response({
            "arquivo": arquivo.name, "abas_ignoradas": ignoradas, "competencia": f"{competencia:%Y-%m}",
            "janela": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
            "vidas_soc": {nome: len(v) for nome, v in metodos.items()}, "vidas_planilha": len(pessoas),
            "contagem_disponivel": bool(metodos["contagem"]), "metodos": saida, "entre_metodos": entre,
        })


class VidasComparativoView(APIView):
    """
    POST multipart {arquivo}: compara a contagem do mês da competência A (?a=AAAA-MM, a da planilha) com a da competência B
    (?b=AAAA-MM). Nada é gravado. ?excluir= tira empresas; ?formato=excel devolve o relatório. Só a equipe.
    """
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "vidas"
    ITEM = ("nome", "empresa", "unidade")

    def acao_necessaria(self, request):
        return EXPORTAR if request.query_params.get("formato") else CONSULTA  # sem formato só mostra na tela

    def post(self, request):
        if not eh_equipe(request.user):
            raise PermissionDenied("Comparativo liberado só para a equipe")
        arquivo = request.FILES.get("arquivo")
        if not arquivo:
            return Response({"erro": "Escolha a planilha da Contabilidade"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            comp_a = date.fromisoformat(request.query_params["a"] + "-01")
            comp_b = date.fromisoformat(request.query_params["b"] + "-01")
            pessoas, _ = ler_planilha(arquivo)
        except PlanilhaInvalida as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        except (KeyError, ValueError):
            return Response({"erro": "Informe o mês da planilha e o mês comparado no formato AAAA-MM"}, status=status.HTTP_400_BAD_REQUEST)
        if comp_a == comp_b:
            return Response({"erro": "O mês comparado precisa ser diferente do mês da planilha"}, status=status.HTTP_400_BAD_REQUEST)
        empresas, restricoes, _ = _escopo(request)
        excluir = {c for c in request.query_params.get("excluir", "").split(",") if c}
        empresas = [c for c in empresas if c not in excluir]
        restricoes = {c: u for c, u in restricoes.items() if c not in excluir}

        vidas_a = vidas_da_contagem(empresas, restricoes, comp_a)
        vidas_b = vidas_da_contagem(empresas, restricoes, comp_b)
        faltando = [f"{c:%m/%Y}" for c, v in ((comp_a, vidas_a), (comp_b, vidas_b)) if not v]
        if faltando:
            return Response({"erro": f"A contagem de {' e '.join(faltando)} ainda não foi sincronizada"}, status=status.HTTP_400_BAD_REQUEST)

        inicio, fim = janela_do_soc(comp_a)
        todos = cadastros(empresas, restricoes)
        exames = exames_no_periodo({v["empresa_codigo"] for v in vidas_a}, inicio, fim)
        admitidos_depois = {}
        for _, dados in todos:
            admissao = _para_data(dados.get("DATA_ADMISSAO"))
            if admissao and admissao > fim:
                admitidos_depois[_chave(dados.get("NOME"))] = admissao
        r = comparar_competencias(pessoas, vidas_a, vidas_b, exames, (inicio, fim), inativos_do_soc(todos, comp_a), admitidos_depois, ativos_do_soc(todos))

        sincronizacao = {f"{c:%Y-%m}": ContagemVida.objects.filter(mes=c).aggregate(m=Max("obtido_em"))["m"] for c in (comp_a, comp_b)}
        em_andamento = hoje() < janela_do_soc(comp_b)[1]
        posicao = "anterior" if comp_b < comp_a else "posterior"
        if request.query_params.get("formato") == "excel":
            resposta = HttpResponse(gerar_excel_comparativo(f"{comp_a:%m/%Y}", f"{comp_b:%m/%Y}", posicao, r, {
                f"{c:%m/%Y}": (timezone.localtime(m).strftime("%d/%m/%Y, %H:%M") if m else "sem registro") for c, m in zip((comp_a, comp_b), sincronizacao.values())}),
                                    content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            resposta["Content-Disposition"] = f'attachment; filename="comparativo_{comp_a:%Y-%m}_com_{comp_b:%Y-%m}.xlsx"'
            return resposta
        return Response({
            "a": f"{comp_a:%Y-%m}", "b": f"{comp_b:%Y-%m}", "posicao_b": posicao, "arquivo": arquivo.name,
            "janela_a": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
            "sincronizacao": {c: (m.isoformat() if m else None) for c, m in sincronizacao.items()},
            "b_em_andamento": em_andamento, "totais": r["totais"], "totais_a": r["a"]["totais"], "totais_b": r["b"]["totais"],
            "entraram": r["entraram"], "sairam": r["sairam"], "inativados": r["inativados"], "repetidos": r["repetidos"],
            "acompanhamento": r["acompanhamento"], "por_empresa": r["por_empresa"],
        })


class ConciliacaoEmailBase(APIView):
    """E-mails da Conciliação de vidas às unidades: só a equipe (o anexo leva nome e CPF)."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "vidas"

    def equipe(self, request, codigo=None):
        _so_equipe(request)
        if codigo:
            _convocacao_permitida(request, codigo)


class ConciliacaoEmailView(ConciliacaoEmailBase):
    """?empresa=: quem pode enviar (caixas com chave e o e-mail do perfil) e os e-mails ligados a cada unidade da empresa."""

    def get(self, request):
        codigo = request.query_params.get("empresa") or None
        self.equipe(request, codigo)
        resposta = {"remetentes": envio_conciliacao.remetentes(request.user), "meu_email": (request.user.email or "").strip()}
        if codigo:
            resposta["contatos"] = _contatos(codigo)
        return Response(resposta)


class ConciliacaoContatosView(ConciliacaoEmailBase):
    """Liga um e-mail a uma ou mais unidades: {empresa, unidades, email}. São os mesmos e-mails da convocação (um cadastro só)."""

    def post(self, request):
        d = request.data
        try:
            codigo = d.get("empresa")
            if not codigo:
                raise ValueError("Escolha a empresa")
            self.equipe(request, codigo)
            email = envio_convocacao.ler_destinatarios(d.get("email"))
            if len(email) != 1:
                raise ValueError("Informe um e-mail por vez")
            pedidas = d.get("unidades") or []
            conhecidas = (set(ContagemVida.objects.filter(empresa_codigo=codigo).values_list("unidade_codigo", flat=True))
                          | set(Unidade.objects.filter(empresa_codigo=codigo).values_list("codigo", flat=True)))
            if not pedidas or any(p not in conhecidas for p in pedidas):
                raise ValueError("Escolha ao menos uma unidade da empresa")
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        for unidade in pedidas:
            ContatoUnidade.objects.get_or_create(empresa_codigo=codigo, unidade_codigo=unidade, email=email[0].lower(),
                                                 defaults={"criado_por": request.user})
        contatos = _contatos(codigo, pedidas)
        return Response({"contatos": {u: contatos.get(u, []) for u in pedidas}}, status=status.HTTP_201_CREATED)


class ConciliacaoContatoView(ConciliacaoEmailBase):
    def delete(self, request, contato_id):
        contato = get_object_or_404(ContatoUnidade, id=contato_id)
        self.equipe(request, contato.empresa_codigo)
        contato.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class VidasConciliacaoEmailView(VidasConciliacaoView):
    """
    POST multipart {arquivo (a mesma planilha da análise), envio} com ?mes= &metodo= &situacoes= &excluir= como na análise.
    `envio` (JSON) = {empresa, lista (1 sem retorno, 2 exame avulso, 3 inativados com exame), remetente, teste_para (opcional),
    mensagens: [{unidade (código, vazio = empresa inteira), unidade_nome, para, assunto, corpo}]}.
    O servidor refaz a análise (mesmo escopo da tela), monta a planilha de cada mensagem (sem nomes repetidos, CPF do SOC na hora)
    e envia pela caixa do remetente, que precisa ter chave. Com `teste_para`, só a primeira mensagem sai, para esse endereço.
    Cada mensagem fica registrada (quem, de qual caixa, para quem, quantas pessoas); o anexo não é guardado.
    """

    def acao_necessaria(self, request):
        return ENVIAR_EMAIL

    def post(self, request):
        if not eh_equipe(request.user):
            raise PermissionDenied("Envio liberado só para a equipe")
        arquivo = request.FILES.get("arquivo")
        try:
            if not arquivo:
                raise ValueError("Envie de novo a planilha da Contabilidade")
            envio = json.loads(request.data.get("envio") or "{}")
            codigo = str(envio.get("empresa") or "")
            lista = int(envio.get("lista") or 0)
            mensagens = envio.get("mensagens") or []
            if not codigo or lista not in envio_conciliacao.LISTAS or not mensagens:
                raise ValueError("Escolha a empresa, a lista e ao menos uma mensagem")
            if len(mensagens) > envio_conciliacao.MAX_MENSAGENS:
                raise ValueError(f"No máximo {envio_conciliacao.MAX_MENSAGENS} e-mails por envio")
            _convocacao_permitida(request, codigo)
            remetente = (envio.get("remetente") or "").strip()
            acesso = envio_conciliacao.acesso_do_remetente(remetente)
            if not acesso:
                return Response({"erro": f"O endereço {remetente or '(vazio)'} não tem chave de envio. Use \"Copiar\" ou escolha uma caixa com chave."},
                                status=status.HTTP_503_SERVICE_UNAVAILABLE)
            teste = envio_convocacao.ler_destinatarios(envio.get("teste_para")) if envio.get("teste_para") else None
            pessoas, _ = ler_planilha(arquivo)
            competencia = date.fromisoformat(request.query_params["mes"] + "-01")
            preparadas = []
            for m in mensagens[:1] if teste else mensagens:
                assunto, corpo = (m.get("assunto") or "").strip(), (m.get("corpo") or "").strip()
                if not assunto or not corpo:
                    raise ValueError("Preencha o assunto e o texto do e-mail")
                nome_unidade = m.get("unidade_nome") or m.get("unidade") or "empresa inteira"
                try:
                    para = teste or envio_convocacao.ler_destinatarios(m.get("para"))
                except ValueError as erro:
                    raise ValueError(f"{nome_unidade}: {erro}")
                preparadas.append({"unidade": (m.get("unidade") or "").strip(), "unidade_nome": nome_unidade, "para": para,
                                   "assunto": ("[TESTE] " if teste else "") + assunto[:240], "corpo": corpo})
        except PlanilhaInvalida as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, KeyError, TypeError) as erro:
            return Response({"erro": str(erro) if isinstance(erro, ValueError) else "Pedido de envio incompleto"}, status=status.HTTP_400_BAD_REQUEST)

        resultados, _, exames, _, _, _ = self.analisar(request, pessoas, competencia)
        escolhido = resultados.get(request.query_params.get("metodo", "cadastro"))
        if not escolhido:
            return Response({"erro": "A contagem desse mês ainda não foi sincronizada"}, status=status.HTTP_400_BAD_REQUEST)
        inativados_exame = []
        for f in escolhido["inativados"]:
            exame = exames.get((f["empresa_codigo"], f["funcionario_codigo"]))
            if exame:
                inativados_exame.append({**f, "exame_competencia": exame[0], "tipo_exame_competencia": exame[1]})
        try:
            cpfs = {(codigo, func): cpf for func, cpf in cpfs_da_empresa(codigo).items()}
        except Exception:
            return Response({"erro": "Não foi possível buscar os CPFs no SOC agora. Tente de novo em alguns minutos."}, status=status.HTTP_502_BAD_GATEWAY)
        empresa_nome = Empresa.objects.filter(codigo=codigo).values_list("nome", flat=True).first() or codigo
        referencia = f"competência {competencia:%m/%Y}"

        saida, registros = [], []
        for m in preparadas:
            na_lista = envio_conciliacao.da_lista(escolhido, lista, inativados_exame, codigo, m["unidade"] or None)
            if not any(na_lista):
                saida.append({"unidade": m["unidade_nome"], "enviado": False, "erro": "Ninguém nesta lista"})
                continue
            # O anexo é o mesmo arquivo da empresa no ZIP (ou só da unidade), com as três listas
            divergentes, inativados = envio_conciliacao.do_zip(escolhido, inativados_exame, codigo, m["unidade"] or None)
            total = len(divergentes) + len(inativados)
            planilha = gerar_excel_conciliacao(empresa_nome, divergentes, cpfs, referencia, inativados)
            erro_envio = ""
            try:
                envio_conciliacao.enviar(acesso, remetente, m["para"], m["assunto"], m["corpo"],
                                         [(envio_conciliacao.nome_arquivo(empresa_nome, codigo, m["unidade_nome"] if m["unidade"] else ""), planilha)],
                                         responder_para=(request.user.email or "").strip())
            except Exception as erro:  # servidor de e-mail recusou/fora do ar: registra e avisa, e segue com as outras
                erro_envio = str(erro)[:1000]
            registros.append(EnvioConciliacao(
                empresa_codigo=codigo, unidade_codigo=m["unidade"], unidade_nome=m["unidade_nome"] if m["unidade"] else "", competencia=competencia,
                lista=lista, remetente=remetente, destinatarios=", ".join(m["para"]), assunto=m["assunto"], corpo=m["corpo"], pessoas=total,
                teste=bool(teste), enviado_por=request.user, sucesso=not erro_envio, erro=erro_envio))
            saida.append({"unidade": m["unidade_nome"], "enviado": not erro_envio, "pessoas": total, "para": m["para"], "erro": erro_envio})
        EnvioConciliacao.objects.bulk_create(registros)
        return Response({"teste": bool(teste), "resultados": saida, "enviados": sum(1 for r in saida if r["enviado"]),
                         "falhas": sum(1 for r in saida if not r["enviado"])})


class VidasCompetenciaView(APIView):
    """
    Excel total da competência (?mes=AAAA-MM), só para a equipe: a contagem de vidas do mês de todas as empresas
    (a base do faturamento) comparada com o cadastro atual, mais a lista nominal. Precisa da contagem sincronizada.
    """
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "vidas"
    acoes = {"get": EXPORTAR}

    def get(self, request):
        if not eh_equipe(request.user):
            raise PermissionDenied("Relatório liberado só para a equipe")
        try:
            mes = date.fromisoformat((request.query_params.get("mes") or f"{hoje():%Y-%m}") + "-01")
        except ValueError:
            return Response({"erro": "Mês no formato AAAA-MM"}, status=status.HTTP_400_BAD_REQUEST)
        empresas, restricoes, _ = _escopo(request)
        contagem = vidas_da_contagem(empresas, restricoes, mes)
        if not contagem:
            return Response({"erro": f"A contagem de {mes:%m/%Y} ainda não foi sincronizada"}, status=status.HTTP_400_BAD_REQUEST)
        cadastro = funcionarios_ativos(empresas, restricoes)
        oficiais = {e: n for e, n in ContagemEmpresa.objects.filter(mes=mes).values_list("empresa_codigo", "numero_vidas")}
        resposta = HttpResponse(gerar_excel_competencia(f"{mes:%m/%Y}", contagem, cadastro, oficiais),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="vidas_competencia_{mes:%Y-%m}.xlsx"'
        return resposta


def _filtrar_exportacao(request, linhas):
    """Filtros da exportação (?unidade= &situacao= &de= &ate=). Levanta ValueError se as datas forem inválidas."""
    unidade, situacao = request.query_params.get("unidade"), request.query_params.get("situacao")
    if unidade:
        linhas = [l for l in linhas if l["unidade_codigo"] == unidade or l["unidade"] == unidade]
    if situacao:
        linhas = [l for l in linhas if l["situacao"] == situacao]
    # Período dos vencimentos (já com a antecipação somada pela tela): só filtra, não altera datas
    try:
        de, ate = (date.fromisoformat(request.query_params[p]) if request.query_params.get(p) else None for p in ("de", "ate"))
    except ValueError:
        raise ValueError("Datas no formato AAAA-MM-DD")
    if de or ate:
        linhas = [l for l in linhas if l["refazer"] and (not de or l["refazer"] >= de) and (not ate or l["refazer"] <= ate)]
    return linhas


def _nome_convocacao_varias(codigos, inicio, fim=None):
    """Nome do arquivo pelos códigos do SOC: até 5; passando disso, os 5 primeiros e quantos faltam."""
    nome = "-".join(str(c) for c in codigos[:5])
    if len(codigos) > 5:
        nome += f"_e-mais-{len(codigos) - 5}"
    return f"convocacao_{nome}_{rotulo_periodo(inicio, fim or fim_do_mes(inicio), True)}"


def _arquivo_exportacao(formato, empresa, titulo, tabela, nome):
    if formato == "pdf":
        resposta = HttpResponse(gerar_pdf(empresa, titulo, tabela), content_type="application/pdf")
        resposta["Content-Disposition"] = f'attachment; filename="{nome}.pdf"'
    else:
        resposta = HttpResponse(gerar_excel(empresa, titulo, tabela),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="{nome}.xlsx"'
    return resposta


class ConvocacaoExportarView(APIView):
    """
    Excel ou PDF da convocação (?formato=xlsx|pdf &inicio= &fim= &unidade= &situacao=), só para a equipe.
    O CPF é buscado no SOC agora e vai só para o arquivo.
    """
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "convocacao"
    acoes = {"get": EXPORTAR}

    def get(self, request, codigo):
        if not eh_equipe(request.user):
            raise PermissionDenied("Exportação liberada só para a equipe")
        liberadas = _convocacao_permitida(request, codigo)
        try:
            inicio, fim = _periodo_convocacao(request)
            linhas = _filtrar_exportacao(request, painel_convocacao(codigo, inicio, unidades=liberadas, corta_no_mes=True, fim=fim)["linhas"])
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        empresa = Empresa.objects.filter(codigo=codigo).values("codigo", "nome").first()
        try:
            cpfs = cpfs_da_empresa(codigo)
        except Exception:
            cpfs = {}  # SOC fora do ar: o arquivo sai sem CPF em vez de não sair
        titulo = f"Convocação de exames - {empresa['nome']} - {rotulo_periodo(inicio, fim)}"
        return _arquivo_exportacao(request.query_params.get("formato", "xlsx"), empresa, titulo,
                                   montar_linhas(empresa, linhas, cpfs), f"convocacao_{codigo}_{rotulo_periodo(inicio, fim, True)}")


class ConvocacaoExportarVariasView(APIView):
    """
    Um único Excel ou PDF com a convocação de várias empresas (?empresas=codigo1,codigo2 — sem o parâmetro, todas as do
    usuário — &formato= &inicio= &fim= &unidade= &situacao=), só para a equipe. Uma coluna diz a empresa de cada linha.
    """
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "convocacao"
    acoes = {"get": EXPORTAR}

    def get(self, request):
        if not eh_equipe(request.user):
            raise PermissionDenied("Exportação liberada só para a equipe")
        try:
            inicio, fim = _periodo_convocacao(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        permitidas = list(empresas_do_usuario(request.user).values_list("codigo", flat=True)) + list(unidades_restritas(request.user))
        pedidas = [c.strip() for c in request.query_params.get("empresas", "").split(",") if c.strip()]
        codigos = pedidas or permitidas
        liberadas = {codigo: _convocacao_permitida(request, codigo) for codigo in codigos}  # 404 se alguma não for do usuário
        nomes = dict(Empresa.objects.filter(codigo__in=codigos).values_list("codigo", "nome"))
        tabela, sem_cpf = [], []
        try:
            for codigo in sorted(codigos, key=lambda c: nomes.get(c, c).lower()):
                linhas = _filtrar_exportacao(request, painel_convocacao(codigo, inicio, unidades=liberadas[codigo], corta_no_mes=True, fim=fim)["linhas"])
                if not linhas:
                    continue
                try:
                    cpfs = cpfs_da_empresa(codigo)
                except Exception:
                    cpfs, sem_cpf = {}, sem_cpf + [codigo]  # SOC fora do ar: essa empresa sai sem CPF
                tabela += montar_linhas({"codigo": codigo, "nome": nomes.get(codigo, codigo)}, linhas, cpfs)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        if not tabela:
            return Response({"erro": "Nenhum exame a convocar nas empresas escolhidas neste período."}, status=status.HTTP_400_BAD_REQUEST)
        incluidas = list(dict.fromkeys(l["valores"][0] for l in tabela))  # na ordem em que saem no arquivo
        quantas = len(incluidas)
        empresa = {"codigo": "várias", "nome": "Várias empresas", "varias": True,
                   "rotulo": f"{quantas} {'empresa' if quantas == 1 else 'empresas'}"}
        titulo = f"Convocação de exames - {quantas} {'empresa' if quantas == 1 else 'empresas'} - {rotulo_periodo(inicio, fim)}"
        resposta = _arquivo_exportacao(request.query_params.get("formato", "xlsx"), empresa, titulo, tabela,
                                       _nome_convocacao_varias(incluidas, inicio, fim))
        if sem_cpf:
            resposta["X-Sem-Cpf"] = ",".join(sem_cpf)
        return resposta


class EnvioConvocacaoBase(APIView):
    """Envio do relatório de convocação por e-mail às unidades: só a equipe (o anexo leva nome e CPF)."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "envio_convocacao"

    def unidades(self, codigo):
        """Unidades da empresa que podem receber o relatório (com "Minha carteira", só as dela)."""
        return [u for u in envio_convocacao.unidades_da_empresa(codigo) if na_carteira(self.request.user, codigo, u["codigo"])]

    def empresa_liberada(self, dados):
        _so_equipe(self.request)
        codigo = dados.get("empresa")
        if not codigo:
            raise ValueError("Escolha a empresa")
        _convocacao_permitida(self.request, codigo)
        return codigo

    def escopo(self, dados):
        """
        (empresa {codigo, nome}, [unidades {codigo, nome, cnpj}], mês) a partir de empresa/unidades/mes.
        `unidades` = lista ou códigos separados por vírgula; `unidade` (uma só) continua valendo.
        """
        codigo = self.empresa_liberada(dados)
        pedidas = dados.get("unidades") or dados.get("unidade") or []
        if isinstance(pedidas, str):
            pedidas = pedidas.split(",")
        pedidas = list(dict.fromkeys(p.strip() for p in pedidas if p and p.strip()))
        if not pedidas:
            raise ValueError("Escolha a empresa e ao menos uma unidade")
        texto_mes = dados.get("mes")
        try:
            mes = date.fromisoformat(texto_mes + "-01") if texto_mes else hoje().replace(day=1)
        except ValueError:
            raise ValueError("Mês no formato AAAA-MM")
        existentes = {u["codigo"]: u for u in self.unidades(codigo)}
        if any(p not in existentes for p in pedidas):
            raise Http404
        return Empresa.objects.filter(codigo=codigo).values("codigo", "nome").first(), [existentes[p] for p in pedidas], mes

    def relatorio(self, empresa, unidade, mes):
        """(funcionários, PDF, nome do arquivo). CPF do SOC na hora; SOC fora do ar = erro (o relatório externo exige CPF)."""
        funcionarios = envio_convocacao.funcionarios_do_relatorio(empresa["codigo"], unidade["codigo"], mes)
        if not funcionarios:
            raise ValueError(f"Nenhum funcionário com exame clínico pendente em {unidade['nome']}")
        if not hasattr(self, "_cpfs"):  # uma busca no SOC serve a todas as unidades do envio
            try:
                self._cpfs = cpfs_da_empresa(empresa["codigo"])
            except Exception:
                raise ValueError("Não foi possível buscar os CPFs no SOC agora. Tente de novo em alguns minutos.")
        pdf = envio_convocacao.gerar_pdf(empresa, unidade["nome"], mes, funcionarios, self._cpfs)
        return funcionarios, pdf, envio_convocacao.nome_arquivo(empresa, unidade["nome"], mes)


def _contatos(empresa, unidades=None):
    """{unidade: [{id, email}]} dos e-mails vinculados às unidades da empresa."""
    contatos = defaultdict(list)
    qs = ContatoUnidade.objects.filter(empresa_codigo=empresa).order_by("email")
    if unidades is not None:
        qs = qs.filter(unidade_codigo__in=unidades)
    for c in qs:
        contatos[c.unidade_codigo].append({"id": c.id, "email": c.email})
    return contatos


class EnvioConvocacaoView(EnvioConvocacaoBase):
    """
    Dados da tela: sem empresa, só o remetente e se o envio está configurado; com empresa, as unidades (com os
    e-mails vinculados); com empresa e unidades (&unidades=a,b &mes=), a prévia de cada uma (nome e tipo de
    exame, sem CPF), o texto padrão e os envios anteriores.
    """

    def get(self, request):
        _so_equipe(request)
        base = {"remetente": settings.CONVOCACAO_EMAIL_REMETENTE, "configurado": envio_convocacao.configurado()}
        codigo = request.query_params.get("empresa")
        if not codigo:
            return Response(base)
        _convocacao_permitida(request, codigo)
        contatos = _contatos(codigo)
        base["unidades"] = [{**u, "emails": contatos.get(u["codigo"], [])} for u in self.unidades(codigo)]
        if not (request.query_params.get("unidades") or request.query_params.get("unidade")):
            return Response(base)
        try:
            empresa, unidades, mes = self.escopo(request.query_params)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        escolhidas = []
        for u in unidades:
            funcionarios = envio_convocacao.funcionarios_do_relatorio(codigo, u["codigo"], mes)
            escolhidas.append({**u, "emails": contatos.get(u["codigo"], []),
                               "funcionarios": [{"nome": f["nome"], "tipo": f["tipo"]} for f in funcionarios]})
        nomes = ", ".join(u["nome"] for u in unidades)
        assunto, corpo = envio_convocacao.texto_padrao(empresa, nomes, mes, varias=len(unidades) > 1)
        envios = (EnvioConvocacao.objects.filter(empresa_codigo=codigo, unidade_codigo__in=[u["codigo"] for u in unidades])
                  .select_related("enviado_por").order_by("-enviado_em")[:10])
        return Response({**base, "empresa": empresa, "mes": mes, "assunto": assunto, "corpo": corpo, "escolhidas": escolhidas,
                         "envios": [{"em": e.enviado_em, "por": (e.enviado_por.get_full_name() or e.enviado_por.username) if e.enviado_por else "",
                                     "unidade": e.unidade_nome, "destinatarios": e.destinatarios, "mes": e.mes, "funcionarios": e.funcionarios,
                                     "sucesso": e.sucesso, "erro": e.erro} for e in envios]})


class EnvioConvocacaoPdfView(EnvioConvocacaoBase):
    """Prévia de uma unidade: o mesmo PDF que vai anexo no e-mail (?empresa= &unidade= &mes=)."""
    acoes = {"get": EXPORTAR}

    def get(self, request):
        try:
            empresa, unidades, mes = self.escopo(request.query_params)
            if len(unidades) != 1:
                raise ValueError("A prévia em PDF é de uma unidade por vez")
            _, pdf, arquivo = self.relatorio(empresa, unidades[0], mes)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        resposta = HttpResponse(pdf, content_type="application/pdf")
        resposta["Content-Disposition"] = f'attachment; filename="{arquivo}"'
        return resposta


class EnvioConvocacaoEnviarView(EnvioConvocacaoBase):
    """
    Envia um e-mail com um PDF por unidade: {empresa, unidades, mes, destinatarios, assunto, corpo}. Unidade sem
    exame clínico pendente fica de fora (só é erro se nenhuma tiver). Cada unidade fica registrada no histórico.
    """
    acoes = {"post": ENVIAR_EMAIL}

    def post(self, request):
        d = request.data
        if not envio_convocacao.configurado():
            _so_equipe(request)
            return Response({"erro": "O envio de e-mail ainda não está configurado: falta o acesso ao e-mail (pedido à Infra). "
                                     "Enquanto isso, use \"Baixar PDF\" e envie pelo seu e-mail."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            empresa, unidades, mes = self.escopo(d)
            destinatarios = envio_convocacao.ler_destinatarios(d.get("destinatarios"))
            assunto, corpo = (d.get("assunto") or "").strip(), (d.get("corpo") or "").strip()
            if not assunto or not corpo:
                raise ValueError("Preencha o assunto e o texto do e-mail")
            relatorios = []
            for u in unidades:
                if envio_convocacao.funcionarios_do_relatorio(empresa["codigo"], u["codigo"], mes):
                    relatorios.append((u, *self.relatorio(empresa, u, mes)))
            if not relatorios:
                raise ValueError("Nenhum funcionário com exame clínico pendente nas unidades escolhidas")
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        registros = [EnvioConvocacao(empresa_codigo=empresa["codigo"], unidade_codigo=u["codigo"], unidade_nome=u["nome"],
                                     mes=mes, remetente=settings.CONVOCACAO_EMAIL_REMETENTE, destinatarios=", ".join(destinatarios),
                                     assunto=assunto[:255], corpo=corpo, funcionarios=len(funcionarios), enviado_por=request.user)
                     for u, funcionarios, _, _ in relatorios]
        erro_envio = ""
        try:
            envio_convocacao.enviar(settings.CONVOCACAO_EMAIL_REMETENTE, destinatarios, assunto[:255], corpo,
                                    [(arquivo, pdf) for _, _, pdf, arquivo in relatorios])
        except Exception as erro:  # servidor de e-mail recusou/fora do ar: registra e avisa
            erro_envio = str(erro)[:1000]
        for r in registros:
            r.sucesso, r.erro = not erro_envio, erro_envio
        EnvioConvocacao.objects.bulk_create(registros)
        if erro_envio:
            return Response({"erro": f"O servidor de e-mail não aceitou o envio: {erro_envio}"}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({"enviado": True, "destinatarios": destinatarios, "anexos": len(relatorios),
                         "funcionarios": sum(len(funcionarios) for _, funcionarios, _, _ in relatorios)})


class ContatosUnidadeView(EnvioConvocacaoBase):
    """Vincula um e-mail a uma ou mais unidades: {empresa, unidades, email}. Já vinculado = não duplica."""

    def post(self, request):
        d = request.data
        try:
            codigo = self.empresa_liberada(d)
            email = envio_convocacao.ler_destinatarios(d.get("email"))
            if len(email) != 1:
                raise ValueError("Informe um e-mail por vez")
            pedidas = d.get("unidades") or []
            existentes = {u["codigo"] for u in self.unidades(codigo)}
            if not pedidas or any(p not in existentes for p in pedidas):
                raise ValueError("Escolha ao menos uma unidade da empresa")
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        for unidade in pedidas:
            ContatoUnidade.objects.get_or_create(empresa_codigo=codigo, unidade_codigo=unidade, email=email[0].lower(),
                                                 defaults={"criado_por": request.user})
        contatos = _contatos(codigo, pedidas)
        return Response({"contatos": {u: contatos.get(u, []) for u in pedidas}}, status=status.HTTP_201_CREATED)


class ContatoUnidadeView(EnvioConvocacaoBase):
    def delete(self, request, contato_id):
        _so_equipe(request)
        contato = get_object_or_404(ContatoUnidade, id=contato_id)
        _convocacao_permitida(request, contato.empresa_codigo)
        contato.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class EpiView(APIView):
    """Tela de EPI: ?empresa= (opcional, todas as do usuário) &unidade= (opcional) &inicio= &fim="""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "epi"

    def get(self, request):
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        empresas, restricoes, filtro = _escopo(request)
        return Response({**painel_epi(empresas, inicio, fim, restricoes), "filtro": filtro})


class AtestadosView(APIView):
    """Tela de Atestados: ?empresa= (opcional, todas as do usuário) &unidade= (opcional) &inicio= &fim="""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "atestados"

    def get(self, request):
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        empresas, restricoes, filtro = _escopo(request)
        return Response({**painel_atestados(empresas, inicio, fim, restricoes), "filtro": filtro})


def _escopo(request, permitir_unidade=True):
    """
    (empresas inteiras, {empresa: [unidades]}, filtro) a partir de ?empresa= e ?unidade=.
    Sem empresa: todas as do usuário (e as unidades liberadas a ele, quando permitir_unidade).
    """
    codigo, unidade = request.query_params.get("empresa"), request.query_params.get("unidade")
    filtro = {}
    if not codigo:
        empresas = list(empresas_do_usuario(request.user).values_list("codigo", flat=True))
        return empresas, (unidades_restritas(request.user) if permitir_unidade else {}), filtro
    acesso, liberadas = acesso_empresa(request.user, codigo)
    if not acesso or (unidade and liberadas is not None and unidade not in liberadas) or (acesso != "inteira" and not permitir_unidade):
        raise Http404
    filtro["empresa"] = Empresa.objects.filter(codigo=codigo).values("codigo", "nome").first()
    if unidade and permitir_unidade:
        filtro["unidade"] = Unidade.objects.filter(empresa_codigo=codigo, codigo=unidade).values("codigo", "nome").first()
        return [], {codigo: [unidade]}, filtro
    return ([codigo], {}, filtro) if acesso == "inteira" else ([], {codigo: liberadas}, filtro)


class TreinamentosView(APIView):
    """Tela de Treinamentos: ?empresa= (opcional) &unidade= (opcional) &inicio= &fim="""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "treinamentos"

    def get(self, request):
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        empresas, restricoes, filtro = _escopo(request)
        return Response({**painel_treinamentos(empresas, inicio, fim, restricoes), "filtro": filtro})


def _parciais(usuario):
    """Empresas em que a pessoa só vê algumas unidades. A equipe (mesmo com "Minha carteira") vê os totais inteiros."""
    return set() if eh_equipe(usuario) else set(unidades_restritas(usuario))


class QuestionariosView(APIView):
    """Tela de Questionários: ?empresa= (opcional) &unidade= (opcional) &inicio= &fim=. Unidade = público do "Configurar link"."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "questionarios"

    def get(self, request):
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        empresas, restricoes, filtro = _escopo(request)
        parciais = _parciais(request.user)
        return Response({**painel_questionarios(empresas, inicio, fim, restricoes, parciais), "filtro": filtro,
                         "so_algumas_unidades": any(e in parciais for e in restricoes)})


class QuestionariosExportarView(QuestionariosView):
    """
    Excel da tela de Questionários, com os mesmos filtros: ?empresa= &unidade= &inicio= &fim= &situacao= &busca= &f_<coluna>=
    Herda a permissão da tela: cada pessoa só exporta o que ela já vê.
    """
    acoes = {"get": EXPORTAR}

    def get(self, request):
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        situacao = request.query_params.get("situacao", "")
        if situacao and situacao not in SITUACOES_QUESTIONARIOS:
            return Response({"erro": "Situação desconhecida"}, status=status.HTTP_400_BAD_REQUEST)
        busca = request.query_params.get("busca", "").strip()[:200]
        colunas = {c: request.query_params[f"f_{c}"][:200] for c in ROTULOS_FILTRO if request.query_params.get(f"f_{c}")}
        empresas, restricoes, filtro = _escopo(request)
        linhas = filtrar_linhas(painel_questionarios(empresas, inicio, fim, restricoes, _parciais(request.user))["questionarios"], situacao, busca, colunas)
        escopo = " · ".join(filter(None, [(filtro.get("empresa") or {}).get("nome", ""), (filtro.get("unidade") or {}).get("nome", "")]))
        resposta = HttpResponse(gerar_excel_questionarios(linhas, inicio, fim, escopo, situacao, busca, colunas),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="questionarios_{inicio:%Y%m%d}_{fim:%Y%m%d}.xlsx"'
        return resposta


def _empresas_do_relatorio(request):
    """
    ?empresas=1,2 [&unidades=10,11] -> (empresas, unidades escolhidas ou None). Quem só vê algumas unidades de uma
    empresa recebe só elas; pedir uma unidade de fora é "não encontrado".
    """
    pedidas = [c.strip() for c in (request.query_params.get("empresas") or "").split(",") if c.strip()]
    if not pedidas:
        raise ValueError("Escolha pelo menos uma empresa")
    escolhidas = [u.strip() for u in (request.query_params.get("unidades") or "").split(",") if u.strip()] or None
    if len(pedidas) == 1:
        acesso, liberadas = acesso_empresa(request.user, pedidas[0])
        if acesso is None:
            raise Http404
        if acesso == "unidades":
            escolhidas = escolhidas or liberadas
            if set(escolhidas) - set(liberadas):
                raise Http404
        elif escolhidas and set(escolhidas) - set(Unidade.objects.filter(empresa_codigo=pedidas[0]).values_list("codigo", flat=True)):
            raise Http404
    else:
        if escolhidas:
            raise ValueError("Para escolher unidades, marque uma empresa só")
        permitidas = set(todas_do_usuario(request.user).filter(codigo__in=pedidas).values_list("codigo", flat=True))
        if set(pedidas) - permitidas:
            raise Http404
    return pedidas, escolhidas

class RelatorioUnidadesView(APIView):
    """?empresa=1 -> as unidades que a pessoa pode escolher no relatório."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "relatorio"

    def get(self, request):
        codigo = (request.query_params.get("empresa") or "").strip()
        acesso, liberadas = acesso_empresa(request.user, codigo)
        if not acesso:
            raise Http404
        unidades = Unidade.objects.filter(empresa_codigo=codigo, ativa=True)
        if acesso == "unidades":
            unidades = unidades.filter(codigo__in=liberadas)
        return Response({"acesso": acesso, "unidades": list(unidades.order_by("nome").values("codigo", "nome"))})

class RelatorioView(APIView):
    """Relatório de adoção: ?empresas=1,2 &inicio= &fim="""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "relatorio"

    def get(self, request):
        try:
            empresas, escolhidas = _empresas_do_relatorio(request)
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        dados = montar_relatorio(empresas, inicio, fim, escolhidas)
        for e in dados["empresas"]:
            e["modulos"] = _serializar_modulos(e["modulos"])
        return Response(dados)


class RelatorioPdfView(APIView):
    """O mesmo relatório em PDF (baixa o arquivo)."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "relatorio"
    acoes = {"get": EXPORTAR}

    def get(self, request):
        try:
            empresas, escolhidas = _empresas_do_relatorio(request)
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        dados = montar_relatorio(empresas, inicio, fim, escolhidas)
        nome = f"relatorio_adocao_{dados['empresas'][0]['codigo'] if len(empresas) == 1 else f'{len(empresas)}_empresas'}_{fim:%Y-%m-%d}"
        resposta = HttpResponse(gerar_pdf_relatorio(dados), content_type="application/pdf")
        resposta["Content-Disposition"] = f'attachment; filename="{nome}.pdf"'
        return resposta


class RelatorioHtmlView(APIView):
    """O relatório em HTML (mostrado na tela e convertido em PDF pelo Chrome)."""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "relatorio"

    def get(self, request):
        try:
            empresas, escolhidas = _empresas_do_relatorio(request)
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        return HttpResponse(renderizar_relatorio(montar_relatorio(empresas, inicio, fim, escolhidas)))


# ----------------------------------------------------------------- Implantação e suporte (planilha do suporte)

def _ultima_leitura_planilha():
    from .models import ExecucaoSincronizacao
    return (ExecucaoSincronizacao.objects.filter(modulo__codigo="planilha-suporte", status="ok", finalizado_em__isnull=False)
            .order_by("-finalizado_em").values_list("finalizado_em", flat=True).first())


class ImplantacaoView(APIView):
    """Treinamentos de implantação: ?empresa= &unidade= &responsavel= &mostrar=atraso|faltando"""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "implantacao"

    def get(self, request):
        q = request.query_params
        if not q.get("empresa") and eh_equipe(request.user) and carteira_ativa(request.user) is None:
            empresas, restricoes, filtro = None, None, {}  # equipe: todas as unidades da planilha (menos as de empresas fora das telas gerais)
        else:
            empresas, restricoes, filtro = _escopo(request)
        dados = implantacao.painel_implantacao(empresas, restricoes, q.get("responsavel", ""), q.get("mostrar", ""))
        return Response({**dados, "filtro": filtro, "lido_em": _ultima_leitura_planilha(), "equipe": eh_equipe(request.user)})


class ChamadosView(APIView):
    """Chamados do suporte (só a equipe): ?empresa= &inicio= &fim= &demanda="""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "implantacao"

    def get(self, request):
        _so_equipe(request)
        try:
            inicio, fim = ler_periodo(request)
        except ValueError as erro:
            return Response({"erro": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        q = request.query_params
        if not q.get("inicio"):
            inicio = date(fim.year, 1, 1)  # padrão: o ano atual (só os chamados de 2026 em diante interessam)
        carteira = carteira_ativa(request.user)  # chamado só informa a instituição: o filtro é por empresa
        return Response({**suporte.painel_chamados(inicio, fim, q.get("empresa", ""), q.get("demanda", ""),
                                                   None if carteira is None else set(carteira)),
                         "lido_em": _ultima_leitura_planilha()})


class CorrespondenciasView(APIView):
    """
    Nomes de instituição dos chamados sem empresa (GET) e a correspondência definida pela equipe
    (POST {nome, empresa_codigo} ou {nome, nao_cliente: true}).
    """
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "implantacao"
    acoes = {"post": ALTERACAO}

    def get(self, request):
        _so_equipe(request)
        return Response({"pendentes": suporte.instituicoes_sem_empresa(),
                         "empresas": list(Empresa.objects.filter(ativo=True).order_by("nome").values("codigo", "nome"))})

    def post(self, request):
        _so_equipe(request)
        from .unidades import nome_busca
        nome = (request.data.get("nome") or "").strip()
        empresa = (request.data.get("empresa_codigo") or "").strip()
        nao_cliente = bool(request.data.get("nao_cliente"))
        if not nome or (not empresa and not nao_cliente):
            return Response({"erro": "Escolha a empresa ou marque \"Não é empresa cliente\""}, status=status.HTTP_400_BAD_REQUEST)
        if empresa and not Empresa.objects.filter(codigo=empresa).exists():
            return Response({"erro": "Empresa não encontrada"}, status=status.HTTP_400_BAD_REQUEST)
        CorrespondenciaInstituicao.objects.update_or_create(
            nome_busca=nome_busca(nome), defaults={"nome": nome[:255], "empresa_codigo": "" if nao_cliente else empresa,
                                                   "nao_cliente": nao_cliente, "definido_por": request.user})
        return Response({"ok": True})


# ----------------------------------------------------------------- Usuários do SOC

def _dias_limite(request):
    try:
        return max(1, min(3650, int(request.query_params.get("dias") or usuarios_soc.DIAS_PADRAO)))
    except ValueError:
        return usuarios_soc.DIAS_PADRAO


class UsuariosSocView(APIView):
    """Logins do SOC com o último acesso e as empresas de acesso (só a equipe): ?dias=90"""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "usuarios"

    def get(self, request):
        _so_equipe(request)
        carteira = carteira_ativa(request.user)
        return Response(usuarios_soc.painel_usuarios(hoje(), _dias_limite(request), None if carteira is None else set(carteira)))


class UsuariosSocExportarView(APIView):
    """A mesma planilha do comando auditar_usuarios_soc, a partir da última leitura: ?dias=90"""
    permission_classes = [IsAuthenticated, TelaPermitida]
    tela = "usuarios"
    acoes = {"get": EXPORTAR}

    def get(self, request):
        _so_equipe(request)
        dia, dias = hoje(), _dias_limite(request)
        resposta = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resposta["Content-Disposition"] = f'attachment; filename="usuarios_soc_{dia:%Y%m%d}.xlsx"'
        carteira = carteira_ativa(request.user)
        linhas = usuarios_soc.linhas_do_banco(dia, dias, None if carteira is None else set(carteira))
        usuarios_soc.gerar_planilha(linhas, resposta, dias)
        return resposta
