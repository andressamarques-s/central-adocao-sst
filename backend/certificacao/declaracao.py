"""
Declaração de curso: preenche o modelo PDF (parágrafo, tabela de nome/CPF, data de emissão e assinaturas).

O modelo é o mesmo para todos os cursos; muda só a arte (cor e logo) e o texto. O PDF traz o parágrafo (com a palavra
DECLARA), a linha "Cidade Exemplo - UF ..." e as assinaturas, e NÃO traz a tabela: ela é desenhada na hora com as linhas
necessárias (cabeçalho NOME/CPF + uma linha por pessoa), com as pessoas divididas por igual entre as páginas.
"""
import html
import re
from datetime import date

import pymupdf

from .gerador import BASE, FONTE_NEGRITO, FONTE_REGULAR, LAYOUTS_DIR, MESES, extenso

MARCA_DATA = "Cidade Exemplo - UF"

# Tabela desenhada na página (pontos PDF, página A4)
DIN = {"x0": 95.0, "x_meio": 297.5, "x1": 500.0, "topo": 254.0, "altura_linha": 35.25, "max_pessoas": 10,
       "tamanho": 10.0, "margem": 10.0}

CAMPOS = ("instituicao", "artigo", "curso", "qtd", "qtd_extenso", "horas", "horas_extenso", "quando", "periodo")

TEXTO_LEI_LUCAS = (
    "A <b>Clínica Exemplo SST Ltda</b>, CNPJ 00.000.000/0001-00, localizada na Alameda Júlia da "
    "Costa, 1447, Bigorrilho, Curitiba/PR, DECLARA que {artigo} {instituicao}, formou com aproveitamento satisfatório "
    "<b>{qtd} ({qtd_extenso}) {qtd?colaborador|colaboradores}</b> no curso de <b>{curso}</b> - devidamente avaliados "
    "em conformidade com a Lei Nº 13.722, de 4 de Outubro de 2018 - Lei Lucas - realizado nas dependências da "
    "instituição patrocinadora - no período de <b>{periodo}</b>, com carga horária de <b>{horas} ({horas_extenso}) "
    "{horas?hora|horas}.</b> {qtd?O colaborador citado está apto|Os colaboradores citados estão aptos} a prestar "
    "serviços de primeiros socorros e a conduzir atendimentos emergenciais em ambiente escolar.")

TEXTO_BRIGADA = (
    "A <b>Clínica Exemplo SST Ltda</b>, CNPJ 00.000.000/0001-00, localizada na Alameda Júlia da "
    "Costa, 1447, Bigorrilho, Curitiba/PR, DECLARA que {artigo} {instituicao}, formou com aproveitamento satisfatório "
    "<b>{qtd} ({qtd_extenso}) {qtd?colaborador|colaboradores}</b> no curso de <b>{curso}</b> - devidamente avaliados em "
    "conformidade com Instrução Técnica Nº. 17/2025, ABNT – NBR 14276/2020 e NR 23 - Brigada de Incêndio - realizado "
    "nas dependências da instituição patrocinadora - <b>{quando}</b>, com carga horária de <b>{horas} "
    "({horas_extenso}) {horas?hora|horas}.</b>")


def data_declaracao(d: date) -> str:
    """'08 de Abril de 2025': dia com dois dígitos e mês capitalizado, como no modelo."""
    return f"{d.day:02d} de {MESES[d.month - 1].capitalize()} de {d.year}"


def formatar_cpf(valor) -> str:
    texto = "" if valor is None else str(valor).strip()
    digitos = "".join(ch for ch in texto if ch.isdigit())
    if not digitos or len(digitos) > 11:
        return texto
    d = digitos.zfill(11)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


# ----------------------------------------------------------------- texto

_ALTERNATIVA = re.compile(r"\{(qtd|horas)\?([^{}|]*)\|([^{}|]*)\}")
_CAMPO = re.compile(r"\{(\w+)\}")


