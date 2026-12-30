"""
Auditoria dos usuários do SOC: quem tem login, em quais empresas entra, quando acessou pela última vez
e quem pode ser inativado.

Usa dois Exporta Dados (cadastrados no admin):
- 208599 "Pessoas/Usuários" (parâmetro ativo): traz CD_USUARIO, LOGIN_USUARIO, USUARIO_ATIVO, DATA_ULTIMO_ACESSO...
- 221841 "Empresas de Acesso do Usuário" (parâmetro usuario): uma chamada por usuário.
  Não retorna nada para quem tem acesso a todas as empresas (TODAS_EMPRESAS = 1).

O comando auditar_usuarios_soc grava no banco (UsuarioSoc); a situação é calculada na hora, com o limite de
dias escolhido na tela.
"""
import re
import time
from datetime import datetime

from django.db import transaction
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import UsuarioSoc, UsuarioSocEmpresa
from .soc_cliente import SocErro

CODIGO_PESSOAS = "208599"
CODIGO_EMPRESAS_ACESSO = "221841"
DIAS_PADRAO = 90

NUNCA_ACESSOU = "Nunca acessou"
INATIVAR = "Sugerido inativar"
EM_USO = "Em uso"
SITUACOES = (NUNCA_ACESSOU, INATIVAR, EM_USO)

FORMATOS_DATA = ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d")
# O SOC gera login automático (ex.: cadastro de profissional) como nome colado + timestamp em milissegundos
LOGIN_AUTOMATICO = re.compile(r"\d{13}$")

COLUNAS = [
    ("Situação", "situacao", 20),
    ("Dias sem acesso", "dias", 16),
    ("Último acesso", "ultimo_acesso", 18),
    ("Cód. usuário", "codigo", 13),
    ("Login", "login", 30),
    ("Login automático", "login_automatico", 17),
    ("Nome", "nome", 40),
    ("E-mail", "email", 36),
    ("Usuário ativo", "usuario_ativo", 14),
    ("Todas as empresas", "todas_empresas", 18),
    ("Qtd. empresas", "qtd_empresas", 14),
    ("Só empresas inativas", "so_empresas_inativas", 20),
    ("Empresas de acesso", "empresas_texto", 70),
]
COLUNAS_EMPRESAS = [
    ("Cód. usuário", "codigo", 13),
    ("Login", "login", 30),
    ("Nome", "nome", 40),
    ("Situação", "situacao", 20),
    ("Último acesso", "ultimo_acesso", 18),
    ("Cód. empresa", "empresa_codigo", 13),
    ("Empresa", "empresa_nome", 55),
    ("Empresa ativa", "empresa_ativa", 14),
]
CORES = {NUNCA_ACESSOU: "F4CCCC", INATIVAR: "FCE5CD"}


def para_data_acesso(texto):
    texto = (texto or "").strip()
    for formato in FORMATOS_DATA:
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def eh_usuario(registro):
    """O cadastro de Pessoas traz também quem não tem login; usuário é quem tem CD_USUARIO."""
    return str(registro.get("CD_USUARIO") or "").strip() not in ("", "0")


def sim(valor):
    return str(valor or "").strip().lower() in ("1", "sim", "s")


def sim_nao(valor):
    return "Sim" if valor else "Não"


def classificar(ultimo, hoje, dias_limite):
    """(situação, dias sem acesso). Sem data = nunca acessou."""
    if not ultimo:
        return NUNCA_ACESSOU, None
    dias = (hoje - ultimo).days
    return (INATIVAR if dias > dias_limite else EM_USO), dias


def montar_linhas(registros, hoje, dias_limite, so_ativos=True):
    """Uma linha por usuário (o SOC pode repetir a pessoa), dos mais parados para os mais recentes."""
    usuarios = {}
    for registro in filter(eh_usuario, registros):
        if so_ativos and not sim(registro.get("USUARIO_ATIVO")):
            continue
        codigo = str(registro["CD_USUARIO"]).strip()
        login = registro.get("LOGIN_USUARIO") or ""
        ultimo = para_data_acesso(registro.get("DATA_ULTIMO_ACESSO"))
        todas = sim(registro.get("TODAS_EMPRESAS"))
        usuarios[codigo] = linha_base(codigo, login, registro.get("NOME") or "", registro.get("EMAIL") or "", ultimo,
                                      sim(registro.get("USUARIO_ATIVO")), todas, bool(LOGIN_AUTOMATICO.search(login)),
                                      hoje, dias_limite)
    return ordenar(usuarios.values())


