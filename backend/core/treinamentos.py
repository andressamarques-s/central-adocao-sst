"""
Números da tela de Treinamentos.

- Presença: Lista de Presença 215300 (PresencaTreinamento: funcionário + turma + dia, chamadas e presenças).
- Curso: Cadastro de Turmas 219639 (fotos), ligado pelo nome da turma; traz periodicidade (meses) e se é admissional.
"""
from collections import defaultdict

from .convocacao import somar_meses
from .exames import mes_curto
from .models import Empresa, Foto, PresencaTreinamento, Unidade
from .registros import para_inteiro
from .unidades import nome_busca


def _cursos_por_turma(empresas):
    """{(empresa, nome da turma normalizado): {curso, periodicidade, admissional, tipo}}."""
    cursos, grafia = {}, {}
    for empresa, dados in (Foto.objects.filter(modulo__codigo="219639", empresa_codigo__in=list(empresas), substituido_em__isnull=True)
                           .values_list("empresa_codigo", "dados")):
        nome = (dados.get("NOMECURSO") or "").strip() or "Curso não identificado"
        # Mesmo curso com grafias diferentes (maiúsculas, acentos) vira um só, com a primeira grafia vista
        nome = grafia.setdefault(nome_busca(nome), nome)
        cursos[(empresa, nome_busca(dados.get("NOMETURMA")))] = {
            "curso": nome,
            "periodicidade": para_inteiro(dados.get("PERIODICIDADECURSO")) or 0,
            "admissional": str(dados.get("ADMISSIONAL") or "").lower().startswith("s"),
            "tipo": (dados.get("DESCRICAOTIPOCURSO") or "").strip(),
        }
    return cursos


def painel_treinamentos(empresas, inicio, fim, restricoes=None):
    """`empresas` = empresas inteiras; `restricoes` = {empresa: [códigos de unidade]} (filtro ou acesso de diretor)."""
    restricoes = restricoes or {}
    todas = list(empresas) + list(restricoes)
    cursos = _cursos_por_turma(todas)
    codigo_unidade = {(e, nome_busca(n)): c for e, c, n in Unidade.objects.filter(empresa_codigo__in=todas)
                      .values_list("empresa_codigo", "codigo", "nome")}
    nomes_empresa = dict(Empresa.objects.filter(codigo__in=todas).values_list("codigo", "nome"))

    no_periodo = []
    for p in PresencaTreinamento.objects.filter(empresa_codigo__in=todas, removido_no_soc__isnull=True,
                                                data_lista__gte=inicio, data_lista__lte=fim).values(
            "empresa_codigo", "funcionario_codigo", "nome_turma", "data_lista", "unidade_nome", "chamadas", "presencas"):
        unidade = codigo_unidade.get((p["empresa_codigo"], nome_busca(p["unidade_nome"])), "")
        if p["empresa_codigo"] in restricoes and unidade not in restricoes[p["empresa_codigo"]]:
            continue
        curso = cursos.get((p["empresa_codigo"], nome_busca(p["nome_turma"])),
                           {"curso": "Curso não identificado", "periodicidade": 0, "admissional": False, "tipo": ""})
        no_periodo.append({**p, **curso, "unidade_codigo": unidade})

    # Por mês: turmas e participantes (funcionário em turma) distintos
    turmas_mes, participantes_mes = defaultdict(set), defaultdict(set)
    for l in no_periodo:
        mes = l["data_lista"].strftime("%Y-%m")
        turmas_mes[mes].add((l["empresa_codigo"], l["nome_turma"]))
        participantes_mes[mes].add((l["empresa_codigo"], l["nome_turma"], l["funcionario_codigo"]))
    meses, cursor = [], inicio.replace(day=1)
    while cursor <= fim:
        meses.append(cursor)
        cursor = somar_meses(cursor, 1)

    # Cursos mais aplicados (participantes) e presença por unidade
    por_curso = defaultdict(set)
    por_unidade = defaultdict(lambda: {"turmas": set(), "participantes": set(), "chamadas": 0, "presencas": 0})
    for l in no_periodo:
        por_curso[l["curso"]].add((l["empresa_codigo"], l["nome_turma"], l["funcionario_codigo"]))
        chave = (l["unidade_nome"] or "Unidade não identificada", nomes_empresa.get(l["empresa_codigo"], ""))
        u = por_unidade[chave]
        u["turmas"].add((l["empresa_codigo"], l["nome_turma"]))
        u["participantes"].add((l["empresa_codigo"], l["funcionario_codigo"]))
        u["chamadas"] += l["chamadas"]
        u["presencas"] += l["presencas"]
    chamadas = sum(l["chamadas"] for l in no_periodo)
    presencas = sum(l["presencas"] for l in no_periodo)

    # Faltas: participação na turma sem nenhuma presença
    participacoes = defaultdict(lambda: {"chamadas": 0, "presencas": 0})
    for l in no_periodo:
        chave = (l["empresa_codigo"], l["nome_turma"], l["funcionario_codigo"])
        participacoes[chave]["chamadas"] += l["chamadas"]
        participacoes[chave]["presencas"] += l["presencas"]
    faltosos = sum(1 for v in participacoes.values() if v["presencas"] == 0)

    return {
        "inicio": inicio, "fim": fim,
        "indicadores": {
            "turmas": len({(l["empresa_codigo"], l["nome_turma"]) for l in no_periodo}),
            "participantes": len({(l["empresa_codigo"], l["funcionario_codigo"]) for l in no_periodo}),
            "presenca_pct": (presencas / chamadas * 100) if chamadas else None, "chamadas": chamadas, "presencas": presencas,
            "faltosos": faltosos,
        },
        "por_mes": [{"rotulo": mes_curto(m), "turmas": len(turmas_mes[m.strftime("%Y-%m")]),
                     "participantes": len(participantes_mes[m.strftime("%Y-%m")])} for m in meses],
        "cursos": [{"curso": c, "participantes": len(v)} for c, v in sorted(por_curso.items(), key=lambda x: -len(x[1]))[:10]],
        "por_unidade": sorted(({"unidade": u, "empresa": e, "turmas": len(v["turmas"]), "participantes": len(v["participantes"]),
                                "chamadas": v["chamadas"], "presencas": v["presencas"],
                                "presenca_pct": (v["presencas"] / v["chamadas"] * 100) if v["chamadas"] else None}
                               for (u, e), v in por_unidade.items()), key=lambda x: -x["participantes"])[:30],
    }
