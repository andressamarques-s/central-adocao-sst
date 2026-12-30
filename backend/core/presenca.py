"""
Presença em treinamento: o que antes era um robô dentro da planilha do Suporte (Apps Script) agora roda na Central.

- Leitura: a aba "Base de dados (Suporte)" do Google Sheets (só leitura) vira linhas de PresencaPlanilha. Vem pela página do
  Apps Script da própria planilha (PRESENCA_URL) ou pela conta de serviço de core/planilha_suporte.py. As colunas são achadas pelo nome do cabeçalho, então a ordem na planilha não importa.
- Regra de duplicidade (a do robô antigo): nome (ou CPF, se não houver nome) + data + treinamento valem um registro só.
- Painel: totais, presenças por dia e a tabela no formato da planilha (CPF mascarado).
- Relatório: o HTML do modelo "Lista de Presença em Treinamento" (core/templates/relatorio/presenca.html, A4 paisagem) recebe os
  registros em JSON e o Chrome o imprime em PDF. O modelo é o mesmo do PDF aprovado; mexer no visual é mexer nesse arquivo.
"""
import hashlib
import io
import os
import re
import zipfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import requests
from django.db import transaction
from django.db.models import Max, Min, Q
from django.utils import timezone
from django.utils.html import json_script

from .models import CampoInstitucional, ExecucaoSincronizacao, Modulo, PresencaPlanilha, Uniao
from .planilha_suporte import ESCOPO, PlanilhaNaoConfigurada, para_data
from .robo.navegador import CAMINHO_CHROME
from .unidades import nome_busca

MODELO = Path(__file__).resolve().parent / "templates" / "relatorio" / "presenca.html"
ABA_PADRAO = "Base de dados (Suporte)"
MODELO_SEM_TREINAMENTO = MODELO.with_name("sem_treinamento.html")
MARCA_DOS_DADOS = '<script id="dados" type="application/json">null</script>'

# Cabeçalho da planilha (sem acento, maiúsculo) -> campo. A primeira linha que tiver DATA e NOME é o cabeçalho.
CABECALHOS = {
    "data": ["DATA_HORA", "DATA", "DATA/HORA", "DATA E HORA", "DATAHORA", "CARIMBO DE DATA/HORA", "TIMESTAMP"], "nome": ["NOME", "COLABORADOR"], "cpf": ["CPF"],
    "campo": ["SIGLA_CAMPO", "SIGLA CAMPO", "CAMPO", "CAMPO INSTITUCIONAL"],
    "unidade": ["UNIDADE"], "profissional": ["PROFISSIONAL", "RESPONSAVEL"],
    "treinamento": ["TREINAMENTO", "TREINAMENTO APLICADO"],
    "area": ["AREA_SERVICO", "AREA SERVICO", "AREA"], "tipo_unidade": ["TIPO DE UNIDADE", "TIPO UNIDADE"],  # opcionais
}
OBRIGATORIAS = ["data", "nome", "campo", "unidade", "treinamento"]

# Nome por extenso das áreas (legenda do relatório). A sigla vem da planilha; sigla sem nome aqui sai só como sigla.
NOMES_DE_AREA = {"SUX": "Suporte de Sistemas", "SST": "Saúde e Segurança do Trabalho",
                 "AMX": "Assistência Médica Exemplo", "GPX": "Gestão de Planos"}

MAXIMO_NA_TABELA = 200
# Presença sem treinamento informado: fica no banco e no Painel, mas não entra no relatório (prévia, PDF, ZIP e e-mail)
SEM_TREINAMENTO = "Sem treinamento"
# O filtro "União" das telas: nesta ordem, com o rótulo curto (chave = o que vem antes de " - " no nome da união cadastrada)
UNIOES_NO_FILTRO = {"UX2": "UX2", "UX3": "UX3", "UX9": "UX9", "UX4": "UX4", "UX1": "UX1", "UX8": "UX8", "IX4": "IX4",
                    "MARCA EXEMPLO": "MARCA EXEMPLO", "REDE DE SAÚDE EXEMPLO": "REDE SAÚDE EXEMPLO"}
LIMITE_DE_LINHAS = 20000


def aba():
    return os.environ.get("PRESENCA_ABA", "").strip() or ABA_PADRAO


# ----------------------------------------------------------------- leitura da planilha

def ler_planilha():
    """
    Linhas da aba (valores como aparecem). Dois jeitos, o primeiro que estiver no .env:
    1. PRESENCA_URL + PRESENCA_TOKEN: a página do Apps Script da própria planilha (conta Google comum, sem Google Cloud).
    2. Conta de serviço (GOOGLE_SHEETS_CREDENCIAIS) + PRESENCA_PLANILHA_ID, ou a mesma planilha do suporte.
    """
    if os.environ.get("PRESENCA_URL", "").strip():
        return _ler_pelo_apps_script()
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    credenciais = os.environ.get("GOOGLE_SHEETS_CREDENCIAIS", "")
    planilha = os.environ.get("PRESENCA_PLANILHA_ID", "").strip() or os.environ.get("GOOGLE_SHEETS_PLANILHA_ID", "")
    if not credenciais or not planilha:
        raise PlanilhaNaoConfigurada("Preencha PRESENCA_URL e PRESENCA_TOKEN (Apps Script) ou GOOGLE_SHEETS_CREDENCIAIS e "
                                     "PRESENCA_PLANILHA_ID (conta de serviço) no backend/.env")
    sessao = AuthorizedSession(service_account.Credentials.from_service_account_file(credenciais, scopes=ESCOPO))
    resposta = sessao.get(f"https://sheets.googleapis.com/v4/spreadsheets/{planilha}/values/'{aba()}'!A1:Z{LIMITE_DE_LINHAS}",
                          params={"valueRenderOption": "FORMATTED_VALUE"}, timeout=120)
    resposta.raise_for_status()
    return resposta.json().get("values", [])


def _ler_pelo_apps_script():
    """A planilha entrega a própria aba: o Apps Script (implantado como aplicativo da Web) devolve {"valores": [[...]]}."""
    url, token = os.environ.get("PRESENCA_URL", "").strip(), os.environ.get("PRESENCA_TOKEN", "").strip()
    if not url.startswith("https://script.google.com/"):
        raise PlanilhaNaoConfigurada("PRESENCA_URL deve ser o endereço da implantação do Apps Script (começa com https://script.google.com/)")
    if not token:
        raise PlanilhaNaoConfigurada("Preencha PRESENCA_TOKEN no backend/.env (o mesmo texto da propriedade TOKEN_CENTRAL do Apps Script)")
    resposta = requests.get(url, params={"token": token}, timeout=180)
    resposta.raise_for_status()
    try:
        dados = resposta.json()
    except ValueError:
        raise ValueError(f"O Apps Script não devolveu dados: {_explicar_pagina(resposta)}")
    if dados.get("erro"):
        raise ValueError(f"O Apps Script respondeu: {dados['erro']}")
    return dados.get("valores", [])


