"""
Exportação da Convocação de exames em Excel e PDF, com as colunas da planilha que a equipe
preenchia à mão. O CPF não fica no banco: é buscado no SOC (Funcionários, 193228) na hora de
exportar e vai só para o arquivo.
"""
import re
from collections import Counter, defaultdict
from datetime import date
from io import BytesIO

from django.conf import settings

from .models import Modulo
from .soc_cliente import SocCliente

MESES_EXTENSO = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro",
                 "Outubro", "Novembro", "Dezembro"]
SITUACOES = {"VENCIDO": "Vencido", "NO MES": "No mês", "A VENCER": "A vencer", "REALIZADO": "Realizado",
             "SEM DATA": "Sem data"}
COLUNAS = ["Código", "Empresa", "Unidade do Funcionário", "CNPJ da Unidade", "Cargo do Funcionário", "Funcionário",
           "CPF Funcionário", "Dt. Admissão", "Exame", "Último Pedido", "Data Resultado", "Periodicidade",
           "Refazer em", "Mês prev.", "Mês prev. Nº", "Situação", "Ajuste da equipe"]
AZUL = "00558C"
ROXO = "7A4AC9"
VERDE = "0B6B3A"
LOGO = settings.BASE_DIR.parent / "frontend" / "public" / "imagens" / "logo-demo.png"


def cpfs_da_empresa(empresa):
    """{funcionário: CPF} direto do SOC - não é gravado."""
    modulo = Modulo.objects.get(codigo="193228")
    return {str(r.get("CODIGO")): (r.get("CPF") or "") for r in SocCliente(timeout=180).consultar(modulo, {"empresa": empresa})}


def formatar_cpf(cpf):
    numeros = "".join(c for c in str(cpf or "") if c.isdigit())
    if len(numeros) != 11:
        return str(cpf or "")
    return f"{numeros[:3]}.{numeros[3:6]}.{numeros[6:9]}-{numeros[9:]}"


def _br(dia):
    return dia.strftime("%d/%m/%Y") if dia else ""


def _texto_ajuste(a):
    """Coluna "Ajuste da equipe": a data do SOC e o motivo (a data ajustada já vai em "Refazer em")."""
    if not a:
        return ""
    texto = f"Data no SOC: {_br(a['data_soc']) or 'sem data'} · {a['motivo']}"
    return texto + (f" · {a['observacao']}" if a["observacao"] else "") + (f" ({a['por']}, {_br(a['em'])})" if a["por"] else "")


def montar_linhas(empresa, linhas, cpfs):
    saida = []
    for l in linhas:
        refazer = l["refazer"]
        saida.append({
            "valores": [empresa["codigo"], empresa["nome"], l["unidade"], l["cnpj_unidade"], l["cargo"], l["funcionario"],
                        formatar_cpf(cpfs.get(l["funcionario_codigo"], "")), _br(l["admissao"]), l["exame"],
                        _br(l["ultimo_pedido"]) or ("nunca realizado" if l["nunca_realizado"] else ""),
                        _br(l["data_resultado"]), f"{l['periodicidade']} meses" if l["periodicidade"] else "",
                        _br(refazer), MESES_EXTENSO[refazer.month - 1] if refazer else "", refazer.month if refazer else "",
                        SITUACOES.get(l["situacao"], l["situacao"]), _texto_ajuste(l.get("ajuste"))],
            "calculado": l["refazer_calculado"], "ajustado": bool(l.get("ajuste")),
        })
    return saida


def resumo_exportacao(empresa, linhas):
    """
    Quantidade de exames do relatório: por empresa no de várias empresas, por unidade no de uma só.
    Devolve (nome da coluna, [(rótulo, quantidade)]) já com os filtros aplicados (conta as linhas que saem no arquivo).
    """
    if empresa.get("varias"):
        contagem = Counter((l["valores"][1], l["valores"][0]) for l in linhas)
        return "Empresa", [(f"{nome} ({codigo})", q) for (nome, codigo), q in sorted(contagem.items(), key=lambda x: str(x[0][0]).lower())]
    coluna = COLUNAS.index("Unidade do Funcionário")
    contagem = Counter(l["valores"][coluna] or "Sem unidade" for l in linhas)
    return "Unidade", sorted(contagem.items(), key=lambda x: x[0].lower())


def _aba_resumo(livro, empresa, titulo, linhas):
    from openpyxl.styles import Font

    coluna, totais = resumo_exportacao(empresa, linhas)
    aba = livro.active
    aba.title = "Resumo"
    aba.append([titulo])
    aba["A1"].font = Font(bold=True, size=13, color=AZUL)
    aba.append([coluna, "Quantidade de exames"])
    _cabecalho(aba, 2)
    for rotulo, quantidade in totais:
        aba.append([rotulo, quantidade])
    aba.append(["Total", len(linhas)])
    for celula in aba[aba.max_row]:
        celula.font = Font(bold=True)
    aba.column_dimensions["A"].width = 60
    aba.column_dimensions["B"].width = 22
    aba.freeze_panes = "A3"


def gerar_excel(empresa, titulo, linhas):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    livro = Workbook()
    _aba_resumo(livro, empresa, titulo, linhas)
    aba = livro.create_sheet("Convocação")
    aba.append([titulo])
    aba["A1"].font = Font(bold=True, size=13, color=AZUL)
    aba.append(["Datas em roxo: \"Refazer em\" calculado pelo sistema (o SOC não informou) - conferir. "
                "Datas em verde: ajustadas pela equipe (a data do SOC está na coluna \"Ajuste da equipe\")."])
    aba["A2"].font = Font(italic=True, size=9, color=ROXO)
    aba.append(COLUNAS)
    for celula in aba[3]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor=AZUL)
        celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for linha in linhas:
        aba.append(linha["valores"])
        if linha["calculado"]:
            celula = aba.cell(row=aba.max_row, column=COLUNAS.index("Refazer em") + 1)
            celula.font = Font(bold=True, color=ROXO)
            celula.fill = PatternFill("solid", fgColor="F1EBFB")
        if linha["ajustado"]:
            celula = aba.cell(row=aba.max_row, column=COLUNAS.index("Refazer em") + 1)
            celula.font = Font(bold=True, color=VERDE)
            celula.fill = PatternFill("solid", fgColor="E3F6EC")
    larguras = [10, 28, 32, 20, 24, 30, 15, 12, 34, 13, 13, 12, 12, 11, 8, 11, 60]
    for i, largura in enumerate(larguras, start=1):
        aba.column_dimensions[get_column_letter(i)].width = largura
    aba.freeze_panes = "A4"
    aba.auto_filter.ref = f"A3:{get_column_letter(len(COLUNAS))}{max(aba.max_row, 3)}"
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


