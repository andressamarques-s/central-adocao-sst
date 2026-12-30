"""
Exames in company.

Quando uma unidade tem muitos exames a fazer, a enfermeira combina com a empresa que a clínica (prestador) vá
até a unidade e atenda, de uma vez, quem tem só o exame clínico pendente (sem complementar). O médico da clínica
cria o pedido, então a ficha nasce no SOC. O SOC não registra que foi in company: a enfermeira marca o atendimento
aqui (unidade, data, prestador) e o relatório cruza a data e a unidade com as fichas criadas no SOC.

Definições (as mesmas do relatório de envio às unidades):
- clínico pendente: exame clínico da convocação ainda não feito, com "refazer em" dentro do período escolhido
  (a data ajustada pela equipe vale no lugar da do SOC);
- "só clínico": o funcionário não tem nenhum complementar pendente (em qualquer data), logo pode ser atendido in company.
"""
from collections import defaultdict
from datetime import date
from io import BytesIO

from .adocao import hoje
from .convocacao import CODIGO_EXAME_CLINICO, ajustes_validos, realizado_em
from .exames import TIPOS_FICHA, _cadastro_funcionarios, _feitos
from .exportacao import AZUL, LOGO, formatar_cpf
from .models import AtendimentoInCompany, ConvocacaoExame, Empresa, ExameDaFicha, Ficha, Unidade
from .sincronizacao_incompany import MINIMO_SINCRONIZACOES
from .unidades import nome_busca

LIMITE_SUGERIDO = 30  # a enfermeira procura unidades com mais de 30 exames; a tela só mostra o número


def _pendentes(empresa):
    """Versões atuais da convocação (com a data ajustada pela equipe) que ainda não foram feitas."""
    feitos = _feitos(empresa)
    ajustes = ajustes_validos([empresa])
    pendentes = []
    for c in ConvocacaoExame.objects.filter(empresa_codigo=empresa, substituido_em__isnull=True):
        ajuste = ajustes.get((empresa, c.funcionario_codigo, c.codigo_exame))
        if ajuste:
            c.refazer = ajuste.nova_data
        if not realizado_em(c, feitos):
            pendentes.append(c)
    return pendentes


def _chave_unidade(c):
    return c.unidade_codigo or c.unidade_nome


def funcionarios_da_empresa(empresa, inicio=None, fim=None):
    """
    {chave da unidade: [{funcionario_codigo, nome, cargo, setor, unidade, cnpj, refazer, so_clinico}]} de quem tem o
    exame clínico pendente com "refazer em" no período (sem período = qualquer data, inclusive sem data).
    """
    pendentes = _pendentes(empresa)
    com_complementar = {c.funcionario_codigo for c in pendentes if c.codigo_exame != CODIGO_EXAME_CLINICO}
    por_unidade = defaultdict(list)
    for c in pendentes:
        if c.codigo_exame != CODIGO_EXAME_CLINICO:
            continue
        if inicio and not (c.refazer and c.refazer >= inicio):
            continue
        if fim and not (c.refazer and c.refazer <= fim):
            continue
        por_unidade[_chave_unidade(c)].append({
            "funcionario_codigo": c.funcionario_codigo, "nome": c.nome_funcionario, "cargo": c.cargo, "setor": c.setor,
            "unidade": c.unidade_nome, "cnpj": c.cnpj_unidade, "refazer": c.refazer,
            "so_clinico": c.funcionario_codigo not in com_complementar})
    return por_unidade


def resumo(empresas, inicio, fim):
    """
    Por empresa e unidade: exames clínicos pendentes no período e quantos são só clínico (atendíveis in company).
    Empresas sem nenhum pendente no período ficam de fora; as maiores primeiro.
    """
    nomes = dict(Empresa.objects.filter(codigo__in=list(empresas)).values_list("codigo", "nome"))
    saida = []
    for empresa in empresas:
        unidades = []
        for chave, funcionarios in funcionarios_da_empresa(empresa, inicio, fim).items():
            unidades.append({"codigo": chave, "nome": funcionarios[0]["unidade"] or chave, "clinicos": len(funcionarios),
                             "so_clinico": sum(f["so_clinico"] for f in funcionarios)})
        if not unidades:
            continue
        unidades.sort(key=lambda u: (-u["clinicos"], u["nome"]))
        saida.append({"codigo": empresa, "nome": nomes.get(empresa, empresa),
                      "clinicos": sum(u["clinicos"] for u in unidades), "so_clinico": sum(u["so_clinico"] for u in unidades),
                      "unidades": unidades})
    return sorted(saida, key=lambda e: (-e["clinicos"], e["nome"]))


