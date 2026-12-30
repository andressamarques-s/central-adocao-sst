"""
Números do relatório de adoção além da situação dos módulos (seções do ID-SST 027 antigo):

- Vidas: funcionários ativos/afastados hoje e admitidos/inativados no período, por unidade.
- Detalhamento por módulo: resumo da empresa e números de cada unidade no período.
- Documentação entregue: PGR/PCMSO vigentes ou em atualização, LTCAT e laudos disponíveis ou não.

Mesma ligação evento -> unidade da régua de adoção (adocao._eventos_por_unidade), para os números
por unidade baterem com a situação. Nada de nome, CPF ou resultado de exame sai daqui.
"""
from collections import Counter, defaultdict

from .adocao import (CODIGO_FUNCIONARIOS, CODIGO_PLANO_ACAO, _eventos_plano_acao, _para_data, _unidade_dos_funcionarios,
                     classificar)
from .models import (AtestadoRecebido, Compromisso, Documento, DoseVacina, EntregaEpi, ExameDaFicha, Ficha, Foto,
                     LancamentoEstoque, Ocorrencia, PresencaTreinamento, Questionario, Unidade)
from .unidades import nome_busca

SEM_UNIDADE = ""


def numero(valor):
    return f"{valor:,}".replace(",", ".") if valor is not None else "—"


def percentual(parte, total):
    return f"{round(parte / total * 100)}%" if total else "—"


# ----------------------------------------------------------------- vidas

def contar_vidas(empresa, inicio, fim):
    """
    {"total": Counter, "por_unidade": {código: Counter}} com ativos, afastados, vidas (ativos + afastados),
    admitidos e inativados no período. Inativação = data de demissão; sem ela (a maioria dos inativos no SOC),
    a data da última alteração do cadastro, que é quando o funcionário foi inativado.
    """
    total, por_unidade = Counter(), defaultdict(Counter)
    for dados in (Foto.objects.filter(modulo__codigo=CODIGO_FUNCIONARIOS, empresa_codigo=empresa, substituido_em__isnull=True)
                  .values_list("dados", flat=True)):
        c = Counter()
        situacao = dados.get("SITUACAO")
        if situacao == "Ativo":
            c["ativos"] += 1
        elif situacao == "Afastado":
            c["afastados"] += 1
        admissao = _para_data(dados.get("DATA_ADMISSAO"))
        if admissao and inicio <= admissao <= fim:
            c["admitidos"] += 1
        if situacao == "Inativo":
            inativacao = _para_data(dados.get("DATA_DEMISSAO")) or _para_data(dados.get("DATAULTALTERACAO"))
            if inativacao and inicio <= inativacao <= fim:
                c["inativados"] += 1
        c["vidas"] = c["ativos"] + c["afastados"]
        total.update(c)
        por_unidade[str(dados.get("CODIGOUNIDADE") or "")].update(c)
    return {"total": total, "por_unidade": por_unidade}


# ----------------------------------------------------------------- detalhamento por módulo

GRUPO_EXAME = {"2": "periódicos", "1": "admissionais", "5": "demissionais", "3": "retorno ao trabalho", "4": "mudança de função"}
ORDEM_EXAME = ["periódicos", "admissionais", "demissionais", "retorno ao trabalho", "mudança de função", "outros"]


def texto_contagem(contagem, ordem):
    return " · ".join(f"{numero(contagem[k])} {k}" for k in ordem if contagem.get(k))


def _no_periodo(data, inicio, fim):
    return data is not None and inicio <= data <= fim


