"""
Relatório de adoção do SOC de uma ou mais empresas (formato ID-SST 027).

Só entram os módulos que se aplicam a cada empresa (o relatório vai para as empresas: nada de
"não se aplica"). Com várias empresas, o resumo combina os índices em %: amplitude e vitalidade =
média das empresas; alcance = média entre TODAS as unidades ativas (cada unidade pesa igual).
O mesmo HTML aparece na tela e vira PDF pelo Chrome (relatorio_pdf.py).
"""
import base64
from collections import Counter
from functools import lru_cache

from django.conf import settings
from django.template.loader import render_to_string

from .adocao import (DIAS_ATENCAO, DIAS_ATIVO, MODULOS, SO_EMPRESA, TIPOS_EMPRESA, _eventos_por_unidade, alcance,
                     calcular_adocao, calcular_adocao_unidades, descrever_modulos, hoje, percentual_alcance,
                     tipo_da_empresa, classificar, _resumir)
from .implantacao import secao_relatorio as secao_implantacao
from .models import Empresa, Unidade
from .relatorio_detalhe import (DETALHES, SUBTITULOS, contar_vidas, detalhar_modulo, documentacao, numero)
from .unidades import mapa_por_nome

SITUACOES = ("ATIVO", "ATENCAO", "OCIOSO", "SEM MOVIMENTO")
ROTULO = {"ATIVO": "Ativo", "ATENCAO": "Atenção", "OCIOSO": "Inativo", "SEM MOVIMENTO": "Sem registro"}
CLASSE = {"ATIVO": "ativo", "ATENCAO": "atencao", "OCIOSO": "ocioso", "SEM MOVIMENTO": "sem"}
TITULOS = {m["chave"]: m["titulo"] for m in MODULOS}


def data_br(d):
    return d.strftime("%d/%m/%Y") if d else "—"


def pct(valor):
    return f"{round(valor)}%" if valor is not None else "—"


def _selo(situacao):
    return {"rotulo": ROTULO[situacao], "classe": CLASSE[situacao]}


def _local(u):
    return "/".join(p for p in (u.get("cidade"), u.get("uf")) if p)

def _adocao_das_unidades(codigo, da_empresa, inicio, fim, escolhidas):
    """A conta da empresa refeita só com o que é das unidades escolhidas."""
    por_nome = mapa_por_nome(codigo)
    modulos = dict(da_empresa["modulos"])
    for chave in da_empresa["aplicaveis"]:
        eventos = [(data, item) for unidade, data, item in _eventos_por_unidade(chave, codigo, fim, por_nome) or []
                   if str(unidade) in escolhidas]
        resumo = _resumir(eventos, inicio, fim, False)
        dias = (fim - resumo["ultima"]).days if resumo["ultima"] else None
        modulos[chave] = {"situacao": classificar(dias), "ultima": resumo["ultima"], "dias": dias, "qtd": resumo["qtd"]}
    situacoes = [modulos[c]["situacao"] for c in da_empresa["aplicaveis"]]
    return {**da_empresa, "modulos": modulos,
            "amplitude": sum(s != "SEM MOVIMENTO" for s in situacoes),
            "vitalidade": sum(s in ("ATIVO", "ATENCAO") for s in situacoes)}

def _so_escolhidas(calculado, escolhidas):
    """Tira do detalhe o que é da empresa toda ou de outra unidade."""
    novo = dict(calculado)
    novo["resumo"] = []
    novo["distribuicao"] = []
    novo["total"] = []
    if "linhas_prontas" in calculado:
        novo["linhas_prontas"] = []
        for linha in calculado["linhas_prontas"]:
            alcancadas = linha["unidades"] & set(escolhidas)
            if not alcancadas:
                continue
            if linha["unidades"] - set(escolhidas):
                linha = {**linha, "valores": [numero(len(alcancadas)), "Sem dado por unidade", "—", "—"]}
            novo["linhas_prontas"].append(linha)
    else:
        novo["linhas"] = {u: v for u, v in calculado["linhas"].items() if u in escolhidas}
    return novo