COLUNAS_VIDAS = ["Empresa", "Unidade", "Nome do colaborador", "CPF", "Data de admissão", "Data do último exame realizado",
                 "Tipo do último exame realizado"]


def gerar_excel_vidas(titulo, funcionarios, cpfs):
    """Relatório de vidas ativas: `funcionarios` de vidas.funcionarios_ativos; `cpfs` = {(empresa, funcionário): CPF}."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    livro = Workbook()
    resumo = livro.active
    resumo.title = "Resumo"
    resumo.append([titulo])
    resumo["A1"].font = Font(bold=True, size=13, color=AZUL)
    situacoes = sorted({f["situacao"] for f in funcionarios})
    resumo.append(["Empresa", "Vidas"] + situacoes)
    _cabecalho(resumo, 2)
    por_empresa = defaultdict(Counter)
    for f in funcionarios:
        por_empresa[f["empresa"]][f["situacao"]] += 1
    for empresa in sorted(por_empresa, key=str.lower):
        contagem = por_empresa[empresa]
        resumo.append([empresa, sum(contagem.values())] + [contagem[s] or "-" for s in situacoes])
    resumo.append(["Total", len(funcionarios)] + [sum(c[s] for c in por_empresa.values()) or "-" for s in situacoes])
    for celula in resumo[resumo.max_row]:
        celula.font = Font(bold=True)
    resumo.column_dimensions["A"].width = 44
    for i in range(2, len(situacoes) + 3):
        resumo.column_dimensions[get_column_letter(i)].width = 14
    resumo.freeze_panes = "A3"
    aba = livro.create_sheet("Vidas ativas")
    aba.append([titulo])
    aba["A1"].font = Font(bold=True, size=13, color=AZUL)
    aba.append(COLUNAS_VIDAS)
    for celula in aba[2]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor=AZUL)
        celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for f in funcionarios:
        aba.append([f["empresa"], f["unidade"], f["nome"], formatar_cpf(cpfs.get((f["empresa_codigo"], f["funcionario_codigo"]), "")),
                    _br(f["admissao"]), _br(f["ultimo_exame"]) or "-", f["tipo_ultimo_exame"]])
    for i, largura in enumerate([30, 32, 34, 15, 14, 18, 24], start=1):
        aba.column_dimensions[get_column_letter(i)].width = largura
    aba.freeze_panes = "A3"
    aba.auto_filter.ref = f"A2:{get_column_letter(len(COLUNAS_VIDAS))}{max(aba.max_row, 2)}"
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


def gerar_excel_riscos(titulo, cargos, com_nomes):
    """
    Cargos com pessoas e sem risco. `cargos` = [(instituição, unidade, setor, cargo, [nomes])]. Com `com_nomes`, uma linha
    por pessoa; sem, uma linha por cargo, só com a quantidade.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    def aba_de_tabela(aba, colunas, linhas, larguras):
        aba.append([titulo])
        aba["A1"].font = Font(bold=True, size=13, color=AZUL)
        aba.append(colunas)
        _cabecalho(aba, 2)
        for linha in linhas:
            aba.append(linha)
            for celula in aba[aba.max_row]:
                if celula.data_type == "f":  # texto do SOC que começa com "=" não pode virar fórmula
                    celula.data_type = "s"
        for i, largura in enumerate(larguras, start=1):
            aba.column_dimensions[get_column_letter(i)].width = largura
        aba.freeze_panes = "A3"
        aba.auto_filter.ref = f"A2:{get_column_letter(len(colunas))}{max(aba.max_row, 2)}"

    por_unidade = defaultdict(lambda: [0, 0])
    for instituicao, unidade, _, _, nomes in cargos:
        por_unidade[(instituicao, unidade)][0] += 1
        por_unidade[(instituicao, unidade)][1] += len(nomes)
    livro = Workbook()
    resumo = livro.active
    resumo.title = "Resumo"
    aba_de_tabela(resumo, ["Instituição", "Unidade", "Cargos sem risco", "Pessoas nesses cargos"],
                  [[i, u, c, p] for (i, u), (c, p) in por_unidade.items()], [50, 40, 18, 22])
    resumo.append(["Total", "", len(cargos), sum(len(c[4]) for c in cargos)])
    for celula in resumo[resumo.max_row]:
        celula.font = Font(bold=True)
    if com_nomes:
        linhas = [[i, u, s, c, nome] for i, u, s, c, nomes in cargos for nome in sorted(nomes)]
        ultima, largura = "Funcionário", 40
    else:
        linhas = [[i, u, s, c, len(nomes)] for i, u, s, c, nomes in cargos]
        ultima, largura = "Pessoas no cargo", 18
    aba_de_tabela(livro.create_sheet("Cargos sem risco"), ["Instituição", "Unidade", "Setor", "Cargo sem risco", ultima],
                  linhas, [50, 40, 30, 34, largura])
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


# 1ª fase: no arquivo das unidades (ZIP e anexo do e-mail), quem fez exame avulso entra junto com quem será inativado, porque a regra de
# cobrar o exame avulso fica para a 2ª fase. Mude para True quando essa regra for implantada: a seção "Exames avulso" volta separada.
EXAME_AVULSO_SEPARADO = False
COLUNAS_CONCILIACAO = COLUNAS_VIDAS + ["Exame na competência", "Ação recomendada", "Observação sobre a divergência"]


def _nome_arquivo(texto):
    return re.sub(r"[^\w\- ]+", "", texto.replace("/", "-")).strip()[:80] or "arquivo"


