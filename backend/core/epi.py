"""
Números da tela de EPI: todas as empresas do usuário, uma empresa ou uma unidade.
Com mais de uma empresa, auditoria e EPIs em uso agrupam por empresa (senão, por unidade).

- Entregas: Exporta Dados 221732 (tabela EntregaEpi), com funcionário, data da troca e assinatura biométrica.
- Vencido: a data da troca já passou (sem tolerância) e o funcionário não recebeu o mesmo EPI depois.
- Em uso: a última entrega de cada funcionário ativo/afastado + EPI.
- Auditoria: EPIs entregues × EPIs assinados (assinatura biométrica na entrega). 
- Estoque: saldo da tela 1066 e lançamentos da tela 1063 (só empresas que usam o controle de estoque).
"""
from collections import Counter, defaultdict
from datetime import timedelta

from .adocao import hoje
from .convocacao import somar_meses
from .exames import mes_curto
from django.db.models import Q

from .models import Empresa, EntregaEpi, Foto, LancamentoEstoque, SaldoEstoque, Unidade

SITUACOES_EM_USO = ("Ativo", "Afastado")
DIAS_A_VENCER = 30
LIMITE_PENDENCIAS = 300


def _situacao_funcionarios(empresas):
    """{(empresa, código do funcionário): situação} pela versão mais recente."""
    situacao = {}
    for empresa, dados in (Foto.objects.filter(modulo__codigo="193228", empresa_codigo__in=list(empresas))
                           .order_by("visto_desde").values_list("empresa_codigo", "dados")):
        situacao[(empresa, str(dados.get("CODIGO")))] = dados.get("SITUACAO") or ""
    return situacao


def _meses(inicio, fim):
    meses, cursor = [], inicio.replace(day=1)
    while cursor <= fim:
        meses.append(cursor)
        cursor = somar_meses(cursor, 1)
    return meses


