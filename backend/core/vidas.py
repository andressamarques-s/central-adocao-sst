"""
Tela de Vidas ativas e alertas de cadastro, a partir do cadastro de funcionários (Exporta Dados 193228, fotos).

- Situações do SOC: Ativo, Afastado, Férias, Pendente, Inativo (filtro da tela; padrão = todas menos Inativo).
- Admitidos no período: data de admissão. Inativados: data de demissão ou, sem ela (a maioria no SOC), a
  data da última alteração do cadastro do inativo (mesma regra do relatório de adoção).
- Possível duplicidade: dois ou mais cadastros não inativos com o mesmo nome e a mesma data de nascimento
  na mesma empresa (cada cadastro gera convocação própria). A equipe pode marcar "não é duplicidade".
- Mesma pessoa em duas empresas: mesmo nome e nascimento, não inativa em empresas diferentes (vínculo duplo
  legítimo ou transferência sem inativar o cadastro antigo).
"""
from collections import Counter, defaultdict

from .adocao import CODIGO_FUNCIONARIOS, TIPOS_EMPRESA, _para_data, tipo_da_empresa
from .convocacao import somar_meses
from .exames import TIPOS_FICHA, mes_curto
from .models import Aso, ContagemVida, ConvocacaoExame, DuplicidadeDescartada, Empresa, Foto, Unidade
from .unidades import nome_busca

SITUACOES = ["Ativo", "Afastado", "Férias", "Pendente", "Inativo"]
PADRAO = ["Ativo", "Afastado", "Férias", "Pendente"]
_SITUACAO = {nome_busca(s): s for s in SITUACOES}


def situacao(dados):
    return _SITUACAO.get(nome_busca(dados.get("SITUACAO") or ""), dados.get("SITUACAO") or "Sem situação")


def cadastros(empresas, restricoes=None):
    """Versão atual de cada funcionário do escopo: [(empresa, dados)]. `restricoes` = {empresa: [unidades]}."""
    restricoes = restricoes or {}
    todas = list(empresas) + list(restricoes)
    saida = []
    for emp, dados in (Foto.objects.filter(modulo__codigo=CODIGO_FUNCIONARIOS, empresa_codigo__in=todas, substituido_em__isnull=True)
                       .values_list("empresa_codigo", "dados")):
        if emp in restricoes and str(dados.get("CODIGOUNIDADE") or "") not in restricoes[emp]:
            continue
        saida.append((emp, dados))
    return saida


def _chave_pessoa(dados):
    nome, nascimento = nome_busca(dados.get("NOME") or ""), (dados.get("DATA_NASCIMENTO") or "").strip()
    return f"{nome}|{nascimento}" if nome and nascimento else None


def duplicados(empresas, restricoes=None, lista=None):
    """Grupos de possível cadastro duplicado na mesma empresa (sem os que a equipe descartou)."""
    lista = lista if lista is not None else cadastros(empresas, restricoes)
    grupos = defaultdict(list)
    for emp, dados in lista:
        chave = _chave_pessoa(dados)
        if chave and situacao(dados) != "Inativo":
            grupos[(emp, chave)].append(dados)
    grupos = {k: v for k, v in grupos.items() if len({str(d.get("CODIGO")) for d in v}) > 1}
    if not grupos:
        return []
    empresas_grupos = {e for e, _ in grupos}
    descartados = set(DuplicidadeDescartada.objects.filter(empresa_codigo__in=empresas_grupos)
                      .values_list("empresa_codigo", "chave", "codigos"))
    convocacoes = Counter(ConvocacaoExame.objects.filter(empresa_codigo__in=empresas_grupos, substituido_em__isnull=True)
                          .values_list("empresa_codigo", "funcionario_codigo"))
    nomes_emp = dict(Empresa.objects.filter(codigo__in=empresas_grupos).values_list("codigo", "nome"))
    saida = []
    for (emp, chave), itens in grupos.items():
        itens = sorted(itens, key=lambda d: str(d.get("CODIGO")))
        codigos = ",".join(str(d.get("CODIGO")) for d in itens)
        if (emp, chave, codigos) in descartados:
            continue
        saida.append({
            "empresa_codigo": emp, "empresa": nomes_emp.get(emp, emp), "chave": chave, "codigos": codigos,
            "nome": itens[0].get("NOME") or "", "nascimento": itens[0].get("DATA_NASCIMENTO") or "",
            "cadastros": [{"codigo": str(d.get("CODIGO")), "unidade": d.get("NOMEUNIDADE") or "", "cargo": d.get("NOMECARGO") or "",
                           "admissao": _para_data(d.get("DATA_ADMISSAO")), "situacao": situacao(d),
                           "convocacoes": convocacoes[(emp, str(d.get("CODIGO")))]} for d in itens],
        })
    saida.sort(key=lambda g: (g["empresa"], g["nome"]))
    return saida