def _exames(empresa, inicio, fim, ctx):
    funcionarios = _unidade_dos_funcionarios(empresa)
    fichas = list(Ficha.objects.filter(empresa_codigo=empresa, data_ficha__range=(inicio, fim), removido_no_soc__isnull=True)
                  .values_list("sequencia_ficha", "funcionario_codigo", "tipo_ficha"))
    unidade_da_ficha = {s: funcionarios.get(f, SEM_UNIDADE) for s, f, _ in fichas}
    atendimentos, tipos = Counter(), defaultdict(Counter)
    for s, _, tipo in fichas:
        unidade = unidade_da_ficha[s]
        atendimentos[unidade] += 1
        tipos[unidade][GRUPO_EXAME.get(tipo, "outros")] += 1
    exames = Counter()
    for s in (ExameDaFicha.objects.filter(empresa_codigo=empresa, data_ficha__range=(inicio, fim), removido_no_soc__isnull=True)
              .values_list("sequencia_ficha", flat=True)):
        if s in unidade_da_ficha:
            exames[unidade_da_ficha[s]] += 1
    por_tipo = sum(tipos.values(), Counter())
    vidas = ctx["vidas"]["por_unidade"]
    return {
        "resumo": [("Atendimentos", numero(len(fichas))), ("Exames realizados", numero(sum(exames.values())))]
                  + [(k.capitalize(), numero(por_tipo[k])) for k in ORDEM_EXAME if por_tipo[k]],
        "colunas": ["Admitidos", "Atendimentos", "Exames", "~Por tipo"],
        "linhas": {u: [numero(vidas.get(u, Counter())["admitidos"]), numero(atendimentos[u]), numero(exames[u]),
                       texto_contagem(tipos[u], ORDEM_EXAME)] for u in atendimentos},
        "total": [numero(sum(vidas.get(u, Counter())["admitidos"] for u in atendimentos)), numero(len(fichas)),
                  numero(sum(exames.values())), ""],
        "tipos_por_unidade": {u: texto_contagem(tipos[u], ORDEM_EXAME) for u in tipos},
    }


def _epi(empresa, inicio, fim, ctx):
    entregas, epis, assinadas = Counter(), Counter(), Counter()
    for unidade, qtd, assinatura in (EntregaEpi.objects.filter(empresa_codigo=empresa, data_entrega__range=(inicio, fim),
                                                               removido_no_soc__isnull=True)
                                     .values_list("unidade_codigo", "quantidade", "assinatura_biometrica")):
        entregas[unidade] += 1
        epis[unidade] += qtd or 0
        assinadas[unidade] += assinatura is not None
    t_ent, t_epi, t_ass = sum(entregas.values()), sum(epis.values()), sum(assinadas.values())
    return {
        "resumo": [("Entregas", numero(t_ent)), ("EPIs entregues", numero(t_epi)), ("Assinadas na biometria", numero(t_ass)),
                   ("Assinadas", percentual(t_ass, t_ent))],
        "colunas": ["Entregas", "EPIs", "Assinadas", "%"],
        "linhas": {u: [numero(entregas[u]), numero(epis[u]), numero(assinadas[u]), percentual(assinadas[u], entregas[u])]
                   for u in entregas},
        "total": [numero(t_ent), numero(t_epi), numero(t_ass), percentual(t_ass, t_ent)],
    }


def _contagem_simples(rotulo):
    """Módulos medidos só pela quantidade de eventos por unidade (GED, agenda, vacinação...)."""
    def calcular(empresa, inicio, fim, ctx, chave):
        contagem = Counter(u for u, d, _ in ctx["eventos"](chave) if _no_periodo(d, inicio, fim))
        return {"resumo": [], "colunas": [rotulo],
                "linhas": {u: [numero(q)] for u, q in contagem.items()},
                "total": [numero(sum(contagem.values()))]}
    return calcular


def _treinamentos(empresa, inicio, fim, ctx):
    from .treinamentos import _cursos_por_turma
    cursos_da_turma = _cursos_por_turma([empresa])
    turmas, cursos, participantes, presentes = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(set)
    for unidade_nome, turma, funcionario, presencas in (
            PresencaTreinamento.objects.filter(empresa_codigo=empresa, data_lista__range=(inicio, fim))
            .values_list("unidade_nome", "nome_turma", "funcionario_codigo", "presencas")):
        u = ctx["por_nome"].get(nome_busca(unidade_nome), SEM_UNIDADE)
        turmas[u].add(turma)
        cursos[u].add(cursos_da_turma.get((empresa, nome_busca(turma)), {}).get("curso") or turma)
        participantes[u].add(funcionario)
        if presencas:
            presentes[u].add(funcionario)
    t_cursos = set().union(*cursos.values()) if cursos else set()
    t_turmas = sum(len(v) for v in turmas.values())
    t_part = sum(len(v) for v in participantes.values())
    t_pres = sum(len(v) for v in presentes.values())
    return {
        "resumo": [("Cursos", numero(len(t_cursos))), ("Turmas", numero(t_turmas)), ("Participantes", numero(t_part)),
                   ("Presentes", numero(t_pres)), ("Presença", percentual(t_pres, t_part))],
        "colunas": ["#Cursos", "Turmas", "Participantes", "Presentes"],
        "linhas": {u: [sorted(cursos[u]), numero(len(turmas[u])), numero(len(participantes[u])),
                       numero(len(presentes[u]))] for u in turmas},
        "total": ["", numero(t_turmas), numero(t_part), numero(t_pres)],
    }