def _explicar_pagina(resposta):
    """Diz o que veio no lugar dos dados (página de login, erro do script...), sem mostrar endereço nem token."""
    from urllib.parse import urlparse

    html = resposta.text or ""
    host = urlparse(str(resposta.url)).netloc
    achado = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
    titulo = " ".join(achado.group(1).split())[:80] if achado else "-"
    texto = " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style).*?</\1>", " ", html, flags=re.S | re.I)).split())[:160] or "-"
    if host.endswith("accounts.google.com"):
        causa = 'o Google pediu login: "Quem pode acessar" deve ser "Qualquer pessoa" (ou a empresa bloqueia acesso externo)'
    else:
        causa = f"veio uma página de {host or '?'}"
    return f"{causa}. HTTP {resposta.status_code}. Título: {titulo}. Texto: {texto}"


def _texto(linha, i):
    return " ".join(linha[i].split()) if i is not None and i < len(linha) and linha[i] else ""


def _data_da_celula(texto):
    """'5/1/2027 14:32:10', '05/01/2027', '2027-01-05'... Só o dia importa; a hora é ignorada."""
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{2,4})", texto or "")
    if m:
        dia, mes, ano = int(m[1]), int(m[2]), int(m[3])
        try:
            return date(ano + 2000 if ano < 100 else ano, mes, dia)
        except ValueError:
            return None
    return para_data(texto)


# União de cada campo: a mesma lista (GRUPOS_UNIAO) que o script do Apps Script usava no filtro de união.
GRUPOS_UNIAO = {
    "UX1": {"nome": "UX1 - UNIÃO SUL EXEMPLO", "campos": ["AX1", "AX2", "AX3", "AX4", "AX5", "AX7", "AX9", "AY1", "AY2", "CX2", "CX3", "FX1", "IX1", "IX2", "UX1"]},
    "UX2": {"nome": "UX2 - UNIÃO CENTRO-OESTE EXEMPLO", "campos": ["ABC", "AY6", "AX8", "AY4", "AY3", "IX3", "MX1", "UX2"]},
    "REDEX": {"nome": "REDE DE SAÚDE EXEMPLO", "campos": ["REDEX", "REDEX", "CX4", "CX1", "CX5", "HX1", "HX2"]},
    "UX3": {"nome": "UX3 - UNIÃO NORDESTE EXEMPLO", "campos": ["AY7", "AY5", "UX3"]},
    "UX4": {"nome": "UX4 - UNIÃO LESTE EXEMPLO", "campos": ["UX4"]},
    "UX9": {"nome": "UX9", "campos": ["UX9", "UX9-EC", "UX9-HT", "UX9-SP"]},
    "UX8": {"nome": "UX8", "campos": ["UX8"]},
    "IX4": {"nome": "IX4", "campos": ["IX4"]},
    "MARCAEX": {"nome": "MARCA EXEMPLO", "campos": ["NOVO", "NOV"]},
}
# Siglas digitadas diferente na planilha -> a sigla certa
SIGLA_CORRIGIDA = {"AX6": "AX5"}
UNIAO_DO_CAMPO = {sigla: chave for chave, grupo in GRUPOS_UNIAO.items() for sigla in grupo["campos"]}


def sigla_do_campo(valor):
    """A sigla é a primeira palavra da célula, como no script: 'UX4 - UNIÃO LESTE EXEMPLO' -> 'UX4'."""
    partes = str(valor or "").split()
    sigla = partes[0].upper().rstrip("-")[:30] if partes else ""  # 'AY2-' (hífen sobrando) -> 'AY2'
    return SIGLA_CORRIGIDA.get(sigla, sigla)


def nome_do_campo(valor):
    """O que vem depois de 'SIGLA - ': 'UX4 - UNIÃO LESTE EXEMPLO' -> 'União Leste Exemplo'. Vazio se a célula só tem a sigla."""
    partes = str(valor or "").split(" - ", 1)
    return " ".join(p.capitalize() for p in partes[1].lower().split()) if len(partes) == 2 else ""


def cpf_digitos(texto):
    return re.sub(r"\D", "", texto or "")[:14]


def _achar_cabecalho(linhas):
    """(índice da linha do cabeçalho, {campo: coluna}). Erro claro se faltar coluna obrigatória."""
    for numero, linha in enumerate(linhas[:15]):
        nomes = [nome_busca(c) for c in linha]
        colunas = {campo: next((nomes.index(a) for a in apelidos if a in nomes), None) for campo, apelidos in CABECALHOS.items()}
        if colunas["data"] is not None and colunas["nome"] is not None:
            faltam = [CABECALHOS[c][0] for c in OBRIGATORIAS if colunas[c] is None]
            if faltam:
                raise ValueError(f"Faltam colunas na aba \"{aba()}\": {', '.join(faltam)}. Achei: {', '.join(n for n in nomes if n)}")
            return numero, colunas
    vistos = [str(c).strip() for c in (linhas[0] if linhas else []) if re.fullmatch(r"[^\W\d][\w /]{0,39}", str(c).strip())]
    raise ValueError(f"Não achei o cabeçalho (colunas DATA e NOME) nas primeiras linhas da aba \"{aba()}\". "
                     f"Títulos da 1ª linha: {', '.join(vistos) or '(nenhum)'}. Linhas lidas: {len(linhas)}")


def sigla_da_area(texto):
    """A planilha às vezes traz a área por extenso ("AMX - Assistência Médica Exemplo"): fica só a sigla ("AMX").
    Texto que não começa por uma sigla curta (até 5 letras) fica como está."""
    texto = " ".join(str(texto or "").split())
    primeira = re.split(r"\s*[-–—:/]\s*|\s+", texto, maxsplit=1)[0]
    return primeira.upper() if re.fullmatch(r"[A-Za-zÀ-ú]{2,5}", primeira) and primeira.isupper() else texto


def chave_do_registro(nome, cpf, data, treinamento):
    """A regra do robô antigo: nome (ou CPF) + data + treinamento."""
    pessoa = nome_busca(nome) or cpf_digitos(cpf)
    return hashlib.sha1("|".join([pessoa, data.isoformat() if data else "", nome_busca(treinamento)]).encode()).hexdigest()


def converter(linhas):
    """([registros sem repetição], quantas linhas vazias ou repetidas ficaram de fora)."""
    if not linhas:
        return [], 0
    primeira, colunas = _achar_cabecalho(linhas)
    vistos, registros, descartadas = set(), [], 0
    for numero, linha in enumerate(linhas[primeira + 1:], start=primeira + 2):
        v = {campo: _texto(linha, coluna) for campo, coluna in colunas.items()}
        if not v["nome"] and not cpf_digitos(v["cpf"]):
            descartadas += 1
            continue
        v["data"] = _data_da_celula(v["data"])
        v["cpf"] = cpf_digitos(v["cpf"])
        v["treinamento"] = v["treinamento"] or SEM_TREINAMENTO
        v["unidade"] = v["unidade"] or "Sem unidade"
        v["area"] = sigla_da_area(v["area"])
        v["campo_nome"] = nome_do_campo(v["campo"])
        v["campo"] = sigla_do_campo(v["campo"])
        chave = chave_do_registro(v["nome"], v["cpf"], v["data"], v["treinamento"])
        if chave in vistos:
            descartadas += 1
            continue
        vistos.add(chave)
        registros.append({**v, "chave": chave, "linha": numero})
    return registros, descartadas


