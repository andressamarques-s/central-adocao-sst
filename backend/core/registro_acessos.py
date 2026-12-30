"""
Registro de acessos: quem entrou, consultou, exportou ou mudou acessos, e quando.

O que entra:
- entrar, sair e login recusado (sinais do próprio Django: valem para o site e para a Administração);
- exportar e baixar (qualquer resposta da API que seja arquivo: planilha, PDF, anexo), com os filtros permitidos e o tamanho;
- abrir telas com nome de pessoa (uma linha por abertura, sem repetir em poucos minutos) e telas de saúde sem nome
  (uma linha por empresa em um período maior);
- mudar acessos na Administração (usuário, perfil de acesso, perfil de permissões, grupo).

O que NUNCA entra: o dado consultado. Nada de nome, CPF, texto digitado numa busca ou conteúdo de planilha. Dos filtros
só passam os de PARAMETROS_PERMITIDOS, e só se parecerem com código ou data.

O registro não se altera nem se apaga por código; os vencidos (RETENCAO_DIAS) saem só por `apagar_vencidos`.
Falha ao registrar nunca derruba o pedido de quem está usando o site.
"""
import logging
import re
import threading
from datetime import timedelta

from django.contrib.admin.models import ADDITION, DELETION, LogEntry, LogEntryManager
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from .models import RegistroAcesso

logger = logging.getLogger(__name__)

RETENCAO_DIAS = 365

# Telas em que há nome de pessoa (colaborador, contato ou usuário) / dado de saúde sem nome
TELAS_COM_NOME = {"convocacao", "envio_convocacao", "vidas", "contatos", "usuarios", "in_company", "epi", "presenca_painel", "presenca_relatorio"}
TELAS_DE_SAUDE = {"exames", "atestados"}
JANELA_COM_NOME = timedelta(minutes=5)  # uma tela abre várias consultas de uma vez: conta como uma abertura
JANELA_SAUDE = timedelta(minutes=30)

ROTULO_DA_TELA = {
    "inicio": "Início", "adocao": "Adoção dos módulos", "relatorio": "Relatório de adoção",
    "registro_treinamento": "Registrar treinamento", "consulta_treinamentos": "Consulta de treinamentos",
    "ficha_unidade": "Ficha da unidade", "riscos": "Riscos por unidade", "vidas": "Vidas ativas", "implantacao": "Implantação e suporte",
    "exames": "Exames", "convocacao": "Convocação", "envio_convocacao": "Envio da convocação",
    "in_company": "Exames in company", "epi": "EPI", "questionarios": "Questionários",
    "gestao_questionarios": "Acompanhamento de questionários", "treinamentos": "Treinamentos SOC",
    "usuarios": "Usuários do SOC", "contatos": "Contatos das unidades", "certificacao": "Certificação",
    "atestados": "Atestados",  "presenca_painel": "Painel de presença", "presenca_relatorio": "Relatório de presença em treinamentos",
}
# Para as views sem `tela`: o primeiro trecho do endereço depois de /api/
ROTULO_DO_ENDERECO = {"acessos": "Registro de acessos", "relatorio": "Relatório de adoção", "in-company": "Exames in company",
                      "homologacao": "Homologação", "suporte": "Suporte", "duplicidades": "Duplicidades"}

# Só estes filtros vão para o detalhe, e só com cara de código ou data (nunca texto digitado)
PARAMETROS_PERMITIDOS = ["empresa", "unidade", "inicio", "fim", "competencia", "periodo", "situacao", "situacoes", "pendencia",
                         "modulo", "tipo", "dias", "ano", "mes"]
_VALOR_SEGURO = re.compile(r"^[\w.,:/\- ]{1,60}$")

TIPOS_DE_ARQUIVO = [("pdf", "PDF"), ("spreadsheetml", "planilha"), ("ms-excel", "planilha"), ("csv", "CSV"), ("zip", "arquivo")]
MODELOS_DE_ACESSO = {"user": "Usuário", "perfilacesso": "Perfil de acesso", "perfilpermissoes": "Perfil de permissões",
                     "group": "Grupo"}

