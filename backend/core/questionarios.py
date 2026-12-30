"""
Números da tela de Questionários digitais (robô, tela 1626).

O SOC dá os totais de links (gerados, respondidos, pendentes) de cada questionário. A unidade vem do
"Configurar link" (público do questionário): todos os funcionários da empresa ou uma lista de
unidade/setor/cargo. Os totais são do questionário inteiro: quando ele cobre várias unidades, não dá
para separar as respostas por unidade. Entram os questionários cujo período cruza o período escolhido.
Quem só vê algumas unidades não recebe os totais de um questionário que alcança outras ("Sem dado por
unidade"), nem o nome dessas outras no público (mesma regra do relatório de adoção, D31).
"""
import unicodedata
from collections import Counter, defaultdict

from django.db.models import Q

from .adocao import hoje
from .models import Empresa, Questionario, Unidade
from .unidades import mapa_por_nome, nome_busca


SITUACOES = {"EM ANDAMENTO": "Em andamento", "ENCERRADO": "Encerrado", "PREVISTO": "Previsto"}


def situacao(q, dia):
    if q.previsto or (q.data_inicio and q.data_inicio > dia):
        return "PREVISTO"
    if q.data_fim and q.data_fim < dia:
        return "ENCERRADO"
    return "EM ANDAMENTO"


def unidades_do_questionario(q, por_nome, ativas):
    """Códigos das unidades que o questionário alcança; None = público ainda não lido pelo robô."""
    if q.todos_funcionarios:
        return set(ativas)
    if not q.publico_alvo:
        return None
    # Unidade "Todas" no Configurar link = um setor/cargo em todas as unidades
    if any(nome_busca(p.get("unidade")) == "TODAS" for p in q.publico_alvo):
        return set(ativas)
    return {por_nome.get(nome_busca(p.get("unidade")), "") for p in q.publico_alvo} - {""}


def so_alcanca(q, por_nome, ativas, permitidas):
    """O questionário fica inteiro dentro das unidades permitidas? Nome não reconhecido conta como outra unidade."""
    publico = q.publico_alvo or []
    if q.todos_funcionarios or any(nome_busca(p.get("unidade")) == "TODAS" for p in publico):
        return set(ativas) <= permitidas
    return bool(publico) and all(por_nome.get(nome_busca(p.get("unidade"))) in permitidas for p in publico)


def _soma(valores):
    """Soma o que há; None quando nenhuma linha tem número (tudo "Sem dado por unidade")."""
    valores = list(valores)
    conhecidos = [v for v in valores if v is not None]
    return None if valores and not conhecidos else sum(conhecidos)


def _pct(respondidos, gerados):
    return (respondidos / gerados * 100) if gerados else None


def resumo_por_empresa(linhas):
    """Totais por empresa das linhas dadas, da que tem mais links enviados para a que tem menos."""
    nomes, grupos = {}, defaultdict(list)
    for l in linhas:
        nomes[l["empresa_codigo"]] = l["empresa"]
        grupos[l["empresa_codigo"]].append(l)
    resumo = []
    for empresa, do_grupo in grupos.items():
        gerados = _soma(l["gerados"] for l in do_grupo)
        respondidos = _soma(l["respondidos"] for l in do_grupo)
        resumo.append({"empresa": nomes[empresa], "questionarios": len(do_grupo), "gerados": gerados,
                       "respondidos": respondidos, "respostas_pct": _pct(respondidos, gerados)})
    return sorted(resumo, key=lambda x: (-(x["gerados"] or 0), x["empresa"]))


# Colunas que o filtro da tabela escolhe uma a uma (?f_modelo=...)
COLUNAS_FILTRO = {"empresa": "Empresa", "codigo": "Código", "nome": "Questionário", "modelo": "Modelo", "publico": "Público"}
# Colunas de número e de data: o pedido é ">=valor" e/ou "<=valor", juntos por ";" (?f_gerados=>=5;<=10)
FAIXAS_FILTRO = {"gerados": "Enviados", "respondidos": "Respondidos", "pendentes": "Sem resposta", "respostas_pct": "Respostas",
                 "inicio": "Início", "fim": "Fim"}
ROTULOS_FILTRO = {**COLUNAS_FILTRO, **FAIXAS_FILTRO}


def _normalizar(texto):
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", str(texto)) if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def _na_faixa(valor, pedido):
    """`pedido` = ">=5", "<=9" ou os dois juntos (">=5;<=9"), para número ou data. Linha sem valor não passa."""
    if valor is None or valor == "":
        return False
    for parte in pedido.split(";"):
        limite = parte[2:]
        if not limite:
            continue
        try:
            a, b = float(valor), float(limite)
        except (TypeError, ValueError):
            a, b = str(valor), limite  # datas AAAA-MM-DD
        if (parte.startswith(">=") and a < b) or (parte.startswith("<=") and a > b):
            return False
    return True