@transaction.atomic
def gravar(registros, agora):
    """Atualiza o banco com a leitura. Devolve {novos, alterados, removidos}."""
    CAMPOS = ["linha", "data", "nome", "cpf", "campo", "unidade", "profissional", "treinamento", "area", "tipo_unidade"]
    existentes = {p.chave: p for p in PresencaPlanilha.objects.all()}
    novos, alterados, vivos, mudaram = [], [], set(), 0
    for r in registros:
        vivos.add(r["chave"])
        atual = existentes.get(r["chave"])
        if atual is None:
            novos.append(PresencaPlanilha(**{c: r[c] for c in CAMPOS}, chave=r["chave"], primeira_leitura=agora, lida_em=agora))
            continue
        mudaram += any(getattr(atual, c) != r[c] for c in CAMPOS) or atual.removido_em is not None
        for c in CAMPOS:
            setattr(atual, c, r[c])
        atual.removido_em, atual.lida_em = None, agora
        alterados.append(atual)
    PresencaPlanilha.objects.bulk_create(novos, batch_size=500)
    PresencaPlanilha.objects.bulk_update(alterados, CAMPOS + ["removido_em", "lida_em"], batch_size=500)
    removidos = PresencaPlanilha.objects.filter(removido_em__isnull=True).exclude(chave__in=vivos).update(removido_em=agora)
    return {"novos": len(novos), "alterados": mudaram, "removidos": removidos}


def _uniao_do_grupo(chave, achadas):
    """A união já cadastrada com esse nome (ou só a sigla); se não houver, cria com o nome do grupo."""
    from . import contatos

    if chave not in achadas:
        grupo = GRUPOS_UNIAO[chave]
        alvos = {contatos.normalizar(chave), contatos.normalizar(grupo["nome"])}
        achadas[chave] = next((u for u in Uniao.objects.all() if contatos.normalizar(u.nome) in alvos), None) or \
            Uniao.objects.create(nome=grupo["nome"], nome_busca=contatos.normalizar(grupo["nome"]))
    return achadas[chave]


def completar_cadastro(registros):
    """Cada sigla de campo da planilha vira um campo institucional, já ligado à sua união (tabela GRUPOS_UNIAO).
    Só preenche o que está em branco: o que alguém ajustou na Administração (nome, união, e-mails) não é mexido."""
    siglas = {}
    for r in registros:
        if r["campo"] and (r["campo"] not in siglas or (not siglas[r["campo"]] and r.get("campo_nome"))):
            siglas[r["campo"]] = r.get("campo_nome", "")
    # Cadastros criados antes por uma sigla digitada errada (AX6, AY2-) saem, se ninguém os usa nem pôs e-mail neles
    erradas = [c for c in CampoInstitucional.objects.all()
               if (c.sigla in SIGLA_CORRIGIDA or c.sigla.endswith("-")) and c.sigla not in siglas and not c.emails.strip()]
    for c in erradas:
        if not PresencaPlanilha.objects.filter(campo=c.sigla).exists():
            c.delete()
    achadas = {}
    for sigla, nome in siglas.items():
        chave = UNIAO_DO_CAMPO.get(sigla)
        uniao = _uniao_do_grupo(chave, achadas) if chave else None
        campo, criado = CampoInstitucional.objects.get_or_create(sigla=sigla, defaults={"nome": nome, "uniao": uniao})
        if criado:
            continue
        mudou = []
        if not campo.nome and nome:
            campo.nome = nome
            mudou.append("nome")
        if campo.uniao_id is None and uniao:
            campo.uniao = uniao
            mudou.append("uniao")
        if mudou:
            campo.save(update_fields=mudou)


# ----------------------------------------------------------------- sincronização

CODIGO_DO_MODULO = "presenca-planilha"
ESPERA_MAXIMA = timedelta(minutes=10)  # uma rodada sem fim há mais que isso é tratada como travada, e não bloqueia a próxima


class SincronizacaoEmAndamento(Exception):
    """Outra leitura da planilha está rodando agora."""


class FalhaNaSincronizacao(Exception):
    """Problema esperado (planilha, colunas, acesso): a mensagem não tem segredo e pode ir para a tela."""


def _sem_segredos(texto):
    """O endereço e o token do Apps Script não vão para o banco nem para a tela (a mensagem de um erro de rede traz a URL inteira)."""
    texto = re.sub(r"(token=)[^&\s'\"]+", r"\1***", str(texto))
    texto = re.sub(r"/macros/s/[^/\s?'\"]+", "/macros/s/***", texto)  # o erro de conexão traz só o caminho
    return re.sub(r"https://script\.google\.com/\S+", "(endereço do Apps Script)", texto)


def sincronizar():
    """Lê a planilha e atualiza o banco (o que o comando sincronizar_presenca e o botão do Painel fazem).
    Devolve {registros, descartadas, novos, alterados, removidos, mensagem}. Cada rodada fica em ExecucaoSincronizacao."""
    modulo, _ = Modulo.objects.get_or_create(codigo=CODIGO_DO_MODULO, defaults={
        "nome": "Presença em treinamento (planilha do Suporte)", "chave": "-", "ativo": True})
    agora = timezone.now()
    if ExecucaoSincronizacao.objects.filter(modulo=modulo, finalizado_em__isnull=True, iniciado_em__gte=agora - ESPERA_MAXIMA).exists():
        raise SincronizacaoEmAndamento("A planilha já está sendo lida neste momento. Espere um instante e atualize a tela.")
    execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=agora)

    def falhou(erro):
        execucao.status, execucao.mensagem, execucao.finalizado_em = "erro", _sem_segredos(erro)[:2000], timezone.now()
        execucao.save()

    try:
        registros, descartadas = converter(ler_planilha())
        if not registros:
            raise ValueError("A aba veio sem nenhuma presença: nada foi alterado (confira o nome da aba e o acesso à planilha).")
        total = gravar(registros, execucao.iniciado_em)
        completar_cadastro(registros)
    except (PlanilhaNaoConfigurada, ValueError) as erro:
        falhou(erro)
        raise FalhaNaSincronizacao(_sem_segredos(erro)) from erro
    except Exception as erro:
        falhou(f"{type(erro).__name__}: {erro}")
        # O erro de rede traz o endereço com o token, e o rastro dele vai para o log: segue sem o segredo
        if isinstance(erro, requests.RequestException):
            raise type(erro)(_sem_segredos(erro)) from None
        raise
    execucao.finalizado_em, execucao.chamadas, execucao.registros = timezone.now(), 1, len(registros)
    execucao.novos, execucao.alterados, execucao.removidos = total["novos"], total["alterados"], total["removidos"]
    execucao.mensagem = f"{len(registros)} presenças | {descartadas} linhas vazias ou repetidas ignoradas | aba: {aba()}"
    execucao.save()
    return {"registros": len(registros), "descartadas": descartadas, **total, "mensagem": execucao.mensagem}


