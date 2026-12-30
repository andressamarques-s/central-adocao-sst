"""
Números da tela de Atestados: todas as empresas do usuário, uma empresa ou uma unidade.
Só lê o que já foi extraído; nada é gravado.

Duas fontes, em duas abas:
- Recebidos pelo app: tela 1239 do SOC (tabela AtestadoRecebido). Período pela data do envio.
  Analisado = Aprovado, Reprovado ou Aguardando ajustes (campo `analisado`); Pendente fica na fila.
- Absenteísmo: Exporta Dados 220505 (tabela Atestado), sem CID/CPF/nome. Período pelo início do
  afastamento (data_inicio; sem ela, data_ficha). Atestado removido no SOC não entra.

Os dois relatórios trazem a unidade só pelo nome: a ligação com o cadastro é por nome (unidades.py).
Com mais de uma empresa, os agrupamentos são por empresa (senão, por unidade).
"""
import statistics
from collections import Counter, defaultdict

from .epi import _meses
from .exames import mes_curto
from .models import Atestado, AtestadoRecebido, Empresa, Unidade
from .unidades import mapa_por_nome, nome_busca

MIN_REINCIDENCIA = 2  # pessoas com este número de atestados (ou mais) no período são reincidentes
DIAS_LONGO = 15  # a partir daqui o atestado é destacado como longo
LIMITE_LISTA = 300
TOP = 8
SEM_UNIDADE = "Sem unidade"
# (rótulo, dias mínimos, dias máximos) dos atestados com dias; os de 0 dia têm faixas próprias
FAIXAS_COM_DIAS = [("1 a 2 dias", 1, 2), ("3 a 5 dias", 3, 5), ("6 a 14 dias", 6, 14), (f"{DIAS_LONGO} dias ou mais", DIAS_LONGO, None)]


def _percentual(parte, total):
    return round(parte * 100 / total, 1) if total else None


def _horas_em_minutos(texto):
    """'01:30' -> 90; vazio ou inválido -> 0."""
    try:
        h, m = str(texto or "").split(":")[:2]
        return int(h) * 60 + int(m)
    except ValueError:
        return 0


class _Escopo:
    """Empresas inteiras + {empresa: [unidades liberadas]}; devolve a unidade (código e nome) de cada linha."""

    def __init__(self, empresas, restricoes):
        self.empresas = list(empresas)
        self.restricoes = {e: set(u) for e, u in (restricoes or {}).items()}
        self.todas = self.empresas + list(self.restricoes)
        self.por_empresa = len(self.todas) > 1
        self.nomes_empresa = dict(Empresa.objects.filter(codigo__in=self.todas).values_list("codigo", "nome"))
        self.nomes_unidade = {(e, c): n for e, c, n in
                              Unidade.objects.filter(empresa_codigo__in=self.todas).values_list("empresa_codigo", "codigo", "nome")}
        self._mapas = {}

    def codigo_unidade(self, empresa, nome):
        if empresa not in self._mapas:
            self._mapas[empresa] = mapa_por_nome(empresa)
        return self._mapas[empresa].get(nome_busca(nome), "")

    def permite(self, empresa, codigo):
        """Empresa inteira passa; empresa restrita só deixa passar as unidades liberadas (sem unidade conhecida, não)."""
        return empresa in self.empresas or codigo in self.restricoes.get(empresa, ())

    def grupo(self, empresa, codigo, nome_original=""):
        if self.por_empresa:
            return self.nomes_empresa.get(empresa, empresa)
        return self.nomes_unidade.get((empresa, codigo)) or nome_original or SEM_UNIDADE


def _por_mes_vazio(inicio, fim, **campos):
    return {m.strftime("%Y-%m"): {"mes": m.strftime("%Y-%m"), "rotulo": mes_curto(m), **campos} for m in _meses(inicio, fim)}


def _top(contagem, n=TOP):
    return [{"nome": nome, "valor": valor} for nome, valor in sorted(contagem.items(), key=lambda x: (-x[1], x[0]))[:n]]


def _recebidos(escopo, inicio, fim):
    qs = AtestadoRecebido.objects.filter(data_envio__range=(inicio, fim), empresa_codigo__in=escopo.todas)
    linhas = []
    for l in qs.values("empresa_codigo", "data_envio", "unidade_nome", "status", "analisado", "data_ultima_movimentacao"):
        codigo = escopo.codigo_unidade(l["empresa_codigo"], l["unidade_nome"])
        if escopo.permite(l["empresa_codigo"], codigo):
            l["grupo"] = escopo.grupo(l["empresa_codigo"], codigo, l["unidade_nome"])
            linhas.append(l)
    analisados = [l for l in linhas if l["analisado"]]
    espera = [(l["data_ultima_movimentacao"] - l["data_envio"]).days for l in analisados
              if l["data_ultima_movimentacao"] and l["data_ultima_movimentacao"] >= l["data_envio"]]

    por_mes = _por_mes_vazio(inicio, fim, analisados=0, pendentes=0)
    por_grupo = defaultdict(lambda: {"recebidos": 0, "analisados": 0})
    for l in linhas:
        mes = por_mes[l["data_envio"].strftime("%Y-%m")]
        mes["analisados" if l["analisado"] else "pendentes"] += 1
        g = por_grupo[l["grupo"]]
        g["recebidos"] += 1
        g["analisados"] += l["analisado"]
    return {
        "total": len(linhas),
        "analisados": len(analisados),
        "pendentes": len(linhas) - len(analisados),
        "taxa_analise": _percentual(len(analisados), len(linhas)),
        "tempo_mediano_dias": statistics.median(espera) if espera else None,
        "por_mes": list(por_mes.values()),
        "por_status": [{"status": s or "Sem status", "total": n} for s, n in Counter(l["status"] for l in linhas).most_common()],
        "por_unidade": sorted(({"unidade": nome, **g, "pendentes": g["recebidos"] - g["analisados"],
                                "taxa_analise": _percentual(g["analisados"], g["recebidos"])} for nome, g in por_grupo.items()),
                              key=lambda x: (-x["recebidos"], x["unidade"])),
    }