def em_varias_empresas(lista):
    """Mesma pessoa (nome + nascimento) não inativa em mais de uma empresa do escopo."""
    por_pessoa = defaultdict(list)
    for emp, dados in lista:
        chave = _chave_pessoa(dados)
        if chave and situacao(dados) != "Inativo":
            por_pessoa[chave].append((emp, dados))
    grupos = {k: v for k, v in por_pessoa.items() if len({e for e, _ in v}) > 1}
    nomes_emp = dict(Empresa.objects.filter(codigo__in={e for v in grupos.values() for e, _ in v}).values_list("codigo", "nome"))
    saida = [{"nome": v[0][1].get("NOME") or "", "nascimento": v[0][1].get("DATA_NASCIMENTO") or "",
              "cadastros": [{"empresa": nomes_emp.get(e, e), "codigo": str(d.get("CODIGO")), "unidade": d.get("NOMEUNIDADE") or "",
                             "cargo": d.get("NOMECARGO") or "", "admissao": _para_data(d.get("DATA_ADMISSAO")), "situacao": situacao(d)}
                            for e, d in sorted(v, key=lambda x: nomes_emp.get(x[0], x[0]))]}
             for v in grupos.values()]
    saida.sort(key=lambda g: g["nome"])
    pares = Counter(" × ".join(sorted({c["empresa"] for c in g["cadastros"]})) for g in saida)
    return saida, [{"empresas": p, "pessoas": n} for p, n in pares.most_common(5)]


def _ultimos_asos(escopo):
    """{(empresa, funcionário): (data, tipo)} do ASO mais recente de cada funcionário."""
    ultimo = {}
    for emp, func, dia, tipo in (Aso.objects.filter(empresa_codigo__in=escopo, data_aso__isnull=False, removido_no_soc__isnull=True)
                                 .order_by("data_aso").values_list("empresa_codigo", "funcionario_codigo", "data_aso", "tipo_aso")):
        ultimo[(emp, func)] = (dia, TIPOS_FICHA.get(tipo, tipo))
    return ultimo


def exames_no_periodo(escopo, inicio, fim):
    """{(empresa, funcionário): (data, tipo)} do ASO mais recente dentro do período (para o faturamento avulso)."""
    ultimo = {}
    for emp, func, dia, tipo in (Aso.objects.filter(empresa_codigo__in=escopo, data_aso__range=(inicio, fim), removido_no_soc__isnull=True)
                                 .order_by("data_aso").values_list("empresa_codigo", "funcionario_codigo", "data_aso", "tipo_aso")):
        ultimo[(emp, func)] = (dia, TIPOS_FICHA.get(tipo, tipo))
    return ultimo


def _ordenar(saida):
    saida.sort(key=lambda f: (f["empresa"], f["unidade"], nome_busca(f["nome"])))
    return saida


