"""
Relatório de convocação enviado por e-mail ao responsável de uma unidade.

O relatório é RESTRITO: só código da empresa, empresa, unidade, CNPJ, nome, CPF e o tipo de exame
("Exame clínico" ou "Exames clínicos + complementares"). Nada dos controles internos da equipe
(datas de refazer, ajustes, situação, periodicidade). Entra quem tem o exame clínico pendente até o
fim do mês escolhido, como na tela e na exportação da Convocação (vencido, do mês ou sem data, e ainda não feito);
se o funcionário também tem complementares pendentes,
o tipo vira "clínicos + complementares". O CPF vem do SOC na hora (não é gravado).
"""
import re
from datetime import date
from io import BytesIO

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.core.validators import validate_email

from .convocacao import CODIGO_EXAME_CLINICO
from .exames import painel_convocacao
from .exportacao import AZUL, LOGO, formatar_cpf
from .models import ConvocacaoExame

MAILER = "convocacao"
FORA_DO_RELATORIO = ("REALIZADO",)
SO_CLINICO = "Exame clínico"
CLINICO_E_COMPLEMENTARES = "Exames clínicos + complementares"
COLUNAS = ["Código da empresa", "Empresa", "Unidade do funcionário", "CNPJ", "Nome do funcionário", "CPF do funcionário",
           "Tipo de exame"]
MAX_DESTINATARIOS = 10


def configurado():
    """O envio só funciona depois que a Infra entregar o acesso (CONVOCACAO_EMAIL_* no .env)."""
    return bool(settings.CONVOCACAO_EMAIL_REMETENTE) and MAILER in getattr(settings, "MAILERS", {})


def unidades_da_empresa(empresa):
    """Unidades com exame clínico na convocação atual: [{codigo, nome, cnpj}]. Sem código = achada só pelo nome."""
    vistas = {}
    for codigo, nome, cnpj in (ConvocacaoExame.objects.filter(empresa_codigo=empresa, substituido_em__isnull=True,
                                                              codigo_exame=CODIGO_EXAME_CLINICO)
                               .values_list("unidade_codigo", "unidade_nome", "cnpj_unidade").distinct()):
        chave = codigo or nome
        if chave and chave not in vistas:
            vistas[chave] = {"codigo": chave, "nome": nome or chave, "cnpj": cnpj}
    return sorted(vistas.values(), key=lambda u: u["nome"])


def funcionarios_do_relatorio(empresa, unidade, mes):
    """
    [{funcionario_codigo, nome, unidade, cnpj, tipo}] de quem tem o exame clínico pendente ATÉ O FIM DO MÊS escolhido
    (vencidos, do mês e sem data), o mesmo corte da tela e da exportação da Convocação. `unidade` = código (ou o
    nome, quando a unidade não foi achada no cadastro). O previsto do mês já feito sai da lista.
    """
    linhas = [l for l in painel_convocacao(empresa, mes, so_clinicos=False, corta_no_mes=True)["linhas"]
              if unidade in (l["unidade_codigo"], l["unidade"]) and l["situacao"] not in FORA_DO_RELATORIO]
    por_funcionario = {}
    for l in linhas:
        f = por_funcionario.setdefault(l["funcionario_codigo"], {
            "funcionario_codigo": l["funcionario_codigo"], "nome": l["funcionario"], "unidade": l["unidade"],
            "cnpj": l["cnpj_unidade"], "clinico": False, "complementares": False})
        if l["codigo_exame"] == CODIGO_EXAME_CLINICO:
            f["clinico"] = True
        else:
            f["complementares"] = True
    saida = []
    for f in por_funcionario.values():
        if not f["clinico"]:  # a convocação é do exame clínico: só complementar pendente não entra
            continue
        tipo = CLINICO_E_COMPLEMENTARES if f["complementares"] else SO_CLINICO
        saida.append({k: f[k] for k in ("funcionario_codigo", "nome", "unidade", "cnpj")} | {"tipo": tipo})
    return sorted(saida, key=lambda f: f["nome"])