def _vacinacao(empresa, inicio, fim, ctx):
    doses, pessoas = Counter(), defaultdict(set)
    for unidade_nome, pessoa in (DoseVacina.objects.filter(empresa_codigo=empresa, data_aplicacao__range=(inicio, fim))
                                 .values_list("unidade_nome", "funcionario_hash")):
        u = ctx["por_nome"].get(nome_busca(unidade_nome), SEM_UNIDADE)
        doses[u] += 1
        pessoas[u].add(pessoa)
    t_doses, t_pessoas = sum(doses.values()), sum(len(v) for v in pessoas.values())
    return {"resumo": [("Doses aplicadas", numero(t_doses)), ("Funcionários vacinados", numero(t_pessoas))],
            "colunas": ["Doses", "Funcionários"],
            "linhas": {u: [numero(doses[u]), numero(len(pessoas[u]))] for u in doses},
            "total": [numero(t_doses), numero(t_pessoas)]}


def _ocorrencias(empresa, inicio, fim, ctx):
    acidentes, outras = Counter(), Counter()
    for unidade, acidente in (Ocorrencia.objects.filter(empresa_codigo=empresa, data_ocorrencia__range=(inicio, fim))
                              .values_list("unidade_codigo", "eh_acidente")):
        (acidentes if acidente else outras)[unidade] += 1
    unidades = set(acidentes) | set(outras)
    t_a, t_o = sum(acidentes.values()), sum(outras.values())
    return {"resumo": [("Registros", numero(t_a + t_o)), ("Acidentes", numero(t_a)), ("Outras ocorrências", numero(t_o))],
            "colunas": ["Acidentes", "Outras ocorrências", "Total"],
            "linhas": {u: [numero(acidentes[u]), numero(outras[u]), numero(acidentes[u] + outras[u])] for u in unidades},
            "total": [numero(t_a), numero(t_o), numero(t_a + t_o)]}


def _estoque(tipo):
    def calcular(empresa, inicio, fim, ctx):
        entradas, saidas = Counter(), Counter()
        for unidade, movimento in (LancamentoEstoque.objects.filter(empresa_codigo=empresa, tipo_item=tipo, data__range=(inicio, fim))
                                   .values_list("unidade_codigo", "movimento")):
            (entradas if movimento == "ENTRADA" else saidas)[unidade] += 1
        unidades = set(entradas) | set(saidas)
        t_e, t_s = sum(entradas.values()), sum(saidas.values())
        return {"resumo": [("Lançamentos", numero(t_e + t_s)), ("Entradas", numero(t_e)), ("Saídas", numero(t_s))],
                "colunas": ["Entradas", "Saídas", "Total"],
                "linhas": {u: [numero(entradas[u]), numero(saidas[u]), numero(entradas[u] + saidas[u])] for u in unidades},
                "total": [numero(t_e), numero(t_s), numero(t_e + t_s)]}
    return calcular


def _questionarios(empresa, inicio, fim, ctx):
    """Uma linha por questionário (o público pode ser várias unidades)."""
    from .questionarios import unidades_do_questionario
    ativas = list(Unidade.objects.filter(empresa_codigo=empresa, ativa=True).values_list("codigo", flat=True))
    linhas, alcancadas = [], set()
    t_env = t_resp = 0
    for q in Questionario.objects.filter(empresa_codigo=empresa, previsto=False, data_inicio__range=(inicio, fim)).order_by("data_inicio"):
        unidades = unidades_do_questionario(q, ctx["por_nome"], ativas) or set()
        alcancadas |= unidades
        enviados, respondidos = q.links_gerados or 0, q.links_respondidos or 0
        t_env += enviados
        t_resp += respondidos
        linhas.append({"nome": q.nome or f"Questionário {q.codigo}",
                       "valores": [numero(len(unidades)), numero(enviados), numero(respondidos), percentual(respondidos, enviados)],
                       "situacao": classificar((fim - q.data_inicio).days), "unidades" : unidades})
    return {"resumo": [("Aplicados", numero(len(linhas))), ("Enviados", numero(t_env)), ("Respondidos", numero(t_resp)),
                       ("Respostas", percentual(t_resp, t_env)), ("Unidades alcançadas", numero(len(alcancadas)))],
            "primeira_coluna": "Questionário",
            "colunas": ["Unidades", "Enviados", "Respondidos", "%"],
            "linhas_prontas": linhas,
            "total": [numero(len(alcancadas)), numero(t_env), numero(t_resp), percentual(t_resp, t_env)]}