def _faixa(a):
    dias = a["dias_afastados"] or 0
    if dias == 0:
        return "Por horas" if a["minutos"] else "Sem dias nem horas"
    return next(rotulo for rotulo, minimo, maximo in FAIXAS_COM_DIAS if dias >= minimo and (maximo is None or dias <= maximo))


def _absenteismo(escopo, inicio, fim):
    todas = []
    qs = Atestado.objects.filter(removido_no_soc__isnull=True, empresa_codigo__in=escopo.todas)
    for a in qs.values("empresa_codigo", "funcionario_codigo", "unidade_nome", "setor_nome", "data_inicio", "data_ficha",
                       "data_fim", "dias_afastados", "horas_afastado"):
        a["inicio"] = a["data_inicio"] or a["data_ficha"]
        if not a["inicio"] or not (inicio <= a["inicio"] <= fim):
            continue
        codigo = escopo.codigo_unidade(a["empresa_codigo"], a["unidade_nome"])
        if not escopo.permite(a["empresa_codigo"], codigo):
            continue
        a["grupo"] = escopo.grupo(a["empresa_codigo"], codigo, a["unidade_nome"])
        a["minutos"] = _horas_em_minutos(a["horas_afastado"])
        a["dias"] = a["dias_afastados"] or 0
        todas.append(a)

    com_dias = [a for a in todas if a["dias"] > 0]
    por_pessoa = Counter((a["empresa_codigo"], a["funcionario_codigo"]) for a in todas if a["funcionario_codigo"])
    reincidentes = {p for p, n in por_pessoa.items() if n >= MIN_REINCIDENCIA}

    por_mes = _por_mes_vazio(inicio, fim, atestados=0, dias=0)
    faixas = Counter()
    dias_por_grupo, atestados_por_setor = Counter(), Counter()
    for a in todas:
        mes = por_mes[a["inicio"].strftime("%Y-%m")]
        mes["atestados"] += 1
        mes["dias"] += a["dias"]
        faixas[_faixa(a)] += 1
        dias_por_grupo[a["grupo"]] += a["dias"]
        atestados_por_setor[a["setor_nome"] or "Sem setor"] += 1

    ordem_faixas = ["Sem dias nem horas", "Por horas"] + [r for r, _, _ in FAIXAS_COM_DIAS]
    lista = []
    for a in sorted(todas, key=lambda x: (x["inicio"], x["funcionario_codigo"]), reverse=True)[:LIMITE_LISTA]:
        pessoa = (a["empresa_codigo"], a["funcionario_codigo"])
        avisos = []
        if pessoa in reincidentes:
            avisos.append({"tipo": "reincidente", "texto": f"Reincidente ({por_pessoa[pessoa]})"})
        if a["dias"] >= DIAS_LONGO:
            avisos.append({"tipo": "longo", "texto": f"Longo ({a['dias']} dias)"})
        if a["dias"] == 0 and a["minutos"]:
            avisos.append({"tipo": "horas", "texto": "Por horas"})
        lista.append({"funcionario_codigo": a["funcionario_codigo"], "empresa": escopo.nomes_empresa.get(a["empresa_codigo"], a["empresa_codigo"]),
                      "unidade": a["grupo"] if not escopo.por_empresa else a["unidade_nome"] or SEM_UNIDADE,
                      "setor": a["setor_nome"], "inicio": a["inicio"], "fim": a["data_fim"], "dias": a["dias"],
                      "horas": a["horas_afastado"] if a["minutos"] else "", "avisos": avisos})
    return {
        "total": len(todas),
        "dias": sum(a["dias"] for a in todas),
        "media_dias": round(sum(a["dias"] for a in com_dias) / len(com_dias), 1) if com_dias else None,
        "pessoas": len(por_pessoa),
        "reincidentes": len(reincidentes),
        "por_mes": list(por_mes.values()),
        "faixas": [{"faixa": f, "total": faixas[f]} for f in ordem_faixas],
        "por_unidade": _top(dias_por_grupo),
        "por_setor": _top(atestados_por_setor),
        "lista_total": len(todas),
        "lista": lista,
    }


def painel_atestados(empresas, inicio, fim, restricoes=None):
    """`empresas` = empresas inteiras; `restricoes` = {empresa: [unidades]}, no mesmo formato das telas de EPI e Treinamentos."""
    escopo = _Escopo(empresas, restricoes)
    return {"agrupamento": "empresa" if escopo.por_empresa else "unidade",
            "recebidos": _recebidos(escopo, inicio, fim), "absenteismo": _absenteismo(escopo, inicio, fim)}