def _cabecalho(aba, linha):
    from openpyxl.styles import Alignment, Font, PatternFill
    for celula in aba[linha]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor=AZUL)
        celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def gerar_excel_conciliacao(empresa, divergentes, cpfs, referencia, inativados_exame=()):
    """
    Planilha de uma empresa para o RH: aba "Resumo" e uma aba por unidade. Em cada unidade, seções separadas (só saem as que
    têm gente): "Serão inativadas" (com quem fez exame avulso, enquanto EXAME_AVULSO_SEPARADO for False), "Exames avulso" (só se separado)
    e "Inativados com exame na competência". Sem observações por nome.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    def cpf_de(f):
        return formatar_cpf(cpfs.get((f["empresa_codigo"], f["funcionario_codigo"]), "")) or "-"

    livro = Workbook()
    resumo = livro.active
    resumo.title = "Resumo"
    resumo.append([f"Conciliação SOC x Contabilidade - {empresa}"])
    resumo["A1"].font = Font(bold=True, size=13, color=AZUL)
    resumo.append([f"Vidas do SOC que não constam na relação da Contabilidade ({referencia}). Cada aba é uma unidade. "
                   "São cobradas as vidas ativas e as inativadas nos últimos 30 dias."])
    tem_ja = any(d.get("ja_inativa") for d in divergentes)
    cabecalho = (["Unidade", "Serão inativadas"] + (["Já inativas (cobradas)"] if tem_ja else [])
                 + (["Exames avulso"] if EXAME_AVULSO_SEPARADO else []) + ["Inativados com exame", "Total"])
    resumo.append(cabecalho)
    _cabecalho(resumo, 3)

    # Quem já está inativo sai de "Serão inativadas": continua cobrado, mas não há o que inativar. A coluna só sai se houver.
    por_unidade = defaultdict(lambda: {"sem": [], "ja": [], "avulso": [], "inativados": []})
    for d in divergentes:
        grupo = "ja" if d.get("ja_inativa") else "avulso" if EXAME_AVULSO_SEPARADO and d.get("exame_competencia") else "sem"
        por_unidade[d["unidade"] or "Sem unidade"][grupo].append(d)
    for f in inativados_exame:
        por_unidade[f["unidade"] or "Sem unidade"]["inativados"].append(f)
    usados = {"Resumo"}
    soma = [0] * (len(cabecalho) - 2)
    for unidade in sorted(por_unidade):
        grupos = por_unidade[unidade]
        base = re.sub(r"[\[\]\*\?/\\:]", " ", unidade).strip()[:28] or "Unidade"
        titulo, n = base, 2
        while titulo.lower() in {u.lower() for u in usados}:
            titulo, n = f"{base[:26]} {n}", n + 1
        usados.add(titulo)
        quantidades = ([len(grupos["sem"])] + ([len(grupos["ja"])] if tem_ja else [])
                       + ([len(grupos["avulso"])] if EXAME_AVULSO_SEPARADO else []) + [len(grupos["inativados"])])
        soma = [a + b for a, b in zip(soma, quantidades)]
        resumo.append([unidade] + quantidades + [sum(quantidades)])
        aba = livro.create_sheet(titulo)

        def secao(texto, colunas, linhas):
            if not linhas:
                return
            if aba.max_row > 1:
                aba.append([])
            aba.append([texto])
            aba.cell(row=aba.max_row, column=1).font = Font(bold=True, size=12, color=AZUL)
            aba.append(colunas)
            _cabecalho(aba, aba.max_row)
            for linha in linhas:
                aba.append(linha)

        secao(f"Serão inativadas ({len(grupos['sem'])}):",
              ["Empresa", "Unidade", "Nome do colaborador", "CPF", "Data de admissão", "Data do último exame", "Tipo do último exame"],
              [[f["empresa"], f["unidade"], f["nome"], cpf_de(f), _br(f["admissao"]), _br(f["ultimo_exame"]) or "-", f["tipo_ultimo_exame"] or "-"]
               for f in sorted(grupos["sem"], key=lambda f: f["nome"].lower())])
        secao(f"Já inativas no SOC, ainda cobradas ({len(grupos['ja'])}): nada a inativar.",
              ["Empresa", "Unidade", "Nome do colaborador", "CPF", "Data de admissão", "Data de inativação", "Data do último exame", "Tipo do último exame"],
              [[f["empresa"], f["unidade"], f["nome"], cpf_de(f), _br(f["admissao"]), _br(f.get("inativacao")) or "-", _br(f["ultimo_exame"]) or "-",
                f["tipo_ultimo_exame"] or "-"] for f in sorted(grupos["ja"], key=lambda f: f["nome"].lower())])
        secao(f"Exames avulso ({len(grupos['avulso'])}): Vida não informada pela Contabilidade, com exame prestado no SOC.",
              ["Empresa", "Unidade", "Nome do colaborador", "CPF", "Data de admissão", "Data do exame", "Tipo do exame"],
              [[f["empresa"], f["unidade"], f["nome"], cpf_de(f), _br(f["admissao"]), _br(f["exame_competencia"]), f["tipo_exame_competencia"]]
               for f in grupos["avulso"]])
        secao(f"Inativados com exame na competência ({len(grupos['inativados'])}): Vida válida (Contabilidade x SOC) e inativada dentro da competência.",
              ["Empresa", "Unidade", "Nome do colaborador", "CPF", "Data de inativação", "Data do exame", "Tipo do exame"],
              [[f["empresa"], f["unidade"], f["nome"], cpf_de(f), _br(f.get("inativacao")) or "-", _br(f["exame_competencia"]), f["tipo_exame_competencia"]]
               for f in grupos["inativados"]])
        for i, largura in enumerate([30, 32, 34, 16, 16, 18, 24, 24], start=1):
            aba.column_dimensions[get_column_letter(i)].width = largura
        aba.freeze_panes = "A1"
    resumo.append(["Total"] + soma + [sum(soma)])
    for c in resumo[resumo.max_row]:
        c.font = Font(bold=True)
    resumo.column_dimensions["A"].width = 44
    for letra in "BCDEF":
        resumo.column_dimensions[letra].width = 22
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


def gerar_excel_inversos(inversos, referencia):
    """Sentido inverso (na Contabilidade, fora dos ativos do SOC): separado do escopo principal."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    livro = Workbook()
    aba = livro.active
    aba.title = "Contabilidade fora do SOC"
    aba.append([f"Na relação da Contabilidade, mas sem cadastro ativo no SOC ({referencia})"])
    aba["A1"].font = Font(bold=True, size=13, color=AZUL)
    aba.append(["Empresa na planilha", "Nome", "CPF informado", "Aba da planilha", "Observação"])
    _cabecalho(aba, 2)
    for p in sorted(inversos, key=lambda p: ((p.get("empresa") or "~").lower(), p["nome"].lower())):
        aba.append([p.get("empresa") or "-", p["nome"], formatar_cpf(p["cpf"]), p["aba"], p["observacao"]])
    for letra, largura in zip("ABCDE", (44, 40, 16, 22, 60)):
        aba.column_dimensions[letra].width = largura
    aba.freeze_panes = "A3"
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