# ----------------------------------------------------------------- consulta

def ativos():
    return PresencaPlanilha.objects.filter(removido_em__isnull=True)


def _lista(valor):
    if isinstance(valor, str):
        valor = valor.split("|")  # só "|" separa: nome de unidade ou de treinamento pode ter vírgula
    return [v.strip() for v in (valor or []) if str(v).strip()]


def _data(valor):
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor))
    except ValueError:
        return None


def filtrar(filtros, base=None):
    """
    `filtros`: {uniao (id), campos [], unidades [], treinamentos [], profissionais [], inicio, fim, busca}. Lista vazia = todos.
    `inicio`/`fim` em AAAA-MM-DD. Linha sem data só entra quando não há período.
    """
    qs = ativos() if base is None else base
    if filtros.get("uniao"):
        qs = qs.filter(campo__in=CampoInstitucional.objects.filter(uniao_id=filtros["uniao"]).values_list("sigla", flat=True))
    for campo_do_filtro, coluna in (("campos", "campo"), ("unidades", "unidade"), ("treinamentos", "treinamento"),
                                    ("profissionais", "profissional")):
        escolhidos = _lista(filtros.get(campo_do_filtro))
        if escolhidos:
            qs = qs.filter(**{f"{coluna}__in": [c.upper() for c in escolhidos] if coluna == "campo" else escolhidos})
    inicio, fim = _data(filtros.get("inicio")), _data(filtros.get("fim"))
    if inicio:
        qs = qs.filter(data__gte=inicio)
    if fim:
        qs = qs.filter(data__lte=fim)
    busca = (filtros.get("busca") or "").strip()
    if busca:
        qs = qs.filter(Q(nome__icontains=busca) | Q(unidade__icontains=busca))
    return qs


def ultima_leitura():
    return ativos().order_by("-lida_em").values_list("lida_em", flat=True).first()


def sigla_da_uniao(nome):
    """"UX1 - UNIÃO SUL EXEMPLO" -> "UX1"; "UX9" -> "UX9"."""
    return (nome or "").split(" - ")[0].strip().upper()


def unioes_do_filtro(unioes):
    """[{id, nome}] das uniões de UNIOES_NO_FILTRO, na ordem da lista e com o rótulo curto ("UX1 - UNIÃO SUL..." -> "UX1")."""
    por_sigla = {sigla_da_uniao(u.nome): u for u in unioes}
    return [{"id": por_sigla[chave].id, "nome": rotulo} for chave, rotulo in UNIOES_NO_FILTRO.items() if chave in por_sigla]


def opcoes():
    """O que os filtros das duas telas oferecem."""
    base = ativos()
    cadastrados = {c.sigla: c for c in CampoInstitucional.objects.select_related("uniao")}
    siglas = sorted(set(base.exclude(campo="").values_list("campo", flat=True)) | set(cadastrados))
    datas = [d for d in base.exclude(data__isnull=True).dates("data", "month")]
    return {
        "unioes": unioes_do_filtro({c.uniao for c in cadastrados.values() if c.uniao}),
        "campos": [{"sigla": s, "nome": cadastrados[s].nome if s in cadastrados else "",
                    "uniao": cadastrados[s].uniao_id if s in cadastrados else None,
                    "emails": cadastrados[s].emails if s in cadastrados else ""} for s in siglas],
        "unidades": [{"nome": u, "campo": c} for c, u in sorted(set(base.exclude(unidade="").values_list("campo", "unidade")))],
        "treinamentos": sorted(set(base.exclude(treinamento="").values_list("treinamento", flat=True))),
        "profissionais": sorted(set(base.exclude(profissional="").values_list("profissional", flat=True))),
        "meses": [{"valor": d.strftime("%Y-%m"), "inicio": d.isoformat(), "fim": _fim_do_mes(d).isoformat()} for d in reversed(datas)],
        "atualizado_em": ultima_leitura(),
    }


def _fim_do_mes(d):
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def pessoa_de(r):
    cpf = r["cpf"]
    return cpf if re.search(r"[1-9]", cpf or "") else nome_busca(r["nome"])


def cpf_formatado(cpf):
    d = cpf_digitos(cpf)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}" if len(d) == 11 else (cpf or "")


def cpf_mascarado(cpf):
    d = cpf_digitos(cpf)
    return f"***.***.***-{d[-2:]}" if len(d) == 11 else ("" if not d else "***")


COLUNAS_DO_PAINEL = ("id", "linha", "data", "nome", "cpf", "campo", "unidade", "profissional", "treinamento", "area", "tipo_unidade")
# O que a pessoa escolheu clicando nos gráficos do Painel (como no Power BI): uma escolha por gráfico, somada aos filtros da tela.
# sel_inicio/sel_fim = o dia ou o mês clicado em "Presenças por dia/mês"; as demais são o nome do item clicado.
CHAVES_DA_SELECAO = ("sel_inicio", "sel_fim", "sel_treinamento", "sel_unidade", "sel_area", "sel_tipo")
_GRAFICO_DA_COLUNA = {"treinamento": "treinamento", "unidade": "unidade", "area": "area", "tipo": "tipo_unidade"}


def _selecionar(qs, filtros, ignorar=()):
    """Aplica a seleção dos gráficos. `ignorar`: gráficos cuja própria escolha não vale (cada gráfico segue mostrando todas as
    opções do que ele mesmo mostra, e só destaca a escolhida: é o que o Power BI faz)."""
    inicio, fim = _data(filtros.get("sel_inicio")), _data(filtros.get("sel_fim"))
    if "periodo" not in ignorar and inicio and fim:
        qs = qs.filter(data__gte=inicio, data__lte=fim)
    for grafico, coluna in _GRAFICO_DA_COLUNA.items():
        valor = (filtros.get(f"sel_{grafico}") or "").strip()
        if not valor or grafico in ignorar:
            continue
        qs = qs.filter(Q(unidade="") | Q(unidade=valor)) if (grafico, valor) == ("unidade", "Sem unidade") else qs.filter(**{coluna: valor})
    return qs


def _com_treinamento(linhas):
    return [r for r in linhas if (r["treinamento"] or "") not in ("", SEM_TREINAMENTO)]


