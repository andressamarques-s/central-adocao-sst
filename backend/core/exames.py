"""
Números das telas de Exames e de Convocação de exames.

Convocação: "previsto no mês" = exame com data de refazer no mês (em qualquer versão gravada,
porque depois de feito o SOC já mostra a próxima data); "realizado" = o funcionário fez o mesmo
exame depois do último pedido, numa ficha ocupacional (TIPOS_OCUPACIONAIS); "vencido" = refazer antes do mês e não feito.
A tela de Convocação (e o que leva a ela: card e alerta do Início) considera só o exame clínico;
o banco continua com todos os exames exigidos.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta

from django.db.models import Q

from .adocao import CODIGO_FUNCIONARIOS, hoje
from .convocacao import CODIGO_EXAME_CLINICO, ajustes_validos, realizado_em, somar_meses
from .models import ConvocacaoExame, Documento, Empresa, ExameDaFicha, Ficha, Foto, ParecerFicha, Unidade

# Situação de cada atendimento (ficha) na tela de Exames
PARECERES_LANCADOS = ("Apto", "Apto com restrições", "Inapto")
SEM_PARECER = ("Pendente", "Exame não realizado")  # as situações que viram pendência
SITUACOES = PARECERES_LANCADOS + SEM_PARECER
# Atendimento com parecer pendente: o que o SOCGED mostra da ficha (Termo de Aceite não conta)
PENDENCIAS = {
    "aso_anexado": "ASO anexado, parecer não lançado",
    "tipo_errado": "ASO anexado com tipo errado",
    "provavel_tipo_errado": "Provável ASO com tipo errado",
    "sem_aso": "Sem ASO anexado",
}
GED_ASO, GED_TERMO_ACEITE = "8", "25"
TIPOS_FICHA = {"1": "Admissional", "2": "Periódico", "3": "Retorno ao trabalho", "4": "Mudança de função", "5": "Demissional", "6": "Monitoração pontual"}
# Só os tipos ocupacionais podem ter ASO (resposta do suporte do SOC), então só eles geram pendência e só eles contam
# como exame feito na convocação. A Monitoração pontual (6) fica de fora dos dois (decisões da equipe em 10/12 e
# 11/12/2026: não é tratada como exame ocupacional), mas continua em Atendimentos e nos exames da tela de Exames.
# Lista separada de TIPOS_FICHA de propósito: dar nome a outro código não pode fazer ele passar a gerar pendência.
TIPOS_OCUPACIONAIS = {"1", "2", "3", "4", "5"}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def mes_curto(dia):
    return f"{MESES[dia.month - 1]}/{str(dia.year)[2:]}"


def fim_do_mes(dia):
    return somar_meses(dia.replace(day=1), 1) - timedelta(days=1)


def _feitos(empresa, funcionarios=None):
    """
    {(funcionário, exame): [datas]}; com `funcionarios`, só deles (mais rápido para os alertas).
    Só fichas ocupacionais contam como exame feito na convocação: Monitoração pontual, consultas e os demais
    tipos não (decisão da equipe em 11/12/2026).
    """
    fichas = Ficha.objects.filter(empresa_codigo=empresa, tipo_ficha__in=TIPOS_OCUPACIONAIS, removido_no_soc__isnull=True)
    if funcionarios is not None:
        fichas = fichas.filter(funcionario_codigo__in=list(funcionarios))
    funcionario_da_ficha = dict(fichas.values_list("sequencia_ficha", "funcionario_codigo"))
    feitos = defaultdict(list)
    exames = ExameDaFicha.objects.filter(empresa_codigo=empresa, removido_no_soc__isnull=True,
                                         sequencia_ficha__in=list(funcionario_da_ficha))
    # Data da ficha (= data do pedido no SOC), não a do exame: comparar com o "último pedido" da convocação
    for ficha, codigo, data in exames.values_list("sequencia_ficha", "codigo_exame", "data_ficha"):
        if data:
            feitos[(funcionario_da_ficha[ficha], codigo)].append(data)
    return feitos


def _filtrar_unidades(qs, unidades):
    return qs if unidades is None else qs.filter(unidade_codigo__in=list(unidades))


def _ajuste(a):
    if not a:
        return None
    usuario = a.criado_por.get_full_name() or a.criado_por.username if a.criado_por else ""
    return {"id": a.id, "data_soc": a.data_soc, "nova_data": a.nova_data, "motivo": a.get_motivo_display(),
            "observacao": a.observacao, "por": usuario, "em": a.criado_em.date()}


def _linha(c, situacao, realizado=None, ajuste=None):
    return {
        "empresa_codigo": c.empresa_codigo, "funcionario_codigo": c.funcionario_codigo, "funcionario": c.nome_funcionario, "cargo": c.cargo, "setor": c.setor,
        "unidade": c.unidade_nome, "unidade_codigo": c.unidade_codigo, "cnpj_unidade": c.cnpj_unidade,
        "admissao": c.data_admissao, "exame": c.nome_exame, "codigo_exame": c.codigo_exame,
        "ultimo_pedido": c.ultimo_pedido, "data_resultado": c.data_resultado, "periodicidade": c.periodicidade,
        "refazer": c.refazer, "refazer_calculado": c.refazer_calculado, "nunca_realizado": c.ultimo_pedido is None,
        "origem": c.origem, "situacao": situacao, "realizado_em": realizado, "ajuste": _ajuste(ajuste),
    }


def situacao_da_convocacao(c, realizado, inicio, dia, fim=None):
    """Situação no período [inicio, fim] (sem `fim`: o mês de `inicio`). "NO MES" = vence dentro do período."""
    fim = fim or fim_do_mes(inicio)
    if realizado:
        return "REALIZADO"
    if c.refazer is None:
        return "SEM DATA"
    if c.refazer < inicio:
        return "VENCIDO"
    if c.refazer <= fim:
        return "VENCIDO" if c.refazer < dia else "NO MES"
    return "A VENCER"


def ate_o_fim(linhas, fim):
    """
    Só o que vence até o fim do período escolhido, como o período da Convocação do SOC. O SOC lista sempre, de qualquer
    mês, quem está sem data; aqui isso inclui a data que o sistema calculou (refazer_calculado = o SOC não informou).
    """
    return [l for l in linhas if not l["refazer"] or l["refazer_calculado"] or l["refazer"] <= fim]


def _previstos_entre(todas, inicio, fim, feitos):
    """Exames com "refazer em" entre as datas (qualquer versão) e quantos foram feitos, em exames e em funcionários."""
    previstos = {}
    for c in todas.filter(refazer__gte=inicio, refazer__lte=fim).order_by("visto_desde"):
        previstos.setdefault((c.funcionario_codigo, c.codigo_exame), c)
    feitos_no_periodo = {chave for chave, c in previstos.items() if realizado_em(c, feitos)}
    # Também por funcionário: realizado = fez todos os exames previstos para ele no período
    funcionarios = {f for f, _ in previstos}
    com_pendencia = {chave[0] for chave in previstos if chave not in feitos_no_periodo}
    return {"previstos": len(previstos), "realizados": len(feitos_no_periodo),
            "previstos_funcionarios": len(funcionarios), "realizados_funcionarios": len(funcionarios - com_pendencia)}


def painel_convocacao(empresa, inicio, unidades=None, so_clinicos=True, corta_no_mes=False, fim=None):
    """
    Tudo da tela de Convocação para uma empresa e um período: de `inicio` a `fim` (sem `fim`, o mês de `inicio`, que
    é como o envio mensal às unidades chama). A tela mostra só o exame clínico; so_clinicos=False traz também os
    complementares (relatório enviado às unidades).
    corta_no_mes=True lista só o que vence até o fim do período (tela e exportação); o calendário e o alerta da semana
    continuam olhando à frente, e o relatório às unidades segue listando pendentes de qualquer mês.
    """
    fim = fim or fim_do_mes(inicio)
    mes = inicio.replace(day=1)
    dia = hoje()
    feitos = _feitos(empresa)
    todas = _filtrar_unidades(ConvocacaoExame.objects.filter(empresa_codigo=empresa), unidades)
    if so_clinicos:
        todas = todas.filter(codigo_exame=CODIGO_EXAME_CLINICO)
    atuais = list(todas.filter(substituido_em__isnull=True))

    # Previstos × realizados nos 6 meses até o mês do fim do período (qualquer versão com refazer no mês)
    serie = []
    ultimo_mes = fim.replace(day=1)
    for k in range(5, -1, -1):
        mes_serie = somar_meses(ultimo_mes, -k)
        serie.append({"mes": mes_serie.strftime("%Y-%m"), "rotulo": mes_curto(mes_serie),
                      **_previstos_entre(todas, mes_serie, fim_do_mes(mes_serie), feitos)})
    do_periodo = _previstos_entre(todas, inicio, fim, feitos)

    # Data ajustada pela equipe (vale no lugar do "refazer em" do SOC enquanto não houver exame novo)
    ajustes = ajustes_validos([empresa])
    linhas = []
    for c in atuais:
        ajuste = ajustes.get((empresa, c.funcionario_codigo, c.codigo_exame))
        if ajuste:
            c.refazer, c.refazer_calculado = ajuste.nova_data, False
        realizado = realizado_em(c, feitos)
        linhas.append(_linha(c, situacao_da_convocacao(c, realizado, inicio, dia, fim), realizado, ajuste))
    # Os previstos do período que já foram feitos (a versão atual já mostra a próxima data) também entram na tabela
    atuais_ids = {(c.funcionario_codigo, c.codigo_exame, c.refazer) for c in atuais}
    feitos_no_mes = todas.filter(refazer__gte=inicio, refazer__lte=fim, substituido_em__isnull=False)
    vistos = set()
    for c in feitos_no_mes.order_by("visto_desde"):
        chave = (c.funcionario_codigo, c.codigo_exame, c.refazer)
        if chave in atuais_ids or chave in vistos:
            continue
        vistos.add(chave)
        realizado = realizado_em(c, feitos)
        if realizado:
            linhas.append(_linha(c, "REALIZADO", realizado))
    linhas.sort(key=lambda l: (l["refazer"] or date.max, l["unidade"], l["funcionario"]))

    do_mes = do_periodo
    vencidas = [l for l in linhas if l["situacao"] == "VENCIDO" and l["refazer"] and l["refazer"] < inicio]
    vencidos = len(vencidas)

    # Calendário: a vencer (não feitos) por unidade nos 6 meses a partir do mês do início
    meses_cal = [somar_meses(mes, k) for k in range(6)]
    calendario = defaultdict(lambda: [0] * 6)
    for l in linhas:
        if l["situacao"] in ("REALIZADO",) or not l["refazer"]:
            continue
        for i, mes_cal in enumerate(meses_cal):
            if mes_cal <= l["refazer"] <= fim_do_mes(mes_cal):
                calendario[l["unidade"] or "Sem unidade"][i] += 1

    alerta = alerta_semana(linhas, dia)
    if corta_no_mes:
        linhas = ate_o_fim(linhas, fim)
    return {
        "mes": mes, "inicio": inicio, "fim": fim, "hoje": dia,
        # Cada indicador em exames e em funcionários (um funcionário pode ter vários exames na convocação)
        "indicadores": {"previstos": do_mes["previstos"], "realizados": do_mes["realizados"],
                        "nao_realizados": do_mes["previstos"] - do_mes["realizados"], "vencidos_anteriores": vencidos,
                        "previstos_funcionarios": do_mes["previstos_funcionarios"],
                        "realizados_funcionarios": do_mes["realizados_funcionarios"],
                        "nao_realizados_funcionarios": do_mes["previstos_funcionarios"] - do_mes["realizados_funcionarios"],
                        "vencidos_anteriores_funcionarios": len({l["funcionario_codigo"] for l in vencidas}),
                        "calculados": sum(1 for l in linhas if l["refazer_calculado"])},
        "serie": serie,
        "calendario": {"meses": [mes_curto(m) for m in meses_cal],
                       "unidades": sorted(({"unidade": u, "valores": v} for u, v in calendario.items()),
                                          key=lambda x: -sum(x["valores"]))},
        "alerta": alerta,
        "linhas": linhas,
    }


def painel_convocacao_todas(empresas, restricoes, inicio, corta_no_mes=False, fim=None):
    """
    Convocação de várias empresas (tela aberta pelo menu, "Todas"): soma indicadores e série, junta as
    linhas (com o nome da empresa) e o calendário passa a ser por empresa. `restricoes` = {empresa: [unidades]}.
    """
    nomes = dict(Empresa.objects.filter(codigo__in=list(empresas) + list(restricoes)).values_list("codigo", "nome"))
    escopo = [(e, None) for e in empresas] + list(restricoes.items())
    com_convocacao = set(ConvocacaoExame.objects.filter(empresa_codigo__in=[e for e, _ in escopo])
                         .values_list("empresa_codigo", flat=True).distinct())
    indicadores, serie, linhas, calendario = Counter(), {}, [], []
    fim = fim or fim_do_mes(inicio)
    mes = inicio.replace(day=1)
    dia, meses_cal = hoje(), None
    for empresa, unidades in escopo:
        if empresa not in com_convocacao:
            continue
        p = painel_convocacao(empresa, inicio, unidades, fim=fim)
        indicadores.update(p["indicadores"])
        for s in p["serie"]:
            somar = ("previstos", "realizados", "previstos_funcionarios", "realizados_funcionarios")
            atual = serie.setdefault(s["mes"], {**s, **{k: 0 for k in somar}})
            for k in somar:
                atual[k] += s[k]
        nome = nomes.get(empresa, empresa)
        for l in p["linhas"]:
            l["empresa"] = nome
        linhas += p["linhas"]
        meses_cal = p["calendario"]["meses"]
        valores = [sum(u["valores"][i] for u in p["calendario"]["unidades"]) for i in range(6)]
        if any(valores):
            calendario.append({"unidade": nome, "valores": valores})
    linhas.sort(key=lambda l: (l["refazer"] or date.max, l["empresa"], l["unidade"], l["funcionario"]))
    alerta = alerta_semana(linhas, dia)
    if corta_no_mes:
        linhas = ate_o_fim(linhas, fim)
        indicadores["calculados"] = sum(1 for l in linhas if l["refazer_calculado"])
    return {
        "mes": mes, "inicio": inicio, "fim": fim, "hoje": dia,
        "indicadores": {k: indicadores[k] for k in ("previstos", "realizados", "nao_realizados", "vencidos_anteriores", "calculados",
                                                    "previstos_funcionarios", "realizados_funcionarios",
                                                    "nao_realizados_funcionarios", "vencidos_anteriores_funcionarios")},
        "serie": [serie[m] for m in sorted(serie)],
        "calendario": {"meses": meses_cal or [mes_curto(somar_meses(mes, k)) for k in range(6)],
                       "unidades": sorted(calendario, key=lambda x: -sum(x["valores"]))},
        "alerta": alerta,
        "linhas": linhas,
    }


def alerta_semana(linhas, dia, limite=5):
    """Exames não feitos que vencem de hoje até 7 dias."""
    proximos = sorted((l for l in linhas if l["situacao"] != "REALIZADO" and l["refazer"]
                       and dia <= l["refazer"] <= dia + timedelta(days=7)),
                      key=lambda l: (l["refazer"], l["funcionario"]))
    return {"total": len(proximos), "ate": dia + timedelta(days=7),
            "itens": [{"funcionario": l["funcionario"], "unidade": l["unidade"], "exame": l["exame"],
                       "refazer": l["refazer"], "dias": (l["refazer"] - dia).days} for l in proximos[:limite]]}


def alerta_geral(empresas, restricoes, limite=5):
    """Alerta da tela inicial, somando as empresas do usuário. `restricoes` = {empresa: [unidades]}."""
    dia = hoje()
    qs = ConvocacaoExame.objects.filter(substituido_em__isnull=True, codigo_exame=CODIGO_EXAME_CLINICO,
                                        refazer__gte=dia, refazer__lte=dia + timedelta(days=7))
    filtro = Q(empresa_codigo__in=list(empresas))
    for empresa, unidades in restricoes.items():
        filtro |= Q(empresa_codigo=empresa, unidade_codigo__in=unidades)
    candidatos = list(qs.filter(filtro))
    por_empresa = defaultdict(list)
    for c in candidatos:
        por_empresa[c.empresa_codigo].append(c)
    itens = []
    for empresa, lista in por_empresa.items():
        feitos = _feitos(empresa, {c.funcionario_codigo for c in lista})
        for c in lista:
            if not realizado_em(c, feitos):
                itens.append({"empresa_codigo": empresa, "funcionario": c.nome_funcionario, "unidade": c.unidade_nome,
                              "exame": c.nome_exame, "refazer": c.refazer, "dias": (c.refazer - dia).days})
    itens.sort(key=lambda i: (i["refazer"], i["funcionario"]))
    return {"total": len(itens), "ate": dia + timedelta(days=7), "itens": itens[:limite]}


# ----------------------------------------------------------------- tela de Exames

def _cadastro_funcionarios(empresas):
    """{(empresa, funcionário): (código da unidade, setor, cargo, nome)} pela foto mais recente."""
    cadastro = {}
    for empresa, dados in (Foto.objects.filter(modulo__codigo=CODIGO_FUNCIONARIOS, empresa_codigo__in=list(empresas))
                           .order_by("visto_desde").values_list("empresa_codigo", "dados")):
        cadastro[(empresa, str(dados.get("CODIGO")))] = (str(dados.get("CODIGOUNIDADE") or ""), dados.get("NOMESETOR") or "",
                                                         dados.get("NOMECARGO") or "", dados.get("NOME") or "")
    return cadastro


def situacao_do_parecer(parecer):
    """Texto do 222203 ("Apto para Função", "Inapto para Função", "Pendente"...) -> situação da tela."""
    parecer = (parecer or "").strip().lower()
    if "inapto" in parecer:
        return "Inapto"
    if "restri" in parecer:
        return "Apto com restrições"
    if parecer.startswith("apto"):
        return "Apto"
    return "Pendente"


def pendencia_pelo_ged(documentos):
    """
    Atendimento com parecer pendente: o que foi anexado na ficha. `documentos` = [(tipo do SOCGED,
    conteúdo pelo nome do arquivo)], já sem o Termo de Aceite. A clínica às vezes anexa o ASO como
    Ficha Clínica ou Pedido de Exame; um arquivo que não é ficha, pedido nem termo provavelmente é o ASO.
    """
    if any(tipo == GED_ASO for tipo, _ in documentos):
        return "aso_anexado"
    if any(conteudo == "ASO" for _, conteudo in documentos):
        return "tipo_errado"
    if any(conteudo == "OUTRO" for _, conteudo in documentos):
        return "provavel_tipo_errado"
    return "sem_aso"


AGRUPAMENTOS = ("empresa", "unidade", "setor")
LIMITE_PENDENCIAS = 200  # por tipo de pendência (um corte geral deixava os últimos tipos sem nenhuma linha na tela)


def _limitar_por_tipo(lista, limite):
    """Mantém a ordem e devolve no máximo `limite` linhas de cada pendência (None = tudo)."""
    if not limite:
        return lista
    vistas, saida = Counter(), []
    for p in lista:
        vistas[p["pendencia"]] += 1
        if vistas[p["pendencia"]] <= limite:
            saida.append(p)
    return saida


def painel_exames(empresas, inicio, fim, restricoes=None, limite_pendencias=LIMITE_PENDENCIAS):
    """
    Atendimentos, exames e pareceres de ASO no período. `empresas` = empresas inteiras;
    `restricoes` = {empresa: [unidades]} para quem só vê algumas unidades (ou para filtrar uma unidade).
    `limite_pendencias`: quantas pendências de CADA tipo devolver na lista (None = todas, usado na exportação).
    O ranking agrupa por empresa, unidade ou setor (unidade/setor atuais do funcionário).

    Cada atendimento (ficha do 201173) tem uma situação: "Exame não realizado" quando nenhum exame
    da ficha tem data de realização; senão o parecer da ficha no 222203 (sem parecer = Pendente).
    Os pendentes são classificados pelo que foi anexado no SOCGED da ficha.
    """
    restricoes = restricoes or {}
    todas = list(empresas) + list(restricoes)
    cadastro = _cadastro_funcionarios(todas)
    nomes_empresa = dict(Empresa.objects.filter(codigo__in=todas).values_list("codigo", "nome"))
    nomes_unidade = {(e, c): n for e, c, n in Unidade.objects.filter(empresa_codigo__in=todas)
                     .values_list("empresa_codigo", "codigo", "nome")}

    def permitido(empresa, funcionario):
        if empresa not in restricoes:
            return True
        return cadastro.get((empresa, funcionario), ("",))[0] in restricoes[empresa]

    def grupos(empresa, funcionario):
        unidade, setor = cadastro.get((empresa, funcionario), ("", ""))[:2]
        return {"empresa": empresa, "unidade": (empresa, unidade), "setor": setor or "Sem setor"}

    fichas = [(e, f, s, d, t) for e, f, s, d, t in
              Ficha.objects.filter(empresa_codigo__in=todas, data_ficha__range=(inicio, fim), removido_no_soc__isnull=True)
              .values_list("empresa_codigo", "funcionario_codigo", "sequencia_ficha", "data_ficha", "tipo_ficha")
              if permitido(e, f)]
    grupos_da_ficha = {(e, s): grupos(e, f) for e, f, s, _, _ in fichas}

    ranking = {a: defaultdict(Counter) for a in AGRUPAMENTOS}
    meses, cursor = [], inicio.replace(day=1)
    while cursor <= fim:
        meses.append(cursor)
        cursor = somar_meses(cursor, 1)

    exames = Counter()
    total_exames = 0
    realizadas = set()  # fichas com pelo menos um exame com data de realização
    for e, s, nome, data_exame in (ExameDaFicha.objects.filter(empresa_codigo__in=todas, data_ficha__range=(inicio, fim),
                                                               removido_no_soc__isnull=True)
                                   .values_list("empresa_codigo", "sequencia_ficha", "nome_exame", "data_exame")):
        if (e, s) in grupos_da_ficha:
            exames[nome] += 1
            total_exames += 1
            if data_exame:
                realizadas.add((e, s))
            for a, chave in grupos_da_ficha[(e, s)].items():
                ranking[a][chave]["exames"] += 1

    parecer_da_ficha = {(e, s): p for e, s, p in ParecerFicha.objects.filter(
        empresa_codigo__in=todas, data_ficha__range=(inicio, fim)).values_list("empresa_codigo", "sequencia_ficha", "parecer")}
    situacao = {}
    for e, _, s, _, _ in fichas:
        situacao[(e, s)] = (situacao_do_parecer(parecer_da_ficha.get((e, s))) if (e, s) in realizadas
                            else "Exame não realizado")

    # SOCGED das fichas pendentes (o documento é enviado depois do atendimento)
    pendentes = {chave for chave, sit in situacao.items() if sit == "Pendente"}
    anexos = defaultdict(list)
    for e, s, tipo, conteudo in (Documento.objects.filter(empresa_codigo__in=todas, data_upload__gte=inicio,
                                                          removido_no_soc__isnull=True)
                                 .exclude(sequencia_ficha="").exclude(tipo_ged=GED_TERMO_ACEITE)
                                 .values_list("empresa_codigo", "sequencia_ficha", "tipo_ged", "conteudo_arquivo")):
        if (e, s) in pendentes and conteudo != "TERMO":
            anexos[(e, s)].append((tipo, conteudo))
    pendencia = {chave: pendencia_pelo_ged(anexos[chave]) for chave in pendentes}

    por_mes = defaultdict(Counter)
    por_tipo = Counter()
    pareceres = Counter()
    resumo_pendencias = Counter()
    lista_pendencias = []
    for e, f, s, data, tipo in fichas:
        grupo = {"2": "Periódico", "1": "Admissional", "5": "Demissional"}.get(tipo, "Outros")
        por_mes[data.strftime("%Y-%m")][grupo] += 1
        por_tipo[TIPOS_FICHA.get(tipo, "Outros")] += 1
        sit = situacao[(e, s)]
        # Ficha não ocupacional sem parecer: continua em atendimentos e exames, mas não é pendência em lugar nenhum
        if sit in SEM_PARECER and tipo not in TIPOS_OCUPACIONAIS:
            sit = None
        if sit:
            pareceres[sit] += 1
        tipo_errado = sit == "Pendente" and pendencia.get((e, s)) in ("tipo_errado", "provavel_tipo_errado")
        for a, chave in grupos_da_ficha[(e, s)].items():
            ranking[a][chave]["atendimentos"] += 1
            if sit:
                ranking[a][chave][sit] += 1
            ranking[a][chave]["tipo_errado"] += tipo_errado
        if sit in SEM_PARECER:
            resumo_pendencias[pendencia.get((e, s), "nao_realizado")] += 1
            unidade, setor, _, nome = cadastro.get((e, f), ("", "", "", ""))
            lista_pendencias.append({
                "funcionario": nome or f"Funcionário {f}", "codigo": f, "empresa": nomes_empresa.get(e, e), "empresa_codigo": e,
                "unidade": nomes_unidade.get((e, unidade), ""), "setor": setor, "data_ficha": data,
                "tipo": TIPOS_FICHA.get(tipo, "Outros"), "ficha": s, "situacao": sit,
                "pendencia": PENDENCIAS.get(pendencia.get((e, s)), "Ficha aberta sem exame realizado"),
            })
    # Primeiro o que dá para resolver no SOC (ASO anexado), depois os mais antigos
    ordem = {rotulo: i for i, rotulo in enumerate(list(PENDENCIAS.values()) + ["Ficha aberta sem exame realizado"])}
    lista_pendencias.sort(key=lambda p: (ordem[p["pendencia"]], p["data_ficha"], p["funcionario"]))

    def nome_do_grupo(agrupamento, chave):
        if agrupamento == "empresa":
            return nomes_empresa.get(chave, chave), ""
        if agrupamento == "unidade":
            empresa, unidade = chave
            return nomes_unidade.get(chave, "Sem unidade" if not unidade else f"Unidade {unidade}"), nomes_empresa.get(empresa, empresa)
        return chave, ""

    def linhas(agrupamento):
        saida = []
        for chave, c in ranking[agrupamento].items():
            nome, detalhe = nome_do_grupo(agrupamento, chave)
            saida.append({"nome": nome, "detalhe": detalhe, "atendimentos": c["atendimentos"], "exames": c["exames"],
                          "lancados": sum(c[p] for p in PARECERES_LANCADOS), "tipo_errado": c["tipo_errado"],
                          **{p: c[p] for p in SITUACOES}})
        ordenada = sorted(saida, key=lambda x: (-x["exames"], -x["atendimentos"], x["nome"]))
        # Uma empresa só: todas as unidades/setores (a tela agrupa por unidade); várias empresas: as 20 maiores
        return ordenada if len(todas) == 1 else ordenada[:20]

    # Exames em dia: exames exigidos hoje (versão atual da convocação) que não estão vencidos
    dia = hoje()
    conv = ConvocacaoExame.objects.filter(substituido_em__isnull=True)
    filtro = Q(empresa_codigo__in=list(empresas))
    for empresa, unidades in restricoes.items():
        filtro |= Q(empresa_codigo=empresa, unidade_codigo__in=unidades)
    conv = conv.filter(filtro)
    exigidos = conv.count()
    vencidos = conv.filter(Q(refazer__lt=dia) | Q(refazer__isnull=True)).count()

    lancados = sum(pareceres[p] for p in PARECERES_LANCADOS)
    ordem_tipos = list(TIPOS_FICHA.values()) + ["Outros"]
    return {
        "inicio": inicio, "fim": fim,
        "indicadores": {
            "atendimentos": len(fichas), "exames": total_exames, "lancados": lancados,
            "pendentes": pareceres["Pendente"], "nao_realizados": pareceres["Exame não realizado"],
            "aptos_pct": (pareceres["Apto"] / lancados * 100) if lancados else None,
            "em_dia_pct": ((exigidos - vencidos) / exigidos * 100) if exigidos else None,
            "exigidos": exigidos, "vencidos": vencidos,
        },
        "por_mes": [{"mes": m.strftime("%Y-%m"), "rotulo": mes_curto(m), **{g: por_mes[m.strftime("%Y-%m")][g]
                     for g in ("Periódico", "Admissional", "Demissional", "Outros")}} for m in meses],
        "por_tipo": sorted(({"tipo": t, "qtd": por_tipo[t]} for t in ordem_tipos if por_tipo[t]), key=lambda x: -x["qtd"]),
        "top_exames": [{"exame": n, "qtd": q} for n, q in exames.most_common(8)],
        "pareceres": [{"parecer": p, "qtd": pareceres[p]} for p in SITUACOES],
        "ranking": {a: linhas(a) for a in AGRUPAMENTOS},
        "pendencias": {
            "resumo": [{"pendencia": rotulo, "qtd": resumo_pendencias[chave]}
                       for chave, rotulo in list(PENDENCIAS.items()) + [("nao_realizado", "Ficha aberta sem exame realizado")]
                       if resumo_pendencias[chave]],
            "total": len(lista_pendencias),
            "linhas": _limitar_por_tipo(lista_pendencias, limite_pendencias),
        },
    }