def gerar_excel_competencia(competencia, contagem, cadastro, oficiais):
    """
    Documento total da competência: aba Resumo por empresa (número oficial do SOC, vidas da contagem e do cadastro atual,
    para ver se o nosso sistema bate) e aba com todas as vidas da contagem. Sem CPF.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    por_empresa = {}
    for v in contagem:
        e = por_empresa.setdefault(v["empresa_codigo"], {"nome": v["empresa"], "contagem": 0, "inativos": 0, "cadastro": 0})
        e["contagem"] += 1
        e["inativos"] += v["situacao"] == "Inativo"
    for v in cadastro:
        e = por_empresa.setdefault(v["empresa_codigo"], {"nome": v["empresa"], "contagem": 0, "inativos": 0, "cadastro": 0})
        e["cadastro"] += 1

    livro = Workbook()
    resumo = livro.active
    resumo.title = "Resumo"
    resumo.append([f"Vidas da competência {competencia} - todas as empresas"])
    resumo["A1"].font = Font(bold=True, size=13, color=AZUL)
    resumo.append(["Compara duas fotografias das vidas de cada empresa no SOC: as vidas cobradas pelo SOC no fechamento do mês "
               "e o cadastro de hoje (ativos, afastados, em férias e pendentes). A diferença costuma vir de quem foi "
               "admitido ou inativado depois do fechamento."])
    resumo.append(["Empresa", "Vidas cobradas pelo SOC", "Qtd. na lista nominal", "Dif. Número x Lista",
               "Inativos contabilizados no mês", "Cadastro Atual (hoje)", "Diferença (Atual vs. Fechamento)"])
    _cabecalho(resumo, 3)
    totais = [0] * 5
    for codigo, e in sorted(por_empresa.items(), key=lambda x: x[1]["nome"]):
        oficial = oficiais.get(codigo, 0)
        resumo.append([e["nome"], oficial, e["contagem"], e["contagem"] - oficial, e["inativos"], e["cadastro"], e["cadastro"] - oficial])
        totais = [t + x for t, x in zip(totais, [oficial, e["contagem"], e["contagem"] - oficial, e["inativos"], e["cadastro"]])]
    resumo.append(["Total", totais[0], totais[1], totais[2], totais[3], totais[4], totais[4] - totais[0]])
    for c in resumo[resumo.max_row]:
        c.font = Font(bold=True)
    resumo.column_dimensions["A"].width = 56
    for i in range(2, 8):
        resumo.column_dimensions[get_column_letter(i)].width = 22
    resumo.freeze_panes = "A4"

    aba = livro.create_sheet("Lista Nominal do Fechamento")
    aba.append(["Empresa", "Unidade", "Nome do colaborador", "Situação no fechamento", "Data de admissão", "Data de inativação",
                "Último exame realizado", "Tipo do último exame"])
    _cabecalho(aba, 1)
    for f in contagem:
        aba.append([f["empresa"], f["unidade"], f["nome"], f["situacao"], _br(f["admissao"]), _br(f.get("inativacao")) or "-",
                    _br(f["ultimo_exame"]) or "-", f["tipo_ultimo_exame"]])
    for i, largura in enumerate([40, 36, 36, 18, 14, 16, 18, 22], start=1):
        aba.column_dimensions[get_column_letter(i)].width = largura
    aba.freeze_panes = "A2"
    aba.auto_filter.ref = f"A1:H{max(aba.max_row, 1)}"
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


def gerar_excel_relatorio(competencia, rotulo_metodo, resultado, resumo_metodos):
    """
    Relatório geral da conciliação: o que bate e o que diverge entre o SOC e a Contabilidade (sem CPF, para sair na hora).
    `resumo_metodos` = [(rótulo do método, totais)] para o quadro comparativo da aba Resumo.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    livro = Workbook()
    resumo = livro.active
    resumo.title = "Resumo"
    resumo.append([f"Conciliação de vidas SOC x Contabilidade - competência {competencia}"])
    resumo["A1"].font = Font(bold=True, size=13, color=AZUL)
    resumo.append([f"Detalhes pelo método: {rotulo_metodo}. A comparação é pelo nome. Cada bloco abaixo soma exatamente o seu total."])
    resumo.append([])
    colunas_resumo = [rotulo for rotulo, _ in resumo_metodos]

    def bloco(titulo, linhas, campo_total):
        """Um bloco do resumo: as linhas somam o total da base (SOC ou planilha)."""
        resumo.append([titulo] + colunas_resumo)
        _cabecalho(resumo, resumo.max_row)
        for rotulo, campo in linhas:
            resumo.append([rotulo] + [totais[campo] for _, totais in resumo_metodos])
        resumo.append([f"Total ({'vidas do SOC' if campo_total == 'soc' else 'nomes da planilha'})"] + [totais[campo_total] for _, totais in resumo_metodos])
        for c in resumo[resumo.max_row]:
            c.font = Font(bold=True)
        resumo.append([])

    bloco("Vidas cobradas no SOC (ativas + inativadas nos últimos 30 dias)", [("Conferem com a planilha", "conferem"),
                           ("Não estão na planilha e não fizeram exame: serão inativadas", "avisar_serao_inativadas"),
                           ("Não estão na planilha e já estão inativas no SOC, ainda cobradas", "avisar_ja_inativas"),
                           ("Não estão na planilha, mas fizeram exame: cobrar só o exame (avulso)", "avulso")], "soc")
    resumo.append(["   do avulso: vida mantida ativa"] + [totais["avulso_manter"] for _, totais in resumo_metodos])
    resumo.append(["   do avulso: exame cobrado e vida inativada"] + [totais["avulso_inativar"] for _, totais in resumo_metodos])
    resumo.append(["TOTAL DE DIVERGÊNCIAS ENCONTRADAS (sem exame + exame avulso)"] + [totais["avisar"] + totais["avulso"] for _, totais in resumo_metodos])
    for c in resumo[resumo.max_row]:
        c.font = Font(bold=True, color=AZUL)
    resumo.append([])
    bloco("Nomes da planilha da Contabilidade", [("Conferem com o SOC", "conferem"),
                                                 ("Ativos no SOC, fora da contagem", "ativos_fora_contagem"),
                                                 ("Inativos no SOC (fora das vidas)", "inativos_fora"),
                                                 ("Não encontrados no SOC", "inversos"),
                                                 ("Admitidos no SOC depois do fechamento", "fora_janela")], "contabilidade")
    resumo.append(["Observação: dos que conferem, alguns já constam como inativos no SOC (aba \"Já inativas no SOC\")."])
    if resultado.get("grafia_parecida"):
        resumo.append([f"Observação: {len(resultado['grafia_parecida'])} conferem por grafia parecida (até 2 letras de diferença no nome): aba \"Grafia parecida\"."])
    resumo.column_dimensions["A"].width = 72
    for i in range(2, len(resumo_metodos) + 2):
        resumo.column_dimensions[get_column_letter(i)].width = 20

    # Abas pensadas para quem recebe o arquivo: cada uma diz o que fazer e só sai se tiver gente.
    def aba_sem_dado(titulo, aviso, colunas, linhas, larguras):
        if not linhas:
            return
        aba = livro.create_sheet(titulo)
        aba.append([aviso])
        aba["A1"].font = Font(bold=True, color=AZUL)
        aba.append(colunas)
        _cabecalho(aba, 2)
        for linha in linhas:
            aba.append(linha)
        for i, largura in enumerate(larguras, start=1):
            aba.column_dimensions[get_column_letter(i)].width = largura
        aba.freeze_panes = "A3"
        aba.auto_filter.ref = f"A2:{get_column_letter(len(colunas))}{max(aba.max_row, 2)}"

    def por_empresa_e_nome(f):
        return ((f["empresa"] or "").lower(), (f["unidade"] or "").lower(), f["nome"].lower())

    conferem = [[f["empresa"], f["unidade"], f["nome"], f["situacao"], _br(f["admissao"]), _br(f["ultimo_exame"]) or "-", f["tipo_ultimo_exame"] or "-"]
                for f in sorted(resultado["conferem"], key=por_empresa_e_nome)]
    aba_sem_dado("Conferem", "Pessoas ativas no SOC que constam na planilha da Contabilidade: nada a fazer.",
                 ["Empresa", "Unidade", "Nome do colaborador", "Situação no SOC", "Data de admissão", "Data do último exame", "Tipo do último exame"],
                 conferem, [34, 34, 34, 14, 14, 18, 22])

    sem_exame = [[f["empresa"], f["unidade"], f["nome"], _br(f["admissao"]), _br(f["ultimo_exame"]) or "-", f["tipo_ultimo_exame"] or "-", "Não está na Contabilidade e não realizou exame na competência", f["observacao"] or "-"]
                 for f in sorted(resultado["avisar"], key=por_empresa_e_nome) if not f.get("ja_inativa")]
    aba_sem_dado("Serão inativadas", "Pessoas ativas no SOC que não constam na planilha da Contabilidade e não fizeram exame na competência: serão inativadas no sistema, salvo justificativa.",
                 ["Empresa", "Unidade", "Nome do colaborador", "Data de admissão", "Data do último exame", "Tipo do último exame", "Situação", "Observação"],
                 sem_exame, [34, 34, 34, 14, 18, 22, 52, 50])

    ainda_cobradas = [[f["empresa"], f["unidade"], f["nome"], _br(f["admissao"]), _br(f.get("inativacao")) or "-", f["observacao"] or "-"]
                      for f in sorted(resultado["avisar"], key=por_empresa_e_nome) if f.get("ja_inativa")]
    aba_sem_dado("Já inativas, ainda cobradas", "Pessoas que não constam na planilha da Contabilidade e já estão inativas no SOC: ainda são cobradas nesta competência, mas não há o que inativar.",
                 ["Empresa", "Unidade", "Nome do colaborador", "Data de admissão", "Data de inativação", "Observação"],
                 ainda_cobradas, [34, 34, 34, 14, 16, 50])

    avulsos = [[f["empresa"], f["unidade"], f["nome"], _br(f["admissao"]), _br(f["exame_competencia"]), f["tipo_exame_competencia"],
                "Realizou exame na competência, mas não está na Contabilidade", "Manter ativa" if f.get("grupo") == "a" else "Cobrar exame e inativar", f["observacao"] or "-"]
               for f in sorted(resultado["avulso"], key=por_empresa_e_nome)]
    aba_sem_dado("Exames avulso", "Pessoas que não constam na planilha, mas fizeram exame na competência: a vida não é cobrada como vida mensal; cobra-se só o exame, de forma pontual. "
                 "Se a vida permanecer ativa na próxima competência, ela passa a ser cobrada pelo SOC.",
                 ["Empresa", "Unidade", "Nome do colaborador", "Data de admissão", "Data do exame", "Tipo do exame", "Situação", "Ação", "Observação"],
                 avulsos, [34, 34, 34, 14, 14, 22, 52, 26, 50])

    inativadas = [[f["empresa"], f["unidade"], f["nome"], _br(f["admissao"]), _br(f["inativacao"]) or "-", f["observacao"]]
                  for f in sorted(resultado["inativados"], key=lambda f: (f["inativacao"] is None, f["inativacao"] or date.min, f["nome"]))]
    inativadas += [[p.get("empresa") or "-", "-", p["nome"], "-", "-", p["observacao"]]
                   for p in sorted(resultado["inativos_fora"], key=lambda p: ((p.get("empresa") or "~").lower(), p["nome"].lower()))]
    aba_sem_dado("Já inativas no SOC", "Pessoas que constam na planilha da Contabilidade, mas já estão inativadas no SOC. A observação mostra desde quando.",
                 ["Empresa", "Unidade", "Nome do colaborador", "Data de admissão", "Data de inativação", "Observação"],
                 inativadas, [34, 34, 34, 14, 16, 70])

    def so_planilha(lista):
        return [[p.get("empresa") or "-", p["nome"], p["aba"], p["observacao"]]
                for p in sorted(lista, key=lambda p: ((p.get("empresa") or "~").lower(), p["nome"].lower()))]

    aba_sem_dado("Ativas fora da contagem", "Pessoas da planilha com cadastro ATIVO no SOC que não entraram na contagem do mês (quem tem um cadastro ativo está ativa). A observação mostra o cadastro ativo.",
                 ["Empresa na planilha", "Nome na planilha", "Aba da planilha", "Observação"], so_planilha(resultado.get("ativos_fora_contagem", [])), [44, 40, 24, 90])
    aba_sem_dado("Não encontradas no SOC", "Pessoas da planilha da Contabilidade que não encontramos no sistema SOC (conferir grafia do nome).",
                 ["Empresa na planilha", "Nome na planilha", "Aba da planilha", "Observação"], so_planilha(resultado["inversos"]), [44, 40, 24, 60])
    aba_sem_dado("Admitidas após o fechamento", "Pessoas da planilha admitidas no SOC depois do fechamento da contagem: entram na competência seguinte.",
                 ["Empresa na planilha", "Nome na planilha", "Aba da planilha", "Observação"], so_planilha(resultado["fora_janela"]), [44, 40, 24, 60])
    aba_sem_dado("Grafia parecida", "Nomes quase iguais (até 2 letras de diferença) na Contabilidade e no SOC: tratados como a mesma pessoa e contados em \"Conferem\". Revise os pares.",
                 ["Empresa", "Unidade", "Nome no SOC", "Nome na Contabilidade", "Semelhança", "Situação no SOC"],
                 [[g["empresa"], g["unidade"], g["nome_soc"], g["nome_contabilidade"], g["semelhanca"], g["situacao"]] for g in resultado.get("grafia_parecida", [])],
                 [44, 40, 38, 38, 12, 16])
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