def _atestados(empresa, inicio, fim, ctx):
    recebidos, analisados = Counter(), Counter()
    for unidade_nome, analisado in (AtestadoRecebido.objects.filter(empresa_codigo=empresa, data_envio__range=(inicio, fim))
                                    .values_list("unidade_nome", "analisado")):
        u = ctx["por_nome"].get(nome_busca(unidade_nome), SEM_UNIDADE)
        recebidos[u] += 1
        analisados[u] += analisado
    t_r, t_a = sum(recebidos.values()), sum(analisados.values())
    return {"resumo": [("Recebidos", numero(t_r)), ("Analisados", numero(t_a)), ("Taxa de análise", percentual(t_a, t_r)),
                       ("Unidades com atestado", numero(len([u for u in recebidos if u])))],
            "colunas": ["Recebidos", "Analisados", "Taxa"],
            "linhas": {u: [numero(recebidos[u]), numero(analisados[u]), percentual(analisados[u], recebidos[u])] for u in recebidos},
            "total": [numero(t_r), numero(t_a), percentual(t_a, t_r)]}


SITUACOES_PLANO = [("CONCLUIDA", "Concluídas", "ativo"), ("EM_ANDAMENTO", "Em andamento", "atencao"), ("PENDENTE", "Não iniciadas", "sem")]


def _plano_acao(empresa, inicio, fim, ctx):
    atuais = list(Foto.objects.filter(modulo__codigo=CODIGO_PLANO_ACAO, empresa_codigo=empresa, substituido_em__isnull=True)
                  .values_list("dados", flat=True))
    por_situacao = Counter(d.get("SITUACAO") for d in atuais)
    acoes = Counter(ctx["por_nome"].get(nome_busca(d.get("UNIDADE") or ""), SEM_UNIDADE) for d in atuais)
    alteradas = Counter(ctx["por_nome"].get(nome_busca(u), SEM_UNIDADE)
                        for _, u, d in _eventos_plano_acao([empresa]) if _no_periodo(d, inicio, fim))
    return {"resumo": [("Ações no plano", numero(len(atuais))), ("Alteradas no período", numero(sum(alteradas.values())))],
            "distribuicao": [{"rotulo": r, "qtd": numero(por_situacao[s]), "classe": c} for s, r, c in SITUACOES_PLANO if por_situacao[s]],
            "colunas": ["Ações", "Alteradas no período"],
            "linhas": {u: [numero(acoes[u]), numero(alteradas[u])] for u in alteradas},
            "total": [numero(sum(acoes[u] for u in alteradas)), numero(sum(alteradas.values()))]}


