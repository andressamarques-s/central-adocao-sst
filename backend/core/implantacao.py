"""
Treinamentos de implantação (planilha "Controles Suporte de Sistemas", lida por planilha_suporte.py).

Regras:
- As unidades acompanhadas são as da aba do ano atual (layout de 2026 em diante); a unidade liga ao SOC pelo CNPJ.
- "Não se aplica" na aba atual: o módulo fica fora da conta e não aparece.
- Realizado = tem data de realização (o "SIM" sozinho não basta). Sem data na aba atual, vale a realização
  registrada nas abas anteriores (2025, depois 2024) para a mesma unidade (CNPJ) e módulo.
- Não realizado: "atrasado" se a data prevista já passou; senão "previsto" (com ou sem data).
- Treinamento registrado no sistema (tela Registrar treinamento) também conta como realizado.
"""
import re
from collections import Counter, defaultdict

from django.db.models import Q

from .adocao import hoje
from .models import Empresa, RegistroTreinamento, TreinamentoImplantacao, Unidade
from .planilha_suporte import MODULOS_IMPLANTACAO
from .unidades import nome_busca

TITULOS = {m["chave"]: m["titulo"] for m in MODULOS_IMPLANTACAO}
ORDEM = [m["chave"] for m in MODULOS_IMPLANTACAO]
REALIZADO, ATRASADO, PREVISTO = "REALIZADO", "ATRASADO", "PREVISTO"


def _cnpj(texto):
    return re.sub(r"\D", "", texto or "")


def _unidades_por_cnpj():
    """{cnpj: [(empresa, código da unidade, nome)]} do cadastro de unidades do SOC."""
    mapa = defaultdict(list)
    for e, c, n, cnpj in Unidade.objects.exclude(cnpj="").values_list("empresa_codigo", "codigo", "nome", "cnpj"):
        mapa[_cnpj(cnpj)].append((e, c, n))
    return mapa


# Unidades "física" usam o CNPJ da mantenedora: o mesmo CNPJ está em unidades de várias empresas. Para achar a
# empresa da unidade da planilha: 1) correspondência definida pela equipe (pelo nome da instituição); 2) só uma
# empresa ativa com o CNPJ; 3) a empresa da associação da coluna "Campo" (sigla antes da "/"); 4) o setor pelo
# perfil (escola/colégio = EDUC, sede = SEDE, OGX, loja), preferindo a associação à união.
UNIOES = ("UX1", "UX2", "UX3", "UX4", "UX5", "UX6", "UX7", "UX8")
PERFIL_SETOR = {"ESC./COL.": "EDUC", "INTERNATO": "EDUC", "SEDE": "SEDE", "OGX": "OGX", "IGREJA": "IGRE", "LOJA": "LOJA"}


def _sigla_setor(nome_empresa):
    """("AX1", "EDUC") de "AX1/EDUC - ASSOCIAÇÃO ..."; ("PX1", "") de "PX1 - 9114"."""
    inicio = nome_busca(nome_empresa).split(" - ")[0]
    sigla, _, setor = inicio.partition("/")
    return sigla.strip(), setor.strip()


def empresa_da_unidade(t, candidatas, nomes_emp, ativas, manual):
    """(empresas escolhidas, como). Mais de uma empresa = ligação ambígua (a equipe resolve na correspondência)."""
    if nome_busca(t.instituicao) in manual:
        return {manual[nome_busca(t.instituicao)]}, "correspondência da equipe"
    emps = {e for e in candidatas if e in ativas} or set(candidatas)
    if len(emps) <= 1:
        return emps, "CNPJ"
    campo = nome_busca(t.campo).strip()
    if campo:
        f = {e for e in emps if _sigla_setor(nomes_emp.get(e, ""))[0] == campo}
        if len(f) == 1:
            return f, "associação (Campo)"
        emps = f or emps
    inst = nome_busca(t.instituicao)
    setor = "LOJA" if ("LOJA" in inst or "STORE" in inst) else "OGX" if "OGX" in inst else PERFIL_SETOR.get(t.perfil.strip().upper(), "")
    if setor:
        f = {e for e in emps if _sigla_setor(nomes_emp.get(e, ""))[1] == setor}
        if len(f) > 1:
            f = {e for e in f if not _sigla_setor(nomes_emp.get(e, ""))[0].startswith(UNIOES)} or f
        if len(f) == 1:
            return f, "perfil da instituição"
    return emps, "ambígua"


def _registrados_no_sistema(ano=None):
    """{(empresa, unidade, módulo): (data, quem realizou)} do mais recente registrado nas telas do sistema."""
    qs = (RegistroTreinamento.objects.filter(cancelado_em__isnull=True, da_planilha=False).exclude(treinamento__modulo="")
          .order_by("data", "id").values_list("empresa_codigo", "unidade_codigo", "treinamento__modulo", "data", "instrutor"))
    if ano:
        qs = qs.filter(data__year=ano)
    return {(e, u, m): (data, instrutor) for e, u, m, data, instrutor in qs}