def montar_texto(texto: str, *, qtd: int, instituicao: str, artigo: str, curso: str, inicio: date, fim: date,
                 horas: int) -> str:
    """
    Troca os campos {instituicao}, {artigo}, {curso}, {qtd}, {qtd_extenso}, {horas}, {horas_extenso}, {quando}
    ("no dia ..." ou "no período de ... a ...") e {periodo}. {qtd?singular|plural} e {horas?singular|plural}
    escolhem a forma pelo número. <b>...</b> deixa em negrito.
    """
    d1, d2 = data_declaracao(inicio), data_declaracao(fim)
    valores = {
        "instituicao": instituicao, "artigo": artigo, "curso": curso, "qtd": qtd, "qtd_extenso": extenso(qtd).lower(),
        "horas": horas, "horas_extenso": extenso(horas, True).lower(),
        "quando": f"no dia {d1}" if fim == inicio else f"no período de {d1} a {d2}",
        "periodo": d1 if fim == inicio else f"{d1} a {d2}",
    }
    numeros = {"qtd": qtd, "horas": horas}

    def alternativa(m):
        return m.group(2) if numeros[m.group(1)] == 1 else m.group(3)

    def campo(m):
        if m.group(1) not in valores:
            raise ValueError(f"Campo desconhecido no texto: {{{m.group(1)}}}. Campos: " + ", ".join("{%s}" % c for c in CAMPOS))
        return html.escape(str(valores[m.group(1)]), quote=False)

    # artigo em branco ("DECLARA que  Colégio") não deixa espaço duplo
    return re.sub(r" {2,}", " ", _CAMPO.sub(campo, _ALTERNATIVA.sub(alternativa, texto)))


def validar_texto(texto: str) -> None:
    """Levanta ValueError se o texto tiver campo desconhecido."""
    if not texto.strip():
        raise ValueError("Informe o texto da declaração.")
    amostra = date(2026, 1, 1)
    montar_texto(texto, qtd=2, instituicao="x", artigo="o", curso="x", inicio=amostra, fim=amostra, horas=4)


# ----------------------------------------------------------------- leitura do modelo

def analisar_pagina(pag) -> dict:
    """Parágrafo (bloco com DECLARA) e linha da data ("Cidade Exemplo - UF ...") da página."""
    achado = {"paragrafo": None, "data": None}
    for b in pag.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            if "".join(s["text"] for s in ln["spans"]).strip().startswith(MARCA_DATA):
                achado["data"] = ln
        if "DECLARA" in " ".join(s["text"] for ln in b.get("lines", []) for s in ln["spans"]):
            achado["paragrafo"] = b
    return achado


def _estrutura(doc) -> tuple[str, int]:
    """
    Formato do modelo. Devolve ("unica", 0): tudo (parágrafo, data e assinaturas) na 1ª página, que é repetida; a tabela é
    desenhada pelo sistema. Ou ("paginas", n): a 1ª página tem o parágrafo e a tabela, repetida conforme o número de pessoas,
    e a página n (a que tem a linha da data) é a das assinaturas, que vai uma vez no fim.
    """
    infos = [analisar_pagina(p) for p in doc]
    if not infos[0]["paragrafo"]:
        raise ValueError("Não achei o parágrafo da declaração (o texto de exemplo precisa conter a palavra DECLARA).")
    if infos[0]["data"]:
        return "unica", 0
    for i in range(len(doc) - 1, 0, -1):
        if infos[i]["data"] and infos[i]["paragrafo"]:
            return "paginas", i
    raise ValueError(f"Não achei a linha da data. Deixe um texto começando com “{MARCA_DATA}” (ex.: “{MARCA_DATA} 16 de Abril de 2026”).")


def analisar_modelo(caminho) -> None:
    """Confere se o PDF tem o parágrafo e a linha da data. Levanta ValueError dizendo o que falta."""
    with pymupdf.open(caminho) as doc:
        modo, _ = _estrutura(doc)
        if modo == "paginas":
            _geometria_tabela(doc[0])


# ----------------------------------------------------------------- preenchimento

def _cor(valor: int):
    return ((valor >> 16) & 255) / 255, ((valor >> 8) & 255) / 255, (valor & 255) / 255


def _css(tamanho, altura_linha=1.38):
    return ("@font-face{font-family:os;src:url(OpenSans-Regular.ttf)}"
            "@font-face{font-family:os;font-weight:bold;src:url(OpenSans-Bold.ttf)}"
            f"body{{font-family:os;font-size:{tamanho}pt;line-height:{altura_linha};text-align:justify;margin:0}}")


def _arquivo_fontes():
    return pymupdf.Archive(str(BASE / "fonts"))


def _quebrar_nome(fonte, texto, tamanho, largura_max):
    """Quebra o nome em até 2 linhas (como no modelo); reduz a fonte (até 6 pt) se ainda não couber."""
    while True:
        if fonte.text_length(texto, tamanho) <= largura_max:
            return [texto], tamanho
        palavras = texto.split()
        for corte in range(len(palavras) - 1, 0, -1):
            a, b = " ".join(palavras[:corte]), " ".join(palavras[corte:])
            if fonte.text_length(a, tamanho) <= largura_max:
                if fonte.text_length(b, tamanho) <= largura_max:
                    return [a, b], tamanho
                break
        if tamanho <= 6:
            return [texto], tamanho
        tamanho -= 0.5