def _secao_empresa(cadastro, dados, inicio, fim, escolhidas=None):
    codigo = cadastro["codigo"]
    aplicaveis = dados["aplicaveis"]
    unidades = calcular_adocao_unidades(codigo, inicio, fim, unidades=escolhidas)
    ativas = [u for u in unidades.values() if u["unidade"]["ativa"]]
    vidas = contar_vidas(codigo, inicio, fim)
    if escolhidas is not None:
        vidas["total"] = sum((vidas["por_unidade"][u] for u in escolhidas), Counter())
    por_nome = mapa_por_nome(codigo)
    eventos = {}

    def eventos_do_modulo(chave):
        if chave not in eventos:
            eventos[chave] = _eventos_por_unidade(chave, codigo, fim, por_nome) or []
        return eventos[chave]

    ctx = {"vidas": vidas, "por_nome": por_nome, "eventos": eventos_do_modulo}
    nome_unidade = {c: u["unidade"]["nome"] for c, u in unidades.items()}

    # 5. Módulos utilizados (situação na empresa)
    modulos = sorted(({"chave": c, "titulo": TITULOS[c], **_selo(dados["modulos"][c]["situacao"]),
                       "situacao": dados["modulos"][c]["situacao"],
                       "ultima": data_br(dados["modulos"][c]["ultima"]), "qtd": numero(dados["modulos"][c]["qtd"])}
                      for c in aplicaveis), key=lambda m: SITUACOES.index(m["situacao"]))

    # 7. Detalhamento: primeiro os módulos com registro no período, na ordem do relatório antigo
    detalhe, numero_secao = [], 0
    calculados = {c: detalhar_modulo(c, codigo, inicio, fim, ctx) for c in aplicaveis}
    if escolhidas is not None:
        calculados = {c: _so_escolhidas(d, escolhidas) for c, d in calculados.items()}
    for c in sorted(aplicaveis, key=lambda c: (not _tem_registro(calculados[c]), aplicaveis.index(c))):
        numero_secao += 1
        detalhe.append(_bloco(c, numero_secao, dados["modulos"][c], calculados[c], unidades, nome_unidade))

    # 6. Uso por unidade (cards)
    tipos_exame = calculados.get("exames", {}).get("tipos_por_unidade", {})
    cards, sem_uso = [], []
    for u in sorted(ativas, key=lambda u: (-u["usados_no_periodo"], -u["vitalidade"], u["unidade"]["nome"])):
        cod = u["unidade"]["codigo"]
        v = vidas["por_unidade"].get(cod, Counter())
        vidas_txt = {"vidas": numero(v["vidas"]), "admitidos": numero(v["admitidos"]), "inativados": numero(v["inativados"])}
        if not u["usados_no_periodo"]:
            sem_uso.append({"nome": u["unidade"]["nome"], **vidas_txt})
            continue
        grupos = []
        for situacao in ("ATIVO", "ATENCAO", "OCIOSO"):
            mods = [{"titulo": TITULOS[c], "qtd": numero(u["modulos"][c]["qtd"])}
                    for c in aplicaveis if u["modulos"][c]["situacao"] == situacao]
            if mods:
                grupos.append({**_selo(situacao), "modulos": mods,
                               "tipos_exame": tipos_exame.get(cod) if any(c == "exames" and u["modulos"][c]["situacao"] == situacao
                                                                          for c in aplicaveis) else None})
        cards.append({"nome": u["unidade"]["nome"], "local": _local(u["unidade"]), "alcance": pct(percentual_alcance(u)),
                      **vidas_txt, "grupos": grupos,
                      "sem_movimento": [TITULOS[c] for c in aplicaveis if u["modulos"][c]["situacao"] == "SEM MOVIMENTO"]})

    total_vidas = vidas["total"]
    indice_alcance = alcance(unidades)
    return {
        **cadastro, "tipo": tipo_da_empresa(cadastro), "tipo_rotulo": TIPOS_EMPRESA[tipo_da_empresa(cadastro)],
        "total": dados["total"], "amplitude": dados["amplitude"], "vitalidade": dados["vitalidade"],
        "amplitude_pct": dados["amplitude"] / dados["total"] * 100 if dados["total"] else None,
        "vitalidade_pct": dados["vitalidade"] / dados["total"] * 100 if dados["total"] else None,
        "alcance": indice_alcance, "alcance_txt": pct(indice_alcance),
        "unidades_ativas": len(ativas), "unidades_sem_uso": len(sem_uso),
        "percentuais_unidades": [percentual_alcance(u) for u in ativas],
        "modulos": dados["modulos"], "modulos_lista": modulos,
        "grupos_empresa": [{**_selo(s), "modulos": [m for m in modulos if m["situacao"] == s]} for s in ("ATIVO", "ATENCAO", "OCIOSO")
                           if any(m["situacao"] == s for m in modulos)],
        "sem_movimento": [m["titulo"] for m in modulos if m["situacao"] == "SEM MOVIMENTO"],
        "vidas": {k: total_vidas[k] for k in ("vidas", "ativos", "afastados", "admitidos", "inativados")},
        "vidas_txt": {k: numero(total_vidas[k]) for k in ("vidas", "afastados", "admitidos", "inativados")},
        "cards": cards, "sem_uso": sem_uso, "detalhe": detalhe,
        "documentos": [{**d, "ultimo": data_br(d["ultimo"])} for d in documentacao(codigo, fim, [u["unidade"]["codigo"] for u in ativas],
                                                    {u["unidade"]["codigo"]: u["unidade"]["nome"] for u in ativas}, escolhidas)],
        "tipos_exame": calculados.get("exames", {}).get("resumo", []),
        "implantacao": secao_implantacao(codigo, escolhidas),
    }