def funcionarios_ativos(empresas, restricoes=None, situacoes=None, inativados_entre=None):
    """
    Método do cadastro atual: um item por funcionário nas situações pedidas (padrão = ativos), com o último ASO.
    "inativados_entre" = (início, fim) de uma competência: entram também os inativados nesse período, que estiveram
    ativos em algum dia dele (a empresa cliente os informa à Contabilidade). A data de inativação vem da contagem do
    mês, quando sincronizada, ou da data de demissão do cadastro; sem nenhuma das duas, vale a data da última
    alteração do cadastro (aproximada: "inativacao_aproximada" fica verdadeiro).
    Sem CPF (ele é buscado no SOC só na hora de exportar). Ordem: empresa, unidade, nome.
    """
    situacoes = [s for s in (situacoes or PADRAO) if s in SITUACOES] or PADRAO
    todos = cadastros(empresas, restricoes)
    datas = {}
    if inativados_entre:
        inicio, fim = inativados_entre
        datas = {(e, f): d for e, f, d in ContagemVida.objects.filter(mes=inicio, situacao="Inativo", data_inativacao__isnull=False)
                 .values_list("empresa_codigo", "funcionario_codigo", "data_inativacao")}
    lista = []
    for emp, dados in todos:
        if situacao(dados) in situacoes:
            lista.append((emp, dados, None, False))
        elif inativados_entre and situacao(dados) == "Inativo":
            saida_em = datas.get((emp, str(dados.get("CODIGO")))) or _para_data(dados.get("DATA_DEMISSAO"))
            aproximada = not saida_em
            saida_em = saida_em or _para_data(dados.get("DATAULTALTERACAO"))
            if saida_em and inicio <= saida_em <= fim:
                lista.append((emp, dados, saida_em, aproximada))
    escopo = {e for e, _, _, _ in lista}
    nomes_emp = dict(Empresa.objects.filter(codigo__in=escopo).values_list("codigo", "nome"))
    ultimo = _ultimos_asos(escopo)
    saida = []
    for emp, dados, inativacao, aproximada in lista:
        codigo = str(dados.get("CODIGO"))
        dia, tipo = ultimo.get((emp, codigo), (None, ""))
        saida.append({"empresa_codigo": emp, "empresa": nomes_emp.get(emp, emp), "funcionario_codigo": codigo,
                      "unidade": dados.get("NOMEUNIDADE") or "", "unidade_codigo": str(dados.get("CODIGOUNIDADE") or ""),
                      "nome": dados.get("NOME") or "",
                      "admissao": _para_data(dados.get("DATA_ADMISSAO")), "situacao": situacao(dados), "inativacao": inativacao,
                      "inativacao_aproximada": aproximada, "ultimo_exame": dia, "tipo_ultimo_exame": tipo})
    return _ordenar(saida)


def vidas_da_contagem(empresas, restricoes, mes):
    """
    Método da contagem: os funcionários da contagem de vidas do mês (a base do faturamento), no mesmo formato de
    funcionarios_ativos. Vem vazio se a contagem do mês ainda não foi sincronizada.
    """
    restricoes = restricoes or {}
    linhas = []
    for v in ContagemVida.objects.filter(mes=mes, empresa_codigo__in=list(empresas) + list(restricoes)):
        if v.empresa_codigo in restricoes and v.unidade_codigo not in restricoes[v.empresa_codigo]:
            continue
        linhas.append(v)
    escopo = {v.empresa_codigo for v in linhas}
    nomes_emp = dict(Empresa.objects.filter(codigo__in=escopo).values_list("codigo", "nome"))
    ultimo = _ultimos_asos(escopo)
    saida = []
    for v in linhas:
        dia, tipo = ultimo.get((v.empresa_codigo, v.funcionario_codigo), (None, ""))
        saida.append({"empresa_codigo": v.empresa_codigo, "empresa": nomes_emp.get(v.empresa_codigo, v.empresa_codigo),
                      "funcionario_codigo": v.funcionario_codigo, "unidade": v.unidade_nome, "unidade_codigo": v.unidade_codigo, "nome": v.nome,
                      "admissao": v.data_admissao, "situacao": v.situacao or "Sem situação", "inativacao": v.data_inativacao,
                      "ultimo_exame": dia, "tipo_ultimo_exame": tipo})
    return _ordenar(saida)


