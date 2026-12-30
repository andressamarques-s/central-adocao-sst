"""
Excel do indicador "Unidades sem treinamento" (Painel de presença): a lista inteira das unidades, o resumo por campo e
os filtros usados. Só nomes de unidade e de campo: sem nome de pessoa nem CPF.
"""
import io

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def _cabecalho(aba, titulos_e_larguras):
    aba.append([t for t, _ in titulos_e_larguras])
    for celula in aba[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="00558C")
        celula.alignment = Alignment(vertical="center", wrap_text=True)
    for i, (_, largura) in enumerate(titulos_e_larguras, start=1):
        aba.column_dimensions[get_column_letter(i)].width = largura
    aba.freeze_panes = "A2"


def gerar_excel_sem_treinamento(dados, escopo="", periodo="", atualizado_em=None):
    """`dados` = o que presenca.unidades_sem_treinamento devolve (esperadas, com, sem, pct, por_campo, lista)."""
    livro = openpyxl.Workbook()

    unidades = livro.active
    unidades.title = "Unidades sem treinamento"
    _cabecalho(unidades, [("Campo", 14), ("Unidade", 70)])
    for u in dados["lista"]:
        unidades.append([u["campo"], u["nome"]])
    unidades.auto_filter.ref = f"A1:B{max(unidades.max_row, 2)}"

    por_campo = livro.create_sheet("Por campo")
    _cabecalho(por_campo, [("Campo", 14), ("Unidades da lista", 18), ("Sem treinamento", 18), ("Com treinamento", 18), ("% sem treinamento", 18)])
    for c in dados["por_campo"]:
        por_campo.append([c["nome"], c["total"], c["qtd"], c["total"] - c["qtd"], c["pct"] / 100])
        por_campo.cell(row=por_campo.max_row, column=5).number_format = "0.0%"
    por_campo.auto_filter.ref = f"A1:E{max(por_campo.max_row, 2)}"

    resumo = livro.create_sheet("Resumo")
    resumo.append(["Unidades sem treinamento"])
    resumo["A1"].font = Font(bold=True, size=14)
    resumo.append(["Período", periodo or "Todos"])
    resumo.append(["Filtros", escopo or "Nenhum"])
    if atualizado_em:
        resumo.append(["Planilha do Suporte atualizada em", atualizado_em.astimezone().strftime("%d/%m/%Y %H:%M")])
    resumo.append([])
    resumo.append(["Unidades da lista", dados["esperadas"]])
    resumo.append(["Com treinamento no período", dados["com"]])
    resumo.append(["Sem treinamento", dados["sem"]])
    resumo.append(["% sem treinamento", dados["pct"] / 100])
    resumo.cell(row=resumo.max_row, column=2).number_format = "0.0%"
    resumo.column_dimensions["A"].width = 38
    resumo.column_dimensions["B"].width = 60
    for linha in resumo.iter_rows(min_row=2, max_col=1):
        for celula in linha:
            celula.font = Font(bold=True)
    for linha in resumo.iter_rows(min_row=2, min_col=2, max_col=2):
        for celula in linha:
            celula.alignment = Alignment(horizontal="left", wrap_text=True)

    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()
