"""
Sincronização dos dados do SOC para os atendimentos in company.

A clínica abre as fichas no dia do atendimento, mas as datas dos exames e o parecer entram no SOC dias depois.
Por isso cada atendimento é lido do SOC no mínimo duas vezes depois da data (a 1ª no próprio dia, a 2ª no dia seguinte) e o relatório avisa enquanto tiver menos que isso. Só lê o que o relatório usa, e só do dia do atendimento:
- Exames (201173): fichas e exames do dia (uma chamada traz todas as empresas);
- Parecer por atendimento (222203): da empresa, do dia do atendimento até hoje.
"""
import time
from datetime import timedelta

import requests
from django.utils import timezone

from .models import AtendimentoInCompany, ExecucaoSincronizacao, Modulo
from .registros import FONTES, gravar
from .soc_cliente import SocCliente, SocErro

MINIMO_SINCRONIZACOES = 2
# Dias depois do atendimento em que cada leitura automática vira devida (a 1ª no próprio dia)
DIAS_DAS_LEITURAS = (0, 1)
MAXIMO_DIAS_PARECER = 360  # a janela do parecer é de 1 ano
PAUSA = 0.3


def proxima_leitura(a):
    """Data a partir da qual o atendimento precisa de nova leitura automática, ou None se já fez as devidas."""
    if a.sincronizacoes >= len(DIAS_DAS_LEITURAS):
        return None
    return a.data + timedelta(days=DIAS_DAS_LEITURAS[a.sincronizacoes])


def devidos(hoje):
    """Atendimentos não cancelados com leitura automática vencida."""
    lista = AtendimentoInCompany.objects.filter(cancelado_em__isnull=True, data__lte=hoje)
    return [a for a in lista if (proxima_leitura(a) or hoje + timedelta(days=1)) <= hoje and not _lido_hoje(a, hoje)]


def _lido_hoje(a, hoje):
    return bool(a.sincronizado_em) and timezone.localtime(a.sincronizado_em).date() == hoje


def _ler(cliente, fonte, empresa, inicio, fim, agora):
    modulo = Modulo.objects.filter(codigo=fonte.codigo_modulo).first()
    if not modulo:
        raise SocErro(f"Módulo {fonte.codigo_modulo} ({fonte.nome}) não cadastrado no admin")
    execucao = ExecucaoSincronizacao.objects.create(
        modulo=modulo, empresa_codigo=empresa if fonte.por_empresa else "", janela_inicio=inicio, janela_fim=fim, iniciado_em=agora)
    try:
        registros = cliente.consultar(modulo, fonte.parametros(empresa, inicio, fim))
        gravados, removidos = gravar(fonte, registros, empresa, inicio, fim, execucao.iniciado_em)
    except (SocErro, requests.RequestException) as erro:
        execucao.status, execucao.mensagem = "erro", str(erro)[:2000]
        raise
    finally:
        execucao.finalizado_em = timezone.now()
        execucao.chamadas = 1
        if execucao.status == "ok":
            execucao.registros, execucao.novos, execucao.removidos = len(registros), gravados, removidos
        execucao.save()
        time.sleep(PAUSA)
    return gravados


def sincronizar(atendimentos, cliente=None):
    """
    Lê do SOC as fichas, os exames e o parecer dos atendimentos e conta uma sincronização em cada um (só se a data do
    atendimento já passou: antes disso não há o que ler). Chamadas repetidas (mesma data ou mesma empresa e data)
    são feitas uma vez. Devolve {"ok": [atendimento], "erros": [(atendimento, mensagem)]}.
    """
    cliente = cliente or SocCliente(timeout=300)
    agora = timezone.now()
    hoje = timezone.localdate()
    resultado = {"ok": [], "erros": []}
    exames_lidos, pareceres_lidos = {}, {}  # chave -> None (lido) ou a mensagem de erro

    def ler_uma_vez(lidos, chave, fonte, empresa, inicio, fim):
        if chave not in lidos:
            try:
                _ler(cliente, fonte, empresa, inicio, fim, agora)
                lidos[chave] = None
            except (SocErro, requests.RequestException) as erro:
                lidos[chave] = str(erro)[:300]
        return lidos[chave]

    for a in atendimentos:
        if a.data > hoje:
            resultado["erros"].append((a, "O atendimento ainda não aconteceu: não há o que ler no SOC"))
            continue
        erro = (ler_uma_vez(exames_lidos, a.data, FONTES["exames"], "", a.data, a.data)
                or ler_uma_vez(pareceres_lidos, (a.empresa_codigo, a.data), FONTES["parecer"], a.empresa_codigo, a.data,
                               min(hoje, a.data + timedelta(days=MAXIMO_DIAS_PARECER))))
        if erro:
            resultado["erros"].append((a, erro))
            continue
        if not _lido_hoje(a, hoje):  # vários cliques no mesmo dia atualizam os dados, mas contam uma leitura só
            a.sincronizacoes += 1
        a.sincronizado_em = timezone.now()
        a.save(update_fields=["sincronizacoes", "sincronizado_em"])
        resultado["ok"].append(a)
    return resultado
