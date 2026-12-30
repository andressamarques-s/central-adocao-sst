"""
Avisos de atraso mostrados no topo do site.

Dados (para a equipe): robô e sincronização diária do SOC sem terminar sem erro há mais de um dia; convocação de exames
e usuários do SOC, que são semanais, há mais de 8 dias; atendimentos in company com leitura vencida. A rotina roda todos
os dias (agendamento/crontab.txt). O limite diário é de 24 horas mais 6 de folga: sem a folga, o aviso apareceria sempre
que a rodada de hoje terminasse um pouco mais tarde que a de ontem. Módulos desativados na Administração não contam.
A planilha de suporte fica de fora porque vai deixar de ser usada.

O robô parado no captcha (core/robo/controle.py) também é avisado à equipe, na hora.

Cópia de segurança (só para superusuários): a guardada passou de 7 dias, ou não há uma completa.
"""
from datetime import datetime, timedelta

from django.db.models import Max
from django.utils import timezone

from .convocacao import CODIGO_CONVOCACAO
from .copia_seguranca import BANCO, dias_desde_a_ultima, pasta_da_copia
from .models import AtendimentoInCompany, ExecucaoSincronizacao
from .sincronizacao_incompany import proxima_leitura
from .usuarios_soc import CODIGO_PESSOAS

LIMITE = timedelta(hours=30)
LIMITE_SEMANAL = timedelta(days=8)
DIAS_DA_COPIA = 7  # o mesmo do agendamento (copia_de_seguranca --a-cada-dias 7)
# Módulos que a rotina diária atualiza pela API: um das fotos e um dos registros
CODIGOS_DIARIOS = ["193228", "201172"]


def _ultimas(**filtro):
    """Última rodada terminada de cada módulo do filtro."""
    return list(ExecucaoSincronizacao.objects.filter(finalizado_em__isnull=False, modulo__ativo=True, **filtro)
                .values("modulo").annotate(ultima=Max("finalizado_em")).values_list("ultima", flat=True))


def _in_company_atrasados(agora):
    """Quantos atendimentos estão com a leitura vencida há mais de um dia (cadastro recém-feito ainda não conta)."""
    ontem = timezone.localtime(agora).date() - timedelta(days=1)
    lista = AtendimentoInCompany.objects.filter(cancelado_em__isnull=True, data__lt=ontem, criado_em__lt=agora - LIMITE)
    return sum(1 for a in lista if (proxima_leitura(a) or ontem) < ontem)


def avisos(agora=None):
    """
    [{"origem", "ultima"}] do que está defasado. Em cada grupo vale o módulo mais atrasado: se uma tela do robô
    parar de funcionar, o aviso aparece mesmo que as outras estejam em dia. Sem nenhuma rodada gravada, não há aviso.
    O in company não tem data: vem com "detalhe" no lugar.
    """
    agora = agora or timezone.now()
    # Convocação: vale o mais antigo entre a rodada completa (empresa vazia, que sai "ok" mesmo com lotes falhando)
    # e a última empresa lida sem erro
    convocacao = (_ultimas(modulo__codigo=CODIGO_CONVOCACAO, status="ok", empresa_codigo="")
                  + _ultimas(modulo__codigo=CODIGO_CONVOCACAO, status="ok", empresa_codigo__gt=""))
    grupos = [("Robô", _ultimas(modulo__codigo__startswith="robo-", status="ok"), LIMITE),
              ("Sincronização diária do SOC", _ultimas(modulo__codigo__in=CODIGOS_DIARIOS, status="ok"), LIMITE),
              ("Convocação de exames", convocacao, LIMITE_SEMANAL),
              # Com erro em alguns usuários a leitura conta: os demais foram atualizados
              ("Usuários do SOC", _ultimas(modulo__codigo=CODIGO_PESSOAS), LIMITE_SEMANAL)]
    saida = [{"origem": origem, "ultima": min(datas)} for origem, datas, limite in grupos if datas and agora - min(datas) > limite]
    atrasados = _in_company_atrasados(agora)
    if atrasados:
        saida.append({"origem": "Exames in company", "ultima": None,
                      "detalhe": f"{atrasados} atendimento(s) sem a leitura do SOC"})
    return saida


def copia_atrasada():
    """
    None se a cópia está em dia, ou se esta máquina nunca tentou copiar (sem a pasta). Senão {"ultima": quando foi a
    guardada, ou None se não há uma completa}.
    """
    pasta = pasta_da_copia()
    if not pasta.is_dir():
        return None
    try:
        dias = dias_desde_a_ultima(pasta)
        if dias is None:
            return {"ultima": None}
        if dias <= DIAS_DA_COPIA:
            return None
        return {"ultima": datetime.fromtimestamp((pasta / BANCO).stat().st_mtime, tz=timezone.get_current_timezone())}
    except OSError:  # sem permissão para conferir: melhor avisar do que calar
        return {"ultima": None}