def situacoes(empresas=None, restricoes=None, incluir_ambiguas=None, so_gerais=False, ate_ano=None, so_do_ano=False):
    """
    Unidades da aba atual com a situação de cada módulo. `empresas`=None: todas; senão empresas inteiras e
    `restricoes` = {empresa: [unidades]} (acesso por unidade). Unidades com ligação ambígua (várias empresas
    possíveis) só aparecem na visão geral (empresas=None), para a equipe resolver - nunca no relatório de uma empresa.
    `ate_ano` ignora as abas de anos depois desse (o painel mostra 2026 mesmo que já exista a aba de 2027).
    `so_do_ano` não aproveita o que foi feito em outros anos (o painel conta como o dashboard da planilha).
    """
    from .models import CorrespondenciaInstituicao
    abas = TreinamentoImplantacao.objects.filter(ano__lte=ate_ano) if ate_ano else TreinamentoImplantacao.objects.all()
    linhas = list(abas.order_by("ano"))
    if not linhas:
        return []
    ano_atual = max(t.ano for t in linhas if t.ano >= 2026) if any(t.ano >= 2026 for t in linhas) else max(t.ano for t in linhas)
    atuais = defaultdict(dict)  # (cnpj, instituição) -> {módulo: linha}
    anteriores = {}
    for t in linhas:
        if t.ano == ano_atual:
            atuais[(t.cnpj, nome_busca(t.instituicao))][t.modulo] = t
        elif t.data_realizacao and t.ano < ano_atual and not so_do_ano:
            # ordem por ano: fica o mais recente. Pelo nome da instituição e, à parte, só pelo CNPJ
            anteriores[(t.cnpj, nome_busca(t.instituicao), t.modulo)] = t
            anteriores[(t.cnpj, None, t.modulo)] = t
    por_cnpj = _unidades_por_cnpj()
    nomes_emp = dict(Empresa.objects.values_list("codigo", "nome"))
    ativas = set(Empresa.objects.filter(ativo=True).values_list("codigo", flat=True))
    fora_do_geral = set(Empresa.objects.filter(Q(ativo=False) | Q(fora_das_telas_gerais=True)).values_list("codigo", flat=True)) if so_gerais else set()
    manual = {c.nome_busca: c.empresa_codigo for c in CorrespondenciaInstituicao.objects.filter(nao_cliente=False).exclude(empresa_codigo="")}
    restricoes = restricoes or {}
    incluir_ambiguas = empresas is None if incluir_ambiguas is None else incluir_ambiguas
    dia = hoje()
    no_sistema = _registrados_no_sistema(ano_atual if so_do_ano else None)

    saida = []
    linhas_por_cnpj = Counter(c for c, _ in atuais)
    for (cnpj, instituicao), modulos in atuais.items():
        qualquer = next(iter(modulos.values()))
        candidatas = por_cnpj.get(cnpj, [])
        escolhidas, ligacao = empresa_da_unidade(qualquer, {e for e, _, _ in candidatas}, nomes_emp, ativas, manual)
        ambigua = len(escolhidas) > 1
        if ambigua and not incluir_ambiguas:
            continue
        soc = [u for u in candidatas if u[0] in escolhidas]
        if not soc and escolhidas:  # correspondência manual para empresa sem unidade com esse CNPJ
            soc = [(e, "", qualquer.instituicao) for e in escolhidas]
        if empresas is not None:
            soc = [u for u in soc if u[0] in empresas or (u[0] in restricoes and u[1] in restricoes[u[0]])]
            if not soc:
                continue
        elif fora_do_geral and soc and all(u[0] in fora_do_geral for u in soc):
            continue  # só de empresa de teste/base/inativa: fora da visão geral
        qualquer = next(iter(modulos.values()))
        itens = []
        for chave in ORDEM:
            t = modulos.get(chave)
            if not t:
                continue
            if nome_busca(t.situacao_planilha) == "NAO SE APLICA":
                continue
            item = {"chave": chave, "titulo": TITULOS[chave], "data_prevista": t.data_prevista, "responsavel_previsto": t.responsavel_previsto,
                    "data_realizacao": t.data_realizacao, "responsavel_realizacao": t.responsavel_realizacao, "ano": ano_atual}
            # Escolas "física" dividem o CNPJ da mantenedora: só pelo CNPJ quando ele é de uma unidade só
            anterior = anteriores.get((cnpj, instituicao, chave)) or (
                anteriores.get((cnpj, None, chave)) if linhas_por_cnpj[cnpj] == 1 else None)
            registrado = max((no_sistema[(e, c, chave)] for e, c, _ in soc if (e, c, chave) in no_sistema), default=None)
            if t.data_realizacao:
                item["situacao"] = REALIZADO
            elif registrado:
                item.update(situacao=REALIZADO, data_realizacao=registrado[0], responsavel_realizacao=registrado[1],
                            ano=registrado[0].year)
            elif anterior:
                item.update(situacao=REALIZADO, data_realizacao=anterior.data_realizacao,
                            responsavel_realizacao=anterior.responsavel_realizacao, ano=anterior.ano)
            elif t.data_prevista and t.data_prevista < dia:
                item["situacao"] = ATRASADO
            else:
                item["situacao"] = PREVISTO
            itens.append(item)
        empresas_unidade = sorted({nomes_emp.get(e, e) for e, _, _ in soc})
        saida.append({
            "cnpj": cnpj, "nome": soc[0][2] if len(soc) == 1 and soc[0][1] else qualquer.instituicao,
            "ligacao": "ambígua" if ambigua else ligacao,
            "instituicao": qualquer.instituicao, "empresas": empresas_unidade, "empresa_codigos": sorted({e for e, _, _ in soc}),
            "unidades_soc": [{"empresa": e, "codigo": c, "nome": n} for e, c, n in soc],
            "perfil": qualquer.perfil, "cidade": qualquer.cidade, "estado": qualquer.estado, "uniao": qualquer.uniao, "campo": qualquer.campo,
            "responsavel": qualquer.responsavel_unidade, "modulos": itens,
            "faltam": sum(1 for i in itens if i["situacao"] != REALIZADO),
            "atrasados": sum(1 for i in itens if i["situacao"] == ATRASADO),
        })
    saida.sort(key=lambda u: (-u["atrasados"], -u["faltam"], u["nome"]))
    return saida