REPETIDOS_EXPLICACAO = ("Mesmo nome em mais de um cadastro. Pode ser duas pessoas diferentes com o mesmo nome (homônimos) ou a mesma pessoa "
                        "cadastrada duas vezes. O sistema não consegue distinguir, então estas pessoas ficam de fora de entradas, saídas e divergências resolvidas. Confira no SOC.")
MESES_CURTOS = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


def _n(valor):
    """Número com ponto de milhar: 4171 -> "4.171"."""
    return f"{valor:,}".replace(",", ".")


def _mes_curto(mes):
    """"09/2026" -> "Set/26"."""
    return f"{MESES_CURTOS[int(mes[:2]) - 1]}/{mes[-2:]}"


def gerar_excel_comparativo(a, b, posicao, r, sincronizacao=None):
    """
    Relatório do comparativo de competências (sem CPF), com os mesmos nomes da tela. `a` = mês da planilha e `b` = mês comparado
    ("MM/AAAA"); `posicao` = "anterior" ou "posterior" (o mês comparado em relação ao da planilha); `sincronizacao` = {"MM/AAAA": texto}
    com a data da última atualização de cada contagem. Só saem as abas que têm gente.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    t, ta, tb = r["totais"], r["a"]["totais"], r["b"]["totais"]
    sincronizacao = sincronizacao or {}
    livro = Workbook()
    resumo = livro.active
    resumo.title = "Resumo"
    resumo.append([f"Vidas cobradas: {a} → {b}"])
    resumo["A1"].font = Font(bold=True, size=13, color=AZUL)
    resumo.append([f"Contabilidade de {a} conferida com as contagens do SOC de {a} e {b}"])
    resumo.append([f"A planilha da Contabilidade é de {a}. Quem foi admitido depois dela aparece como novo na contagem do SOC de {b}. "
                   f"O mês comparado ({b}) é {posicao} ao mês da planilha ({a})."])
    if sincronizacao:
        resumo.append([f"Contagem do SOC de {a} atualizada em {sincronizacao.get(a, 'sem registro')}. "
                       f"Contagem do SOC de {b} atualizada em {sincronizacao.get(b, 'sem registro')}."])
    resumo.append([])

    def bloco(titulo, linhas, destaque=None):
        resumo.append([titulo, "Quantidade"])
        _cabecalho(resumo, resumo.max_row)
        for rotulo, valor in linhas:
            resumo.append([rotulo, valor])
            if rotulo == destaque:
                for c in resumo[resumo.max_row]:
                    c.font = Font(bold=True)
        resumo.append([])

    bloco("Vidas cobradas no SOC", [(f"Vidas cobradas no SOC em {a}", t["vidas_a"]), (f"Vidas cobradas no SOC em {b}", t["vidas_b"]),
                                    (f"Diferença ({b} - {a})", t["diferenca"]), (f"Nomes na Contabilidade ({a})", t["planilha"])])
    bloco(f"Contabilidade × SOC de {a} (conciliação normal)",
          [("Conferem", ta["conferem"]), ("Sem exame", ta["avisar"]), ("Exame avulso", ta["avulso"]),
           ("Total de divergências", ta["avisar"] + ta["avulso"])], destaque="Total de divergências")
    bloco(f"Contabilidade × SOC de {b}",
          [("Conferem", tb["conferem"]), (f"No SOC de {b} e fora da Contabilidade", tb["avisar"]),
           (f"Na Contabilidade e fora do SOC de {b}", tb["inversos"])])
    bloco(f"Movimentação de {a[:2]} para {b[:2]} (SOC × SOC)", [("Novos na contagem", t["entraram"]), ("Saíram da contagem", t["sairam"])])
    sinal = "-" if t["ajuste_repetidos"] <= 0 else "+"
    resumo.append([f"{_n(t['vidas_a'])} + {_n(t['entraram'])} novos - {_n(t['sairam'])} saíram {sinal} {_n(abs(t['ajuste_repetidos']))} "
                   f"(nomes repetidos que mudaram de nº de cadastros) = {_n(t['vidas_b'])}"])
    resumo.append([f"{_n(t['inativados'])} inativados (ainda cobrados) · {_n(t['repetidos'])} nomes repetidos (conferir): não entram nem saem da contagem."])
    resumo.append([])
    bloco(f"O que aconteceu em {b} com as divergências de {a}",
          [(f"Continuam cobradas na contagem de {b}", t["continuam_em_b"]), ("Continuam cobradas, mas já foram inativadas", t["inativas_em_b"]),
           ("Saíram da contagem", t["saiu_em_b"]), ("Com nome repetido", t["repetidas_em_b"]), ("Total", t["divergencias_a"])],
          destaque="Total")
    resumo.column_dimensions["A"].width = 70
    resumo.column_dimensions["B"].width = 14

    def aba(titulo, aviso, colunas, linhas, larguras, antes=()):
        """Aba com um aviso em cima; "antes" = linhas de texto entre o aviso e o cabeçalho."""
        if not linhas:
            return
        folha = livro.create_sheet(titulo)
        folha.append([aviso])
        folha["A1"].font = Font(bold=True, color=AZUL)
        for texto in antes:
            folha.append([texto])
        folha.append(colunas)
        cabecalho = folha.max_row
        _cabecalho(folha, cabecalho)
        for linha in linhas:
            folha.append(linha)
        for i, largura in enumerate(larguras, start=1):
            folha.column_dimensions[get_column_letter(i)].width = largura
        folha.freeze_panes = f"A{cabecalho + 1}"
        folha.auto_filter.ref = f"A{cabecalho}:{get_column_letter(len(colunas))}{max(folha.max_row, cabecalho)}"

    ordem = lambda x: ((x["empresa"] or "").lower(), (x.get("unidade") or "").lower(), x["nome"].lower())
    # Por empresa: faixas de cabeçalho agrupando as colunas
    if r["por_empresa"]:
        folha = livro.create_sheet("Por empresa")
        folha.append([f"Vidas cobradas no SOC em {a} e {b} por empresa, com as divergências da Contabilidade × SOC de {a} e a movimentação."])
        folha["A1"].font = Font(bold=True, color=AZUL)
        folha.append(["", "Vidas cobradas no SOC", "", "", f"Divergências Contabilidade × SOC de {a}", "", "", "", "", "Movimentação entre os períodos", "", "", ""])
        for inicio, fim in ((2, 4), (5, 9), (10, 13)):
            folha.merge_cells(start_row=2, start_column=inicio, end_row=2, end_column=fim)
        folha.append(["Empresa", _mes_curto(a), _mes_curto(b), "Dif.", "Total", "Continuam", "Inativadas", "Saíram", "Repetidos",
                      "Novos", "Saíram", "Inativ.", "Ajuste"])
        _cabecalho(folha, 2)
        _cabecalho(folha, 3)
        for x in r["por_empresa"]:
            folha.append([x["empresa"], x["vidas_a"], x["vidas_b"], x["diferenca"], x["divergencias_a"], x["continuam_em_b"], x["inativas_em_b"],
                          x["saiu_em_b"], x["repetidas_em_b"], x["entraram"], x["sairam"], x["inativados"], x["ajuste"]])
        folha.append([])
        legenda = [f"Total = Continuam + Inativadas + Saíram + Repetidos (divergências de {a}). Continuam = continuam cobradas em {b}; Inativadas = continuam cobradas, "
                   "mas já foram inativadas; Repetidos = nome repetido.",
                   f"{_mes_curto(a)} + Novos - Saíram + Ajuste = {_mes_curto(b)}. Inativ. = inativados que continuam cobrados (não são saídas). "
                   "Ajuste = efeito dos nomes repetidos (e, em poucos casos, de quem trocou de empresa) nas vidas cobradas.",
                   "Saíram, nas divergências, é subconjunto dos que saíram da contagem na Movimentação (exceto nomes repetidos, que a Movimentação deixa de fora)."]
        for texto in legenda:
            folha.append([texto])
        for i, largura in enumerate([40, 11, 11, 9, 9, 12, 12, 9, 11, 9, 9, 9, 9], start=1):
            folha.column_dimensions[get_column_letter(i)].width = largura
        folha.freeze_panes = "B4"
        folha.auto_filter.ref = f"A3:M{3 + len(r['por_empresa'])}"
    simples = [("Empresa", "Unidade", "Nome do colaborador"), [34, 34, 36]]
    aba("Novos na contagem", f"Estão na contagem do SOC de {b} e não estavam na de {a}.", list(simples[0]),
        [[x["empresa"], x["unidade"], x["nome"]] for x in sorted(r["entraram"], key=ordem)], simples[1])
    aba("Saíram da contagem", f"Estavam na contagem do SOC de {a} e não estão na de {b}.", list(simples[0]),
        [[x["empresa"], x["unidade"], x["nome"]] for x in sorted(r["sairam"], key=ordem)], simples[1])
    aba("Inativados (ainda cobrados)", f"Continuam sendo cobrados na contagem do SOC de {b}, mas já constam como inativos (estavam ativos em {a}).",
        ["Empresa", "Unidade", "Nome do colaborador", "Data de inativação"],
        [[x["empresa"], x["unidade"], x["nome"], _br(x.get("inativacao")) or "-"] for x in sorted(r["inativados"], key=ordem)], simples[1] + [18])
    situacao_em_b = {"continua": f"Continua cobrada em {b}", "inativo": "Continua cobrada, já inativada", "saiu": f"Saiu da contagem de {b}",
                     "repetido": "Nome repetido (conferir)"}
    aba("Divergências", f"Divergências Contabilidade × SOC de {a}: o que aconteceu com elas na contagem do SOC de {b}.",
        ["Empresa", "Unidade", "Nome do colaborador", f"Divergência em {a}", f"Situação em {b}"],
        [[x["empresa"], x["unidade"], x["nome"], x["tipo"], situacao_em_b[x["situacao_b"]]] for x in sorted(r["acompanhamento"], key=ordem)],
        simples[1] + [18, 40],
        antes=[f"Total: {_n(t['divergencias_a'])} ({_n(t['divergencias_sem_retorno'])} sem retorno + {_n(t['divergencias_avulso'])} exame avulso)",
               f"Continuam cobradas em {b}: {_n(t['continuam_em_b'])} · Continuam, já inativadas: {_n(t['inativas_em_b'])} · Saíram da contagem: {_n(t['saiu_em_b'])} · "
               f"Nomes repetidos: {_n(t['repetidas_em_b'])}",
               ])
    aba("Nomes repetidos (conferir)", REPETIDOS_EXPLICACAO,
        ["Empresa(s)", "Nome", f"Cadastros em {a}", f"Cadastros em {b}"],
        [[x["empresa"], x["nome"], x["em_a"], x["em_b"]] for x in sorted(r["repetidos"], key=lambda x: x["nome"].lower())], [44, 40, 16, 16])
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


def gerar_zip_conciliacao(divergentes, inversos, cpfs, referencia, inativados_exame=(), sem_cpf=()):
    """
    ZIP com um arquivo por empresa (uma aba por unidade) e o de sentido inverso. `sem_cpf` = empresas cujo CPF não veio do SOC:
    saem sem CPF e o LEIA-ME do ZIP diz quais.
    """
    import zipfile
    por_empresa = defaultdict(lambda: {"divergentes": [], "inativados": []})
    for d in divergentes:
        por_empresa[(d["empresa_codigo"], d["empresa"])]["divergentes"].append(d)
    for f in inativados_exame:
        por_empresa[(f["empresa_codigo"], f["empresa"])]["inativados"].append(f)
    saida = BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
        for (codigo, nome), grupos in sorted(por_empresa.items(), key=lambda x: x[0][1]):
            pacote.writestr(f"{_nome_arquivo(nome)} ({codigo}).xlsx",
                            gerar_excel_conciliacao(nome, grupos["divergentes"], cpfs, referencia, grupos["inativados"]))
        if inversos:
            pacote.writestr("Contabilidade fora do SOC.xlsx", gerar_excel_inversos(inversos, referencia))
        if sem_cpf:
            pacote.writestr("LEIA-ME.txt", "O SOC não respondeu a tempo e as planilhas destas empresas saíram SEM CPF "
                            "(gere novamente para tentar de novo):\n" + "\n".join(f"- {n}" for n in sem_cpf) + "\n")
    return saida.getvalue()


def gerar_pdf(empresa, titulo, linhas):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    # Colunas do PDF: as da planilha, sem Código/Empresa (vão no título) e sem o mês por extenso.
    # Relatório de várias empresas (empresa["varias"]): a coluna Empresa entra e as outras ficam mais estreitas.
    if empresa.get("varias"):
        indices = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 15]
        larguras = [27, 28, 24, 24, 36, 22, 17, 34, 17, 15, 18, 15]
    else:
        indices = [2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 15]
        larguras = [38, 27, 28, 40, 22, 17, 40, 17, 15, 18, 15]  # mm: cabe nos 277 mm úteis do A4 deitado
    texto = ParagraphStyle("t", fontName="Helvetica", fontSize=6.5, leading=8)
    cabecalho = ParagraphStyle("c", parent=texto, fontName="Helvetica-Bold", textColor=colors.white)
    roxo = colors.HexColor("#" + ROXO)
    texto_roxo = ParagraphStyle("r", parent=texto, fontName="Helvetica-Bold", textColor=roxo)
    texto_verde = ParagraphStyle("v", parent=texto, fontName="Helvetica-Bold", textColor=colors.HexColor("#" + VERDE))

    dados = [[Paragraph(COLUNAS[i], cabecalho) for i in indices]]
    estilos = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + AZUL)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DFE6EE")),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    coluna_refazer = indices.index(COLUNAS.index("Refazer em"))
    for linha in linhas:
        valores = [str(linha["valores"][i]) for i in indices]
        celulas = [Paragraph(v, texto) for v in valores]
        if linha["calculado"]:
            # a fonte padrão do PDF não tem o ✎: data calculada vai em roxo com *
            celulas[coluna_refazer] = Paragraph(valores[coluna_refazer] + " *", texto_roxo)
        if linha["ajustado"]:
            celulas[coluna_refazer] = Paragraph(valores[coluna_refazer] + " (ajustada)", texto_verde)
        dados.append(celulas)
    tabela = Table(dados, colWidths=[w * mm for w in larguras], repeatRows=1, hAlign="LEFT")
    tabela.setStyle(TableStyle(estilos))

    saida = BytesIO()
    documento = SimpleDocTemplate(saida, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm,
                                  topMargin=10 * mm, bottomMargin=10 * mm, title=titulo)
    partes = []
    if LOGO.exists():
        partes.append(Image(str(LOGO), width=60 * mm, height=60 * mm * 160 / 809, hAlign="LEFT"))
        partes.append(Spacer(1, 4 * mm))
    partes.append(Paragraph(titulo, ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=12,
                                                   textColor=colors.HexColor("#" + AZUL), leading=15)))
    quem = empresa.get("rotulo") or f"Empresa {empresa['codigo']}"
    partes.append(Paragraph(f"{quem} · {len(linhas)} exames · datas em roxo com * calculadas pelo sistema (conferir); \"(ajustada)\" = data ajustada pela equipe (a do SOC está no Excel)",
                            ParagraphStyle("s", fontName="Helvetica", fontSize=8, textColor=colors.HexColor("#4D6074"), leading=11)))
    partes.append(Spacer(1, 4 * mm))
    coluna, totais = resumo_exportacao(empresa, linhas)
    negrito = ParagraphStyle("n", parent=texto, fontName="Helvetica-Bold")
    quadro = [[Paragraph(coluna, cabecalho), Paragraph("Quantidade de exames", cabecalho)]]
    quadro += [[Paragraph(str(rotulo), texto), Paragraph(_n(quantidade), texto)] for rotulo, quantidade in totais]
    quadro.append([Paragraph("Total", negrito), Paragraph(_n(len(linhas)), negrito)])
    resumo = Table(quadro, colWidths=[110 * mm, 32 * mm], repeatRows=1, hAlign="LEFT")
    resumo.setStyle(TableStyle(estilos))
    partes.append(Paragraph("Resumo", ParagraphStyle("rt", fontName="Helvetica-Bold", fontSize=9, textColor=colors.HexColor("#" + AZUL), leading=12)))
    partes.append(resumo)
    partes.append(Spacer(1, 5 * mm))
    partes.append(tabela)
    documento.build(partes)
    return saida.getvalue()
