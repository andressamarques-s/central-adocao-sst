"""Leitura das planilhas de quem recebe o certificado/declaração (.xlsx, .xls, .csv ou a lista de presença em .pdf)."""
import csv
import io
import re
import unicodedata
from datetime import date, datetime

from .gerador import padronizar_nome

COLUNAS = {
    "nome": "nome", "curso": "curso", "local": "local",
    "data de finalizacao": "fin", "data de finalização": "fin", "finalizacao": "fin",
    "finalização": "fin", "data de validade": "val", "validade": "val", "cpf": "cpf",
    "carga horária": "horas", "carga horaria": "horas", "horas": "horas",
}


CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")


def _linhas_pdf(dados: bytes) -> list[list]:
    """Lista de presença do SOC: no bloco de texto de cada funcionário vêm Nome, CPF e Matrícula, nessa ordem.
    Só nome e CPF são aproveitados; curso, datas, local e horas vêm da tela."""
    import pymupdf
    linhas = [["Nome", "CPF"]]
    with pymupdf.open(stream=dados, filetype="pdf") as doc:
        for pagina in doc:
            for bloco in pagina.get_text("blocks"):
                if bloco[6] != 0:
                    continue
                texto = " ".join(bloco[4].split())  # nome longo que quebra de linha continua no mesmo bloco
                achado = CPF.search(texto)
                nome = texto[:achado.start()].strip() if achado else ""
                if nome:
                    linhas.append([nome, achado.group()])
    return linhas


def _linhas_brutas(arquivo) -> list[list]:
    nome = (arquivo.name or "").lower()
    dados = arquivo.read()
    if nome.endswith(".pdf"):
        return _linhas_pdf(dados)
    if nome.endswith(".csv"):
        try:
            texto = dados.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = dados.decode("latin-1")
        try:
            dialeto = csv.Sniffer().sniff(texto[:4096], delimiters=";,\t")
        except csv.Error:
            dialeto = csv.excel
        return [list(r) for r in csv.reader(io.StringIO(texto), dialeto)]
    if nome.endswith(".xls"):
        import xlrd
        livro = xlrd.open_workbook(file_contents=dados)
        aba = livro.sheet_by_index(0)
        return [[_celula_xls(livro, c) for c in aba.row(i)] for i in range(aba.nrows)]
    from openpyxl import load_workbook
    livro = load_workbook(io.BytesIO(dados), read_only=True, data_only=True)
    return [list(r) for r in livro.worksheets[0].iter_rows(values_only=True)]


def _celula_xls(livro, c):
    import xlrd
    if c.ctype == xlrd.XL_CELL_DATE:
        return datetime(*xlrd.xldate_as_tuple(c.value, livro.datemode))
    if c.ctype == xlrd.XL_CELL_NUMBER and float(c.value).is_integer():
        return int(c.value)
    return c.value


def _sem_acento(texto: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(ch))


_COLUNAS_SEM_ACENTO = {_sem_acento(k): v for k, v in COLUNAS.items()}


def _titulo_exato(titulo: str) -> bool:
    return _sem_acento(titulo).strip(" .:;") in _COLUNAS_SEM_ACENTO


def _chave_coluna(titulo: str):
    """
    Campo que o título da coluna representa. Ignora acento, caixa e pontuação no fim ("Data de validade.") e aceita
    complemento depois do nome ("NOME COMPLETO - FUNCIONÁRIO", "CPF - FUNCIONÁRIO", "Nome do colaborador").
    """
    t = _sem_acento(titulo).strip(" .:;")
    if t in _COLUNAS_SEM_ACENTO:
        return _COLUNAS_SEM_ACENTO[t]
    if t.startswith("nome"):
        return "nome"
    if re.match(r"cpf\b", t):
        return "cpf"
    return None


def _vazio(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, float) and v != v)


def _texto(v) -> str:
    if _vazio(v):
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def ler_planilha(arquivo, unicos: bool = True) -> list[dict]:
    """Linhas com as chaves nome, curso, local, fin, val, cpf, horas, linha (as ausentes ficam vazias; "linha" é a linha de origem). Com unicos=True, nomes repetidos saem."""
    try:
        brutas = _linhas_brutas(arquivo)
    except Exception as e:
        raise ValueError("Não foi possível ler a planilha. Envie um arquivo .xlsx, .xls, .csv ou a lista de presença em .pdf.") from e
    brutas = [r for r in brutas if any(not _vazio(c) for c in r)]
    if not brutas:
        return []
    cabecalho, corpo = brutas[0], brutas[1:]
    mapa = {}
    titulos = [_texto(c) for c in cabecalho]
    # Título exato primeiro: "Nome da empresa" não pode tomar o lugar de uma coluna chamada só "Nome"
    for i in sorted(range(len(titulos)), key=lambda i: not _titulo_exato(titulos[i])):
        chave = _chave_coluna(titulos[i])
        if chave and chave not in mapa:
            mapa[chave] = i
    if "nome" not in mapa:
        mapa["nome"] = 0
    linhas, vistos = [], set()
    for n, r in enumerate(corpo, start=2):  # n = número da linha na planilha (a 1ª é o cabeçalho)
        linha = {"linha": n}
        for k, i in mapa.items():
            v = r[i] if i < len(r) else None
            if k in ("fin", "val"):
                linha[k] = "" if _vazio(v) else (v.strip() if isinstance(v, str) else v)
            else:
                linha[k] = _texto(v)
        if not linha["nome"]:
            continue
        chave = padronizar_nome(linha["nome"])
        if unicos and chave in vistos:
            continue
        vistos.add(chave)
        linhas.append(linha)
    return linhas