def elegiveis(empresa, unidade, inicio=None, fim=None):
    """Quem a clínica atende in company na unidade: exame clínico pendente e nenhum complementar. Ordem alfabética."""
    return sorted((f for f in funcionarios_da_empresa(empresa, inicio, fim).get(unidade, []) if f["so_clinico"]),
                  key=lambda f: f["nome"])


# ------------------------------------------------------------------ atendimentos marcados

class Cache:
    """Dados da empresa lidos uma vez só por pedido (o painel e as listas passam por vários atendimentos da mesma empresa)."""

    def __init__(self):
        self._cadastro, self._unidades, self._pendencias = {}, {}, {}

    def cadastro(self, empresa):
        if empresa not in self._cadastro:
            self._cadastro[empresa] = _cadastro_funcionarios([empresa])
        return self._cadastro[empresa]

    def nomes_unidade(self, empresa):
        if empresa not in self._unidades:
            self._unidades[empresa] = dict(Unidade.objects.filter(empresa_codigo=empresa).values_list("codigo", "nome"))
        return self._unidades[empresa]

    def pendencias(self, empresa):
        """{unidade: [funcionários com o clínico pendente (qualquer data)]}."""
        if empresa not in self._pendencias:
            self._pendencias[empresa] = funcionarios_da_empresa(empresa)
        return self._pendencias[empresa]


def _mesma_unidade(atendimento, codigo_do_cadastro, nomes_unidade):
    if codigo_do_cadastro and codigo_do_cadastro == atendimento.unidade_codigo:
        return True
    # Unidade achada só pelo nome na convocação: compara com o nome da unidade do cadastro do funcionário
    return bool(codigo_do_cadastro) and nome_busca(nomes_unidade.get(codigo_do_cadastro)) == nome_busca(atendimento.unidade_codigo)


def atendidos(atendimento, cache=None):
    """
    Fichas criadas no SOC na data do atendimento para funcionários da unidade, em ordem alfabética:
    [{nome, cargo, setor, tipo, exames, realizado}]. `realizado` = algum exame da ficha tem data de realização;
    sem isso a ficha foi aberta mas o exame não foi feito ("ficha aberta, sem exame").
    """
    cache = cache or Cache()
    empresa, data = atendimento.empresa_codigo, atendimento.data
    cadastro, nomes_unidade = cache.cadastro(empresa), cache.nomes_unidade(empresa)
    fichas = list(Ficha.objects.filter(empresa_codigo=empresa, data_ficha=data, removido_no_soc__isnull=True)
                  .values_list("sequencia_ficha", "funcionario_codigo", "tipo_ficha"))
    exames = defaultdict(list)
    for ficha, nome, data_exame in (ExameDaFicha.objects.filter(empresa_codigo=empresa, data_ficha=data, removido_no_soc__isnull=True)
                                    .values_list("sequencia_ficha", "nome_exame", "data_exame")):
        exames[ficha].append((nome, data_exame))
    saida = []
    for ficha, funcionario, tipo in fichas:
        unidade, setor, cargo, nome = cadastro.get((empresa, funcionario), ("", "", "", ""))
        if not _mesma_unidade(atendimento, unidade, nomes_unidade):
            continue
        saida.append({"funcionario_codigo": funcionario, "nome": nome or f"Funcionário {funcionario}", "cargo": cargo, "setor": setor,
                      "tipo": TIPOS_FICHA.get(tipo, "Outros"), "exames": sorted({n for n, _ in exames[ficha]}),
                      "realizado": any(d for _, d in exames[ficha])})
    return sorted(saida, key=lambda a: a["nome"])


def pendentes_da_unidade(atendimento, cache=None):
    """Quem era atendível na unidade e continua com o clínico pendente e nenhum complementar (qualquer data)."""
    cache = cache or Cache()
    return sorted((f for f in cache.pendencias(atendimento.empresa_codigo).get(atendimento.unidade_codigo, []) if f["so_clinico"]),
                  key=lambda f: f["nome"])


