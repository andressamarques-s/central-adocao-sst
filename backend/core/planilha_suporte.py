"""
Leitura (só leitura) da planilha "Controles Suporte de Sistemas" no Google Sheets, pela conta de serviço
(.env: GOOGLE_SHEETS_CREDENCIAIS = arquivo da chave, GOOGLE_SHEETS_PLANILHA_ID = código do link).

- "Treinamentos unidades - AAAA": treinamento de implantação de cada módulo em cada unidade (CNPJ).
  Layout de 2026 em diante: 9 módulos, com status (SIM / NÃO / NÃO SE APLICA) e, por módulo, responsável e
  data prevista, responsável e data de realização. Abas 2024/2025 (layout antigo): só Exames, EPI, Plano de
  ação e Treinamentos, com a data de realização.
- "Chamados Suporte - AAAA": chamados do suporte. Colunas achadas pelo nome do cabeçalho (mudam entre anos).
  Não lê o nome de quem abriu o chamado nem as descrições.
"""
import os
import re
from datetime import date, datetime, timedelta

from django.db import transaction

from .models import ChamadoSuporte, TreinamentoImplantacao
from .unidades import nome_busca

ESCOPO = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
ABA_TREINAMENTOS = re.compile(r"^Treinamentos unidades - (\d{4})$")
ABA_CHAMADOS = re.compile(r"^Chamados Suporte - (\d{4})$")
# Chamados: só interessam os de 2026 em diante; as abas antigas não são lidas
ANO_INICIAL_CHAMADOS = 2026

# Ordem e títulos dos módulos de implantação (layout de 2026: coluna do status e 1ª coluna do bloco)
MODULOS_IMPLANTACAO = [
    {"chave": "carga", "titulo": "Carga inicial e eSocial 2220", "status": 13, "base": 24},
    {"chave": "questionario", "titulo": "Questionário digital (NR 1)", "status": 14, "base": 31},
    {"chave": "exames", "titulo": "Exames ocupacionais", "status": 15, "base": 38},
    {"chave": "epi", "titulo": "Gestão de EPI", "status": 16, "base": 45},
    {"chave": "ordens_servico", "titulo": "Ordens de serviço", "status": 17, "base": 52},
    {"chave": "plano_acao", "titulo": "Plano de ação", "status": 18, "base": 59},
    {"chave": "treinamentos", "titulo": "Gestão de treinamentos", "status": 19, "base": 66},
    {"chave": "meusoc", "titulo": "Aplicativo MeuSOC", "status": 20, "base": 73},
    {"chave": "evidencias", "titulo": "Gestão de evidências", "status": 21, "base": 80},
]
COLUNAS_ATUAL = {"perfil": 0, "uniao": 2, "campo": 3, "estado": 4, "cidade": 5, "instituicao": 8, "cnpj": 9, "responsavel_unidade": 11}
COLUNAS_ANTIGO = {"instituicao": 7, "cnpj": 11}
MODULOS_ANTIGO = {"exames": {"responsavel": 20, "data": 23}, "epi": {"responsavel": 29, "data": 32},
                  "plano_acao": {"responsavel": 38, "data": 41}, "treinamentos": {"responsavel": 47, "data": 50}}


class PlanilhaNaoConfigurada(Exception):
    pass


def _sessao():
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account
    credenciais, planilha = os.environ.get("GOOGLE_SHEETS_CREDENCIAIS", ""), os.environ.get("GOOGLE_SHEETS_PLANILHA_ID", "")
    if not credenciais or not planilha:
        raise PlanilhaNaoConfigurada("Preencha GOOGLE_SHEETS_CREDENCIAIS e GOOGLE_SHEETS_PLANILHA_ID no backend/.env")
    return AuthorizedSession(service_account.Credentials.from_service_account_file(credenciais, scopes=ESCOPO)), planilha