_atual = threading.local()  # o pedido em andamento, para quem registra sem receber o pedido (sinais, Administração)


def endereco_do_pedido(request):
    """Waitress atende direto, sem intermediário: REMOTE_ADDR é a máquina de quem pediu."""
    return (request.META.get("REMOTE_ADDR") or None) if request is not None else None


def registrar(acao, usuario, o_que, request=None, empresa="", unidade="", detalhe=""):
    """Grava uma linha. Nunca levanta erro."""
    try:
        request = request or getattr(_atual, "request", None)
        RegistroAcesso.objects.create(
            acao=acao, usuario=(usuario or "")[:150], o_que=(o_que or "")[:200], empresa_codigo=(empresa or "")[:20],
            unidade_codigo=(unidade or "")[:20], detalhe=(detalhe or "")[:300], endereco=endereco_do_pedido(request))
    except Exception:  # o registro nunca derruba quem está usando o site
        logger.exception("Não consegui gravar o registro de acesso")


def apagar_vencidos(agora=None):
    """Tira o que passou de RETENCAO_DIAS. É o único caminho de apagar. Devolve quantas linhas saíram."""
    corte = (agora or timezone.now()) - timedelta(days=RETENCAO_DIAS)
    vencidos = RegistroAcesso.objects.filter(criado_em__lt=corte)
    quantas = vencidos.count()
    models.QuerySet.delete(vencidos)
    return quantas


# ----------------------------------------------------------------------------------------- o pedido

def _tipo_do_arquivo(resposta):
    """Nome do formato se a resposta é um arquivo (planilha, PDF, anexo); senão None."""
    tipo = (resposta.get("Content-Type") or "").lower()
    anexo = (resposta.get("Content-Disposition") or "").lower().startswith("attachment")
    for trecho, nome in TIPOS_DE_ARQUIVO:
        if trecho in tipo:
            return nome
    return "arquivo" if anexo else None


def _rotulo(tela, caminho):
    if tela in ROTULO_DA_TELA:
        return ROTULO_DA_TELA[tela]
    trecho = (caminho.split("/api/", 1)[-1].split("/", 1)[0] or "").strip()
    return ROTULO_DO_ENDERECO.get(trecho) or trecho.replace("-", " ").capitalize() or "Sistema"


def _empresa_e_unidade(request, kwargs):
    empresa = kwargs.get("empresa") or request.GET.get("empresa") or kwargs.get("codigo") or ""
    unidade = kwargs.get("unidade") or request.GET.get("unidade") or ""
    if "," in empresa or "," in unidade:  # várias de uma vez: fica em branco, os filtros contam no detalhe
        return "", ""
    return empresa if _VALOR_SEGURO.match(empresa) else "", unidade if _VALOR_SEGURO.match(unidade) else ""


def _filtros(request):
    partes = []
    for nome in PARAMETROS_PERMITIDOS:
        valor = request.GET.get(nome, "")
        if valor and _VALOR_SEGURO.match(valor):
            partes.append(f"{nome}={valor}")
    return partes


def _tamanho(resposta):
    if getattr(resposta, "streaming", False):
        bruto = resposta.get("Content-Length")
        tamanho = int(bruto) if bruto and bruto.isdigit() else None
    else:
        tamanho = len(resposta.content)
    if tamanho is None:
        return ""
    return f"{tamanho / 1024 / 1024:.1f} MB" if tamanho >= 1024 * 1024 else f"{max(1, round(tamanho / 1024))} KB"