def painel(filtros, pagina=1, tudo=False):
    """Totais, presenças por dia (por mês quando o período passa de 31 dias) e a tabela no formato da planilha.
    `tudo`: a tabela vem inteira (a tela filtra e pagina por coluna, como numa planilha); senão, só a página pedida.
    Os totais e a tabela seguem os filtros e a seleção dos gráficos; cada gráfico ignora a própria escolha (ver _selecionar).
    Presença sem treinamento não entra nos totais nem nos gráficos (como no relatório), mas continua na tabela."""
    base = filtrar(filtros)
    escolhas = {g for g in _GRAFICO_DA_COLUNA if (filtros.get(f"sel_{g}") or "").strip()}   # gráficos em que a pessoa clicou
    if filtros.get("sel_inicio") and filtros.get("sel_fim"):
        escolhas.add("periodo")
    linhas = list(_selecionar(base, filtros).values(*COLUNAS_DO_PAINEL))
    cache = {}

    def sem_a_propria(grafico):
        """As linhas como o gráfico `grafico` as vê: com os filtros e as escolhas feitas nos outros gráficos."""
        if grafico not in escolhas:
            return linhas
        if grafico not in cache:
            cache[grafico] = list(_selecionar(base, filtros, {grafico}).values(*COLUNAS_DO_PAINEL))
        return cache[grafico]

    # a cor de cada área não muda com a seleção: sai de tudo o que os filtros da tela deixam passar
    ordem = ordem_das_areas(_com_treinamento(list(base.values("treinamento", "area"))))
    datas = sorted(r["data"] for r in _com_treinamento(sem_a_propria("periodo")) if r["data"])
    por_mes = bool(datas) and (datas[-1] - datas[0]).days > 31
    contagem = Counter((d.replace(day=1) if por_mes else d) for d in datas)
    serie = []
    if datas:
        cursor = datas[0].replace(day=1) if por_mes else datas[0]
        while cursor <= datas[-1]:
            serie.append({"data": cursor.isoformat(), "qtd": contagem.get(cursor, 0)})
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1) if por_mes else cursor + timedelta(days=1)
    ordenadas = sorted(linhas, key=lambda r: (r["linha"], r["id"]))
    inicio = 0 if tudo else (max(pagina, 1) - 1) * MAXIMO_NA_TABELA
    fim = None if tudo else inicio + MAXIMO_NA_TABELA
    validas = _com_treinamento(linhas)   # os quatro totais do topo também ignoram "Sem treinamento" (a tabela continua mostrando)
    geral = resumo_dos_graficos(linhas, ordem)
    for grafico, chaves in (("treinamento", ("treinamentos", "concentracao_treinamentos")), ("unidade", ("unidades", "concentracao_unidades")),
                            ("area", ("areas", "total_areas")), ("tipo", ("tipos",))):
        if grafico in escolhas:
            resumo = resumo_dos_graficos(sem_a_propria(grafico), ordem)
            geral.update({c: resumo[c] for c in chaves})
    return {
        "totais": {"registros": len(validas), "colaboradores": len({pessoa_de(r) for r in validas}),
                   "unidades": len({r["unidade"] for r in validas}), "treinamentos": len({r["treinamento"] for r in validas})},
        "serie": serie, "por_mes": por_mes, "graficos": geral, "unidades_sem_treino": unidades_sem_treinamento(filtros, sem_a_propria("unidade")),
        "tabela": [{"linha": r["linha"], "data": r["data"].strftime("%d/%m/%Y") if r["data"] else "",
                    "data_iso": r["data"].isoformat() if r["data"] else "", "nome": r["nome"],
                    "cpf": cpf_mascarado(r["cpf"]), "campo": r["campo"], "unidade": r["unidade"],
                    "profissional": r["profissional"], "treinamento": r["treinamento"]} for r in ordenadas[inicio:fim]],
        "total_na_tabela": len(ordenadas), "por_pagina": MAXIMO_NA_TABELA, "atualizado_em": ultima_leitura(),
    }


# ----------------------------------------------------------------- gráficos do Painel (mesmas contas do modelo do PDF)

# Cor de cada área (posição na paleta do PDF e do Painel): AMX ciano, GPX verde, SUX vermelho, SST azul marinho.
# Áreas fora dessa lista usam as duas cores que sobram (roxo e cinza), na ordem em que aparecem.
COR_DA_AREA = {"AMX": 0, "GPX": 1, "SUX": 2, "SST": 3}


def _ordem_natural(texto):
    """Mesma ordem do modelo (localeCompare com numeric): 'Treinamento 2' vem antes de 'Treinamento 11'."""
    return [int(p) if p.isdigit() else p.casefold() for p in re.split(r"(\d+)", texto)]


def _contar(valores):
    """[(valor, quantidade)]: do maior para o menor; empate pela ordem natural do nome."""
    return sorted(Counter(valores).items(), key=lambda par: (-par[1], _ordem_natural(par[0])))


def _porcento(parte, total):
    return round(parte * 100 / total, 1) if total else 0.0


def ordem_das_areas(linhas):
    """As áreas presentes, na ordem do modelo do PDF (as com nome primeiro, depois as outras em ordem alfabética)."""
    presentes = {r["area"] for r in linhas if r["area"]}
    return [a for a in NOMES_DE_AREA if a in presentes] + sorted(presentes - set(NOMES_DE_AREA))


def resumo_dos_graficos(linhas, ordem=None):
    """
    Treinamentos mais realizados, unidades, áreas e tipos de unidade do Painel. Segue as contas do modelo do relatório
    (core/templates/relatorio/presenca.html): presença sem treinamento fica de fora (e é contada à parte), a porcentagem é sobre
    o total de registros que entram, o empate se resolve pelo nome e as áreas têm cor fixa pela posição.
    `linhas`: dicts com treinamento, unidade, area e tipo_unidade.
    `ordem`: a ordem das áreas, quando a cor tem de ficar fixa mesmo com poucas linhas (seleção nos gráficos).
    """
    base = _com_treinamento(linhas)
    total = len(base)
    treinos = _contar((r["treinamento"] or "").strip() for r in base)
    unidades = _contar(((r["unidade"] or "").strip() or "Sem unidade") for r in base)
    areas = list(ordem) if ordem is not None else ordem_das_areas(base)
    outras = [a for a in areas if a not in COR_DA_AREA]
    cor_da_area = {a: COR_DA_AREA[a] if a in COR_DA_AREA else 4 + outras.index(a) % 2 for a in areas}
    # cada treinamento tem a cor da sua área (a mais frequente nele)
    areas_do_treino = {}
    for r in base:
        if r["area"]:
            areas_do_treino.setdefault((r["treinamento"] or "").strip(), Counter())[r["area"]] += 1
    cor_do_treino = {t: cor_da_area[min(c, key=lambda a: (-c[a], areas.index(a)))] for t, c in areas_do_treino.items()}
    por_area = sorted(Counter(r["area"] for r in base if r["area"]).items(), key=lambda par: areas.index(par[0]))
    total_areas = sum(q for _, q in por_area)
    tipos = _contar(r["tipo_unidade"] for r in base if r["tipo_unidade"])
    primeiros = lambda lista, n: sum(q for _, q in lista[:n])
    return {
        "base": total, "sem_treinamento": len(linhas) - total,
        "treinamentos": [{"nome": t, "qtd": q, "pct": _porcento(q, total), "cor": cor_do_treino.get(t, 5)} for t, q in treinos],
        "concentracao_treinamentos": int(primeiros(treinos, 3) * 100 / total + 0.5) if total and len(treinos) > 3 else None,
        "unidades": [{"nome": u, "qtd": q, "pct": _porcento(q, total)} for u, q in unidades],
        "concentracao_unidades": int(primeiros(unidades, 3) * 100 / total + 0.5) if total and len(unidades) > 3 else None,
        "areas": [{"sigla": a, "nome": NOMES_DE_AREA.get(a, ""), "qtd": q, "pct": _porcento(q, total_areas), "cor": cor_da_area[a]} for a, q in por_area],
        "total_areas": total_areas,
        "tipos": [{"nome": t, "qtd": q, "pct": _porcento(q, total)} for t, q in tipos[:8]],
    }