def situacao_do_atendimento(a):
    """"Marcado" até o dia do atendimento passar; depois, "Realizado" (a data já passou, o relatório mostra o que foi feito)."""
    return "Marcado" if a.data > hoje() else "Realizado"


def dados_do_atendimento(a, cache=None, completo=False):
    base = {"id": a.id, "empresa": a.empresa_codigo, "unidade": a.unidade_codigo, "unidade_nome": a.unidade_nome, "data": a.data,
            "prestador_codigo": a.prestador_codigo, "prestador": a.prestador_nome, "observacao": a.observacao,
            "situacao": situacao_do_atendimento(a),
            "sincronizacoes": a.sincronizacoes, "sincronizado_em": a.sincronizado_em,
            "dados_atualizados": a.sincronizacoes >= MINIMO_SINCRONIZACOES,
            "criado_por": (a.criado_por.get_full_name() or a.criado_por.username) if a.criado_por else "", "criado_em": a.criado_em}
    if completo:
        feitos = atendidos(a, cache)
        base.update(atendiveis=len(pendentes_da_unidade(a, cache)) + sum(f["realizado"] for f in feitos),
                    atendidos=sum(f["realizado"] for f in feitos), sem_exame=sum(not f["realizado"] for f in feitos))
    return base


def atendimentos(empresa=None, unidade=None, prestador=None, inicio=None, fim=None):
    """Atendimentos marcados (não cancelados), os mais recentes primeiro. `prestador` = código ou nome exato."""
    qs = AtendimentoInCompany.objects.filter(cancelado_em__isnull=True).select_related("criado_por")
    if empresa:
        qs = qs.filter(empresa_codigo=empresa)
    if unidade:
        qs = qs.filter(unidade_codigo=unidade)
    if prestador:
        qs = qs.filter(prestador_codigo=prestador) | qs.filter(prestador_nome=prestador)
    if inicio:
        qs = qs.filter(data__gte=inicio)
    if fim:
        qs = qs.filter(data__lte=fim)
    return list(qs.order_by("-data", "unidade_nome"))


def painel(lista, cache=None):
    """
    Painel geral dos atendimentos marcados: totais e uma linha por clínica. "Ainda pendentes" conta cada unidade
    uma vez por clínica (a mesma unidade visitada em duas datas não duplica quem continua pendente).
    """
    cache = cache or Cache()
    por_clinica = {}
    for a in lista:
        linha = por_clinica.setdefault(a.prestador_nome, {"clinica": a.prestador_nome, "codigo": a.prestador_codigo, "atendimentos": 0,
                                                          "unidades": set(), "atendidos": 0, "sem_exame": 0, "pendentes": 0})
        feitos = atendidos(a, cache)
        linha["atendimentos"] += 1
        linha["atendidos"] += sum(f["realizado"] for f in feitos)
        linha["sem_exame"] += sum(not f["realizado"] for f in feitos)
        chave = (a.empresa_codigo, a.unidade_codigo)
        if chave not in linha["unidades"]:
            linha["unidades"].add(chave)
            linha["pendentes"] += len(pendentes_da_unidade(a, cache))
    clinicas = sorted(({**l, "unidades": len(l["unidades"])} for l in por_clinica.values()), key=lambda l: (-l["atendimentos"], l["clinica"]))
    return {
        "totais": {"marcados": len(lista), "realizados": sum(situacao_do_atendimento(a) == "Realizado" for a in lista),
                   "unidades": len({(a.empresa_codigo, a.unidade_codigo) for a in lista}),
                   "empresas": len({a.empresa_codigo for a in lista}), "clinicas": len(clinicas),
                   "atendidos": sum(l["atendidos"] for l in clinicas)},
        "clinicas": clinicas,
    }


CONTEUDOS = {"realizados": "Realizados", "pendentes": "Pendentes", "ambos": "Realizados e pendentes"}


def bloco_do_relatorio(a, empresa_nome, cache=None):
    """Dados de um atendimento para o relatório: quem fez o exame, quem abriu ficha sem exame e quem continua pendente."""
    feitos = atendidos(a, cache)
    return {"data": f"{a.data:%d/%m/%Y}", "empresa": empresa_nome, "unidade": a.unidade_nome, "prestador": a.prestador_nome,
            "observacao": a.observacao, "sincronizacoes": a.sincronizacoes, "sincronizado_em": a.sincronizado_em,
            "realizados": [f for f in feitos if f["realizado"]],
            "sem_exame": [f for f in feitos if not f["realizado"]], "pendentes": pendentes_da_unidade(a, cache)}


