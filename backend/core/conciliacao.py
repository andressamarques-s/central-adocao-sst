"""
Conciliação de vidas ativas: SOC x relação recebida da Contabilidade (planilha enviada na tela).

- Compara por nome (sem acento, maiúsculo, sem pontuação, espaços normalizados). 
- A empresa da planilha (código/nome da entidade) não entra no cruzamento: só o nome do colaborador.
- Escopo principal: vidas do SOC que não constam na Contabilidade. Dois métodos de medir as vidas do SOC:
  o cadastro atual (situações da tela de Vidas) e a contagem do mês (Exporta Dados 222914, base do faturamento).
- Exame na competência: quem está no SOC e fora da planilha mas fez exame no mês pode ser faturado como avulso.
- Sentido inverso (na Contabilidade, fora do SOC) fica separado.
- A planilha da Contabilidade não é gravada: é lida na hora, a cada análise.
"""
import csv
import difflib
import io
import re
from collections import Counter, defaultdict
from datetime import date

from .unidades import nome_busca
from .vidas import situacao

COLUNAS_NOME = ("NOME", "NOME DO COLABORADOR", "COLABORADOR", "FUNCIONARIO", "NOME DO FUNCIONARIO", "NOME FUNCIONARIO",
                "EMPREGADO", "NOME DO EMPREGADO", "NOME EMPREGADO", "NOME COMPLETO")
LINHAS_DE_CABECALHO = 20
PARECIDO = 0.9  # semelhança mínima para sugerir "possível grafia diferente"
# Grafia parecida: nomes que diferem por erro de digitação (até MAX_LETRAS letras e semelhança mínima) são a mesma pessoa e conferem
MAX_LETRAS = 2
PARECIDO_PAR = 0.95

# Exame avulso (ativo no SOC, fora da planilha, com exame na janela): cobra-se só o exame. Pelo tipo do exame mais recente:
# grupo "a" mantém a vida ativa; qualquer outro tipo (Demissional, Mudança de função, desconhecido...) segue como divergência.
# Fica em um só lugar: para mudar o que mantém a vida ativa, edite esta lista (a comparação ignora acento e maiúsculas).
TIPOS_MANTER_ATIVA = ("Admissional", "Periódico", "Retorno ao trabalho", "Monitoração pontual")
TIPOS_CONHECIDOS = TIPOS_MANTER_ATIVA + ("Demissional", "Mudança de função")


class PlanilhaInvalida(ValueError):
    pass


def _chave(nome):
    """Nome sem acento, em maiúsculas, sem pontuação (D'Luca = DLuca; Ana-Maria = Ana Maria) e com espaços normalizados."""
    texto = re.sub(r"['’`´.,;:]", "", nome_busca(nome or ""))
    return re.sub(r"[\s\-_/]+", " ", texto).strip()


def _letras_de_diferenca(a, b):
    """Distância de edição (inserir, apagar ou trocar uma letra)."""
    anterior = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        atual = [i]
        for j, y in enumerate(b, 1):
            atual.append(min(anterior[j] + 1, atual[j - 1] + 1, anterior[j - 1] + (x != y)))
        anterior = atual
    return anterior[-1]


def parear_grafias(da_contabilidade, do_soc):
    """
    Pares de nomes quase iguais: [(chave na Contabilidade, chave no SOC, semelhança)]. Só entram pares únicos: cada nome tem um
    único parecido do outro lado (se houver dois candidatos, nenhum é juntado, pois pode ser outra pessoa).
    "da_contabilidade" e "do_soc" = chaves de nomes que não acharam par exato.
    """
    por_tamanho = defaultdict(list)
    for m in do_soc:
        por_tamanho[len(m)].append(m)
    candidatos, reverso = {}, defaultdict(list)
    for k in da_contabilidade:
        perto = [m for t in range(len(k) - MAX_LETRAS, len(k) + MAX_LETRAS + 1) for m in por_tamanho.get(t, ())]
        achados = [m for m in difflib.get_close_matches(k, perto, n=3, cutoff=PARECIDO_PAR) if _letras_de_diferenca(k, m) <= MAX_LETRAS]
        if achados:
            candidatos[k] = achados
            for m in achados:
                reverso[m].append(k)
    return [(k, m[0], round(difflib.SequenceMatcher(None, k, m[0]).ratio(), 3)) for k, m in candidatos.items()
            if len(m) == 1 and len(reverso[m[0]]) == 1]