class RegistrarAcessos:
    """Middleware: depois da resposta, grava exportações/baixas e aberturas das telas acompanhadas."""

    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view_func, view_args, view_kwargs):
        request._registro_visao = (getattr(view_func, "cls", None), view_kwargs)

    def __call__(self, request):
        _atual.request = request
        try:
            resposta = self.get_response(request)
            try:
                self.registrar_o_pedido(request, resposta)
            except Exception:
                logger.exception("Não consegui avaliar o pedido para o registro de acessos")
            return resposta
        finally:
            _atual.request = None

    def registrar_o_pedido(self, request, resposta):
        if not request.path.startswith("/api/") or request.method == "HEAD" or not 200 <= resposta.status_code < 300:
            return
        usuario = getattr(request, "user", None)
        if usuario is None or not usuario.is_authenticated:
            return
        classe, kwargs = getattr(request, "_registro_visao", (None, {}))
        tela = getattr(classe, "tela", None)
        empresa, unidade = _empresa_e_unidade(request, kwargs)
        formato = _tipo_do_arquivo(resposta)
        if formato:
            detalhe = " · ".join(_filtros(request) + ([_tamanho(resposta)] if _tamanho(resposta) else []))
            registrar(RegistroAcesso.EXPORTOU, usuario.username, f"{_rotulo(tela, request.path)} ({formato})", request,
                      empresa, unidade, detalhe)
            return
        if request.method != "GET" or tela not in (TELAS_COM_NOME | TELAS_DE_SAUDE):
            return
        o_que = _rotulo(tela, request.path)
        janela = JANELA_COM_NOME if tela in TELAS_COM_NOME else JANELA_SAUDE
        if RegistroAcesso.objects.filter(usuario=usuario.username, acao=RegistroAcesso.ABRIU, o_que=o_que,
                                         empresa_codigo=empresa, criado_em__gte=timezone.now() - janela).exists():
            return
        registrar(RegistroAcesso.ABRIU, usuario.username, o_que, request, empresa, unidade)


# ----------------------------------------------------------------------------------------- sinais

@receiver(user_logged_in)
def _entrou(sender, request, user, **kwargs):
    registrar(RegistroAcesso.ENTROU, user.username, "Login", request)


@receiver(user_logged_out)
def _saiu(sender, request, user, **kwargs):
    if user is not None:
        registrar(RegistroAcesso.SAIU, user.username, "Logout", request)


@receiver(user_login_failed)
def _recusado(sender, credentials, request=None, **kwargs):
    bloqueado = bool(getattr(request, "axes_locked_out", False))
    registrar(RegistroAcesso.RECUSADO, (credentials or {}).get("username", ""), "Login", request,
              detalhe="Bloqueado por tentativas erradas" if bloqueado else "Usuário ou senha inválidos")


def _anotar_mudanca(entrada):
    """A Administração anota cada mudança (só os nomes dos campos, nunca os valores). As de acesso entram aqui."""
    if not entrada.content_type_id:
        return
    modelo = entrada.content_type.model
    if modelo not in MODELOS_DE_ACESSO:
        return
    verbo = "Criado" if entrada.action_flag == ADDITION else "Excluído" if entrada.action_flag == DELETION else "Alterado"
    mensagem = entrada.get_change_message() if entrada.action_flag != DELETION else ""
    registrar(RegistroAcesso.ALTEROU_ACESSO, entrada.user.username, f"{MODELOS_DE_ACESSO[modelo]}: {entrada.object_repr}",
              detalhe=mensagem or f"{verbo}.")


@receiver(post_save, sender=LogEntry)
def _acesso_mudou(sender, instance, created, **kwargs):
    if created:
        _anotar_mudanca(instance)


# Ação em lote da Administração (por exemplo, excluir vários usuários de uma vez) grava com bulk_create, que não
# dispara o sinal acima. Uma entrada só passa pelo sinal; só as várias passam por aqui.
_log_actions_original = LogEntryManager.log_actions


def _log_actions(self, user_id, queryset, action_flag, change_message="", *, single_object=False):
    entradas = _log_actions_original(self, user_id, queryset, action_flag, change_message, single_object=single_object)
    if isinstance(entradas, list) and len(entradas) > 1:
        for entrada in entradas:
            try:
                _anotar_mudanca(entrada)
            except Exception:
                logger.exception("Não consegui registrar a mudança de acesso em lote")
    return entradas


LogEntryManager.log_actions = _log_actions
