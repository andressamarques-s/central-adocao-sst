"""
Excel da tela de Questionários: as mesmas linhas e os mesmos números que estão na tela, com os filtros dela.
Só totais por questionário: não mostra quem respondeu.
"""
import io

import openpyxl
from django.utils import timezone
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .questionarios import FAIXAS_FILTRO, ROTULOS_FILTRO, SITUACOES, resumo_por_empresa

SEM_DADO = "Sem dado por unidade"

COLUNAS = [("Empresa", 34), ("Código", 10), ("Questionário", 42), ("Modelo", 28), ("Público", 40), ("Início", 12), ("Fim", 12),
           ("Situação", 15), ("Anônimo", 13), ("Enviados", 11), ("Respondidos", 13), ("Sem resposta", 13), ("% de respostas", 14)]
COLUNAS_RESUMO = [("Empresa", 42), ("Questionários", 15), ("Enviados", 12), ("Respondidos", 13), ("% de respostas", 15)]


def _fracao(percentual):
    return None if percentual is None else percentual / 100


def _numero(valor, sem_dado):
    return SEM_DADO if sem_dado else valor


def _montar(aba, colunas, linhas, formatos=None):
    aba.append([titulo for titulo, _ in colunas])
    for linha in linhas:
        aba.append(linha)
    for celulas in aba.iter_rows(min_row=2):
        for indice, celula in enumerate(celulas, start=1):
            if isinstance(celula.value, str):
                celula.data_type = "s"  # texto que começa com "=" continua texto: o Excel não executa como fórmula
            celula.alignment = Alignment(vertical="top", wrap_text=True)
            if formatos and indice in formatos:
                celula.number_format = formatos[indice]
    for celula in aba[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="00558C")
        celula.alignment = Alignment(vertical="center", wrap_text=True)
    for indice, (_, largura) in enumerate(colunas, start=1):
        aba.column_dimensions[get_column_letter(indice)].width = largura
    aba.freeze_panes = "A2"
    aba.page_setup.orientation = "landscape"
    aba.page_setup.fitToWidth = 1
    aba.page_setup.fitToHeight = 0
    aba.sheet_properties.pageSetUpPr.fitToPage = True
    aba.print_title_rows = "1:1"


def _texto_do_pedido(campo, pedido):
    """Como o filtro aparece na aba "Sobre": o texto escolhido ou digitado, ou "de ... até ..." nas faixas."""
    if campo in FAIXAS_FILTRO:
        return pedido.replace(">=", "de ").replace("<=", "até ").replace(";", " ")
    return pedido[1:]


def gerar_excel_questionarios(linhas, inicio, fim, escopo="", situacao="", busca="", colunas=None):
    """`linhas` = as de painel_questionarios, já filtradas."""
    livro = openpyxl.Workbook()
    aba = livro.active
    aba.title = "Questionários"
    _montar(aba, COLUNAS,
            [[l["empresa"], l["codigo"], l["nome"], l["modelo"], l["publico"], l["inicio"], l["fim"],
              SITUACOES.get(l["situacao"], l["situacao"]), {True: "Sim", False: "Não"}.get(l["anonimo"], "Não informado"),
              *(_numero(valor, l["sem_dado_por_unidade"]) for valor in
                (l["gerados"], l["respondidos"], l["pendentes"], _fracao(l["respostas_pct"])))] for l in linhas],
            {6: "dd/mm/yyyy", 7: "dd/mm/yyyy", 13: "0%"})
    aba.auto_filter.ref = aba.dimensions

    gerados = sum(l["gerados"] or 0 for l in linhas)
    respondidos = sum(l["respondidos"] or 0 for l in linhas)
    so_sem_dado = bool(linhas) and all(l["sem_dado_por_unidade"] for l in linhas)
    resumo = livro.create_sheet("Resumo por empresa")
    _montar(resumo, COLUNAS_RESUMO,
            [[e["empresa"], e["questionarios"], *(_numero(valor, e["gerados"] is None) for valor in
                                                  (e["gerados"], e["respondidos"], _fracao(e["respostas_pct"])))]
             for e in resumo_por_empresa(linhas)]
            + [["Total", len(linhas), *(_numero(valor, so_sem_dado) for valor in
                                        (gerados, respondidos, respondidos / gerados if gerados else None))]],
            {5: "0%"})
    for celula in resumo[resumo.max_row]:
        celula.font = Font(bold=True)

    leituras = [l["lido_em"] for l in linhas if l["lido_em"]]
    informacoes = [["Período", f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}"],
                   ["Empresa / unidade", escopo or "Todas as liberadas para o usuário"],
                   ["Situação", SITUACOES.get(situacao, "Todas")],
                   ["Busca", busca or "Sem busca"],
                   *([ROTULOS_FILTRO[campo], _texto_do_pedido(campo, pedido)] for campo, pedido in (colunas or {}).items()),
                   ["Gerado em", timezone.localtime().strftime("%d/%m/%Y %H:%M")],
                   ["Leitura mais recente dos totais pelo robô",
                    timezone.localtime(max(leituras)).strftime("%d/%m/%Y %H:%M") if leituras else "sem leitura registrada"],
                   ["O que entra", "Questionários cujo período cruza o período escolhido, inclusive os previstos."],
                   ["Totais", "São do questionário inteiro. Quando ele abrange várias unidades, não dá para separar por unidade."],
                   *([[SEM_DADO, "O questionário alcança unidades além das liberadas para você: fica fora das somas."]]
                     if any(l["sem_dado_por_unidade"] for l in linhas) else []),
                   ["Identificação", "O relatório não mostra quem respondeu."]]
    _montar(livro.create_sheet("Sobre"), [("Informação", 44), ("Valor", 90)], informacoes)

    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()