def texto_padrao(empresa, unidade_nome, mes, varias=False):
    """Assunto e corpo sugeridos (a equipe pode editar antes de enviar). `varias`: `unidade_nome` junta várias unidades, um anexo por unidade."""
    assunto = f"Convocação de exames periódicos - {unidade_nome}"
    corpo = (
        "Prezado(a) responsável,\n\n"
        f"Encaminhamos em anexo a relação dos funcionários {'das unidades' if varias else 'da unidade'} {unidade_nome} ({empresa['nome']}) "
        "com exames periódicos vencidos ou a vencer.\n\n"
        "Pedimos, por gentileza, que os funcionários sejam orientados a agendar e realizar os exames o quanto antes. "
        "Se algum funcionário da lista já fez o exame ou não pertence mais à unidade, por favor nos avise "
        "respondendo este e-mail.\n\n"
        "Atenciosamente,\n"
        "Medicina e Segurança do Trabalho\n"
        "Clínica Exemplo"
    )
    return assunto, corpo


def ler_destinatarios(texto):
    """Lista de e-mails válidos a partir do campo (vírgula, ponto e vírgula ou espaço). ValueError se algo estiver errado."""
    emails = [e for e in re.split(r"[,;\s]+", texto or "") if e]
    if not emails:
        raise ValueError("Informe o e-mail do responsável pela unidade")
    if len(emails) > MAX_DESTINATARIOS:
        raise ValueError(f"No máximo {MAX_DESTINATARIOS} destinatários")
    for email in emails:
        try:
            validate_email(email)
        except ValidationError:
            raise ValueError(f"E-mail inválido: {email}")
    return emails


def nome_arquivo(empresa, unidade_nome, mes):
    limpo = re.sub(r"[^A-Za-z0-9]+", "_", unidade_nome or "unidade").strip("_")[:60]
    return f"convocacao_{empresa['codigo']}_{limpo}_{date.today():%Y-%m-%d}.pdf"


def gerar_pdf(empresa, unidade_nome, mes, funcionarios, cpfs):
    """PDF restrito (só as colunas do relatório da unidade), no visual dos outros PDFs do sistema."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    texto = ParagraphStyle("t", fontName="Helvetica", fontSize=8, leading=10)
    cabecalho = ParagraphStyle("c", parent=texto, fontName="Helvetica-Bold", textColor=colors.white)
    larguras = [22, 52, 52, 32, 60, 28, 31]  # mm: 277 mm úteis do A4 deitado
    dados = [[Paragraph(c, cabecalho) for c in COLUNAS]]
    for f in funcionarios:
        valores = [empresa["codigo"], empresa["nome"], f["unidade"], f["cnpj"], f["nome"],
                   formatar_cpf(cpfs.get(f["funcionario_codigo"], "")), f["tipo"]]
        dados.append([Paragraph(str(v or ""), texto) for v in valores])
    tabela = Table(dados, colWidths=[w * mm for w in larguras], repeatRows=1, hAlign="LEFT")
    tabela.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + AZUL)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DFE6EE")),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))

    titulo = "Convocação de exames periódicos"
    saida = BytesIO()
    documento = SimpleDocTemplate(saida, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm,
                                  topMargin=10 * mm, bottomMargin=10 * mm, title=f"{titulo} - {unidade_nome}")
    partes = []
    if LOGO.exists():
        partes += [Image(str(LOGO), width=60 * mm, height=60 * mm * 160 / 809, hAlign="LEFT"), Spacer(1, 4 * mm)]
    partes.append(Paragraph(titulo, ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=13,
                                                   textColor=colors.HexColor("#" + AZUL), leading=16)))
    local = empresa["nome"] if unidade_nome == empresa["nome"] else f"{empresa['nome']} · {unidade_nome}"
    partes.append(Paragraph(f"{local} · gerado em {date.today():%d/%m/%Y} · "
                            f"{len(funcionarios)} funcionário(s)",
                            ParagraphStyle("s", fontName="Helvetica", fontSize=9, textColor=colors.HexColor("#4D6074"), leading=12)))
    partes += [Spacer(1, 4 * mm), tabela]
    documento.build(partes)
    return saida.getvalue()


def enviar(remetente, destinatarios, assunto, corpo, anexos):
    """Um e-mail com um PDF por unidade: `anexos` = [(nome do arquivo, bytes do PDF)]."""
    mensagem = EmailMessage(subject=assunto, body=corpo, from_email=remetente, to=destinatarios)
    for arquivo, pdf in anexos:
        mensagem.attach(arquivo, pdf, "application/pdf")
    mensagem.send(using=MAILER)