def painel_epi(empresas, inicio, fim, restricoes=None):
    """
    `empresas` = empresas inteiras; `restricoes` = {empresa: [unidades]} para quem só vê algumas
    unidades (ou para filtrar uma unidade), no mesmo formato das telas de Exames e Treinamentos.
    """
    dia = hoje()
    restricoes = restricoes or {}
    todas_empresas = list(empresas) + list(restricoes)
    por_empresa = len(todas_empresas) > 1
    nomes_empresa = dict(Empresa.objects.filter(codigo__in=todas_empresas).values_list("codigo", "nome"))
    nomes_unidade = {(e, c): n for e, c, n in Unidade.objects.filter(empresa_codigo__in=todas_empresas)
                     .values_list("empresa_codigo", "codigo", "nome")}

    def do_escopo(qs, campo="unidade_codigo"):
        filtro = Q(empresa_codigo__in=list(empresas))
        for empresa, unidades in restricoes.items():
            filtro |= Q(empresa_codigo=empresa, **{f"{campo}__in": list(unidades)})
        return qs.filter(filtro)

    def grupo(empresa, unidade, sem="Sem unidade"):
        """Rótulo do agrupamento: a empresa (várias empresas) ou a unidade (uma empresa)."""
        if por_empresa:
            return nomes_empresa.get(empresa, empresa)
        return nomes_unidade.get((empresa, unidade), sem)

    todas = list(do_escopo(EntregaEpi.objects.filter(removido_no_soc__isnull=True))
                 .values("empresa_codigo", "codigo_entrega", "data_entrega", "data_troca", "codigo_epi", "nome_epi",
                         "quantidade", "funcionario_nome", "funcionario_codigo", "unidade_codigo", "setor_nome",
                         "cargo_nome", "assinatura_biometrica"))
    for e in todas:
        e["quantidade"] = e["quantidade"] or 0
        # Sem código, o nome identifica; a empresa entra na chave (mesmo código em empresas diferentes)
        e["pessoa"] = (e["empresa_codigo"], e["funcionario_codigo"] or e["funcionario_nome"])
    no_periodo = [e for e in todas if e["data_entrega"] and inicio <= e["data_entrega"] <= fim]

    # Próxima entrega do mesmo EPI ao mesmo funcionário (para saber se a troca foi feita)
    por_pessoa_epi = defaultdict(list)
    for e in todas:
        if e["data_entrega"]:
            por_pessoa_epi[(e["pessoa"], e["codigo_epi"])].append(e)
    for lista in por_pessoa_epi.values():
        lista.sort(key=lambda e: (e["data_entrega"], e["codigo_entrega"]))
        for atual, seguinte in zip(lista, lista[1:] + [None]):
            atual["trocado_em"] = seguinte["data_entrega"] if seguinte else None

    def vencida(e):
        """Troca vencida e não feita até a data da troca."""
        return bool(e["data_troca"] and e["data_troca"] < dia and
                    (e["trocado_em"] is None or e["trocado_em"] > e["data_troca"]))

    # 1 e 2. Entregues por mês × vencidos por mês (quantidades)
    meses = _meses(inicio, fim)
    entregues = Counter()
    for e in no_periodo:
        entregues[e["data_entrega"].strftime("%Y-%m")] += e["quantidade"]
    vencidos = Counter()
    for e in todas:
        if vencida(e) and inicio <= e["data_troca"] <= fim:
            vencidos[e["data_troca"].strftime("%Y-%m")] += e["quantidade"]
    por_epi = Counter()
    for e in no_periodo:
        por_epi[e["nome_epi"] or e["codigo_epi"]] += e["quantidade"]

    # 3. Em uso: última entrega de cada funcionário ativo/afastado + EPI
    situacao = _situacao_funcionarios({e["empresa_codigo"] for e in todas})
    em_uso = []
    for (pessoa, _), lista in por_pessoa_epi.items():
        ultima = lista[-1]
        if (ultima["funcionario_codigo"] and
                situacao.get((ultima["empresa_codigo"], ultima["funcionario_codigo"])) not in SITUACOES_EM_USO):
            continue  # demitido: não está mais em uso
        if ultima["data_troca"] is None:
            estado = "SEM DATA"
        elif ultima["data_troca"] < dia:
            estado = "VENCIDO"
        elif ultima["data_troca"] <= dia + timedelta(days=DIAS_A_VENCER):
            estado = "A VENCER"
        else:
            estado = "EM DIA"
        em_uso.append((ultima, estado))
    uso_por_unidade = defaultdict(Counter)
    uso_por_epi = Counter()
    for e, estado in em_uso:
        uso_por_unidade[grupo(e["empresa_codigo"], e["unidade_codigo"])][estado] += 1
        uso_por_epi[e["nome_epi"] or e["codigo_epi"]] += 1
    estados_uso = Counter(estado for _, estado in em_uso)

    # 4. Estoque (saldo atual + entradas/saídas no período)
    saldos = list(do_escopo(SaldoEstoque.objects.filter(tipo="EPI", removido_no_soc__isnull=True)))
    abaixo = sorted((s for s in saldos if s.quantidade_minima and s.saldo is not None and s.saldo < s.quantidade_minima),
                    key=lambda s: (s.saldo - s.quantidade_minima, s.unidade_nome))
    lancamentos = Counter()
    for movimento, data, quantidade in (do_escopo(LancamentoEstoque.objects.filter(
            tipo_item="EPI", data__range=(inicio, fim))).values_list("movimento", "data", "quantidade")):
        lancamentos[(data.strftime("%Y-%m"), movimento)] += quantidade

    # 5. Auditoria: entregas do período com e sem assinatura biométrica
    auditoria_unidade = defaultdict(Counter)
    pendencias = []
    contagem = Counter()
    for e in no_periodo:
        situacao = "ASSINADA" if e["assinatura_biometrica"] is not None else "PENDENTE"
        contagem[situacao] += 1
        unidade = nomes_unidade.get((e["empresa_codigo"], e["unidade_codigo"]), "Unidade não identificada")
        auditoria_unidade[grupo(e["empresa_codigo"], e["unidade_codigo"], "Unidade não identificada")][situacao] += 1
        if situacao == "PENDENTE":
            pendencias.append({"funcionario": e["funcionario_nome"], "empresa": nomes_empresa.get(e["empresa_codigo"], ""),
                               "unidade": unidade, "setor": e["setor_nome"],
                               "cargo": e["cargo_nome"], "epi": e["nome_epi"], "quantidade": e["quantidade"],
                               "data_entrega": e["data_entrega"]})
    pendencias.sort(key=lambda p: (p["data_entrega"], p["unidade"], p["funcionario"]), reverse=True)
    total_auditadas = sum(contagem.values())

    return {
        "inicio": inicio, "fim": fim, "hoje": dia, "agrupamento": "empresa" if por_empresa else "unidade",
        "indicadores": {
            "entregues": sum(e["quantidade"] for e in no_periodo), "entregas": len(no_periodo),
            "em_uso": len(em_uso), "vencidos_em_uso": estados_uso["VENCIDO"], "a_vencer_30": estados_uso["A VENCER"],
        },
        "auditoria": {
            "entregues": total_auditadas, "assinadas": contagem["ASSINADA"], "pendentes": contagem["PENDENTE"],
            "assinadas_pct": (contagem["ASSINADA"] / total_auditadas * 100) if total_auditadas else None,
            "por_unidade": sorted(({"unidade": u, "entregues": sum(c.values()), "assinadas": c["ASSINADA"],
                                    "pendentes": c["PENDENTE"], "assinadas_pct": c["ASSINADA"] / sum(c.values()) * 100}
                                   for u, c in auditoria_unidade.items()), key=lambda x: (-x["pendentes"], x["unidade"])),
            "pendencias": pendencias[:LIMITE_PENDENCIAS], "pendencias_total": len(pendencias),
        },
        "por_mes": [{"mes": m.strftime("%Y-%m"), "rotulo": mes_curto(m), "entregues": entregues[m.strftime("%Y-%m")],
                     "vencidos": vencidos[m.strftime("%Y-%m")]} for m in meses],
        "top_epis": [{"epi": n, "qtd": q} for n, q in por_epi.most_common(10)],
        "em_uso": {
            "estados": {k: estados_uso[k] for k in ("EM DIA", "A VENCER", "VENCIDO", "SEM DATA")},
            "por_unidade": sorted(({"unidade": u, **{k: c[k] for k in ("EM DIA", "A VENCER", "VENCIDO", "SEM DATA")},
                                    "total": sum(c.values())} for u, c in uso_por_unidade.items()), key=lambda x: -x["total"])[:15],
            "top_epis": [{"epi": n, "qtd": q} for n, q in uso_por_epi.most_common(8)],
        },
        "estoque": {
            "usa_estoque": bool(saldos), "itens": len(saldos),
            "com_minimo": sum(1 for s in saldos if s.quantidade_minima), "abaixo_minimo": len(abaixo),
            "saldo_zero": sum(1 for s in saldos if s.saldo == 0),
            "itens_abaixo": [{"empresa": nomes_empresa.get(s.empresa_codigo, ""), "unidade": s.unidade_nome, "item": s.item_nome, "ca": s.ca, "tamanho": s.tamanho,
                              "saldo": s.saldo, "minimo": s.quantidade_minima, "falta": s.quantidade_minima - s.saldo} for s in abaixo],
            "movimentos": [{"mes": m.strftime("%Y-%m"), "rotulo": mes_curto(m),
                            "entradas": lancamentos[(m.strftime("%Y-%m"), "ENTRADA")],
                            "saidas": lancamentos[(m.strftime("%Y-%m"), "SAIDA")]} for m in meses],
        },
    }