def _por_modulo(unidades):
    contagem = {c: Counter() for c in ORDEM}
    for u in unidades:
        for i in u["modulos"]:
            contagem[i["chave"]][i["situacao"]] += 1
    total_unidades = len(unidades)
    return [{"chave": c, "titulo": TITULOS[c], "realizado": contagem[c][REALIZADO], "atrasado": contagem[c][ATRASADO],
             "previsto": contagem[c][PREVISTO], "nao_se_aplica": total_unidades - sum(contagem[c].values())} for c in ORDEM]


def _indicadores(unidades):
    itens = [i for u in unidades for i in u["modulos"]]
    realizados = sum(1 for i in itens if i["situacao"] == REALIZADO)
    return {"unidades": len(unidades), "ligadas_soc": sum(1 for u in unidades if u["unidades_soc"]),
            "empresas": len({e for u in unidades for e in u["empresa_codigos"]}),
            "previstos": len(itens), "realizados": realizados,
            "realizados_pct": realizados / len(itens) * 100 if itens else None,
            "atrasados": sum(1 for i in itens if i["situacao"] == ATRASADO),
            "unidades_completas": sum(1 for u in unidades if u["modulos"] and not u["faltam"])}


def painel_implantacao(empresas=None, restricoes=None, responsavel="", mostrar=""):
    unidades = situacoes(empresas, restricoes, so_gerais=True)
    responsaveis = sorted({u["responsavel"] for u in unidades if u["responsavel"]})
    if responsavel:
        unidades = [u for u in unidades if u["responsavel"] == responsavel]
    base = unidades
    if mostrar == "atraso":
        unidades = [u for u in unidades if u["atrasados"]]
    elif mostrar == "faltando":
        unidades = [u for u in unidades if u["faltam"]]
    return {"indicadores": _indicadores(base), "por_modulo": _por_modulo(base), "unidades": unidades,
            "responsaveis": responsaveis, "modulos": [{"chave": c, "titulo": TITULOS[c]} for c in ORDEM]}


def resumo_empresa(codigo):
    """Quadro da página da empresa: indicadores e situação por módulo das unidades dela."""
    unidades = situacoes([codigo])
    if not unidades:
        return None
    return {"indicadores": _indicadores(unidades), "por_modulo": [m for m in _por_modulo(unidades) if m["realizado"] + m["atrasado"] + m["previsto"]]}


def secao_relatorio(codigo, escolhidas=None):
    """Seção do relatório de adoção: por unidade, módulos realizados e pendentes (sem "não se aplica")."""
    if escolhidas is None:
        unidades = situacoes([codigo])
    else:
        unidades = situacoes([], {codigo: escolhidas})
    if not unidades:
        return None
    linhas = [{"nome": u["nome"], "realizados": [{"titulo": i["titulo"], "data": i["data_realizacao"].strftime("%d/%m/%Y") if i["data_realizacao"] else ""}
                              for i in u["modulos"] if i["situacao"] == REALIZADO],
               "pendentes": [{"titulo": i["titulo"], "atrasado": i["situacao"] == ATRASADO} for i in u["modulos"] if i["situacao"] != REALIZADO]}
              for u in sorted(unidades, key=lambda u: u["nome"])]
    return {"indicadores": _indicadores(unidades), "unidades": linhas}