def painel_vidas(empresas, inicio, fim, restricoes=None, situacoes=None):
    """Vidas por situação, admitidos × inativados no período e alertas de cadastro, por empresa (ou por unidade)."""
    restricoes = restricoes or {}
    situacoes = [s for s in (situacoes or PADRAO) if s in SITUACOES] or PADRAO
    todas = list(empresas) + list(restricoes)
    por_unidade = len(todas) == 1
    lista = cadastros(empresas, restricoes)
    nomes_emp = dict(Empresa.objects.filter(codigo__in=todas).values_list("codigo", "nome"))
    tipos = {e["codigo"]: e for e in Empresa.objects.filter(codigo__in=todas).values("codigo", "nome", "tipo")}
    nomes_un = {(e, c): n for e, c, n in Unidade.objects.filter(empresa_codigo__in=todas).values_list("empresa_codigo", "codigo", "nome")}

    def grupo(emp, dados):
        if not por_unidade:
            return emp
        return str(dados.get("CODIGOUNIDADE") or "")

    meses, cursor = [], inicio.replace(day=1)
    while cursor <= fim:
        meses.append(cursor)
        cursor = somar_meses(cursor, 1)
    por_situacao, por_grupo = Counter(), defaultdict(Counter)
    admitidos, inativados = Counter(), Counter()
    for emp, dados in lista:
        s, g = situacao(dados), grupo(emp, dados)
        por_situacao[s] += 1
        por_grupo[g][s] += 1
        admissao = _para_data(dados.get("DATA_ADMISSAO"))
        if admissao and inicio <= admissao <= fim:
            admitidos[admissao.strftime("%Y-%m")] += 1
            por_grupo[g]["admitidos"] += 1
        if s == "Inativo":
            saida = _para_data(dados.get("DATA_DEMISSAO")) or _para_data(dados.get("DATAULTALTERACAO"))
            if saida and inicio <= saida <= fim:
                inativados[saida.strftime("%Y-%m")] += 1
                por_grupo[g]["inativados"] += 1

    dup = duplicados(empresas, restricoes, lista)
    dup_por_grupo = Counter()
    for d in dup:
        if por_unidade:
            for c in {x["unidade"] for x in d["cadastros"]}:
                dup_por_grupo[c] += 1
        else:
            dup_por_grupo[d["empresa_codigo"]] += 1
    varias, pares = em_varias_empresas(lista) if not por_unidade else ([], [])

    def nome_grupo(g):
        if por_unidade:
            return nomes_un.get((todas[0], g), "Sem unidade" if not g else f"Unidade {g}")
        return nomes_emp.get(g, g)

    linhas = []
    for g, c in por_grupo.items():
        nome = nome_grupo(g)
        vidas = sum(c[s] for s in situacoes)
        if not vidas and not c["admitidos"] and not c["inativados"]:
            continue
        linhas.append({"codigo": g, "nome": nome, "vidas": vidas, **{s: c[s] for s in SITUACOES},
                       "tipo": "" if por_unidade else TIPOS_EMPRESA[tipo_da_empresa(tipos.get(g, {"nome": nome, "tipo": ""}))],
                       "admitidos": c["admitidos"], "inativados": c["inativados"], "saldo": c["admitidos"] - c["inativados"],
                       "duplicados": dup_por_grupo[nome if por_unidade else g]})
    linhas.sort(key=lambda l: (-l["vidas"], l["nome"]))
    total_adm, total_inat = sum(admitidos.values()), sum(inativados.values())
    return {
        "inicio": inicio, "fim": fim, "agrupamento": "unidade" if por_unidade else "empresa",
        "situacoes_todas": SITUACOES, "situacoes": situacoes,
        "indicadores": {"vidas": sum(por_situacao[s] for s in situacoes), "por_situacao": {s: por_situacao[s] for s in SITUACOES},
                        "admitidos": total_adm, "inativados": total_inat, "saldo": total_adm - total_inat,
                        "empresas": len({e for e, d in lista if situacao(d) in situacoes})},
        "por_mes": [{"mes": m.strftime("%Y-%m"), "rotulo": mes_curto(m), "admitidos": admitidos[m.strftime("%Y-%m")],
                     "inativados": inativados[m.strftime("%Y-%m")]} for m in meses],
        "linhas": linhas,
        "alertas": {"duplicados": dup, "varias_empresas": varias, "pares": pares},
    }