def _tem_registro(calculado):
    return bool(calculado.get("linhas") or calculado.get("linhas_prontas"))


def _bloco(chave, numero_secao, situacao_empresa, calculado, unidades, nome_unidade):
    _, indicador, vazio = DETALHES[chave]
    linhas = []
    if "linhas_prontas" in calculado:
        linhas = [{"nome": l["nome"], "valores": l["valores"], **_selo(l["situacao"])} for l in calculado["linhas_prontas"]]
    else:
        for u, valores in calculado["linhas"].items():
            if u and u in unidades:
                sit = unidades[u]["modulos"][chave]["situacao"]
                selo = _selo(sit) if sit in ROTULO else None
                linhas.append({"nome": nome_unidade[u], "valores": valores, **(selo or {"rotulo": "", "classe": ""})})
            else:
                linhas.append({"nome": "Sem unidade identificada", "valores": valores, "rotulo": "", "classe": "",
                               "sem_unidade": True})
        linhas.sort(key=lambda l: (l.get("sem_unidade", False), l["nome"]))
    colunas = [{"rotulo": c.lstrip("~#"), "texto": c[:1] in "~#", "lista": c.startswith("#")} for c in calculado["colunas"]]
    return {
        "chave": chave, "numero": numero_secao, "titulo": TITULOS[chave], "subtitulo": SUBTITULOS.get(chave, ""),
        **_selo(situacao_empresa["situacao"]), "ultima": data_br(situacao_empresa["ultima"]),
        "indicador": indicador, "vazio": vazio, "tem_registro": bool(linhas),
        "resumo": calculado["resumo"], "distribuicao": calculado.get("distribuicao", []),
        "primeira_coluna": calculado.get("primeira_coluna", "Unidade"),
        "colunas": colunas, "linhas": [{**l, "celulas": list(zip(l["valores"], colunas))} for l in linhas],
        "total": list(zip(calculado["total"], colunas)) if len(linhas) > 1 else None,
    }