def ler_abas():
    """{nome da aba: linhas} das abas de treinamentos e de chamados (valores como aparecem na planilha)."""
    sessao, planilha = _sessao()
    base = f"https://sheets.googleapis.com/v4/spreadsheets/{planilha}"
    meta = sessao.get(base, params={"fields": "sheets.properties.title"}, timeout=60)
    meta.raise_for_status()
    nomes = [s["properties"]["title"].strip() for s in meta.json()["sheets"]]
    nomes = [n for n in nomes if ABA_TREINAMENTOS.match(n)
             or ((m := ABA_CHAMADOS.match(n)) and int(m.group(1)) >= ANO_INICIAL_CHAMADOS)]
    if not nomes:
        return {}
    resposta = sessao.get(f"{base}/values:batchGet", params={"ranges": [f"'{n}'!A1:CZ6000" for n in nomes]}, timeout=120)
    resposta.raise_for_status()
    return {n: vr.get("values", []) for n, vr in zip(nomes, resposta.json()["valueRanges"])}


# ----------------------------------------------------------------- conversões

def _cel(linha, i):
    return linha[i].strip() if i is not None and i < len(linha) and linha[i] else ""


def para_data(texto):
    texto = (texto or "").strip()
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(texto[:10], formato).date()
        except ValueError:
            continue
    try:  # data serial do Excel colada como número
        numero = float(texto.replace(",", "."))
        if 30000 < numero < 80000:
            return date(1899, 12, 30) + timedelta(days=int(numero))
    except ValueError:
        pass
    return None


def para_minutos(texto):
    """'0:22:58', '2:06:00' (h:m:s) ou '1:02:06:00' (d:h:m:s) -> minutos."""
    partes = [p for p in re.split(r"[:\s]", (texto or "").strip()) if p]
    if not partes or not all(p.isdigit() for p in partes):
        return None
    numeros = [int(p) for p in partes]
    if len(numeros) == 4:
        d, h, m, s = numeros
    elif len(numeros) == 3:
        d, (h, m, s) = 0, numeros
    elif len(numeros) == 2:
        d, s, (h, m) = 0, 0, numeros
    else:
        return None
    return d * 1440 + h * 60 + m + (1 if s >= 30 else 0)


def cnpj_digitos(texto):
    return re.sub(r"\D", "", texto or "")


# ----------------------------------------------------------------- treinamentos

def converter_treinamentos(ano, linhas, agora):
    registros = []
    atual = ano >= 2026
    for linha in linhas[2:]:
        cnpj = cnpj_digitos(_cel(linha, (COLUNAS_ATUAL if atual else COLUNAS_ANTIGO)["cnpj"]))
        if len(cnpj) < 11:
            continue
        if atual:
            limites = {"perfil": 60, "uniao": 60, "campo": 60, "estado": 60, "cidade": 100, "instituicao": 255, "responsavel_unidade": 100}
            comum = {k: _cel(linha, COLUNAS_ATUAL[k])[:tamanho] for k, tamanho in limites.items()}
            for m in MODULOS_IMPLANTACAO:
                b = m["base"]
                registros.append(TreinamentoImplantacao(
                    ano=ano, cnpj=cnpj, modulo=m["chave"], situacao_planilha=_cel(linha, m["status"])[:30],
                    responsavel_previsto=_cel(linha, b)[:100], data_prevista=para_data(_cel(linha, b + 1)),
                    responsavel_realizacao=_cel(linha, b + 2)[:100], data_realizacao=para_data(_cel(linha, b + 3)),
                    lido_em=agora, **comum))
        else:
            for chave, cols in MODULOS_ANTIGO.items():
                registros.append(TreinamentoImplantacao(
                    ano=ano, cnpj=cnpj, modulo=chave, instituicao=_cel(linha, COLUNAS_ANTIGO["instituicao"])[:255],
                    responsavel_realizacao=_cel(linha, cols["responsavel"])[:100], data_realizacao=para_data(_cel(linha, cols["data"])),
                    lido_em=agora))
    return registros


