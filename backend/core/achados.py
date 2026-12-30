"""
O que o sistema encontra sozinho para os passos da ficha (core/frentes.py), pelos dados já sincronizados do SOC.
Encontrar não marca o passo: um técnico confirma na ficha, e a confirmação guarda a origem e o que foi encontrado.

- Questionário da unidade: questionário iniciado no SOC cujo público alcança a unidade.
- Respostas acompanhadas: contato ou nota da equipe na tela Questionários, num desses questionários.
- Evidências no SOCGED: documento do tipo Evidências (40) da unidade.
- Documentos legais: a regra do relatório de adoção. PGR e PCMSO enviados há até 395 dias e LTCAT disponível; os laudos
  só aparecem. Documento sem unidade no SOCGED vale para a empresa toda.
- Emissões de ordem de serviço: documento do tipo Ordem de serviço (9) da unidade.
- Registro de atestado: atestado recebido pelo Meu SOC na unidade.
- Riscos incluídos nos GHEs: todos os cargos ativos da unidade têm risco aplicado (hierarquia por riscos, lida
  todo dia). O número "X de Y cargos com risco" aparece sempre; a sugestão só quando X = Y.
Plano de ação: só os números das ações atuais (o passo continua com o técnico).
"""
from django.db.models import Count, Max, Q

from .adocao import CODIGO_PLANO_ACAO, _para_data, hoje
from .models import AtestadoRecebido, CoberturaRisco, Documento, Foto, Questionario, RegistroQuestionario, Unidade
from .questionarios import unidades_do_questionario
from .relatorio_detalhe import TOLERANCIA_DOCUMENTO
from .unidades import mapa_por_nome, nome_busca

# (frente, passo) -> origem (PassoFrente.ORIGENS)
AUTOMATICOS = {("questionario", "questionario"): "soc", ("questionario", "respostas"): "questionarios",
               ("evidencias", "evidencias"): "socged", ("evidencias", "documentos"): "socged",
               ("ordens_servico", "emissoes"): "socged", ("meusoc", "atestado"): "meusoc",
               ("carga", "riscos_ghe"): "soc"}

# tipo do SOCGED, nome curto, obrigatório, renovado (vigente até TOLERANCIA_DOCUMENTO dias)
DOCUMENTOS_LEGAIS = [("14", "PGR", True, True), ("4", "PCMSO", True, True), ("5", "LTCAT", True, False),
                     ("6", "Laudo de insalubridade", False, False), ("7", "Laudo de periculosidade", False, False)]
TIPO_EVIDENCIA, TIPO_ORDEM_SERVICO = "40", "9"


def _data(d):
    return d.strftime("%d/%m/%Y") if d else ""


def _plural(n, um, varios):
    return f"{n} {um if n == 1 else varios}"


def _documentos(empresa, unidade, tipo, so_da_unidade=True, ano=None):
    """{qtd, ultimo} do SOCGED; se so_da_unidade=False, vale para a empresa toda."""
    unidades = [unidade] if so_da_unidade else [unidade, ""]
    do_ano = {"data_upload__year": ano} if ano else {}
    return (Documento.objects.filter(empresa_codigo=empresa, tipo_ged=tipo, unidade_codigo__in=unidades,
                                     removido_no_soc__isnull=True, data_upload__isnull=False, **do_ano)
            .aggregate(qtd=Count("id"), ultimo=Max("data_upload")))


def documentos_legais(empresa, unidade):
    """[{nome, ok, texto, obrigatorio}] na ordem de DOCUMENTOS_LEGAIS; laudo sem documento fica de fora."""
    dia, linhas = hoje(), []
    for tipo, nome, obrigatorio, renovado in DOCUMENTOS_LEGAIS:
        ultimo = _documentos(empresa, unidade, tipo, so_da_unidade=False)["ultimo"]
        if not ultimo and not obrigatorio:
            continue
        if renovado:
            ok = bool(ultimo) and (dia - ultimo).days <= TOLERANCIA_DOCUMENTO
            texto = f"{nome} vigente" if ok else (f"{nome} vencido" if ultimo else f"{nome} não encontrado")
        else:
            ok = bool(ultimo)
            texto = f"{nome} disponível" if ok else f"{nome} não encontrado"
        linhas.append({"nome": nome, "ok": ok, "texto": texto, "obrigatorio": obrigatorio})
    return linhas


