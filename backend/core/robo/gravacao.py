"""Gravação no banco do que o robô leu das planilhas e telas ."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction

from core.models import AtestadoRecebido, DoseVacina, LancamentoEstoque, MovimentacaoEstoque, Questionario, SaldoEstoque
from core.registros import para_data

# Questionário encerrado há mais que isso não muda mais: não precisa ser aberto de novo
DIAS_APOS_FIM_PARA_RELER = 7
# Questionário aberto lido há menos que isso não é aberto de novo: quem retoma depois de um captcha ou de uma queda
# (mesmo dia) não repete o que já leu. A leitura seguinte, horas depois, atualiza os totais.
HORAS_SEM_RELER = 6


@transaction.atomic
def gravar_atestados(empresa, registros, agora):
    """Devolve (novos, com_status_alterado)."""
    novos = alterados = 0
    ordem = Counter()
    for reg in registros:
        ordem[(reg["funcionario_hash"], reg["data_envio"])] += 1
        chave = {"empresa_codigo": empresa, "funcionario_hash": reg["funcionario_hash"],
                 "data_envio": reg["data_envio"], "ordem": ordem[(reg["funcionario_hash"], reg["data_envio"])]}
        atestado = AtestadoRecebido.objects.filter(**chave).first()
        if atestado is None:
            AtestadoRecebido.objects.create(**chave, **reg_sem_chave(reg), primeira_vez_visto=agora, atualizado_em=agora,
                                            historico_status=[{"status": reg["status"], "visto_em": agora.isoformat()}])
            novos += 1
            continue
        if atestado.status != reg["status"]:
            atestado.historico_status = atestado.historico_status + [{"status": reg["status"], "visto_em": agora.isoformat()}]
            alterados += 1
        for campo, valor in reg_sem_chave(reg).items():
            setattr(atestado, campo, valor)
        atestado.atualizado_em = agora
        atestado.save()
    return novos, alterados


def reg_sem_chave(reg):
    return {k: v for k, v in reg.items() if k not in ("funcionario_hash", "data_envio")}


@transaction.atomic
def gravar_estoque(registros, agora):
    """Foto do saldo de todas as empresas. Devolve (novos, movimentacoes, removidos)."""
    novos = movimentacoes = 0
    vistos = set()
    for reg in registros:
        chave = {c: reg[c] for c in ("empresa_codigo", "unidade_codigo", "tipo", "item_codigo", "tamanho")}
        dados = {c: reg[c] for c in ("unidade_nome", "item_nome", "quantidade_minima", "saldo", "ca")}
        item = SaldoEstoque.objects.filter(**chave).first()
        if item is None:
            item = SaldoEstoque.objects.create(**chave, **dados, primeira_vez_visto=agora, atualizado_em=agora)
            novos += 1
        else:
            if item.saldo != reg["saldo"]:
                MovimentacaoEstoque.objects.create(saldo=item, detectada_em=agora,
                                                   saldo_anterior=item.saldo, saldo_novo=reg["saldo"])
                movimentacoes += 1
            for campo, valor in dados.items():
                setattr(item, campo, valor)
            item.atualizado_em = agora
            item.removido_no_soc = None
            item.save()
        vistos.add(item.id)
    removidos = SaldoEstoque.objects.filter(removido_no_soc__isnull=True).exclude(id__in=vistos).update(removido_no_soc=agora)
    return novos, movimentacoes, removidos


@transaction.atomic
def gravar_lista_questionarios(empresa, itens, agora, reler_todos=False):
    """
    Grava código, nome e datas da lista. Devolve os questionários que precisam ser abertos (totais,
    modelo e público). `reler_todos`: abre também os encerrados (ex.: para preencher um campo novo).
    """
    para_detalhar = []
    for item in itens:
        dados = {"nome": item["nome"], "data_inicio": para_data(item["data_inicio"]), "data_fim": para_data(item["data_fim"])}
        questionario, criado = Questionario.objects.get_or_create(
            empresa_codigo=empresa, codigo=item["codigo"],
            defaults={**dados, "primeira_vez_visto": agora, "atualizado_em": agora})
        if not criado:
            for campo, valor in dados.items():
                setattr(questionario, campo, valor)
            questionario.atualizado_em = agora
            questionario.save()
        encerrado = questionario.data_fim and questionario.data_fim < agora.date() - timedelta(days=DIAS_APOS_FIM_PARA_RELER)
        sem_publico = not questionario.publico_alvo and questionario.todos_funcionarios is None  # questionários lidos antes de existir o público-alvo
        lido_ha_pouco = (questionario.detalhado_em is not None and not questionario.previsto
                         and agora - questionario.detalhado_em < timedelta(hours=HORAS_SEM_RELER))
        if reler_todos or sem_publico or questionario.detalhado_em is None or (not encerrado and not lido_ha_pouco):
            para_detalhar.append(questionario)
    return para_detalhar


def gravar_totais_questionario(questionario, detalhe, agora):
    """
    Devolve True se os totais mudaram desde a última leitura. Questionário "previsto" (ainda não
    iniciado) fica só com nome, datas e modelo, sem totais: na rodada seguinte é aberto de novo.
    """
    chaves = ("links_gerados", "links_respondidos", "links_pendentes")
    if detalhe.get("previsto") and (questionario.historico_totais or
                                    (questionario.data_inicio and questionario.data_inicio <= agora.date())):
        
        detalhe = {campo: valor for campo, valor in detalhe.items() if campo not in chaves}
        detalhe["previsto"] = False
        if questionario.links_gerados is None and questionario.historico_totais:
            ultimo = questionario.historico_totais[-1]
            questionario.links_gerados, questionario.links_respondidos, questionario.links_pendentes = (
                ultimo["gerados"], ultimo["respondidos"], ultimo["pendentes"])
    mudou = not detalhe.get("previsto") and all(c in detalhe for c in chaves) and \
        any(getattr(questionario, c) != detalhe[c] for c in chaves)
    for campo, valor in detalhe.items():
        if campo == "modelo" and not valor:
            continue  # modelo não lido nesta vez: fica o da leitura anterior
        if campo == "todos_funcionarios" and valor is None:
            continue
        if campo == "publico_alvo" and not valor and detalhe.get("todos_funcionarios") is not True:
            continue  # tabela do "Configurar link" não lida: fica o público já gravado
        setattr(questionario, campo, valor)
    if mudou:
        questionario.historico_totais = questionario.historico_totais + [
            {"gerados": detalhe["links_gerados"], "respondidos": detalhe["links_respondidos"],
             "pendentes": detalhe["links_pendentes"], "visto_em": agora.isoformat()}]
    questionario.detalhado_em = agora
    questionario.atualizado_em = agora
    questionario.save()
    return mudou


@transaction.atomic
def gravar_vacinas(empresa, registros, agora):
    """Devolve (novas, atualizadas)."""
    novas = atualizadas = 0
    ordem = Counter()
    for reg in registros:
        base = (reg["funcionario_hash"], reg["vacina"], reg["campanha"], reg["dose"])
        ordem[base] += 1
        chave = {"empresa_codigo": empresa, "funcionario_hash": reg["funcionario_hash"], "vacina": reg["vacina"],
                 "campanha": reg["campanha"], "dose": reg["dose"], "ordem": ordem[base]}
        dados = {k: v for k, v in reg.items() if k not in chave}
        _, criada = DoseVacina.objects.update_or_create(
            **chave, defaults={**dados, "atualizado_em": agora}, create_defaults={**dados, "atualizado_em": agora,
                                                                                   "primeira_vez_visto": agora})
        novas += criada
        atualizadas += not criada
    return novas, atualizadas


def _decimal(texto):
    try:
        return Decimal(str(texto or "").replace(".", "").replace(",", ".")) if texto not in (None, "") else None
    except InvalidOperation:
        return None


def converter_lancamento(r, tipo_item, agora):
    """Uma linha da tela 1063 (JSON do data-json) -> LancamentoEstoque. A observação não é gravada."""
    data = datetime.strptime(r["campo_data"], "%d/%m/%Y").date()
    try:
        quantidade = int(str(r.get("campo_quantidade") or "0").replace(".", "").split(",")[0])
    except ValueError:
        quantidade = 0
    extenso = (r.get("campo_tipo_por_extenso") or "").lower()
    movimento = "ENTRADA" if (str(r.get("tipo")) == "1" or "entrada" in extenso) else "SAIDA"
    return LancamentoEstoque(
        empresa_codigo=str(r.get("campo_codigo_empresa") or "").strip(), tipo_item=tipo_item,
        unidade_codigo=str(r.get("campo_codigo_unidade") or "").strip(), unidade_nome=(r.get("campo_nome_unidade") or "").strip(),
        item_codigo=str(r.get("campo_codigo_item") or "").strip(), item_nome=(r.get("campo_nome_item") or "").strip(),
        ca=(r.get("campo_ca_epi") or "").strip(), tamanho=(r.get("campo_tamanho_ca") or "").strip(),
        lote=(r.get("campo_lote") or "").strip(), unidade_medida=str(r.get("campo_unidade_medida") or "").strip(),
        data=data, movimento=movimento, quantidade=quantidade,
        valor_unitario=_decimal(r.get("campo_valor_unitario")), valor_total=_decimal(r.get("campo_valor_total")),
        nota_fiscal=(r.get("campo_nota_fiscal") or "").strip(), codigo_soc=(r.get("campo_rowid_criptografado") or "")[:60],
        gravado_em=agora,
    )


@transaction.atomic
def gravar_lancamentos(empresa, tipo_item, inicio, fim, registros, agora):
    """
    Substitui os lançamentos da empresa + tipo no período pelos que a tela mostrou agora.
    Devolve (gravados, antes) - "antes" = quantos havia no banco nesse período.
    """
    existentes = LancamentoEstoque.objects.filter(empresa_codigo=empresa, tipo_item=tipo_item, data__range=(inicio, fim))
    antes = existentes.count()
    existentes.delete()
    objetos = [converter_lancamento(r, tipo_item, agora) for r in registros]
    for objeto in objetos:
        objeto.empresa_codigo = objeto.empresa_codigo or empresa
    LancamentoEstoque.objects.bulk_create([o for o in objetos if inicio <= o.data <= fim], batch_size=500)
    return len(objetos), antes