# ----------------------------------------------------------------- unidades que ainda não fizeram treinamento

ARQUIVO_DE_UNIDADES = Path(__file__).resolve().parent / "dados" / "unidades_esperadas.txt"
SEM_CAMPO = "Sem campo identificado"
_AVISOS_NO_NOME = re.compile(
    r"\s*\((?:[^)]*ORX[^)]*|[^)]*VERIFICAR[^)]*)\)\*?"      # (ORX's: 46)*  e  (VERIFICAR A EXISTÊNCIA DE FUNCIONÁRIOS)
    r"|\s*-?\s*VERIFICAR SE AINDA POSS[^\n]*"                   # - VERIFICAR SE AINDA POSSUÍ FUNCIONÁRIOS
    r"|\s*N[ãa]o tem Funcion[áa]rios\s*$", re.I)                 # anotação solta no fim do nome


def limpar_nome_da_unidade(texto):
    """O nome da unidade sem as anotações de quem montou a lista ("Não tem Funcionários", "(ORX's: 46)*", "VERIFICAR SE...")."""
    nome = _AVISOS_NO_NOME.sub("", str(texto or ""))
    return re.sub(r"\s*-\s*$", "", " ".join(nome.split())).strip()


def chave_da_unidade(texto):
    return nome_busca(limpar_nome_da_unidade(texto))


def unidades_esperadas():
    """{chave: {"nome", "sigla", "uniao"}} das unidades que deveriam ter treinamento (core/dados/unidades_esperadas.txt, uma por linha).
    Cada linha é "UNIÃO|CAMPO|NOME DA UNIDADE" (união e campo podem faltar: "CAMPO|NOME" ou só "NOME"; o separador também pode ser
    uma tabulação; unidade repetida vale uma vez). O campo é o campo institucional da unidade. O arquivo pode ser editado à mão:
    a próxima abertura do Painel já lê a lista nova."""
    try:
        linhas = ARQUIVO_DE_UNIDADES.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    esperadas = {}
    for linha in linhas:
        separador = "\t" if "\t" in linha else "|"
        partes = linha.split(separador, 2)
        uniao, sigla, nome = ([""] * (3 - len(partes))) + partes   # o que faltar fica vazio, do lado esquerdo
        nome = limpar_nome_da_unidade(nome)
        if not nome:
            continue
        sigla = " ".join(sigla.split()).upper()
        sigla = SIGLA_CORRIGIDA.get(sigla, sigla)
        uniao = " ".join(uniao.split()).upper()
        item = esperadas.setdefault(nome_busca(nome), {"nome": nome, "sigla": sigla, "uniao": uniao})
        item["sigla"] = item["sigla"] or sigla
        item["uniao"] = item["uniao"] or uniao
    return esperadas


def unidades_sem_treinamento(filtros, linhas):
    """
    As unidades da lista (unidades_esperadas) que não têm nenhuma presença com treinamento em `linhas` (as linhas do Painel).
    O campo de cada unidade vem, nesta ordem: da lista de unidades (coluna "campo" do arquivo); da própria planilha (o campo em que
    ela já apareceu); da sigla que abre o nome, se for um campo conhecido. Sem nenhum dos três ela fica em "Sem campo identificado".
    Com filtro de campo ou união só entram as unidades cujo campo é um dos escolhidos.
    Devolve {esperadas, com, sem, pct, por_campo [{nome, qtd, total, pct}], lista [{nome, campo}]}.
    """
    esperadas = unidades_esperadas()
    if not esperadas:
        return {"esperadas": 0, "com": 0, "sem": 0, "pct": 0.0, "por_campo": [], "lista": []}
    cadastrados = {c.sigla: c for c in CampoInstitucional.objects.all()}
    campo_da_unidade = {}
    for campo, unidade in ativos().exclude(campo="").values_list("campo", "unidade").distinct():
        campo_da_unidade.setdefault(chave_da_unidade(unidade), campo)
    siglas_conhecidas = set(cadastrados) | set(campo_da_unidade.values()) | set(UNIAO_DO_CAMPO)

    def campo_de(chave, item):
        if item["sigla"]:                    # o campo da lista de unidades (1ª coluna do arquivo) manda
            return item["sigla"]
        if chave in campo_da_unidade:        # unidade sem campo na lista: o campo em que ela já apareceu na planilha
            return campo_da_unidade[chave]
        prefixo = re.split(r"\s*-\s*|/", item["nome"], maxsplit=1)[0].strip().upper()
        prefixo = SIGLA_CORRIGIDA.get(prefixo, prefixo)
        return prefixo if prefixo in siglas_conhecidas else ""

    campos_filtro = {c.upper() for c in _lista(filtros.get("campos"))}
    if filtros.get("uniao"):
        da_uniao = {sigla for sigla, c in cadastrados.items() if str(c.uniao_id) == str(filtros["uniao"])}
        escolhida = Uniao.objects.filter(pk=filtros["uniao"]).first()
        if escolhida:   # a união que a lista de unidades dá a cada campo vale mais que o cadastro
            chaves = {k for k, g in GRUPOS_UNIAO.items() if nome_busca(g["nome"]) == nome_busca(escolhida.nome) or k == sigla_da_uniao(escolhida.nome)}
            da_lista = {i["sigla"] for i in esperadas.values() if i["sigla"] and i["uniao"]}
            da_uniao = (da_uniao - da_lista) | {i["sigla"] for i in esperadas.values() if i["sigla"] and i["uniao"] in chaves}
        campos_filtro = (campos_filtro & da_uniao) if campos_filtro else da_uniao
    unidades_filtro = {chave_da_unidade(u) for u in _lista(filtros.get("unidades"))}
    fizeram = {chave_da_unidade(r["unidade"]) for r in _com_treinamento(linhas)}

    total_por_campo, sem_por_campo, lista = Counter(), Counter(), []
    for chave, item in esperadas.items():
        nome = item["nome"]
        campo = campo_de(chave, item)
        if (campos_filtro and campo not in campos_filtro) or (unidades_filtro and chave not in unidades_filtro):
            continue
        rotulo = campo or SEM_CAMPO
        total_por_campo[rotulo] += 1
        if chave not in fizeram:
            sem_por_campo[rotulo] += 1
            lista.append({"nome": nome, "campo": rotulo})
    esperadas_n = sum(total_por_campo.values())
    sem_n = len(lista)
    por_campo = [{"nome": c, "qtd": q, "total": total_por_campo[c], "pct": _porcento(q, total_por_campo[c])}
                 for c, q in sorted(sem_por_campo.items(), key=lambda par: (-par[1], par[0] == SEM_CAMPO, par[0]))]
    lista.sort(key=lambda u: (u["campo"] == SEM_CAMPO, u["campo"], _ordem_natural(u["nome"])))
    return {"esperadas": esperadas_n, "com": esperadas_n - sem_n, "sem": sem_n, "pct": _porcento(sem_n, esperadas_n),
            "por_campo": por_campo, "lista": lista}