def linha_base(codigo, login, nome, email, ultimo, ativo, todas, automatico, hoje, dias_limite):
    situacao, dias = classificar(ultimo, hoje, dias_limite)
    return {
        "situacao": situacao, "dias": dias, "ultimo_acesso": ultimo, "codigo": codigo, "login": login,
        "login_automatico": sim_nao(automatico), "nome": nome, "email": email,
        "usuario_ativo": sim_nao(ativo), "todas_empresas": sim_nao(todas),
        "empresas": [], "empresas_lidas": False, "qtd_empresas": "Todas" if todas else None,
        "so_empresas_inativas": "", "empresas_texto": "Todas" if todas else "",
    }


def ordenar(linhas):
    # Nunca acessou primeiro, depois quem está há mais tempo sem entrar
    return sorted(linhas, key=lambda l: (l["dias"] is not None, -(l["dias"] or 0), l["nome"]))


def aplicar_empresas(linha, registros):
    linha["empresas"] = [{"empresa_codigo": str(r.get("CODIGOEMPRESA") or ""), "empresa_nome": r.get("NOMEEMPRESA") or "",
                          "empresa_ativa": sim_nao(sim(r.get("EMPRESAATIVA")))} for r in registros]
    linha["empresas_lidas"] = True
    linha["qtd_empresas"] = len(linha["empresas"])
    linha["so_empresas_inativas"] = sim_nao(linha["empresas"] and all(e["empresa_ativa"] == "Não" for e in linha["empresas"]))
    linha["empresas_texto"] = "; ".join(f"{e['empresa_codigo']} - {e['empresa_nome']}" for e in linha["empresas"])


def preencher_empresas(cliente, modulo, linhas, pausa=0.3, progresso=None):
    """Uma chamada por usuário (menos quem acessa todas). Devolve a lista de erros (usuário: mensagem)."""
    erros = []
    pendentes = [l for l in linhas if l["todas_empresas"] == "Não"]
    for posicao, linha in enumerate(pendentes, start=1):
        try:
            aplicar_empresas(linha, cliente.consultar(modulo, {"usuario": linha["codigo"]}))
        except (SocErro, OSError) as erro:
            linha["empresas_texto"] = "ERRO na consulta"
            erros.append(f"{linha['codigo']}: {erro}")
        if progresso and posicao % 50 == 0:
            progresso(f"  empresas: {posicao}/{len(pendentes)} usuários")
        time.sleep(pausa)
    return erros


# ----------------------------------------------------------------- banco

@transaction.atomic
def gravar(linhas, lido_em):
    """
    Regrava a lista de usuários. Quem saiu da lista (inativado no SOC) sai do banco. As empresas só são
    trocadas para quem teve as empresas lidas agora: erro na consulta ou --sem-empresas mantém as anteriores.
    """
    codigos = [l["codigo"] for l in linhas]
    UsuarioSoc.objects.exclude(codigo__in=codigos).delete()
    existentes = {u.codigo: u for u in UsuarioSoc.objects.filter(codigo__in=codigos)}
    for linha in linhas:
        valores = {"login": linha["login"][:150], "nome": linha["nome"][:255], "email": linha["email"][:255],
                   "ultimo_acesso": linha["ultimo_acesso"], "usuario_ativo": linha["usuario_ativo"] == "Sim",
                   "todas_empresas": linha["todas_empresas"] == "Sim",
                   "login_automatico": linha["login_automatico"] == "Sim", "lido_em": lido_em}
        usuario = existentes.get(linha["codigo"])
        if usuario:
            for campo, valor in valores.items():
                setattr(usuario, campo, valor)
        else:
            usuario = UsuarioSoc(codigo=linha["codigo"], **valores)
        if linha["empresas_lidas"] or linha["todas_empresas"] == "Sim":
            usuario.empresas_lidas = True
        usuario.save()
        if linha["empresas_lidas"] or linha["todas_empresas"] == "Sim":
            usuario.empresas.all().delete()
            UsuarioSocEmpresa.objects.bulk_create(
                UsuarioSocEmpresa(usuario=usuario, empresa_codigo=e["empresa_codigo"], empresa_nome=e["empresa_nome"][:255],
                                  empresa_ativa=e["empresa_ativa"] == "Sim")
                for e in {e["empresa_codigo"]: e for e in linha["empresas"]}.values())


def linhas_do_banco(hoje, dias_limite, empresas=None):
    """As mesmas linhas de montar_linhas, a partir do que foi gravado (com as empresas)."""
    linhas = []
    for u in UsuarioSoc.objects.prefetch_related("empresas"):
        linha = linha_base(u.codigo, u.login, u.nome, u.email, u.ultimo_acesso, u.usuario_ativo, u.todas_empresas,
                           u.login_automatico, hoje, dias_limite)
        if u.empresas_lidas and not u.todas_empresas:
            aplicar_empresas(linha, [{"CODIGOEMPRESA": e.empresa_codigo, "NOMEEMPRESA": e.empresa_nome,
                                      "EMPRESAATIVA": "sim" if e.empresa_ativa else "não"}
                                     for e in sorted(u.empresas.all(), key=lambda e: e.empresa_nome)])
        linhas.append(linha)
    if empresas is not None:  # "Minha carteira": quem acessa alguma delas (ou todas)
        linhas = [l for l in linhas if l["todas_empresas"] == "Sim" or any(e["empresa_codigo"] in empresas for e in l["empresas"])]
    return ordenar(linhas)


