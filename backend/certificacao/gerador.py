import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pymupdf

BASE = Path(__file__).parent
FONTE_REGULAR = BASE / "fonts" / "OpenSans-Regular.ttf"
FONTE_NEGRITO = BASE / "fonts" / "OpenSans-Bold.ttf"
DADOS_DIR = BASE / "dados"  # o "banco de dados" da certificação: cursos.json e os layouts (PDF)
LAYOUTS_DIR = DADOS_DIR / "layouts"

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]

# Geometria em unidades de uma página 1440x810; é escalada pela largura real do layout.
# "base": layout em branco com os rótulos "Data de finalização:" / "Data de validade:" como texto
#         (x e y das datas, e o local do incêndio, são lidos do próprio PDF: não há posição fixa aqui).
# "modelo": layout onde os rótulos fazem parte da arte (x das datas fixo).
GEOM = {
    "padrao": {
        "nome": 306, "nome_modelo": 316, "curso": 392,
        "modelo": {"fin": (738, 493), "val": (727, 521)},
    },
    "incendio": {
        "nome": 306, "nome_modelo": 316, "curso": 392, "local": 502,
        "modelo": {"fin": (727, 521), "val": (717, 551)},
    },
}
# Certificado coletivo (instituição no lugar do nome da pessoa), página 1440x810.
GEOM_COLETIVO = {"nome": 308, "curso": 388}
TAMANHO_NOME_COLETIVO = 32
TAMANHO_NOME = 35
TAMANHO_CURSO = 32
TAMANHO_LOCAL = 22
TAMANHO_DATA = 21

PREPOSICOES = {"de", "da", "do", "das", "dos", "e"}


def padronizar_nome(nome: str) -> str:
    """Primeira letra de cada palavra maiúscula; de/da/do/das/dos/e sempre minúsculas."""
    palavras = []
    for i, p in enumerate(nome.split()):
        if i > 0 and p.lower() in PREPOSICOES:
            palavras.append(p.lower())
        else:
            palavras.append("-".join(x[:1].upper() + x[1:].lower() for x in p.split("-")))
    return " ".join(palavras)


def data_por_extenso(valor) -> str:
    if isinstance(valor, str):
        valor = parse_data(valor)
    return f"{valor.day} de {MESES[valor.month - 1]} de {valor.year}"


def parse_data(texto) -> date:
    """Aceita ISO (2026-10-15), dd/mm/aaaa (também com - ou .), intervalo "02/09/2026 - 04/09/2026" (vale a última data),
    datetime/Timestamp do Excel e o número de série do Excel (célula no formato Geral)."""
    if isinstance(texto, (datetime, date)) or hasattr(texto, "to_pydatetime"):
        return texto.date() if isinstance(texto, datetime) else (
            texto.to_pydatetime().date() if hasattr(texto, "to_pydatetime") else texto)
    if isinstance(texto, (int, float)) and not isinstance(texto, bool):
        return _data_excel(texto, texto)
    t = str(texto).strip()
    if re.fullmatch(r"\d{4,6}(\.0+)?", t):
        return _data_excel(float(t), texto)
    # intervalo copiado da lista de presença ("02/09/2026 - 02/09/2026"): usa a última data
    intervalo = re.fullmatch(r"(\S+)\s+(?:-|a|à|até)\s+(\S+)", t)
    if intervalo:
        t = intervalo.group(2)
    t = t.replace(".", "/") if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{2,4}", t) else t
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Data inválida: {texto!r}. Use dd/mm/aaaa (ex.: 02/09/2026).")


def _data_excel(serie, original) -> date:
    """Número de série do Excel (dias desde 30/12/1899); só aceita datas entre 1955 e 2119."""
    if not 20000 <= serie <= 80000:
        raise ValueError(f"Data inválida: {original!r}. Use dd/mm/aaaa (ex.: 02/09/2026).")
    return (datetime(1899, 12, 30) + timedelta(days=int(serie))).date()


def mais_um_ano(d: date) -> date:
    try:
        return d.replace(year=d.year + 1)
    except ValueError:  # 29/02 num ano sem bissexto
        return d.replace(year=d.year + 1, day=28)


def normalizar_layout(caminho_origem: Path, destino: Path) -> None:
    """Converte imagem (png/jpg) em PDF de 1 página; PDF é apenas copiado."""
    if caminho_origem.suffix.lower() == ".pdf":
        destino.write_bytes(caminho_origem.read_bytes())
        return
    img = pymupdf.open(caminho_origem)
    pdf = pymupdf.open("pdf", img.convert_to_pdf())
    pdf.save(destino)


