"""
Excel dos atendimentos com pendência (tela de Exames): todos os atendimentos, não só os 500 da tela.
Mesmos dados da tela (nome e código do funcionário, unidade, setor, ficha); sem CPF nem resultado de exame.
"""
import io

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

COLUNAS = [("Funcionário", 38), ("Código SOC", 12), ("Empresa", 44), ("Unidade", 40), ("Setor", 30), ("Data do atendimento", 16),
           ("Tipo de atendimento", 18), ("Ficha (SOC)", 14), ("Situação", 20), ("Pendência", 38)]


def gerar_excel_pendencias(linhas, resumo, inicio, fim, escopo="", filtro_pendencia=""):
    """`linhas` = lista de pendências (as mesmas dicts da tela); `resumo` = [{"pendencia", "qtd"}]."""
    livro = openpyxl.Workbook()
    aba = livro.active
    aba.title = "Pendências"
    aba.append([t for t, _ in COLUNAS])
    for celula in aba[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="00558C")
        celula.alignment = Alignment(vertical="center", wrap_text=True)
    for i, (_, largura) in enumerate(COLUNAS, start=1):
        aba.column_dimensions[get_column_letter(i)].width = largura
    for p in linhas:
        aba.append([p["funcionario"], p["codigo"], p["empresa"], p["unidade"], p["setor"], p["data_ficha"], p["tipo"], p["ficha"],
                    p["situacao"], p["pendencia"]])
        aba.cell(row=aba.max_row, column=6).number_format = "DD/MM/YYYY"
    aba.freeze_panes = "A2"
    aba.auto_filter.ref = f"A1:{get_column_letter(len(COLUNAS))}{max(aba.max_row, 2)}"

    resumo_aba = livro.create_sheet("Resumo")
    resumo_aba.append(["Atendimentos com pendência"])
    resumo_aba["A1"].font = Font(bold=True, size=14)
    resumo_aba.append(["Período", f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}"])
    if escopo:
        resumo_aba.append(["Filtro", escopo])
    if filtro_pendencia:
        resumo_aba.append(["Pendência exportada", filtro_pendencia])
    resumo_aba.append([])
    resumo_aba.append(["Pendência", "Atendimentos"])
    for celula in resumo_aba[resumo_aba.max_row]:
        celula.font = Font(bold=True)
    for r in resumo:
        resumo_aba.append([r["pendencia"], r["qtd"]])
    resumo_aba.append(["Total", sum(r["qtd"] for r in resumo)])
    resumo_aba.cell(row=resumo_aba.max_row, column=1).font = Font(bold=True)
    resumo_aba.column_dimensions["A"].width = 42
    resumo_aba.column_dimensions["B"].width = 30
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()