# ----------------------------------------------------------------- chamados

def _coluna(cabecalho, *nomes):
    """Índice da 1ª coluna cujo título (sem acento, maiúsculo) começa por um dos nomes."""
    titulos = [nome_busca(t) for t in cabecalho]
    for nome in nomes:
        alvo = nome_busca(nome)
        for i, t in enumerate(titulos):
            if t.startswith(alvo):
                return i
    return None


def converter_chamados(ano, linhas, agora):
    if not linhas:
        return []
    cab = linhas[0]
    col = {
        "numero": _coluna(cab, "N CHAMADO", "NO CHAMADO", "Nº CHAMADO"), "status": _coluna(cab, "STATUS"),
        "instituicao": _coluna(cab, "INSTITUICAO"), "demanda": _coluna(cab, "DEMANDA"),
        "categoria": _coluna(cab, "CATEGORIA", "CLASSES"), "data_inicial": _coluna(cab, "DATA INICIAL"),
        "data_final": _coluna(cab, "DATA FINAL"), "hora_inicial": _coluna(cab, "HORA INICIAL"), "hora_final": _coluna(cab, "HORA FINAL"),
        "tempo": _coluna(cab, "(EM HORAS) TEMPO TOTAL", "TEMPO TOTAL"),
    }
    registros = []
    for n, linha in enumerate(linhas[1:], start=2):
        inicio = para_data(_cel(linha, col["data_inicial"]))
        instituicao = _cel(linha, col["instituicao"])
        if not inicio and not instituicao:
            continue
        fim = para_data(_cel(linha, col["data_final"]))
        minutos = para_minutos(_cel(linha, col["tempo"]))
        if minutos is None and inicio and fim:
            # Sem a coluna de tempo (abas antigas): datas + horas de início e fim
            try:
                h1 = datetime.strptime(_cel(linha, col["hora_inicial"])[:5], "%H:%M").time()
                h2 = datetime.strptime(_cel(linha, col["hora_final"])[:5], "%H:%M").time()
                total = (datetime.combine(fim, h2) - datetime.combine(inicio, h1)).total_seconds() / 60
                minutos = int(total) if total >= 0 else None
            except ValueError:
                minutos = None
        registros.append(ChamadoSuporte(
            ano=ano, linha=n, numero=_cel(linha, col["numero"])[:20], status=_cel(linha, col["status"])[:40],
            instituicao=instituicao[:255], demanda=_cel(linha, col["demanda"])[:60], categoria=_cel(linha, col["categoria"]).strip('"')[:150],
            data_inicial=inicio, data_final=fim, minutos=minutos, lido_em=agora))
    return registros


@transaction.atomic
def gravar(abas, agora):
    """Substitui, ano a ano, os treinamentos e os chamados lidos. Devolve {"treinamentos": n, "chamados": n, "abas": [...]}."""
    total = {"treinamentos": 0, "chamados": 0, "abas": sorted(abas)}
    ChamadoSuporte.objects.filter(ano__lt=ANO_INICIAL_CHAMADOS).delete()
    for nome, linhas in abas.items():
        if m := ABA_TREINAMENTOS.match(nome):
            ano = int(m.group(1))
            registros = converter_treinamentos(ano, linhas, agora)
            TreinamentoImplantacao.objects.filter(ano=ano).delete()
            TreinamentoImplantacao.objects.bulk_create(registros, batch_size=1000)
            total["treinamentos"] += len(registros)
        elif (m := ABA_CHAMADOS.match(nome)) and int(m.group(1)) >= ANO_INICIAL_CHAMADOS:
            ano = int(m.group(1))
            registros = converter_chamados(ano, linhas, agora)
            ChamadoSuporte.objects.filter(ano=ano).delete()
            ChamadoSuporte.objects.bulk_create(registros, batch_size=1000)
            total["chamados"] += len(registros)
    return total