def _centro(pag, fonte, nome_fonte, texto, y, tam, esc, margem=80):
    largura = pag.rect.width
    max_larg = largura - margem * esc
    tam *= esc
    while fonte.text_length(texto, tam) > max_larg and tam > 8:
        tam -= 0.5
    x = (largura - fonte.text_length(texto, tam)) / 2
    pag.insert_text((x, y * esc), texto, fontsize=tam, fontname=nome_fonte, color=(0, 0, 0))


def _gerar_coletivo(layout: Path, nome: str, curso: str, data_fin: date, data_val: date,
                    horas: int) -> bytes:
    """Certificado coletivo: `nome` é a instituição. Mantém as demais páginas do modelo."""
    doc = pymupdf.open(layout)
    pag = doc[0]
    esc = pag.rect.width / 1440
    ascent = 1.069  # Open Sans: distância do topo da caixa à linha de base, em múltiplos do corpo

    # Apaga a linha de carga horária e as duas linhas de datas do modelo.
    for r in (pymupdf.Rect(420, 407, 1020, 435), pymupdf.Rect(240, 463, 870, 521)):
        pag.add_redact_annot(r * esc, fill=False)
    pag.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                         graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    pag.insert_font(fontname="os", fontfile=str(FONTE_REGULAR))
    pag.insert_font(fontname="osb", fontfile=str(FONTE_NEGRITO))
    regular = pymupdf.Font(fontfile=str(FONTE_REGULAR))
    negrito = pymupdf.Font(fontfile=str(FONTE_NEGRITO))

    _centro(pag, negrito, "osb", nome, GEOM_COLETIVO["nome"], TAMANHO_NOME_COLETIVO, esc, margem=200)
    _centro(pag, negrito, "osb", curso, GEOM_COLETIVO["curso"], TAMANHO_NOME_COLETIVO, esc)

    def linha(segmentos, topo):
        tam = 20 * esc
        total = sum((negrito if b else regular).text_length(t, tam) for t, b in segmentos)
        x = (pag.rect.width - total) / 2
        for t, b in segmentos:
            f = negrito if b else regular
            pag.insert_text((x, topo * esc + ascent * tam), t, fontsize=tam,
                            fontname="osb" if b else "os", color=(0, 0, 0))
            x += f.text_length(t, tam)

    linha([(f"com carga horária de {horas} ", False),
           (f"({extenso(horas, True).lower()}) {'hora' if horas == 1 else 'horas'}", True),
           (", em conformidade com a", False)], 408)
    linha([(f"Data de finalização: {data_fin:%d/%m/%Y}", True)], 464)
    linha([(f"Data de validade: {data_val:%d/%m/%Y}", True)], 492)
    return doc.tobytes(garbage=3, deflate=True)


_CARGA = re.compile(r"^(.*carga hor[aá]ria de )(\d+ \([^)]*\) horas?)(.*)$", re.S)


def _linha_carga_horaria(pag):
    """Linha do layout com "carga horária de N (extenso) horas": texto antes/depois, corpo da fonte e linha de base."""
    for b in pag.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            texto = "".join(s["text"] for s in ln["spans"])
            achou = _CARGA.match(texto)
            if achou:
                return {"bbox": ln["bbox"], "antes": achou.group(1), "depois": achou.group(3),
                        "tam": ln["spans"][0]["size"], "base": ln["spans"][0]["origin"][1]}
    return None


def _escrever_carga_horaria(pag, carga, horas, regular, negrito):
    """Reescreve a linha da carga horária, centralizada como no layout, com o número de horas informado."""
    horas = int(horas)
    miolo = f"{horas} ({extenso(horas, True).lower()}) {'hora' if horas == 1 else 'horas'}"
    segmentos = [(carga["antes"], False), (miolo, True), (carga["depois"], False)]
    tam = carga["tam"]
    total = sum((negrito if b else regular).text_length(t, tam) for t, b in segmentos)
    x = (pag.rect.width - total) / 2
    for t, b in segmentos:
        pag.insert_text((x, carga["base"]), t, fontsize=tam, fontname="osb" if b else "os", color=(0, 0, 0))
        x += (negrito if b else regular).text_length(t, tam)