def _achar_colunas(linhas):
    """
    (índice do cabeçalho, coluna do nome, coluna do CPF ou None, coluna da empresa ou None) na primeira linha que parece
    cabeçalho. A empresa (ex.: "Nome entidade") só serve para agrupar o sentido inverso: não entra no cruzamento.
    """
    for i, linha in enumerate(linhas[:LINHAS_DE_CABECALHO]):
        textos = [re.sub(r"\s+", " ", nome_busca(str(c or ""))).strip() for c in linha]
        coluna = next((j for j, t in enumerate(textos) if t in COLUNAS_NOME), None)
        if coluna is None:  # "Nome da empresa/entidade" não é o nome do colaborador
            coluna = next((j for j, t in enumerate(textos) if t.startswith("NOME") and "EMPRESA" not in t and "ENTIDADE" not in t), None)
        if coluna is not None:
            cpf = next((j for j, t in enumerate(textos) if "CPF" in t), None)
            empresa = next((j for j, t in enumerate(textos) if t in ("NOME ENTIDADE", "NOME DA ENTIDADE", "NOME EMPRESA", "NOME DA EMPRESA")), None)
            if empresa is None:
                empresa = next((j for j, t in enumerate(textos) if t in ("ENTIDADE", "EMPRESA")), None)
            return i, coluna, cpf, empresa
    return None


def _celula(linha, coluna):
    if coluna is None or coluna >= len(linha) or linha[coluna] is None:
        return ""
    texto = str(linha[coluna]).strip()
    return texto[:-2] if re.fullmatch(r"\d+\.0", texto) else texto  # código lido como número: 142141.0


def _linhas_do_arquivo(arquivo):
    """[(nome da aba, [linhas])] de um .xlsx ou .csv."""
    nome = (getattr(arquivo, "name", "") or "").lower()
    conteudo = arquivo.read()
    if nome.endswith(".csv"):
        try:
            texto = conteudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = conteudo.decode("latin-1")
        dialeto = csv.Sniffer().sniff(texto[:4096], delimiters=";,\t") if texto.strip() else csv.excel
        return [("CSV", list(csv.reader(io.StringIO(texto), dialeto)))]
    if not nome.endswith((".xlsx", ".xlsm")):
        raise PlanilhaInvalida("Envie a planilha em Excel (.xlsx) ou CSV")
    from openpyxl import load_workbook
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except Exception:
        raise PlanilhaInvalida("Não consegui abrir o arquivo: confira se é um .xlsx válido")
    for aba in livro.worksheets:
        aba.reset_dimensions()  # exportações do SOC trazem a dimensão errada e o modo leitura pararia na 1ª linha
    return [(aba.title, [list(l) for l in aba.iter_rows(values_only=True)]) for aba in livro.worksheets]


def ler_planilha(arquivo):
    """
    Lê todas as abas que tenham uma coluna de nome: ({"nome", "cpf", "aba", "empresa"}, [abas ignoradas]).
    Só o nome do colaborador entra na comparação: a empresa/entidade da planilha só agrupa o sentido inverso.
    """
    pessoas, ignoradas = [], []
    for aba, linhas in _linhas_do_arquivo(arquivo):
        achado = _achar_colunas(linhas)
        if not achado:
            ignoradas.append(aba)
            continue
        cabecalho, coluna, coluna_cpf, coluna_empresa = achado
        for linha in linhas[cabecalho + 1:]:
            nome = _celula(linha, coluna)
            if not nome or _chave(nome) in COLUNAS_NOME:  # a listagem repete o cabeçalho a cada empresa
                continue
            pessoas.append({"nome": nome, "cpf": _celula(linha, coluna_cpf), "aba": aba, "empresa": _celula(linha, coluna_empresa)})
    if not pessoas:
        raise PlanilhaInvalida('Não encontrei uma coluna de nome (ex.: "Nome", "Colaborador", "Funcionário") com registros na planilha')
    return pessoas, ignoradas