# ----------------------------------------------------------------- tabela do tamanho da lista

def _dividir_igual(pessoas, maximo):
    """Divide em páginas de tamanho parecido (6 pessoas, máx. 5 -> 3 + 3, nunca 5 + 1)."""
    paginas = max(1, -(-len(pessoas) // maximo))
    base, extra = divmod(len(pessoas), paginas)
    grupos, i = [], 0
    for k in range(paginas):
        n = base + (1 if k < extra else 0)
        grupos.append(pessoas[i:i + n])
        i += n
    return grupos


def _tabela_dinamica(pag, fonte, fonte_negrito, grupo, d=DIN):
    linhas = len(grupo) + 1
    base = d["topo"] + linhas * d["altura_linha"]
    pontilhado = dict(color=(0, 0, 0), width=0.5, dashes="[1 1] 0")
    forma = pag.new_shape()
    for k in range(linhas + 1):
        y = d["topo"] + k * d["altura_linha"]
        forma.draw_line((d["x0"], y), (d["x1"], y))
    for x in (d["x0"], d["x_meio"], d["x1"]):
        forma.draw_line((x, d["topo"]), (x, base))
    forma.finish(**pontilhado)
    forma.commit()
    tam = d["tamanho"]
    for k, rotulo in enumerate(("NOME", "CPF")):
        x0, x1 = (d["x0"], d["x_meio"]) if k == 0 else (d["x_meio"], d["x1"])
        y = d["topo"] + d["altura_linha"] / 2 + tam * 0.36
        pag.insert_text(((x0 + x1) / 2 - fonte_negrito.text_length(rotulo, tam + 2) / 2, y), rotulo,
                        fontsize=tam + 2, fontname="osb", color=(0, 0, 0))
    largura = d["x_meio"] - d["x0"] - 2 * d["margem"]
    for i, (nome, cpf) in enumerate(grupo):
        y = d["topo"] + (i + 1.5) * d["altura_linha"] + tam * 0.36
        linhas_nome, t = _quebrar_nome(fonte, nome, tam, largura)
        passo = t * 1.38
        for j, linha in enumerate(linhas_nome):
            pag.insert_text((d["x0"] + d["margem"], y - passo * (len(linhas_nome) - 1) / 2 + j * passo), linha,
                            fontsize=t, fontname="os", color=(0, 0, 0))
        if cpf:
            pag.insert_text((d["x_meio"] + d["margem"], y), cpf, fontsize=tam, fontname="os", color=(0, 0, 0))


def _geometria_tabela(pag) -> dict:
    """Posição da tabela já desenhada na página do modelo (formato "paginas"): cantos, divisória das colunas e nº de linhas."""
    caixas = [pymupdf.Rect(d["rect"]) for d in pag.get_drawings()
              if d["type"] == "f" and len(d["items"]) >= 100 and d["rect"].x0 >= 60 and d["rect"].x1 <= 536 and d["rect"].y0 >= 150]
    if not caixas:
        raise ValueError("Não achei a tabela de nome/CPF na 1ª página do modelo.")
    tabela = pymupdf.Rect(caixas[0])
    for c in caixas[1:]:
        tabela |= c
    internas = [c.x1 for c in caixas if c.x1 < tabela.x1 - 5]
    linhas = max(2, round(tabela.height / 36))  # cabeçalho + pessoas; cada linha tem ~36 pt
    return dict(DIN, x0=tabela.x0, x1=tabela.x1, x_meio=max(internas) if internas else (tabela.x0 + tabela.x1) / 2,
                topo=tabela.y0, altura_linha=tabela.height / linhas, max_pessoas=linhas - 1, caixa=tabela)


def _apagar(pag, area) -> None:
    """Apaga textos e linhas que estejam por inteiro dentro da área (tabela ou nomes já existentes no modelo)."""
    pag.add_redact_annot(pymupdf.Rect(area), fill=False)
    pag.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)


def _area_tabela_unica(info) -> pymupdf.Rect:
    d = DIN
    return pymupdf.Rect(d["x0"] - 10, d["topo"] - 4, d["x1"] + 10, info["data"]["bbox"][1] - 4)


def limpar_modelo(origem, destino) -> None:
    """
    Grava o modelo pronto para uso. Formato de página única: só a 1ª página, sem tabela antiga (uma declaração pronta que
    virou modelo tem várias páginas). Formato com página de assinaturas: o PDF como veio.
    """
    with pymupdf.open(origem) as doc:
        modo, _ = _estrutura(doc)
        if modo == "unica":
            doc.select([0])
            _apagar(doc[0], _area_tabela_unica(analisar_pagina(doc[0])))
        doc.save(str(destino), garbage=3, deflate=True)


def _preencher_pagina(pag, paragrafo_html, limite_baixo, grupo=None, data_texto=None, geo=DIN, apagar=None):
    """Troca o parágrafo e, se pedido, a linha da data; desenha a tabela do grupo (se houver)."""
    info = analisar_pagina(pag)
    x0, y0, x1, y1 = info["paragrafo"]["bbox"]
    redacoes = [pymupdf.Rect(x0 - 1, y0 - 1, x1 + 1, y1 + 1)]
    if data_texto:
        redacoes.append(pymupdf.Rect(info["data"]["bbox"]) + (-1, -1, 1, 1))
    for r in redacoes:
        pag.add_redact_annot(r, fill=False)
    pag.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    if apagar is not None:
        _apagar(pag, apagar)
    primeiro = info["paragrafo"]["lines"][0]["spans"][0]
    passo = info["paragrafo"]["lines"][1]["spans"][0]["origin"][1] - primeiro["origin"][1]
    pag.insert_font(fontname="os", fontfile=str(FONTE_REGULAR))
    pag.insert_font(fontname="osb", fontfile=str(FONTE_NEGRITO))
    pag.insert_htmlbox(pymupdf.Rect(x0, y0, x1, max(limite_baixo, y1 + 6)), paragrafo_html,
                       css=_css(primeiro["size"], round(passo / primeiro["size"], 3)), archive=_arquivo_fontes())
    fonte = pymupdf.Font(fontfile=str(FONTE_REGULAR))
    if grupo is not None:
        _tabela_dinamica(pag, fonte, pymupdf.Font(fontfile=str(FONTE_NEGRITO)), grupo, geo)
    if data_texto:
        ln = info["data"]
        tam = ln["spans"][0]["size"]
        pag.insert_text((ln["bbox"][2] - fonte.text_length(data_texto, tam), ln["spans"][0]["origin"][1]), data_texto,
                        fontsize=tam, fontname="os", color=(0, 0, 0))


def _gerar(caminho, paragrafo_html, pessoas, emissao):
    saida = pymupdf.open()
    data_texto = f"{MARCA_DATA} {data_declaracao(emissao)}"
    with pymupdf.open(caminho) as modelo:
        modo, final = _estrutura(modelo)
        geo = _geometria_tabela(modelo[0]) if modo == "paginas" else DIN
    for grupo in _dividir_igual(pessoas, geo["max_pessoas"]):
        doc = pymupdf.open(caminho)
        if modo == "unica":
            # só a 1ª página é o modelo; as demais (de uma declaração pronta) seriam copiadas junto
            doc.select([0])
            info = analisar_pagina(doc[0])
            _preencher_pagina(doc[0], paragrafo_html, DIN["topo"] - 8, grupo, data_texto, geo,
                              apagar=_area_tabela_unica(info))
        else:
            doc.select([0])
            _preencher_pagina(doc[0], paragrafo_html, geo["topo"] - 8, grupo, None, geo, apagar=geo["caixa"] + (-2, -2, 2, 2))
        saida.insert_pdf(doc)
    if modo == "paginas":  # página das assinaturas, uma vez no fim
        doc = pymupdf.open(caminho)
        doc.select([final])
        info = analisar_pagina(doc[0])
        _preencher_pagina(doc[0], paragrafo_html, info["data"]["bbox"][1] - 4, None, data_texto)
        saida.insert_pdf(doc)
    return saida.tobytes(garbage=3, deflate=True)


# ----------------------------------------------------------------- entrada

def gerar_declaracao(modelo: dict, pessoas: list[tuple[str, str]], instituicao: str, artigo: str, curso: str,
                     inicio: date, fim: date, horas: int, emissao: date) -> bytes:
    """
    modelo: {"arquivo", "texto"} do curso. pessoas: (nome, cpf). Até DIN["max_pessoas"] por
    página, divididas por igual; o texto usa o total de pessoas.
    """
    paragrafo = montar_texto(modelo["texto"], qtd=len(pessoas), instituicao=instituicao, artigo=artigo, curso=curso,
                             inicio=inicio, fim=fim, horas=horas)
    caminho = LAYOUTS_DIR / modelo["arquivo"]
    return _gerar(caminho, paragrafo, pessoas, emissao)