def unidades_sem_treinamento_do_painel(filtros):
    """O indicador "Unidades sem treinamento" com os mesmos filtros e cliques de gráfico que o Painel usa (a escolha no gráfico
    de unidades não vale para ele, como na tela). É o que a planilha Excel do indicador traz."""
    linhas = list(_selecionar(filtrar(filtros), filtros, {"unidade"}).values(*COLUNAS_DO_PAINEL))
    return unidades_sem_treinamento(filtros, linhas)


def relatorio_sem_treinamento(filtros):
    """(dados, inicio, fim): o indicador "Unidades sem treinamento" com o que o PDF e o Excel mostram além dele: um título
    (campo, união ou "Todos os campos"), os filtros em texto, o período e a data da planilha."""
    dados = unidades_sem_treinamento_do_painel(filtros)
    inicio, fim = periodo_efetivo(filtros)
    campos = [c.upper() for c in _lista(filtros.get("campos"))]
    uniao = Uniao.objects.filter(pk=filtros["uniao"]).first() if filtros.get("uniao") else None
    if campos:
        titulo = " · ".join(campos) if len(campos) <= 3 else f"{len(campos)} campos"
    else:
        titulo = (uniao.nome if uniao else "") or "Todos os campos"
    lida = ultima_leitura()
    return {**dados, "titulo": titulo, "escopo": descrever_filtros(filtros),
            "periodo": f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}" if inicio and fim else "",
            "observacao": f"Base de dados do Suporte · atualizada em {lida.astimezone().strftime('%d/%m/%Y %H:%M')}" if lida else ""}, inicio, fim


_ROTULOS_DA_SELECAO = (("sel_treinamento", "Treinamento"), ("sel_unidade", "Unidade"), ("sel_area", "Área"), ("sel_tipo", "Tipo de unidade"))


def descrever_filtros(filtros):
    """Os filtros da tela e os cliques nos gráficos em uma linha, para o cabeçalho de um arquivo exportado."""
    partes = []
    if filtros.get("uniao"):
        uniao = Uniao.objects.filter(pk=filtros["uniao"]).first()
        partes.append(f"União: {uniao.nome if uniao else filtros['uniao']}")
    for chave, rotulo in (("campos", "Campos"), ("unidades", "Unidades"), ("treinamentos", "Treinamentos"), ("profissionais", "Profissionais")):
        itens = _lista(filtros.get(chave))
        if itens:
            partes.append(f"{rotulo}: {', '.join(itens)}")
    if filtros.get("busca"):
        partes.append(f"Busca: {filtros['busca']}")
    if filtros.get("sel_inicio") and filtros.get("sel_fim"):
        partes.append(f"Período clicado no gráfico: {filtros['sel_inicio']} a {filtros['sel_fim']}")
    partes += [f"{rotulo} (gráfico): {filtros[chave]}" for chave, rotulo in _ROTULOS_DA_SELECAO if filtros.get(chave)]
    return " · ".join(partes)


# ----------------------------------------------------------------- relatório

def dados_do_relatorio(filtros):
    """O JSON que o modelo do PDF espera (ver o comentário no começo de core/templates/relatorio/presenca.html)."""
    qs = filtrar(filtros).exclude(treinamento__in=[SEM_TREINAMENTO, ""]).order_by("unidade", "data", "nome")
    registros = [{"data": r.data.strftime("%d/%m/%Y") if r.data else "", "nome": r.nome, "cpf": cpf_formatado(r.cpf),
                  "unidade": r.unidade, "treinamento": r.treinamento, "area": r.area, "tipoUnidade": r.tipo_unidade} for r in qs]
    siglas = sorted({r.campo for r in qs if r.campo})
    cadastro = {c.sigla: c for c in CampoInstitucional.objects.select_related("uniao").filter(sigla__in=siglas)}
    if len(siglas) == 1:
        c = cadastro.get(siglas[0])
        sigla, associacao = siglas[0], (c.nome or (c.uniao.nome if c and c.uniao else "")) if c else ""
    else:
        unioes = {sigla_da_uniao(cadastro[s].uniao.nome) for s in siglas if s in cadastro and cadastro[s].uniao}   # só a sigla na capa e no nome do arquivo
        sigla, associacao = (next(iter(unioes)) if len(unioes) == 1 else ("Vários campos" if siglas else "")), ""
    presentes = {r["area"] for r in registros if r["area"]}
    areas = {a: NOMES_DE_AREA[a] for a in NOMES_DE_AREA if a in presentes}   # sempre na mesma ordem: a cor da área depende da posição
    lida = ultima_leitura()
    return {"sigla": sigla, "associacao": associacao,
            "observacao": f"Base de dados do Suporte · atualizada em {lida.astimezone().strftime('%d/%m/%Y %H:%M')}" if lida else "",
            "areas": areas, "registros": registros}


def periodo_do_filtro(filtros):
    return _data(filtros.get("inicio")), _data(filtros.get("fim"))


def periodo_efetivo(filtros):
    """O período para o e-mail e o nome do arquivo. Sem início ou sem fim escolhido (período "Todos"), usa a primeira e a
    última data dos registros que entram no relatório com estes filtros."""
    inicio, fim = periodo_do_filtro(filtros)
    if inicio and fim:
        return inicio, fim
    datas = filtrar(filtros).exclude(treinamento__in=[SEM_TREINAMENTO, ""]).aggregate(primeira=Min("data"), ultima=Max("data"))
    return inicio or datas["primeira"], fim or datas["ultima"]


def renderizar_html(dados):
    """O modelo aprovado com os dados dentro. json_script protege contra </script> e afins nos textos da planilha."""
    modelo = MODELO.read_text(encoding="utf-8")
    assert MARCA_DOS_DADOS in modelo, "o modelo do relatório perdeu o bloco de dados"
    return modelo.replace(MARCA_DOS_DADOS, str(json_script(dados, "dados")))