def janela_do_soc(mes):
    """Período da competência no SOC: do dia 25 do mês anterior ao dia 25 do mês (ex.: 09/2026 = 25/08 a 25/09)."""
    anterior = date(mes.year - 1, 12, 25) if mes.month == 1 else date(mes.year, mes.month - 1, 25)
    return anterior, date(mes.year, mes.month, 25)


def inativos_hoje(lista):
    """{(empresa, funcionário)} dos cadastros que hoje estão inativos no SOC."""
    return {(emp, str(dados.get("CODIGO"))) for emp, dados in lista if situacao(dados) == "Inativo"}


def conciliar(pessoas, vidas, exames=None, competencia=None, inativos_fora=None, admitidos_depois=None, ativos_fora=None,
              ja_inativos=None):
    """
    Compara a relação da Contabilidade com as vidas do SOC (de qualquer método: cadastro atual ou contagem),
    só pelo nome. "exames" = {(empresa, funcionário): (data, tipo)} dos exames da competência.
    "competencia" = (início, fim) da janela do SOC (ver janela_do_soc); "inativos_fora" = {nome: data de inativação ou
    None} dos inativos do SOC, que explicam quem está na planilha e não nas vidas do SOC; "admitidos_depois" =
    {nome: data de admissão} de quem foi admitido depois do fim da janela (entra na competência seguinte); "ativos_fora" =
    {nome: (admissão, empresa, unidade, última alteração)} de quem tem cadastro ativo no SOC (ver ativos_do_soc): se a pessoa da planilha não está
    na contagem mas tem cadastro ativo, ela está ativa (categoria "ativos_fora_contagem"), não inativa.
    "ja_inativos" = ver inativos_hoje: quem diverge e já está inativo (na contagem ou no cadastro de hoje) leva
    "ja_inativa": continua cobrado nesta competência, mas não há o que inativar.
    Devolve {"avisar", "avulso", "inversos", "conferem", "inativados", "totais"}:
    - avisar: no SOC, fora da planilha e sem exame na competência (instituição avisada; inativação, salvo justificativa);
    - avulso: no SOC, fora da planilha, mas com exame na competência (faturar o exame como avulso);
    - inversos: na planilha, fora do SOC (separado, não é o escopo principal);
    - inativados: conferem com a planilha e constam como inativos no SOC (com a data de inativação).
    """
    exames, inativos_fora, admitidos_depois, ativos_fora = exames or {}, inativos_fora or {}, admitidos_depois or {}, ativos_fora or {}
    ja_inativos = ja_inativos or set()
    contabilidade = defaultdict(list)
    for p in pessoas:
        contabilidade[_chave(p["nome"])].append(p)
    soc = defaultdict(list)
    for v in vidas:
        soc[_chave(v["nome"])].append(v)

    divergentes = []
    for chave, itens in soc.items():
        na_contabilidade = len(contabilidade.get(chave, []))
        if na_contabilidade >= len(itens):
            continue
        # Homônimos/duplicados: aponta só os que passam do que a Contabilidade informou (os mais recentes por admissão)
        itens = sorted(itens, key=lambda f: (f["admissao"] is None, f["admissao"] or date.min))
        for f in itens[na_contabilidade:]:
            obs = (f"Nome repetido: {len(itens)} cadastros no SOC ({_onde(itens)}) e {na_contabilidade} na Contabilidade (conferir duplicidade ou homônimo)"
                   if na_contabilidade else "")
            ja_inativa = f["situacao"] == "Inativo" or (f["empresa_codigo"], f["funcionario_codigo"]) in ja_inativos
            divergentes.append({**f, "observacao": obs, "ja_inativa": ja_inativa})

    sem_par_soc = [c for c in contabilidade if c not in soc]
    # Grafia parecida (erro de digitação): um nome só do SOC e um só da Contabilidade, quase iguais, são a mesma pessoa e conferem.
    # Só entra quem a Contabilidade teria como "não encontrado" (não é inativo nem admitido depois) e quem tem um único cadastro no SOC.
    so_contab = [k for k in sem_par_soc if len(contabilidade[k]) == 1 and not (k in inativos_fora and k not in ativos_fora) and k not in admitidos_depois]
    so_soc = {_chave(d["nome"]): d for d in divergentes if not d["observacao"] and len(soc[_chave(d["nome"])]) == 1}
    grafia_parecida, tirar_soc, tirar_contab = [], set(), set()
    for k, m, semelhanca in parear_grafias(so_contab, list(so_soc)):
        v, pessoa = so_soc[m], contabilidade[k][0]
        grafia_parecida.append({"nome_soc": v["nome"], "nome_contabilidade": pessoa["nome"], "empresa": v["empresa"], "empresa_codigo": v["empresa_codigo"],
                                "unidade": v.get("unidade") or "", "unidade_codigo": v.get("unidade_codigo") or "", "funcionario_codigo": v["funcionario_codigo"],
                                "aba": pessoa["aba"], "semelhanca": semelhanca, "situacao": v["situacao"]})
        tirar_soc.add((v["empresa_codigo"], v["funcionario_codigo"]))
        tirar_contab.add(k)
    divergentes = [d for d in divergentes if (d["empresa_codigo"], d["funcionario_codigo"]) not in tirar_soc]
    sem_par_soc = [c for c in sem_par_soc if c not in tirar_contab]
    grafia_parecida.sort(key=lambda g: (g["empresa"], _chave(g["nome_soc"])))
    # Possível grafia diferente: o nome do SOC divergente é quase igual a um da Contabilidade que não achou par
    for d in divergentes:
        parecido = difflib.get_close_matches(_chave(d["nome"]), sem_par_soc, n=1, cutoff=PARECIDO)
        if parecido and not d["observacao"]:
            d["observacao"] = f"Possível grafia diferente na Contabilidade: {contabilidade[parecido[0]][0]['nome']}"
    avisar, avulso = [], []
    for d in divergentes:
        exame = exames.get((d["empresa_codigo"], d["funcionario_codigo"]))
        if exame:
            tipo = _chave(exame[1])
            manter = tipo in {_chave(t) for t in TIPOS_MANTER_ATIVA}
            desconhecido = tipo not in {_chave(t) for t in TIPOS_CONHECIDOS}
            acao = "Cobrar o exame avulso e manter a vida ativa" if manter else "Cobrar o exame avulso e inativar"
            obs = d["observacao"]
            if desconhecido:
                obs = (obs + "; " if obs else "") + f"Tipo de exame não reconhecido ({exame[1]}): revisar"
            avulso.append({**d, "exame_competencia": exame[0], "tipo_exame_competencia": exame[1], "acao": acao,
                           "grupo": "a" if manter else "b", "tipo_desconhecido": desconhecido, "observacao": obs})
        else:
            acao = "Já inativa no SOC: nada a inativar" if d["ja_inativa"] else "Avisar a instituição (inativar, salvo justificativa)"
            avisar.append({**d, "exame_competencia": None, "tipo_exame_competencia": "", "acao": acao})

    apontados = {(d["empresa_codigo"], d["funcionario_codigo"]) for d in divergentes}
    conferem = [v for v in vidas if (v["empresa_codigo"], v["funcionario_codigo"]) not in apontados]
    inversos, inativos_fora_competencia, fora_janela, ativos_fora_contagem = [], [], [], []
    for chave in sem_par_soc:
        for p in contabilidade[chave]:
            item = {"nome": p["nome"], "cpf": p["cpf"], "aba": p["aba"], "empresa": p.get("empresa", ""), "observacao": _observacao_inativo(chave, inativos_fora, competencia)}
            if chave in admitidos_depois:
                item["observacao"] = (f"Admitido no SOC em {admitidos_depois[chave]:%d/%m/%Y}, depois do fechamento da contagem "
                                      f"({competencia[1]:%d/%m/%Y}): entra na competência seguinte" if competencia else "Admitido depois do fechamento da contagem")
                fora_janela.append(item)
            elif chave in ativos_fora:
                item["observacao"] = _observacao_ativo(chave, ativos_fora, competencia)
                ativos_fora_contagem.append(item)
            elif chave in inativos_fora:
                inativos_fora_competencia.append(item)
            else:
                inversos.append(item)
    for chave, itens in contabilidade.items():
        if chave in soc and len(itens) > len(soc[chave]):  # a Contabilidade tem mais "João Silva" do que o SOC
            for p in itens[len(soc[chave]):]:
                inversos.append({"nome": p["nome"], "cpf": p["cpf"], "aba": p["aba"], "empresa": p.get("empresa", ""),
                                 "observacao": f"Nome repetido: {len(itens)} na Contabilidade e {len(soc[chave])} no SOC ({_onde(soc[chave])})"})
    inversos.sort(key=lambda x: _chave(x["nome"]))
    inativos_fora_competencia.sort(key=lambda x: _chave(x["nome"]))
    fora_janela.sort(key=lambda x: _chave(x["nome"]))
    ativos_fora_contagem.sort(key=lambda x: _chave(x["nome"]))
    inativados = []
    for v in conferem:
        if v["situacao"] != "Inativo":
            continue
        dentro = competencia and v.get("inativacao") and competencia[0] <= v["inativacao"] <= competencia[1]
        obs = "Inativado dentro da competência: esteve ativo no mês" if dentro else "Inativado antes da competência, ainda na contagem do SOC"
        if v.get("inativacao_aproximada"):
            obs += " (data aproximada: última alteração do cadastro)"
        inativados.append({**v, "observacao": obs})
    return {
        "avisar": avisar, "avulso": avulso, "inversos": inversos, "inativos_fora": inativos_fora_competencia, "fora_janela": fora_janela, "ativos_fora_contagem": ativos_fora_contagem, "conferem": conferem, "inativados": inativados,
        "grafia_parecida": grafia_parecida,
        "totais": {"conferem": len(conferem), "soc": len(vidas), "contabilidade": len(pessoas), "diferenca": len(vidas) - len(pessoas),
                   "avisar": len(avisar), "avulso": len(avulso),
                   "avisar_ja_inativas": sum(1 for d in avisar if d["ja_inativa"]),
                   "avisar_serao_inativadas": sum(1 for d in avisar if not d["ja_inativa"]),
                   "avulso_manter": sum(1 for d in avulso if d["grupo"] == "a"), "avulso_inativar": sum(1 for d in avulso if d["grupo"] == "b"), "inversos": len(inversos), "inativos_fora": len(inativos_fora_competencia), "fora_janela": len(fora_janela), "ativos_fora_contagem": len(ativos_fora_contagem),
                   "inativados": len(inativados), "grafia_parecida": len(grafia_parecida)},
    }