def montar_relatorio(codigos, inicio, fim, escolhidas=None):
    empresas = {e["codigo"]: e for e in Empresa.objects.filter(codigo__in=list(codigos))
                .values("codigo", "nome", "razao_social", "cnpj", "uf", "tipo")}
    codigos = [c for c in codigos if c in empresas]
    adocao = calcular_adocao(codigos, inicio, fim)
    if escolhidas is not None:
        adocao = {c: _adocao_das_unidades(c, adocao[c], inicio, fim, escolhidas) for c in codigos}

    secoes = [_secao_empresa(empresas[c], adocao[c], inicio, fim, escolhidas) for c in sorted(codigos, key=lambda c: empresas[c]["nome"])]
    percentuais = [p for s in secoes for p in s["percentuais_unidades"]]

    por_modulo = []
    for m in descrever_modulos():
        if m["pendente"]:
            continue
        usam = [c for c in codigos if m["chave"] in adocao[c]["aplicaveis"]]
        contagem = Counter(adocao[c]["modulos"][m["chave"]]["situacao"] for c in usam)
        por_modulo.append({"chave": m["chave"], "titulo": m["titulo"], **{s: contagem[s] for s in SITUACOES},
                           "qtd": sum(adocao[c]["modulos"][m["chave"]]["qtd"] or 0 for c in usam)})

    nomes = []
    if escolhidas is not None:
        nomes = sorted(Unidade.objects.filter(empresa_codigo__in=codigos, codigo__in=escolhidas).values_list("nome", flat=True))

    n = len(secoes)
    amp = [s["amplitude_pct"] for s in secoes if s["amplitude_pct"] is not None]
    vit = [s["vitalidade_pct"] for s in secoes if s["vitalidade_pct"] is not None]
    resumo = {
        "empresas": n,
        "amplitude_media": sum(amp) / len(amp) if amp else None,
        "vitalidade_media": sum(vit) / len(vit) if vit else None,
        "alcance": sum(percentuais) / len(percentuais) if percentuais else None,
        "unidades_ativas": sum(s["unidades_ativas"] for s in secoes),
        "unidades_sem_uso": sum(s["unidades_sem_uso"] for s in secoes),
        "por_modulo": por_modulo,
    }
    resumo.update({"amplitude_txt": pct(resumo["amplitude_media"]), "vitalidade_txt": pct(resumo["vitalidade_media"]),
                   "alcance_txt": pct(resumo["alcance"])})
    for s in secoes:
        s.pop("percentuais_unidades")
    return {
        "inicio": inicio, "fim": fim, "emissao": hoje(), "regua": {"ativo": DIAS_ATIVO, "atencao": DIAS_ATENCAO},
        "cruzado": n > 1, "resumo": resumo, "empresas": secoes, "unidades_escolhidas" : nomes,
    }


# ----------------------------------------------------------------- HTML

@lru_cache(maxsize=1)
def _logo():
    caminho = settings.BASE_DIR.parent / "frontend" / "public" / "imagens" / "logo-demo.png"
    try:
        return "data:image/png;base64," + base64.b64encode(caminho.read_bytes()).decode()
    except OSError:
        return ""


@lru_cache(maxsize=1)
def _fonte():
    caminho = settings.BASE_DIR / "core" / "fontes" / "plus-jakarta-sans-latin.woff2"
    try:
        return "data:font/woff2;base64," + base64.b64encode(caminho.read_bytes()).decode()
    except OSError:
        return ""


def rotulo_rodape(dados):
    if dados["cruzado"]:
        return f"Relatório cruzado · {dados['resumo']['empresas']} empresas"
    return dados["empresas"][0]["nome"] if dados["empresas"] else ""


def renderizar_relatorio(dados, para_pdf=False):
    return render_to_string("relatorio/relatorio.html", {
        **dados, "logo": _logo(), "fonte": _fonte(), "para_pdf": para_pdf,
        "periodo": f"{data_br(dados['inicio'])} a {data_br(dados['fim'])}", "emitido": data_br(dados["emissao"]),
        "rodape": rotulo_rodape(dados), "SO_EMPRESA": SO_EMPRESA,
        # Relatório de uma empresa começa em 3 (1 objetivo, 2 escopo); no cruzado, cada empresa recomeça em 1
        "base": 0 if dados["cruzado"] else 2,
    })