def renderizar_html_sem_treinamento(dados):
    """O modelo do relatório "Unidades sem treinamento" com os dados dentro. As fontes e o logo são os do relatório de presença
    (lidos dele aqui), para o visual ser o mesmo sem repetir 160 KB no segundo modelo."""
    base = MODELO.read_text(encoding="utf-8")
    fontes = re.findall(r"^@font-face.*$", base, flags=re.M)
    logo = re.search(r'^const LOGO = "(data:[^"]+)";', base, flags=re.M)
    assert fontes and logo, "o modelo do relatório de presença perdeu as fontes ou o logo"
    modelo = MODELO_SEM_TREINAMENTO.read_text(encoding="utf-8")
    assert MARCA_DOS_DADOS in modelo, "o modelo do relatório sem treinamento perdeu o bloco de dados"
    modelo = modelo.replace("__FONTES__", "\n".join(fontes)).replace("__LOGO__", logo.group(1))
    return modelo.replace(MARCA_DOS_DADOS, str(json_script(dados, "dados")))


def gerar_pdfs(lista_de_dados, renderizar=None):
    """Um PDF por item de `lista_de_dados`, num Chrome só. A página já traz capa, rodapé e número: nada de cabeçalho do Chrome.
    `renderizar`: quem monta o HTML de cada item (padrão: o relatório de presença)."""
    renderizar = renderizar or renderizar_html
    from playwright.sync_api import sync_playwright

    executavel = CAMINHO_CHROME if Path(CAMINHO_CHROME).exists() else None
    saida = []
    with sync_playwright() as p:
        navegador = p.chromium.launch(executable_path=executavel, headless=True)
        try:
            for dados in lista_de_dados:
                pagina = navegador.new_page()
                pagina.set_content(renderizar(dados), wait_until="load")
                pagina.evaluate("document.fonts.ready.then(() => true)")
                saida.append(pagina.pdf(prefer_css_page_size=True, print_background=True))
                pagina.close()
        finally:
            navegador.close()
    return saida


def gerar_pdf(dados):
    return gerar_pdfs([dados])[0]


def gerar_pdf_sem_treinamento(dados):
    return gerar_pdfs([dados], renderizar_html_sem_treinamento)[0]


def periodo_no_nome(inicio, fim):
    """Mês inteiro -> "07-26"; um dia só -> "15-07-26"; senão "24-04-26 a 09-12-26" (barra não vale em nome de arquivo)."""
    if not inicio and not fim:
        return "sem data"
    curto = lambda d: d.strftime("%d-%m-%y") if d else "?"
    if inicio and fim and inicio.day == 1 and (inicio.year, inicio.month) == (fim.year, fim.month) and (fim + timedelta(days=1)).day == 1:
        return inicio.strftime("%m-%y")
    if inicio == fim:
        return curto(inicio)
    return f"{curto(inicio)} a {curto(fim)}"


def nome_do_arquivo(dados, inicio, fim, extensao="pdf", prefixo="Relatório"):
    """Ex.: "Relatório ABC - 07-26.pdf" (mês inteiro) ou "Relatório ABC - 24-04-26 a 09-12-26.pdf"."""
    quem = " ".join(re.sub(r'[\\/:*?"<>|]+', " ", dados.get("sigla") or "").split())   # sem os caracteres que nome de arquivo não aceita
    return f"{prefixo} {quem} - {periodo_no_nome(inicio, fim)}.{extensao}" if quem else f"{prefixo} - {periodo_no_nome(inicio, fim)}.{extensao}"


def pdfs_por_campo(filtros):
    """[(nome do arquivo, PDF, registros)]: um PDF por campo, cada um só com os dados daquele campo, em ordem alfabética de campo."""
    sem_treino = filtrar({**filtros, "campos": []}).exclude(treinamento__in=[SEM_TREINAMENTO, ""])
    siglas = sorted(set(sem_treino.exclude(campo="").values_list("campo", flat=True)))
    escolhidos = [s.upper() for s in _lista(filtros.get("campos"))]
    siglas = [s for s in siglas if not escolhidos or s in escolhidos]
    por_campo = [dados_do_relatorio({**filtros, "campos": [s]}) for s in siglas]
    periodos = [periodo_efetivo({**filtros, "campos": [s]}) for s in siglas]   # "Todos": as datas de cada campo
    return [(nome_do_arquivo(dados, inicio, fim), pdf, len(dados["registros"]))
            for dados, (inicio, fim), pdf in zip(por_campo, periodos, gerar_pdfs(por_campo) if por_campo else [])]


def zip_de_todos_os_campos(filtros):
    """(bytes do ZIP, quantos campos): um PDF por campo, cada um só com os dados daquele campo."""
    arquivos = pdfs_por_campo(filtros)
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, pdf, _ in arquivos:
            z.writestr(nome, pdf)
    return memoria.getvalue(), len(arquivos)


def campos_do_email_todos(filtros):
    """Siglas dos campos que entram no e-mail "Todos" (um PDF para cada), com o que a tela escolheu."""
    sem_treino = filtrar({**filtros, "campos": []}).exclude(treinamento__in=[SEM_TREINAMENTO, ""])
    siglas = sorted(set(sem_treino.exclude(campo="").values_list("campo", flat=True)))
    escolhidos = [s.upper() for s in _lista(filtros.get("campos"))]
    return [s for s in siglas if not escolhidos or s in escolhidos]


# ----------------------------------------------------------------- e-mail ao campo

ASSUNTO = "Relatório de presença em treinamento - {sigla} - {inicio} a {fim}"
MENSAGEM = """Prezados, bom dia.

Segue em anexo o relatório de presença em treinamento do campo {sigla}, referente ao período de {inicio} a {fim}.

Em caso de dúvidas, entrem em contato com o suporte SOC: (00) 90000-0000 ou suporte@exemplo.org

Atenciosamente,
Suporte de Sistemas"""
COPIA_PADRAO = "suporte@exemplo.org"
# Relatório com "Todos" os campos: um PDF só, para a equipe responsável (e não para o responsável de um campo).
SIGLA_TODOS = "TODOS"
DESTINO_TODOS = "responsavel.todos@exemplo.org"
COPIA_TODOS = "assistente.sst@exemplo.org"


def texto_do_email(sigla, inicio, fim):
    def br(d):
        return d.strftime("%d/%m/%Y") if d else "—"
    todos = sigla == SIGLA_TODOS
    partes = {"sigla": "Todos os campos" if todos else sigla, "inicio": br(inicio), "fim": br(fim)}
    corpo = MENSAGEM.format(**partes)
    if todos:
        corpo = corpo.replace("o relatório de presença em treinamento do campo Todos os campos",
                              "os relatórios de presença em treinamento de todos os campos institucionais (um arquivo PDF para cada campo)")
    return ASSUNTO.format(**partes), corpo
