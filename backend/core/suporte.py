"""
Chamados do suporte (uso interno da equipe). A instituição vem escrita à mão na planilha; a empresa do SOC é
achada, nesta ordem, por: 1) correspondência definida pela equipe (CorrespondenciaInstituicao, sempre vale);
2) nome igual ao de uma empresa ou de uma unidade (de uma empresa só); 3) nome igual ao de uma instituição da
aba de treinamentos já ligada a uma empresa; 4) mesmas palavras de uma instituição da aba de treinamentos
("Colégio Exemplo Cascavel" = "COLÉGIO EXEMPLO DE CASCAVEL"); 5) sigla da empresa ("CX1 - SESMT"),
com o setor (Educação, Sede, OGX, Loja) quando a sigla tem várias empresas. O resto fica para a equipe.
O tempo usa a mediana: alguns chamados ficam abertos por meses e distorceriam a média.
"""
import re
from collections import Counter, defaultdict
from statistics import median

from .convocacao import somar_meses
from .exames import mes_curto
from .models import ChamadoSuporte, CorrespondenciaInstituicao, Empresa, Unidade
from .unidades import nome_busca
from .vidas import cadastros, situacao


GENERICAS = {"COLEGIO", "ESCOLA", "EXEMPLO", "EXEMPLO", "DE", "DA", "DO", "DOS", "DAS", "E", "EDUCACAO", "INSTITUTO",
             "UNIDADE", "ORX", "ADV", "COL", "ESC", "ENSINO"}
SETORES = [("EDUC", ("EDUC", "COLEGIO", "ESCOLA", "EDUCACAO", "INTERNATO")), ("OGX", ("OGX",)), ("LOJA", ("LOJA", "STORE")),
           ("SEDE", ("SEDE", "RECURSOS HUMANOS", "RH", "TESOURARIA", "SESMT", "FINANCEIRO", "SECRETARIA"))]


def palavras(texto):
    """Palavras que identificam a instituição (sem "Colégio", "Exemplo", "de"...)."""
    return frozenset(t for t in re.split(r"[^A-Z0-9]+", nome_busca(texto)) if t and t not in GENERICAS and len(t) > 1)


def _por_sigla(nome, empresas):
    from .implantacao import _sigla_setor
    n = nome_busca(nome)
    sigla = re.split(r"[\s/|-]+", n)[0] if n else ""
    candidatas = [c for c, nome_e in empresas.items() if _sigla_setor(nome_e)[0] == sigla]
    if len(candidatas) == 1:
        return candidatas[0], candidatas
    for setor, termos in SETORES:
        if any(t in n for t in termos):
            f = [c for c in candidatas if _sigla_setor(empresas[c])[1] == setor]
            if len(f) == 1:
                return f[0], candidatas
    return None, candidatas


def _ligacoes():
    """({nome_busca: empresa ou "" (não cliente)}, {nome_busca: [empresas sugeridas]}) - ver a ordem no topo do módulo."""
    from .implantacao import situacoes
    empresas = dict(Empresa.objects.filter(ativo=True).values_list("codigo", "nome"))
    mapa = {nome_busca(n): c for c, n in Empresa.objects.values_list("codigo", "nome")}
    unidades = defaultdict(set)
    for e, n in Unidade.objects.values_list("empresa_codigo", "nome"):
        unidades[nome_busca(n)].add(e)
    for n, emps in unidades.items():
        if len(emps) == 1:
            mapa.setdefault(n, next(iter(emps)))
    # Instituições da aba de treinamentos já ligadas a uma empresa (pelo CNPJ, associação e perfil)
    treino, treino_palavras = {}, defaultdict(set)
    for u in situacoes(None):
        if u["ligacao"] != "ambígua" and len(u["empresa_codigos"]) == 1:
            treino[nome_busca(u["instituicao"])] = u["empresa_codigos"][0]
            treino_palavras[palavras(u["instituicao"])].add(u["empresa_codigos"][0])
    for n, e in treino.items():
        mapa.setdefault(n, e)
    manual = {c.nome_busca: ("" if c.nao_cliente else c.empresa_codigo) for c in CorrespondenciaInstituicao.objects.all()}

    sugestoes = {}
    for nome in set(ChamadoSuporte.objects.values_list("instituicao", flat=True)):
        n = nome_busca(nome)
        if not n or n in mapa or n in manual:
            continue
        mesmas = treino_palavras.get(palavras(nome), set()) if palavras(nome) else set()
        if len(mesmas) == 1:
            mapa[n] = next(iter(mesmas))
            continue
        empresa, candidatas = _por_sigla(nome, empresas)
        if empresa:
            mapa[n] = empresa
            continue
        sugestoes[n] = sorted(mesmas | set(candidatas), key=lambda c: empresas.get(c, c))
    mapa.update(manual)
    return mapa, sugestoes


def mapa_instituicoes():
    """{nome_busca: empresa ou "" (não cliente)}; nomes que não estão aqui ficam sem empresa."""
    return _ligacoes()[0]