REPETIDO = "Nomes repetidos (conferir)"


def _repetido_da_conciliacao(d):
    """Divergência com nome repetido, pela regra da Conciliação (a observação "Nome repetido": a Contabilidade tem o nome, mas menos vezes)."""
    return "nome repetido" in (d.get("observacao") or "").lower()


def comparar_competencias(pessoas, vidas_a, vidas_b, exames_a=None, janela_a=None, inativos_fora=None, admitidos_depois=None, ativos_fora=None):
    """
    Compara a Contabilidade (planilha, só nomes) com as contagens do SOC de dois meses: o mês da planilha (A) e o mês comparado (B).
    Nada é gravado.
    - "a": Contabilidade x SOC do mês da planilha, a conciliação normal (mesmas regras da tela do mês, janela de 25 a 25 de A);
    - "b": a mesma Contabilidade x SOC do mês comparado, só como foto (sem exame, sem janela, sem ação);
    - movimentação SOC x SOC: novos na contagem, saíram da contagem e inativados (continuam cobrados, já como Inativo). Nomes com mais de
      um cadastro em A ou em B ficam à parte (podem ser homônimos ou a mesma pessoa duplicada) e não contam como novo nem como saída;
    - acompanhamento: o que aconteceu em B com cada divergência de A. "Repetido" aqui é o mesmo da Conciliação (observação "Nome repetido"),
      para o total bater com a tela do mês e com os e-mails. Nos demais, o status em B é: algum cadastro ativo = continua cobrada;
      todos inativos = já inativa; nenhum = saiu.
    "ajuste_repetidos" fecha a conta: vidas de A + novos - saíram + ajuste = vidas de B.
    """
    a = conciliar(pessoas, vidas_a, exames_a, janela_a, inativos_fora, admitidos_depois, ativos_fora)
    b = conciliar(pessoas, vidas_b)
    por_a, por_b = defaultdict(list), defaultdict(list)
    for v in vidas_a:
        por_a[_chave(v["nome"])].append(v)
    for v in vidas_b:
        por_b[_chave(v["nome"])].append(v)
    repetidas = {k for k in set(por_a) | set(por_b) if len(por_a.get(k, ())) > 1 or len(por_b.get(k, ())) > 1}

    def item(v, **extra):
        return {"nome": v["nome"], "empresa": v["empresa"], "unidade": v.get("unidade") or "", **extra}

    entraram = [item(v[0]) for k, v in por_b.items() if k not in por_a and k not in repetidas]
    sairam = [item(v[0]) for k, v in por_a.items() if k not in por_b and k not in repetidas]
    inativados = [item(v[0], inativacao=v[0].get("inativacao")) for k, v in por_b.items()
                  if k in por_a and k not in repetidas and v[0]["situacao"] == "Inativo" and por_a[k][0]["situacao"] != "Inativo"]
    lista_repetidos = [{"nome": (por_a.get(k) or por_b[k])[0]["nome"],
                        "empresa": "; ".join(sorted({v["empresa"] for v in por_a.get(k, []) + por_b.get(k, [])})),
                        "em_a": len(por_a.get(k, ())), "em_b": len(por_b.get(k, ())), "observacao": REPETIDO} for k in repetidas]
    ajuste_repetidos = sum(len(por_b.get(k, ())) - len(por_a.get(k, ())) for k in repetidas)

    acompanhamento = []
    for tipo, d in [("Sem retorno", d) for d in a["avisar"]] + [("Exame avulso", d) for d in a["avulso"]]:
        k = _chave(d["nome"])
        if _repetido_da_conciliacao(d):
            situacao_b = "repetido"
        elif not por_b.get(k):
            situacao_b = "saiu"
        else:
            situacao_b = "continua" if any(v["situacao"] != "Inativo" for v in por_b[k]) else "inativo"
        acompanhamento.append({"nome": d["nome"], "empresa": d["empresa"], "unidade": d.get("unidade") or "",
                               "tipo": tipo, "situacao_b": situacao_b, "amplo": k in repetidas})

    nomes = sorted({v["empresa"] for v in vidas_a + vidas_b})
    conta = lambda lista, e: sum(1 for x in lista if x["empresa"] == e)
    por_empresa = []
    for e in nomes:
        va, vb = conta(vidas_a, e), conta(vidas_b, e)
        da_empresa = Counter(x["situacao_b"] for x in acompanhamento if x["empresa"] == e)
        novos, saidas = conta(entraram, e), conta(sairam, e)
        # "ajuste" fecha a conta da empresa (vidas de A + novos - saíram + ajuste = vidas de B): nomes repetidos e, em poucos casos,
        # quem trocou de empresa entre os meses (some zero no total geral)
        por_empresa.append({"empresa": e, "vidas_a": va, "vidas_b": vb, "diferenca": vb - va,
                            "divergencias_a": sum(da_empresa.values()), "continuam_em_b": da_empresa["continua"], "inativas_em_b": da_empresa["inativo"],
                            "saiu_em_b": da_empresa["saiu"], "repetidas_em_b": da_empresa["repetido"],
                            "entraram": novos, "sairam": saidas, "inativados": conta(inativados, e), "ajuste": vb - va - (novos - saidas)})
    situacoes = Counter(x["situacao_b"] for x in acompanhamento)
    repetidas_div = [x for x in acompanhamento if x["situacao_b"] == "repetido"]
    return {
        "a": a, "b": b, "entraram": entraram, "sairam": sairam, "inativados": inativados, "repetidos": lista_repetidos,
        "acompanhamento": acompanhamento, "por_empresa": por_empresa,
        "totais": {"vidas_a": len(vidas_a), "vidas_b": len(vidas_b), "diferenca": len(vidas_b) - len(vidas_a), "planilha": len(pessoas),
                   "entraram": len(entraram), "sairam": len(sairam), "inativados": len(inativados), "repetidos": len(lista_repetidos),
                   "ajuste_repetidos": ajuste_repetidos,
                   "divergencias_a": len(acompanhamento), "divergencias_sem_retorno": len(a["avisar"]), "divergencias_avulso": len(a["avulso"]),
                   "continuam_em_b": situacoes["continua"], "inativas_em_b": situacoes["inativo"], "saiu_em_b": situacoes["saiu"],
                   "repetidas_em_b": len(repetidas_div), "repetidas_nomes": len({_chave(x["nome"]) for x in repetidas_div}),
                   "repetidas_amplo": sum(1 for x in acompanhamento if x["amplo"]),
                   "saiu_em_b_repetidas": sum(1 for x in acompanhamento if x["situacao_b"] == "saiu" and x["amplo"]),
                   "para_email": len(acompanhamento) - len(repetidas_div)},
    }


