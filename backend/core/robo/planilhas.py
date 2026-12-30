"""
Leitura das planilhas baixadas pelo robô.

Os relatórios em .xlsx são lidos direto do XML do arquivo. A vacinação vem em .xls antigo e é lida com o xlrd.
"""
import hashlib
import re
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

from core.registros import para_data, para_inteiro

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

STATUS_ANALISADOS = {"aprovados", "aprovado", "reprovados", "reprovado", "aguardando ajustes", "aguardando ajuste"}


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "").strip().lower())
    return re.sub(r"\s+", " ", "".join(c for c in texto if not unicodedata.combining(c)))


def hash_funcionario(empresa, nome):
    """Identifica o funcionário sem guardar o nome (LGPD)."""
    return hashlib.sha256(f"{empresa}|{normalizar(nome)}".encode("utf-8")).hexdigest()


# ----------------------------------------------------------------- xlsx

def _texto_da_celula(celula, compartilhadas):
    tipo = celula.get("t")
    if tipo == "inlineStr":
        return "".join(no.text or "" for no in celula.iter(f"{NS}t"))
    valor = celula.find(f"{NS}v")
    if valor is None or valor.text is None:
        return ""
    if tipo == "s":
        try:
            return compartilhadas[int(valor.text)]
        except (ValueError, IndexError):
            return ""
    return valor.text


def _coluna(ref):
    numero = 0
    for letra in "".join(c for c in ref if c.isalpha()):
        numero = numero * 26 + (ord(letra.upper()) - 64)
    return numero - 1


def ler_xlsx(caminho, aba=1):
    with zipfile.ZipFile(caminho) as planilha:
        compartilhadas = []
        if "xl/sharedStrings.xml" in planilha.namelist():
            with planilha.open("xl/sharedStrings.xml") as fonte:
                for item in ET.parse(fonte).getroot().findall(f"{NS}si"):
                    compartilhadas.append("".join(no.text or "" for no in item.iter(f"{NS}t")))
        nome_aba = f"xl/worksheets/sheet{aba}.xml"
        if nome_aba not in planilha.namelist():
            return []
        linhas = []
        with planilha.open(nome_aba) as fonte:
            for linha_xml in ET.parse(fonte).getroot().iter(f"{NS}row"):
                celulas = {_coluna(c.get("r") or ""): _texto_da_celula(c, compartilhadas).strip()
                           for c in linha_xml.findall(f"{NS}c") if c.get("r")}
                linhas.append([celulas.get(i, "") for i in range(max(celulas) + 1)] if celulas else [])
    return linhas


def _achar_cabecalho(linhas, obrigatorias):
    obrigatorias = {normalizar(c) for c in obrigatorias}
    for indice, linha in enumerate(linhas):
        nomes = [normalizar(c) for c in linha]
        if obrigatorias <= set(nomes):
            return indice, nomes
    return None, []


def _registros(linhas, obrigatorias):
    inicio, nomes = _achar_cabecalho(linhas, obrigatorias)
    if inicio is None:
        raise ValueError(f"Cabeçalho não encontrado (esperava {sorted(obrigatorias)}) - o layout do relatório mudou?")
    for linha in linhas[inicio + 1:]:
        if any(str(c).strip() for c in linha):
            yield dict(zip(nomes, [str(c).strip() for c in linha]))


# ----------------------------------------------------------------- relatórios

def ler_atestados_recebidos(caminho, empresa):
    """Tela 1239. Unidade, setor e cargo vêm mesclados: linha vazia herda da linha de cima."""
    ultimo = {}
    for reg in _registros(ler_xlsx(caminho), ["Nome do Funcionário", "Unidade", "Status", "Data do Envio"]):
        for campo in ("unidade", "setor", "cargo"):
            if reg.get(campo):
                ultimo[campo] = reg[campo]
            else:
                reg[campo] = ultimo.get(campo, "")
        status = reg.get("status", "")
        data_envio = para_data(reg.get("data do envio"))
        if not status or not data_envio:
            continue
        yield {
            "funcionario_hash": hash_funcionario(empresa, reg.get("nome do funcionario")),
            "data_envio": data_envio,
            "unidade_nome": reg.get("unidade", ""), "setor_nome": reg.get("setor", ""), "cargo_nome": reg.get("cargo", ""),
            "status": status, "analisado": normalizar(status) in STATUS_ANALISADOS,
            "data_ultima_movimentacao": para_data(reg.get("data da ultima movimentacao")),
            "dados_soc": dict(reg),  # a linha inteira (nome, mensagem...), só para consulta
        }


def ler_estoque(caminho):
    """Tela 1066: aba 1 = EPIs, aba 2 = Medicamentos."""
    for aba, tipo in ((1, "EPI"), (2, "MEDICAMENTO")):
        linhas = ler_xlsx(caminho, aba)
        if not linhas:
            continue
        for reg in _registros(linhas, ["Código Empresa", "Código Item", "Saldo atual"]):
            if not reg.get("codigo empresa", "").isdigit():
                continue
            yield {
                "empresa_codigo": reg["codigo empresa"], "unidade_codigo": reg.get("codigo unidade", ""),
                "tipo": tipo, "item_codigo": reg.get("codigo item", ""), "tamanho": reg.get("tamanho", ""),
                "unidade_nome": reg.get("nome unidade", ""), "item_nome": reg.get("nome item", ""),
                "quantidade_minima": para_inteiro(reg.get("quantidade minima")),
                "saldo": para_inteiro(reg.get("saldo atual")), "ca": reg.get("ca", ""),
            }


def ler_vacinacao(caminho, empresa):
    """
    Tela 348 (.xls). Cada linha é funcionário + vacina; as doses ficam na mesma célula, uma
    por linha do texto (ex.: "30/08/2023\\n01/09/2023\\nPendente"). Só as doses com data viram registro.
    """
    import xlrd

    aba = xlrd.open_workbook(caminho).sheet_by_index(0)
    linhas = [[str(v) for v in aba.row_values(i)] for i in range(aba.nrows)]
    for reg in _registros(linhas, ["Vacina", "Funcionário", "Data"]):
        # "PendentePendente" acontece: separa cada dose, com ou sem quebra de linha entre elas
        doses = re.findall(r"\d{2}/\d{2}/\d{4}|Pendente", reg.get("data", ""))
        proximas = re.findall(r"\d{2}/\d{2}/\d{4}", reg.get("data prox. dose", ""))
        funcionario = hash_funcionario(empresa, reg.get("funcionario"))
        for numero, valor in enumerate(doses, start=1):
            data = para_data(valor)
            if not data:
                continue
            yield {
                "funcionario_hash": funcionario, "vacina": reg.get("vacina", "").strip(), "dose": numero,
                "data_aplicacao": data,
                "data_proxima_dose": para_data(proximas[numero - 1]) if numero <= len(proximas) else None,
                "campanha": reg.get("campanha", ""), "unidade_atendimento": reg.get("unidade de atendimento", ""),
                "local_administracao": reg.get("local administracao da vacina", ""),
                "unidade_nome": reg.get("unidade", ""), "setor_nome": reg.get("setor", ""),
                "cargo_nome": reg.get("cargo", ""), "validade": reg.get("validade", ""),
            }