def plano_de_acao(empresa, nome_da_unidade):
    """Números das ações atuais do plano de ação na unidade (pelo nome, como o SOC manda)."""
    dia, chave = hoje(), nome_busca(nome_da_unidade)
    total = concluidas = atrasadas = 0
    for dados in (Foto.objects.filter(modulo__codigo=CODIGO_PLANO_ACAO, empresa_codigo=empresa, substituido_em__isnull=True)
                  .values_list("dados", flat=True)):
        if nome_busca(dados.get("UNIDADE") or "") != chave:
            continue
        total += 1
        if dados.get("SITUACAO") == "CONCLUIDA":
            concluidas += 1
        else:
            limite = _para_data(dados.get("DATA_LIMITE"))
            atrasadas += bool(limite and limite < dia)
    return {"acoes": total, "abertas": total - concluidas, "concluidas": concluidas, "atrasadas": atrasadas}


def _questionarios_da_unidade(empresa, unidade):
    por_nome = mapa_por_nome(empresa)
    ativas = list(Unidade.objects.filter(empresa_codigo=empresa, ativa=True).values_list("codigo", flat=True))
    return [q for q in Questionario.objects.filter(empresa_codigo=empresa, previsto=False).order_by("-data_inicio", "-id")
            if unidade in (unidades_do_questionario(q, por_nome, ativas) or ())]


def riscos_da_unidade(empresa, unidade):
    """{cargos, com_risco, sem_risco: [{setor, cargo}], lido_em} da última leitura da hierarquia por riscos; None sem leitura."""
    cobertura = CoberturaRisco.objects.filter(empresa_codigo=empresa, unidade_codigo=unidade).first()
    if cobertura is None or not cobertura.cargos_ativos:
        return None
    return {"cargos": cobertura.cargos_ativos, "com_risco": cobertura.cargos_com_risco, "sem_risco": cobertura.sem_risco,
            "lido_em": cobertura.lido_em}


def achados_da_unidade(empresa, unidade, ano=None):
    """{(frente, passo): {"origem", "texto"}} do que foi encontrado agora. Passo sem dado não aparece."""
    ano = ano or hoje().year
    achados = {}

    def achou(chave, texto):
        achados[chave] = {"origem": AUTOMATICOS[chave], "texto": texto[:200]}

    questionarios = [q for q in _questionarios_da_unidade(empresa, unidade) if q.data_inicio and q.data_inicio.year == ano]
    if questionarios:
        q = questionarios[0]
        inicio = f" · início em {_data(q.data_inicio)}" if q.data_inicio else ""
        mais = f" (e mais {len(questionarios) - 1})" if len(questionarios) > 1 else ""
        achou(("questionario", "questionario"), f"{q.nome or 'Questionário ' + q.codigo}{inicio}{mais}")
        registros = (RegistroQuestionario.objects
                     .filter(acompanhamento__empresa_codigo=empresa, acompanhamento__codigo__in=[q.codigo for q in questionarios],
                             cancelado_em__isnull=True)
                     .aggregate(qtd=Count("id"), ultimo=Max("data")))
        if registros["qtd"]:
            achou(("questionario", "respostas"),
                  f"{_plural(registros['qtd'], 'registro', 'registros')} na tela Questionários · último em {_data(registros['ultimo'])}")

    evidencias = _documentos(empresa, unidade, TIPO_EVIDENCIA, ano=ano)
    if evidencias["qtd"]:
        achou(("evidencias", "evidencias"),
              f"{_plural(evidencias['qtd'], 'documento', 'documentos')} · último em {_data(evidencias['ultimo'])}")
    legais = documentos_legais(empresa, unidade)
    if all(d["ok"] for d in legais if d["obrigatorio"]):
        achou(("evidencias", "documentos"), ", ".join(d["texto"] for d in legais))

    ordens = _documentos(empresa, unidade, TIPO_ORDEM_SERVICO, ano=ano)
    if ordens["qtd"]:
        achou(("ordens_servico", "emissoes"), f"Último registro no SOCGED em {_data(ordens['ultimo'])}")

    riscos = riscos_da_unidade(empresa, unidade)
    if riscos and riscos["com_risco"] == riscos["cargos"]:
        achou(("carga", "riscos_ghe"), f"{riscos['com_risco']} de {riscos['cargos']} cargos com risco · lido em {_data(riscos['lido_em'])}")

    nome = Unidade.objects.filter(empresa_codigo=empresa, codigo=unidade).values_list("nome_busca", flat=True).first()
    if nome:
        atestados = {"qtd": 0, "ultimo": None}
        for unidade_nome, qtd, ultimo in (AtestadoRecebido.objects.filter(empresa_codigo=empresa, data_envio__year=ano)
                                          .exclude(Q(unidade_nome="")).values_list("unidade_nome")
                                          .annotate(qtd=Count("id"), ultimo=Max("data_envio"))):
            if nome_busca(unidade_nome) == nome:
                atestados["qtd"] += qtd
                atestados["ultimo"] = max(filter(None, (atestados["ultimo"], ultimo)))
        if atestados["qtd"]:
            achou(("meusoc", "atestado"), f"Último atestado no Meu SOC em {_data(atestados['ultimo'])}")
    return achados