def filtrar_linhas(linhas, situacao="", busca="", colunas=None):
    """
    Os mesmos filtros da tabela da tela (frontend/src/components/FiltroTabela.vue): situação, busca sem diferenciar
    acento (todas as palavras) e colunas, em que o pedido "=texto" é igual e "~texto" é contém
    (colunas de FAIXAS_FILTRO: ">=" e "<=").
    """
    termos = _normalizar(busca).split()

    def passa(l):
        for campo, pedido in (colunas or {}).items():
            if campo in FAIXAS_FILTRO:
                valor = l[campo]
                if campo == "respostas_pct" and valor is not None:
                    valor = round(valor, 1)  # a tela mostra uma casa decimal
                if not _na_faixa(valor, pedido):
                    return False
                continue
            valor, termo = str(l[campo]), pedido[1:]
            if not (valor == termo if pedido.startswith("=") else _normalizar(termo) in _normalizar(valor)):
                return False
        texto = _normalizar(" · ".join([*(str(l[c]) for c in COLUNAS_FILTRO), SITUACOES.get(l["situacao"], l["situacao"])]))
        return all(t in texto for t in termos)

    return [l for l in linhas if (not situacao or l["situacao"] == situacao) and passa(l)]


def painel_questionarios(empresas, inicio, fim, restricoes=None, parciais=()):
    """`empresas` = empresas inteiras; `restricoes` = {empresa: [unidades]} (filtro ou diretor de unidade).
    `parciais` = empresas que a pessoa só vê em algumas unidades (as de `restricoes`)."""
    restricoes = restricoes or {}
    todas = list(empresas) + list(restricoes)
    dia = hoje()
    nomes_empresa = dict(Empresa.objects.filter(codigo__in=todas).values_list("codigo", "nome"))
    mapas = {e: mapa_por_nome(e) for e in todas}
    ativas = defaultdict(list)
    for e, c in Unidade.objects.filter(empresa_codigo__in=todas, ativa=True).values_list("empresa_codigo", "codigo"):
        ativas[e].append(c)
    lista = list(Questionario.objects.filter(empresa_codigo__in=todas)
                 .filter(Q(data_inicio__lte=fim) | Q(data_inicio__isnull=True))
                 .filter(Q(data_fim__gte=inicio) | Q(data_fim__isnull=True))
                 .order_by("-data_inicio", "empresa_codigo", "codigo"))

    linhas, por_modelo = [], Counter()
    for q in lista:
        alcance = unidades_do_questionario(q, mapas[q.empresa_codigo], ativas[q.empresa_codigo])
        if q.empresa_codigo in restricoes and not (alcance and alcance & set(restricoes[q.empresa_codigo])):
            continue  # diretor/filtro de unidade: só os questionários que alcançam a unidade
        s = situacao(q, dia)
        gerados, respondidos, pendentes = q.links_gerados or 0, q.links_respondidos or 0, q.links_pendentes or 0
        parcial = q.empresa_codigo in parciais
        permitidas = set(restricoes.get(q.empresa_codigo, ()))
        sem_dado = parcial and not so_alcanca(q, mapas[q.empresa_codigo], ativas[q.empresa_codigo], permitidas)
        if sem_dado:
            gerados = respondidos = pendentes = None
        if q.todos_funcionarios:
            publico = "Todos os funcionários"
        elif q.publico_alvo:
            nomes = {p.get("unidade", "") for p in q.publico_alvo}
            if parcial:
                por_nome = mapas[q.empresa_codigo]
                proprias = {n for n in nomes if por_nome.get(nome_busca(n)) in permitidas or nome_busca(n) == "TODAS"}
                nomes, outras = proprias, nomes - proprias
                publico = ", ".join(sorted(nomes) + (["outras unidades"] if outras else []))
            else:
                publico = ", ".join(sorted(nomes))
        else:
            publico = "Não lido"
        linhas.append({"empresa_codigo": q.empresa_codigo, "lido_em": q.detalhado_em,
                       "empresa": nomes_empresa.get(q.empresa_codigo, q.empresa_codigo), "codigo": q.codigo, "nome": q.nome,
                       "modelo": q.modelo or "Não identificado", "anonimo": q.anonimo, "inicio": q.data_inicio, "fim": q.data_fim,
                       "situacao": s, "publico": publico, "gerados": gerados, "respondidos": respondidos, "pendentes": pendentes,
                       "respostas_pct": _pct(respondidos, gerados), "sem_dado_por_unidade": sem_dado})
        por_modelo[q.modelo or "Não identificado"] += 1

    situacoes = Counter(l["situacao"] for l in linhas)
    gerados = _soma(l["gerados"] for l in linhas)
    respondidos = _soma(l["respondidos"] for l in linhas)
    por_empresa = resumo_por_empresa(linhas)
    return {
        "inicio": inicio, "fim": fim, "hoje": dia,
        "indicadores": {
            "questionarios": len(linhas), "empresas": len(por_empresa),
            "em_andamento": situacoes["EM ANDAMENTO"], "encerrados": situacoes["ENCERRADO"], "previstos": situacoes["PREVISTO"],
            "gerados": gerados, "respondidos": respondidos, "pendentes": _soma(l["pendentes"] for l in linhas),
            "sem_dado_por_unidade": sum(1 for l in linhas if l["sem_dado_por_unidade"]),
            "respostas_pct": _pct(respondidos, gerados),
            "anonimos": sum(1 for l in linhas if l["anonimo"]),
            "publico_nao_lido": sum(1 for l in linhas if l["publico"] == "Não lido"),
        },
        "modelos": [{"modelo": m, "qtd": q} for m, q in por_modelo.most_common()],
        "por_empresa": por_empresa,
        "questionarios": linhas,
    }