def inativos_do_soc(lista, mes):
    """
    {nome (chave): data de inativação ou None} dos inativos do cadastro, para explicar a planilha que cita quem o SOC já
    inativou. A data vem da contagem do mês (quando sincronizada) ou da demissão; sem elas, da última alteração do
    cadastro (aproximada). Devolve {nome: (data ou None, aproximada)}.
    """
    from .adocao import _para_data
    from .models import ContagemVida
    datas = {(e, f): d for e, f, d in ContagemVida.objects.filter(mes=mes, situacao="Inativo", data_inativacao__isnull=False)
             .values_list("empresa_codigo", "funcionario_codigo", "data_inativacao")}
    saida = {}
    for emp, dados in lista:
        if situacao(dados) != "Inativo":
            continue
        dia = datas.get((emp, str(dados.get("CODIGO")))) or _para_data(dados.get("DATA_DEMISSAO"))
        aproximada = not dia
        dia = dia or _para_data(dados.get("DATAULTALTERACAO"))
        chave = _chave(dados.get("NOME"))
        if chave not in saida or (dia and (saida[chave][0] is None or dia > saida[chave][0])):
            saida[chave] = (dia, aproximada)
    return saida


def ativos_do_soc(lista):
    """
    {nome (chave): (data de admissão, empresa, unidade, última alteração do cadastro)} de quem tem algum cadastro ATIVO no SOC
    (qualquer situação que não seja Inativo). Quem tem mais de um cadastro e um deles está ativo está ativa, não inativa.
    Vale o cadastro admitido por último.
    """
    from .adocao import _para_data
    from .models import Empresa
    nomes_emp = dict(Empresa.objects.values_list("codigo", "nome"))
    saida = {}
    for emp, dados in lista:
        if situacao(dados) == "Inativo":
            continue
        chave = _chave(dados.get("NOME"))
        admissao = _para_data(dados.get("DATA_ADMISSAO"))
        atual = saida.get(chave)
        if atual is None or (admissao and (atual[0] is None or admissao > atual[0])):
            saida[chave] = (admissao, nomes_emp.get(emp, emp), dados.get("NOMEUNIDADE") or "", _para_data(dados.get("DATAULTALTERACAO")))
    return saida