def ultima_leitura():
    return UsuarioSoc.objects.order_by("-lido_em").values_list("lido_em", flat=True).first()


def painel_usuarios(hoje, dias_limite, so_empresas=None):
    linhas = linhas_do_banco(hoje, dias_limite, so_empresas)
    indicadores = {
        "total": len(linhas),
        "nunca": sum(1 for l in linhas if l["situacao"] == NUNCA_ACESSOU),
        "inativar": sum(1 for l in linhas if l["situacao"] == INATIVAR),
        "em_uso": sum(1 for l in linhas if l["situacao"] == EM_USO),
        "automaticos": sum(1 for l in linhas if l["login_automatico"] == "Sim"),
        "todas_empresas": sum(1 for l in linhas if l["todas_empresas"] == "Sim"),
        "so_inativas": sum(1 for l in linhas if l["so_empresas_inativas"] == "Sim"),
    }
    empresas = {}
    for linha in linhas:
        for e in linha["empresas"]:
            if so_empresas is not None and e["empresa_codigo"] not in so_empresas:
                continue  # o seletor da tela só oferece as da carteira
            empresas.setdefault(e["empresa_codigo"], e["empresa_nome"])
    usuarios = [{**{k: v for k, v in l.items() if k not in ("empresas_texto",)},
                 "ultimo_acesso": l["ultimo_acesso"].isoformat() if l["ultimo_acesso"] else None} for l in linhas]
    return {"dias": dias_limite, "indicadores": indicadores, "usuarios": usuarios, "lido_em": ultima_leitura(),
            "empresas": sorted(({"codigo": c, "nome": n} for c, n in empresas.items()), key=lambda e: e["nome"])}


# ----------------------------------------------------------------- planilha

def gerar_planilha(linhas, destino, dias_limite):
    """`destino`: caminho do arquivo ou um objeto de arquivo (ex.: resposta HTTP)."""
    planilha = Workbook()
    aba = planilha.active
    aba.title = "Usuários"
    escrever(aba, COLUNAS, linhas)

    por_empresa = planilha.create_sheet("Empresas por usuário")
    linhas_empresa = []
    for linha in linhas:
        if linha["todas_empresas"] == "Sim":
            linhas_empresa.append({**linha, "empresa_codigo": "", "empresa_nome": "Todas as empresas", "empresa_ativa": ""})
        for empresa in linha["empresas"]:
            linhas_empresa.append({**linha, **empresa})
    escrever(por_empresa, COLUNAS_EMPRESAS, linhas_empresa)

    resumo = planilha.create_sheet("Resumo")
    resumo.append(["Critério", f"Sem acesso há mais de {dias_limite} dias"])
    for situacao in SITUACOES:
        resumo.append([situacao, sum(1 for l in linhas if l["situacao"] == situacao)])
    resumo.append(["Total", len(linhas)])
    resumo.append([])
    resumo.append(["Login automático", sum(1 for l in linhas if l["login_automatico"] == "Sim")])
    resumo.append(["Acessa todas as empresas", sum(1 for l in linhas if l["todas_empresas"] == "Sim")])
    resumo.append(["Só empresas inativas", sum(1 for l in linhas if l["so_empresas_inativas"] == "Sim")])
    resumo.column_dimensions["A"].width = 26
    resumo.column_dimensions["B"].width = 34
    planilha.save(destino)


def escrever(aba, colunas, linhas):
    aba.append([titulo for titulo, _, _ in colunas])
    for celula in aba[1]:
        celula.font = Font(bold=True)
    campos = [campo for _, campo, _ in colunas]
    for linha in linhas:
        aba.append([linha.get(campo) for campo in campos])
        cor = CORES.get(linha["situacao"])
        if cor:
            aba.cell(row=aba.max_row, column=campos.index("situacao") + 1).fill = PatternFill("solid", fgColor=cor)
        aba.cell(row=aba.max_row, column=campos.index("ultimo_acesso") + 1).number_format = "DD/MM/YYYY"
    for indice, (_, _, largura) in enumerate(colunas, start=1):
        aba.column_dimensions[get_column_letter(indice)].width = largura
    aba.freeze_panes = "A2"
    aba.auto_filter.ref = aba.dimensions