def gerar_certificado(layout: Path, tipo: str, nome: str, curso: str, data_fin: date,
                      data_val: date, local: str = "", horas: int | None = None) -> bytes:
    if tipo == "coletivo":
        if not horas:
            raise ValueError("Informe a carga horária (em horas).")
        return _gerar_coletivo(layout, nome, curso, data_fin, data_val, horas)
    g = GEOM[tipo]
    regular = pymupdf.Font(fontfile=str(FONTE_REGULAR))
    negrito = pymupdf.Font(fontfile=str(FONTE_NEGRITO))
    doc = pymupdf.open(layout)
    pag = doc[0]
    largura = pag.rect.width
    esc = largura / 1440

    achou_rotulo = pag.search_for("Data de finalização:")
    e_base = bool(achou_rotulo)

    # Carga horária informada (planilha ou tela): a linha "com carga horária de N (...) horas, ..." vem impressa no
    # layout; sem isso o certificado saía com o valor do layout (24 h) mesmo com 4 h na planilha (17/11/2026)
    carga = _linha_carga_horaria(pag) if horas else None
    if carga:
        pag.add_redact_annot(pymupdf.Rect(carga["bbox"]) + (-3, 0, 3, 2), fill=False)

    # Apaga textos variáveis embutidos nos modelos prontos (fonte FreeSans).
    for b in pag.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for s in ln["spans"]:
                if "FreeSans" in s["font"]:
                    pag.add_redact_annot(pymupdf.Rect(s["bbox"]) + (-3, 0, 3, 2), fill=(1, 1, 1))

    pag.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                         graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    pag.insert_font(fontname="os", fontfile=str(FONTE_REGULAR))
    pag.insert_font(fontname="osb", fontfile=str(FONTE_NEGRITO))


    if carga:
        _escrever_carga_horaria(pag, carga, horas, regular, negrito)

    _centro(pag, negrito, "osb", nome, g["nome" if e_base else "nome_modelo"], TAMANHO_NOME, esc, margem=200)
    _centro(pag, negrito, "osb", curso, g["curso"], TAMANHO_CURSO, esc)
    if tipo == "incendio" and local:
        y_local = g["local"]
        if e_base:
            # Fica logo acima do rótulo "Data de finalização:", lido do PDF: a posição fixa (502) passava por cima dele
            y_local = achou_rotulo[0].y0 / esc - 6  # no meio do espaço entre a frase de cima e o rótulo
        _centro(pag, negrito, "osb", local, y_local, TAMANHO_LOCAL, esc, margem=200)

    tam = TAMANHO_DATA * esc
    for chave, valor in (("fin", data_fin), ("val", data_val)):
        texto = data_por_extenso(valor)
        if e_base:
            r = pag.search_for("Data de finalização:" if chave == "fin" else "Data de validade:")[0]
            # Sempre na linha do próprio rótulo, lida do PDF: posição fixa desalinhava a data do rótulo quando o
            # layout mudava (17/11/2026, brigada: data ~8 unidades abaixo do rótulo)
            x, y = r.x1 + 10 * esc, r.y1 - 5.5 * esc
        else:
            x, y = g["modelo"][chave][0] * esc, g["modelo"][chave][1] * esc
        pag.insert_text((x, y), texto, fontsize=tam, fontname="osb", color=(0, 0, 0))

    return doc.tobytes(garbage=3, deflate=True)


_UNID = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez",
         "onze", "doze", "treze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito",
         "dezenove"]
_DEZ = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta",
        "noventa"]
_CEN = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos",
        "setecentos", "oitocentos", "novecentos"]


def extenso(n: int, feminino: bool = False) -> str:
    """Número de 1 a 999 por extenso, em maiúsculas (5 -> CINCO; 2 feminino -> DUAS)."""
    if not 0 < n < 1000:
        raise ValueError("Informe um número de 1 a 999.")
    if n == 100:
        partes = ["cem"]
    else:
        partes = []
        c, resto = divmod(n, 100)
        if c:
            partes.append(_CEN[c])
        if resto < 20:
            if resto:
                partes.append(_UNID[resto])
        else:
            partes.append(_DEZ[resto // 10] + (f" e {_UNID[resto % 10]}" if resto % 10 else ""))
    texto = " e ".join(partes)
    if feminino:
        texto = " ".join(
            {"um": "uma", "dois": "duas"}.get(p, p[:-5] + "entas" if p.endswith("entos") else p)
            for p in texto.split(" "))
    return texto.upper()