# ------------------------------------------------------------------ PDFs

def _estilos():
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    texto = ParagraphStyle("t", fontName="Helvetica", fontSize=8, leading=10)
    return {
        "texto": texto,
        "cabecalho": ParagraphStyle("c", parent=texto, fontName="Helvetica-Bold", textColor=colors.white),
        "titulo": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=13, textColor=colors.HexColor("#" + AZUL), leading=16),
        "subtitulo": ParagraphStyle("s", fontName="Helvetica", fontSize=9, textColor=colors.HexColor("#4D6074"), leading=12),
        "secao": ParagraphStyle("x", fontName="Helvetica-Bold", fontSize=10.5, textColor=colors.HexColor("#" + AZUL), leading=14),
    }


def _tabela(cabecalho, linhas, larguras_mm, estilos):
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle
    dados = [[Paragraph(c, estilos["cabecalho"]) for c in cabecalho]]
    dados += [[Paragraph(str(v if v not in (None, "") else "—"), estilos["texto"]) for v in linha] for linha in linhas]
    tabela = Table(dados, colWidths=[w * mm for w in larguras_mm], repeatRows=1, hAlign="LEFT")
    tabela.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + AZUL)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DFE6EE")),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return tabela


def _documento(titulo, partes_conteudo, subtitulo):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer
    estilos = _estilos()
    saida = BytesIO()
    documento = SimpleDocTemplate(saida, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm,
                                  topMargin=10 * mm, bottomMargin=10 * mm, title=titulo)
    partes = []
    if LOGO.exists():
        partes += [Image(str(LOGO), width=60 * mm, height=60 * mm * 160 / 809, hAlign="LEFT"), Spacer(1, 4 * mm)]
    partes += [Paragraph(titulo, estilos["titulo"]), Paragraph(subtitulo, estilos["subtitulo"]), Spacer(1, 4 * mm)]
    partes += partes_conteudo(estilos)
    documento.build(partes)
    return saida.getvalue()


def _br(dia):
    return dia.strftime("%d/%m/%Y") if dia else ""


def gerar_pdf_lista(empresa, blocos, cpfs, prestador="", data=None, periodo=""):
    """
    Lista de atendimento para a clínica levar: quem tem só o clínico pendente. `blocos` = [{"unidade", "funcionarios"}],
    um por unidade (cada uma começa em página nova). Colunas: o que a clínica precisa para chamar e identificar o
    colaborador (nome, CPF, cargo, setor), a data prevista do exame e a caixa de presença.
    """
    from reportlab.platypus import PageBreak, Paragraph, Spacer
    cabecalho = ["#", "Funcionário", "CPF", "Cargo", "Setor", "Refazer em", "Presente"]
    total = sum(len(b["funcionarios"]) for b in blocos)
    detalhes = [empresa["nome"] if len(blocos) > 1 else f"{empresa['nome']} · {blocos[0]['unidade']}", f"{total} funcionário(s) a atender"]
    if prestador:
        detalhes.append(f"Prestador: {prestador}")
    if data:
        detalhes.append(f"Data: {_br(data)}")
    if periodo:
        detalhes.append(f"Vencimentos: {periodo}")
    detalhes.append(f"gerado em {date.today():%d/%m/%Y}")

    def conteudo(estilos):
        partes = []
        for i, b in enumerate(blocos):
            if len(blocos) > 1:
                partes += [PageBreak() if i else Spacer(1, 1), Paragraph(f"{b['unidade']} · {len(b['funcionarios'])} funcionário(s)", estilos["secao"]),
                           Spacer(1, 2)]
            linhas = [[n, f["nome"], formatar_cpf(cpfs.get(f["funcionario_codigo"], "")), f["cargo"], f["setor"], _br(f["refazer"]), "[     ]"]
                      for n, f in enumerate(b["funcionarios"], start=1)]
            partes.append(_tabela(cabecalho, linhas, [10, 70, 30, 60, 55, 27, 25], estilos))
        return partes
    return _documento("Lista de atendimento in company", conteudo, " · ".join(detalhes))