def _observacao_ativo(chave, ativos_fora, competencia=None):
    admissao, empresa, unidade, alteracao = ativos_fora[chave]
    onde = f"{empresa} / {unidade}" if unidade else empresa
    quando = f", admitido em {admissao:%d/%m/%Y}" if admissao else ""
    contagem = f"da contagem de {competencia[1]:%m/%Y}" if competencia else "da contagem do mês"
    obs = f"Ativa no SOC (cadastro ativo em {onde}{quando}), mas fora {contagem}"
    # A última alteração dentro da competência é um indício (qualquer edição a muda): pode ter sido reativada e entra na do mês seguinte
    if competencia and alteracao and competencia[0] <= alteracao <= competencia[1]:
        obs += f"; cadastro alterado em {alteracao:%d/%m/%Y}, dentro da competência"
    return obs


def _onde(itens, limite=3):
    """Empresas (e unidades) dos cadastros do SOC, para a observação de nome repetido."""
    locais = sorted({f"{i['empresa']} / {i['unidade']}" if i.get("unidade") else i["empresa"] for i in itens})
    return "; ".join(locais[:limite]) + (f" e mais {len(locais) - limite}" if len(locais) > limite else "")


def _observacao_inativo(chave, inativos_fora, janela=None):
    """
    Por que alguém da planilha não está nas vidas do SOC: inativo no SOC (com a data, quando houver) ou não encontrado.
    "janela" = (início, fim) da competência no SOC: a data é comparada com ela para dizer onde a inativação caiu.
    """
    if chave not in inativos_fora:
        return "Não encontrado no SOC"
    data, aproximada = inativos_fora[chave]
    if not data:
        return "Inativo no SOC (sem data de inativação)"
    aviso = " (data aproximada: última alteração do cadastro, pode ser bem anterior)" if aproximada else ""
    if not janela:
        return f"Inativo no SOC desde {data:%d/%m/%Y}{aviso}"
    inicio, fim = janela
    periodo = f"{inicio:%d/%m} a {fim:%d/%m/%Y}"
    if data < inicio:
        return f"Inativo no SOC desde {data:%d/%m/%Y}{aviso}: antes do período da competência ({periodo})"
    if data <= fim:
        return f"Inativo no SOC em {data:%d/%m/%Y}{aviso}: dentro do período ({periodo}), mas a contagem do SOC não o listou"
    return f"Inativo no SOC em {data:%d/%m/%Y}{aviso}: depois do fechamento da contagem ({fim:%d/%m/%Y})"