# chave -> (cálculo, indicador, frase quando não há registro), na linha das seções 6.x do relatório antigo
DETALHES = {
    "exames": (_exames, "Atendimentos e exames realizados no período, por tipo, comparados com as admissões da unidade.",
               "Não houve registros de exames no período."),
    "epi": (_epi, "Entregas realizadas no período e quantas foram assinadas na biometria.", "Não houve entregas no período."),
    "ordem_servico": (_contagem_simples("Emitidas"), "Ordens de serviço emitidas no período.", "Não houve emissões no período."),
    "treinamentos": (_treinamentos, "Cursos, turmas e participantes no período.", "Não houve treinamentos no período."),
    "vacinacao": (_vacinacao, "Doses de vacina aplicadas no período.", "Não houve registros de vacinação no período."),
    "agenda": (_contagem_simples("Agendamentos"), "Agendamentos da agenda médica e multiprofissional no período.",
               "Não houve registros de movimentações no período."),
    "ambulatorio": (_contagem_simples("Atendimentos"), "Atendimentos ambulatoriais com chegada registrada no período.",
                    "Não houve registros de movimentações no período."),
    "evidencias": (_contagem_simples("Registradas"), "Evidências registradas no período.",
                   "Não houve registros de documentos armazenados no período."),
    "ocorrencias": (_ocorrencias, "Acidentes, ocorrências e incidentes registrados no período.",
                    "Não houve registros de acidentes, ocorrências ou incidentes no período."),
    "estoque_epi": (_estoque("EPI"), "Entradas e saídas lançadas no estoque de EPI no período.",
                    "Não houve movimentações de estoque no período."),
    "estoque_medicamentos": (_estoque("MEDICAMENTO"), "Entradas e saídas lançadas no estoque de medicamentos no período.",
                             "Não houve movimentações de estoque no período."),
    "questionarios": (_questionarios, "Questionários digitais aplicados e percentual de respostas.",
                      "Não houve questionários aplicados no período."),
    "atestados": (_atestados, "Atestados recebidos pelo aplicativo e analisados pela equipe.",
                  "Não houve atestados recebidos no período."),
    "plano_acao": (_plano_acao, "Ações registradas no plano e distribuição por situação.", "Não houve registros no período."),
}
SUBTITULOS = {"questionarios": "Risco psicossocial", "atestados": "Documentos recebidos"}
SIMPLES = {"ordem_servico", "agenda", "ambulatorio", "evidencias"}


def detalhar_modulo(chave, empresa, inicio, fim, ctx):
    calculo = DETALHES[chave][0]
    return calculo(empresa, inicio, fim, ctx, chave) if chave in SIMPLES else calculo(empresa, inicio, fim, ctx)


# ----------------------------------------------------------------- documentação entregue

TOLERANCIA_DOCUMENTO = 395  # dias desde o último envio (PGR/PCMSO)
DOCUMENTOS = [
    ("14", "PGR – Programa de Gerenciamento de Riscos", True),
    ("4", "PCMSO – Programa de Controle Médico de Saúde Ocupacional", True),
    ("5", "LTCAT – Laudo Técnico das Condições Ambientais do Trabalho", False),
    ("6", "Laudo de Insalubridade", False),
    ("7", "Laudo de Periculosidade", False),
]


def documentacao(empresa, fim, unidades_ativas, nomes=None, escolhidas=None):
    """
    `nomes` = {código da unidade: nome}: com ele a linha traz os nomes das unidades com e sem o documento.
    PGR e PCMSO são renovados: "vigente" se o último envio ao SOCGED foi há até 395 dias, senão
    "em atualização". LTCAT e laudos não têm renovação: "disponível" ou "não disponível".
    """
    linhas = []
    ativas = set(unidades_ativas)
    for tipo, nome, periodico in DOCUMENTOS:
        docs = list(Documento.objects.filter(empresa_codigo=empresa, tipo_ged=tipo, data_upload__lte=fim, removido_no_soc__isnull=True)
                    .values_list("unidade_codigo", "data_upload"))
        if escolhidas is not None:
            docs = [(u, d) for u, d in docs if not u or u in escolhidas]
        ultimo = max((d for _, d in docs if d), default=None)
        if periodico:
            vigente = ultimo is not None and (fim - ultimo).days <= TOLERANCIA_DOCUMENTO
            situacao, classe = ("Documentação vigente", "ativo") if vigente else ("Documentação em atualização", "atencao")
        else:
            situacao, classe = ("Disponível", "ativo") if docs else ("Não disponível", "sem")
        com_documento = {u for u, _ in docs if u in ativas}
        if com_documento:
            alcance = f"{len(com_documento)} de {len(ativas)}"
        else:
            alcance = "Empresa toda" if docs else "—"
        nomes = nomes or {}
        linhas.append({"nome": nome, "unidades": alcance, "ultimo": ultimo, "situacao": situacao, "classe": classe,
                       "com_documento": sorted(nomes.get(u, u) for u in com_documento),
                       "sem_documento": sorted(nomes.get(u, u) for u in ativas - com_documento) if com_documento else []})
    return linhas