def gerar_pdf_relatorio(titulo, subtitulo, blocos, conteudo="ambos"):
    """
    `blocos` = [bloco_do_relatorio(...)], um por atendimento. `conteudo`: "realizados" (quem fez o exame, mais as
    fichas abertas sem exame), "pendentes" (quem continua com o clínico pendente) ou "ambos". Começa por um resumo.
    """
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, Spacer
    com_feitos, com_pendentes = conteudo in ("realizados", "ambos"), conteudo in ("pendentes", "ambos")

    def montar(estilos):
        cabecalho = ["Data", "Empresa", "Unidade", "Prestador"]
        larguras = [22, 60, 60, 55]
        if com_feitos:
            cabecalho += ["Com exame realizado", "Ficha sem exame"]
            larguras += [30, 26]
        if com_pendentes:
            cabecalho += ["Ainda pendentes"]
            larguras += [26]
        linhas = [[b["data"], b["empresa"], b["unidade"], b["prestador"]]
                  + ([len(b["realizados"]), len(b["sem_exame"])] if com_feitos else []) + ([len(b["pendentes"])] if com_pendentes else [])
                  for b in blocos]
        partes = [Paragraph("Resumo", estilos["secao"]), Spacer(1, 2 * mm), _tabela(cabecalho, linhas, larguras, estilos)]
        desatualizados = [b for b in blocos if b["sincronizacoes"] < MINIMO_SINCRONIZACOES]
        if desatualizados:
            partes += [Spacer(1, 2 * mm), Paragraph(
                f"Atenção: {len(desatualizados)} atendimento(s) com menos de {MINIMO_SINCRONIZACOES} leituras do SOC depois da data "
                "(as datas dos exames e o parecer entram no SOC dias depois). Os números podem estar incompletos: "
                + ", ".join(f"{b['data']} {b['unidade']} ({b['sincronizacoes']})" for b in desatualizados) + ".", estilos["texto"])]
        for i, b in enumerate(blocos):
            # Um atendimento: segue logo abaixo do resumo; vários: cada um começa em página nova
            partes += [PageBreak() if i else Spacer(1, 6 * mm), Paragraph(f"{b['data']} · {b['empresa']} · {b['unidade']}", estilos["secao"]),
                       Paragraph(f"Prestador: {b['prestador']}" + (f" · {b['observacao']}" if b["observacao"] else ""), estilos["subtitulo"]),
                       Spacer(1, 2 * mm)]
            if com_feitos:
                partes += [Paragraph(f"Exame realizado no atendimento ({len(b['realizados'])})", estilos["secao"]), Spacer(1, 1 * mm)]
                partes.append(_tabela(["Funcionário", "Cargo", "Setor", "Atendimento", "Exames"],
                                      [[a["nome"], a["cargo"], a["setor"], a["tipo"], ", ".join(a["exames"])] for a in b["realizados"]],
                                      [62, 50, 50, 30, 85], estilos) if b["realizados"] else
                              Paragraph("Nenhum exame realizado nesta data para funcionários da unidade.", estilos["texto"]))
                if b["sem_exame"]:
                    partes += [Spacer(1, 3 * mm), Paragraph(f"Ficha aberta, sem exame realizado ({len(b['sem_exame'])})", estilos["secao"]), Spacer(1, 1 * mm),
                               _tabela(["Funcionário", "Cargo", "Setor", "Atendimento"],
                                       [[a["nome"], a["cargo"], a["setor"], a["tipo"]] for a in b["sem_exame"]], [75, 70, 70, 32], estilos)]
            if com_pendentes:
                partes += [Spacer(1, 3 * mm), Paragraph(f"Ainda com o exame clínico pendente ({len(b['pendentes'])})", estilos["secao"]), Spacer(1, 1 * mm)]
                partes.append(_tabela(["Funcionário", "Cargo", "Setor", "Refazer em"],
                                      [[p["nome"], p["cargo"], p["setor"], _br(p["refazer"])] for p in b["pendentes"]], [75, 70, 70, 27], estilos)
                              if b["pendentes"] else Paragraph("Ninguém mais com o exame clínico pendente (sem complementar) nesta unidade.", estilos["texto"]))
        return partes
    return _documento(titulo, montar, subtitulo)