def comparar_metodos(cadastro, contagem, cadastro_atual):
    """
    Quem está num método e não no outro (mesma empresa + código do funcionário), com o porquê.
    "cadastro_atual" = {(empresa, funcionário): dados do SOC} para explicar quem saiu do cadastro depois da contagem.
    """
    chave = lambda v: (v["empresa_codigo"], v["funcionario_codigo"])
    na_contagem, no_cadastro = {chave(v): v for v in contagem}, {chave(v): v for v in cadastro}
    so_cadastro = [{**v, "observacao": "Não está na contagem: cadastrado ou ativado depois dela"} for k, v in no_cadastro.items() if k not in na_contagem]
    so_contagem = []
    for k, v in na_contagem.items():
        if k in no_cadastro:
            continue
        hoje = cadastro_atual.get(k)
        if v["situacao"] == "Inativo":
            obs = f"Inativado em {v['inativacao']:%d/%m/%Y}, ainda dentro da contagem" if v.get("inativacao") else "Inativo, mas dentro da contagem"
        elif hoje:
            obs = f"Hoje consta como {situacao(hoje)} no cadastro (era {v['situacao']} na contagem)"
        else:
            obs = "Sem cadastro de funcionário no SOC"
        so_contagem.append({**v, "observacao": obs})
    return so_cadastro, so_contagem