def _tempo(minutos):
    return round(median(minutos)) if minutos else None


def painel_chamados(inicio, fim, empresa="", demanda="", so_empresas=None):
    mapa = mapa_instituicoes()
    qs = ChamadoSuporte.objects.filter(data_inicial__range=(inicio, fim))
    if demanda:
        qs = qs.filter(demanda=demanda)
    chamados = []
    for c in qs.values("instituicao", "demanda", "categoria", "data_inicial", "data_final", "minutos"):
        c["empresa"] = mapa.get(nome_busca(c["instituicao"]))  # None = sem correspondência; "" = não cliente
        if (not empresa or c["empresa"] == empresa) and (so_empresas is None or c["empresa"] in so_empresas):
            chamados.append(c)

    meses, cursor = [], inicio.replace(day=1)
    while cursor <= fim:
        meses.append(cursor)
        cursor = somar_meses(cursor, 1)
    por_mes = Counter(c["data_inicial"].strftime("%Y-%m") for c in chamados)
    total = len(chamados)
    por_empresa = defaultdict(list)
    for c in chamados:
        if c["empresa"]:
            por_empresa[c["empresa"]].append(c)
    nomes = dict(Empresa.objects.filter(codigo__in=list(por_empresa)).values_list("codigo", "nome"))
    vidas = Counter(e for e, d in cadastros(list(por_empresa)) if situacao(d) != "Inativo") if por_empresa else Counter()
    linhas = []
    for e, lista in por_empresa.items():
        categorias = Counter(c["categoria"] for c in lista if c["categoria"])
        linhas.append({"empresa_codigo": e, "empresa": nomes.get(e, e), "chamados": len(lista),
                       "por_100_vidas": len(lista) / vidas[e] * 100 if vidas[e] else None,
                       "tempo_mediano": _tempo([c["minutos"] for c in lista if c["minutos"] is not None]),
                       "categoria": categorias.most_common(1)[0][0] if categorias else ""})
    linhas.sort(key=lambda l: -l["chamados"])
    minutos = [c["minutos"] for c in chamados if c["minutos"] is not None]
    mesmo_dia = sum(1 for c in chamados if c["data_final"] and c["data_final"] == c["data_inicial"])
    return {
        "inicio": inicio, "fim": fim,
        "indicadores": {"chamados": total, "media_mes": total / len(meses) if meses else 0, "tempo_mediano": _tempo(minutos),
                        "mesmo_dia_pct": mesmo_dia / total * 100 if total else None,
                        "empresas": len(por_empresa), "sem_empresa": sum(1 for c in chamados if c["empresa"] is None)},
        "demandas": [{"demanda": d or "Não informada", "qtd": q} for d, q in Counter(c["demanda"] for c in chamados).most_common()],
        "por_mes": [{"mes": m.strftime("%Y-%m"), "rotulo": mes_curto(m), "chamados": por_mes[m.strftime("%Y-%m")]} for m in meses],
        "categorias": [{"categoria": c, "qtd": q} for c, q in Counter(c["categoria"] for c in chamados if c["categoria"]).most_common(10)],
        "por_empresa": linhas,
        "opcoes_demanda": sorted({d for d in ChamadoSuporte.objects.values_list("demanda", flat=True).distinct() if d}),
    }


def instituicoes_sem_empresa():
    """
    O que a equipe precisa ligar: nomes dos chamados sem empresa (com a quantidade e as empresas sugeridas) e
    unidades da aba de treinamentos com mais de uma empresa possível (o CNPJ da mantenedora é de várias empresas).
    """
    from .implantacao import situacoes
    mapa, sugestoes = _ligacoes()
    nomes = dict(Empresa.objects.values_list("codigo", "nome"))
    contagem, grafia = Counter(), {}
    for nome in ChamadoSuporte.objects.values_list("instituicao", flat=True):
        chave = nome_busca(nome)
        if chave and chave not in mapa:
            contagem[chave] += 1
            grafia.setdefault(chave, nome)
    saida = [{"nome": grafia[k], "nome_busca": k, "chamados": n, "origem": "Chamados",
              "sugeridas": [{"codigo": c, "nome": nomes.get(c, c)} for c in sugestoes.get(k, [])]} for k, n in contagem.most_common()]
    for u in situacoes(None):
        if u["ligacao"] == "ambígua":
            saida.append({"nome": u["instituicao"], "nome_busca": nome_busca(u["instituicao"]), "chamados": 0,
                          "origem": "Treinamentos (CNPJ de várias empresas)",
                          "sugeridas": [{"codigo": c, "nome": nomes.get(c, c)} for c in u["empresa_codigos"]]})
    return saida


def resumo_empresa(codigo, inicio, fim):
    dados = painel_chamados(inicio, fim, empresa=codigo)
    i = dados["indicadores"]
    if not i["chamados"]:
        return None
    return {"chamados": i["chamados"], "tempo_mediano": i["tempo_mediano"],
            "categoria": dados["categorias"][0]["categoria"] if dados["categorias"] else ""}
