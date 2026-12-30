"""
Indicadores de adoção dos módulos do SOC por empresa:
dias desde o último movimento até o fim do período -> ATIVO (até 60), ATENCAO (até 90), OCIOSO (mais de 90)
ou SEM MOVIMENTO (nenhum registro). Amplitude = módulos com algum registro; vitalidade = módulos ATIVO/ATENCAO.
"""
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.db.models import Count, Max, Q
from django.db.models.functions import TruncMonth

from .models import (AtestadoRecebido, Compromisso, Documento, DoseVacina, Empresa, EntregaEpi, Ficha, Foto,
                     LancamentoEstoque, Ocorrencia, PresencaTreinamento, Questionario, Unidade)
from .unidades import mapa_por_nome, nome_busca

DIAS_ATIVO = 60
DIAS_ATENCAO = 90

CODIGO_PLANO_ACAO = "221344"
CODIGO_FUNCIONARIOS = "193228"


def classificar(dias):
    if dias is None:
        return "SEM MOVIMENTO"
    if dias <= DIAS_ATIVO:
        return "ATIVO"
    if dias <= DIAS_ATENCAO:
        return "ATENCAO"
    return "OCIOSO"


def _consulta_orm(model, campo_data, filtro=None, campo_empresa="empresa_codigo", campo_e_datahora=False):
    """Monta a consulta de um módulo que é uma tabela com data do evento."""

    def consultar(empresas, inicio, fim, por_mes=False):
        lookup = f"{campo_data}__date" if campo_e_datahora else campo_data
        base = model.objects.filter(**{f"{campo_empresa}__in": empresas, f"{lookup}__lte": fim})
        if filtro is not None:
            base = base.filter(filtro)
        resultado = {}
        no_periodo = Q(**{f"{lookup}__gte": inicio})
        for linha in base.values(campo_empresa).annotate(ultima=Max(campo_data), qtd=Count("id", filter=no_periodo)):
            ultima = linha["ultima"]
            if isinstance(ultima, datetime):
                ultima = ultima.date()
            resultado[linha[campo_empresa]] = {"ultima": ultima, "qtd": linha["qtd"], "por_mes": {}}
        if por_mes:
            meses = (base.filter(no_periodo).annotate(mes=TruncMonth(campo_data))
                     .values(campo_empresa, "mes").annotate(qtd=Count("id")))
            for linha in meses:
                resultado[linha[campo_empresa]]["por_mes"][linha["mes"].strftime("%Y-%m")] = linha["qtd"]
        return resultado

    return consultar


def _para_data(texto):
    """DATA_CONCLUSAO vem como AAAA-MM-DD; dd/mm/aaaa aceito por garantia."""
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime((texto or "").strip(), formato).date()
        except ValueError:
            continue
    return None


def _eventos_plano_acao(empresas):
    """
    Plano de ação: as ações são criadas pela equipe de SST; a adoção é o cliente mexer nelas.
    Conta como movimento a conclusão (DATA_CONCLUSAO) e cada mudança de situação percebida
    entre duas fotos (versão nova de uma ação que já existia).
    Devolve [(empresa, nome da unidade, data)] - a unidade vem preenchida em parte das ações.
    """
    eventos, vistas, conclusoes = [], set(), set()
    fotos = (Foto.objects.filter(modulo__codigo=CODIGO_PLANO_ACAO, empresa_codigo__in=empresas)
             .order_by("visto_desde").values("empresa_codigo", "chave", "dados", "visto_desde"))
    for foto in fotos:
        empresa, unidade = foto["empresa_codigo"], foto["dados"].get("UNIDADE") or ""
        if (empresa, foto["chave"]) in vistas:
            eventos.append((empresa, unidade, foto["visto_desde"].date()))
        vistas.add((empresa, foto["chave"]))
        concluida = _para_data(foto["dados"].get("DATA_CONCLUSAO"))
        if concluida and (empresa, foto["chave"], concluida) not in conclusoes:
            conclusoes.add((empresa, foto["chave"], concluida))
            eventos.append((empresa, unidade, concluida))
    return eventos


def _consulta_plano_acao(empresas, inicio, fim, por_mes=False):
    por_empresa = defaultdict(list)
    for empresa, _, data in _eventos_plano_acao(empresas):
        por_empresa[empresa].append((data, None))
    return {empresa: _resumir(eventos, inicio, fim, por_mes) for empresa, eventos in por_empresa.items()
            if any(d <= fim for d, _ in eventos)}


def _resumir(eventos, inicio, fim, por_mes):
    """
    eventos = [(data, item)]. Quantidade = eventos no período; quando há `item` (ex.: turma),
    conta itens distintos (no período e em cada mês).
    """
    eventos = [(d, item) for d, item in eventos if d and d <= fim]
    if not eventos:
        return {"ultima": None, "qtd": 0, "por_mes": {}}
    no_periodo = [(d, item) for d, item in eventos if d >= inicio]

    def contar(lista):
        com_item = {item for _, item in lista if item is not None}
        return len(com_item) + sum(1 for _, item in lista if item is None)

    meses = defaultdict(list)
    if por_mes:
        for d, item in no_periodo:
            meses[d.strftime("%Y-%m")].append((d, item))
    return {"ultima": max(d for d, _ in eventos), "qtd": contar(no_periodo),
            "por_mes": {mes: contar(lista) for mes, lista in meses.items()}}


def _consulta_treinamentos(empresas, inicio, fim, por_mes=False):
    """Treinamento: turmas com lista de presença (uma turma de vários dias conta uma vez por mês/período)."""
    base = PresencaTreinamento.objects.filter(empresa_codigo__in=empresas, data_lista__lte=fim)
    resultado = {}
    for linha in base.values("empresa_codigo").annotate(
            ultima=Max("data_lista"),
            qtd=Count("nome_turma", distinct=True, filter=Q(data_lista__gte=inicio))):
        resultado[linha["empresa_codigo"]] = {"ultima": linha["ultima"], "qtd": linha["qtd"], "por_mes": {}}
    if por_mes:
        meses = (base.filter(data_lista__gte=inicio).annotate(mes=TruncMonth("data_lista"))
                 .values("empresa_codigo", "mes").annotate(qtd=Count("nome_turma", distinct=True)))
        for linha in meses:
            resultado[linha["empresa_codigo"]]["por_mes"][linha["mes"].strftime("%Y-%m")] = linha["qtd"]
    return resultado


# Ordem e títulos dos módulos nos relatórios. Um módulo com "pendente": True (ainda sem fonte na API/robô)
# aparece na tela, mas fica fora da amplitude e da vitalidade.
MODULOS = [
    {"chave": "exames", "titulo": "Exames", "indicador": "Atendimentos (fichas)",
     "consulta": _consulta_orm(Ficha, "data_ficha")},
    {"chave": "epi", "titulo": "Entregas de EPI", "indicador": "Entregas",
     "consulta": _consulta_orm(EntregaEpi, "data_entrega")},
    {"chave": "ordem_servico", "titulo": "Ordem de Serviço", "indicador": "OS emitidas",
     "consulta": _consulta_orm(Documento, "data_upload", Q(tipo_ged="9"))},
    {"chave": "treinamentos", "titulo": "Treinamentos", "indicador": "Turmas com lista de presença",
     "consulta": _consulta_treinamentos},
    {"chave": "vacinacao", "titulo": "Vacinação", "indicador": "Doses aplicadas",
     "consulta": _consulta_orm(DoseVacina, "data_aplicacao")},
    {"chave": "agenda", "titulo": "Agenda", "indicador": "Agendamentos",
     "consulta": _consulta_orm(Compromisso, "data_compromisso")},
    {"chave": "ambulatorio", "titulo": "Atividades Ambulatoriais", "indicador": "Atendimentos com chegada",
     "consulta": _consulta_orm(Compromisso, "data_compromisso", ~Q(hora_chegada=""))},
    {"chave": "evidencias", "titulo": "Evidências", "indicador": "Documentos",
     "consulta": _consulta_orm(Documento, "data_upload", Q(tipo_ged="40"))},
    {"chave": "ocorrencias", "titulo": "Acidentes e Ocorrências", "indicador": "Registros",
     "consulta": _consulta_orm(Ocorrencia, "data_ocorrencia")},
    # Entradas e saídas lançadas na tela 1063 (robô), com a data do lançamento
    {"chave": "estoque_epi", "titulo": "Estoque de EPI", "indicador": "Entradas e saídas de estoque",
     "consulta": _consulta_orm(LancamentoEstoque, "data", Q(tipo_item="EPI"))},
    {"chave": "estoque_medicamentos", "titulo": "Medicamentos", "indicador": "Entradas e saídas de estoque",
     "consulta": _consulta_orm(LancamentoEstoque, "data", Q(tipo_item="MEDICAMENTO"))},
    {"chave": "questionarios", "titulo": "Questionários", "indicador": "Questionários iniciados",
     "consulta": _consulta_orm(Questionario, "data_inicio", Q(previsto=False))},
    {"chave": "atestados", "titulo": "Atestados", "indicador": "Atestados recebidos",
     "consulta": _consulta_orm(AtestadoRecebido, "data_envio")},
    {"chave": "plano_acao", "titulo": "Plano de Ação", "indicador": "Conclusões e mudanças de situação",
     "consulta": _consulta_plano_acao},
]

# ----------------------------------------------------------------- módulos que se aplicam a cada empresa
#
# Hospital usa os 14 módulos; sede administrativa não tem vacinação, agenda, atividades ambulatoriais
# nem medicamentos. A equipe pode ajustar empresa a empresa
# (Empresa.modulos_aplicaveis). Módulo que não se aplica fica fora da amplitude, da vitalidade e do alcance.

NAO_SE_APLICA = "NAO SE APLICA"
TIPOS_EMPRESA = {"hospital": "Hospital", "sede": "Sede administrativa"}
SO_HOSPITAL = {"vacinacao", "agenda", "ambulatorio", "estoque_medicamentos"}


def tipo_padrao(nome):
    return "hospital" if "HOSPITAL" in nome_busca(nome or "") else "sede"


def tipo_da_empresa(empresa):
    """`empresa`: dict ou objeto com tipo e nome."""
    pegar = empresa.get if isinstance(empresa, dict) else lambda campo: getattr(empresa, campo)
    return pegar("tipo") or tipo_padrao(pegar("nome"))


def modulos_do_tipo(tipo):
    return [m["chave"] for m in MODULOS if not m.get("pendente") and (tipo == "hospital" or m["chave"] not in SO_HOSPITAL)]


def modulos_aplicaveis(empresas):
    """{código: [chaves na ordem de MODULOS]}. Empresa fora do cadastro: todos os módulos."""
    todos = [m["chave"] for m in MODULOS if not m.get("pendente")]
    resultado = {c: todos for c in empresas}
    for e in Empresa.objects.filter(codigo__in=list(empresas)).values("codigo", "nome", "tipo", "modulos_aplicaveis"):
        if e["modulos_aplicaveis"] is not None:
            escolhidos = set(e["modulos_aplicaveis"])
            resultado[e["codigo"]] = [c for c in todos if c in escolhidos]
        else:
            resultado[e["codigo"]] = modulos_do_tipo(tipo_da_empresa(e))
    return resultado


def calcular_adocao(empresas, inicio, fim, por_mes=False):
    """
    `empresas`: lista de códigos. Devolve {codigo: {"modulos": {chave: {...}}, "amplitude", "vitalidade",
    "total", "aplicaveis"}}. Situação medida no fim do período; quantidade = eventos dentro de [inicio, fim].
    """
    empresas = list(empresas)
    por_modulo = {m["chave"]: m["consulta"](empresas, inicio, fim, por_mes)
                  for m in MODULOS if not m.get("pendente")}
    aplicaveis = modulos_aplicaveis(empresas)

    resultado = {}
    for empresa in empresas:
        modulos = {}
        amplitude = vitalidade = 0
        for m in MODULOS:
            if m.get("pendente"):
                modulos[m["chave"]] = {"situacao": "PENDENTE", "ultima": None, "dias": None, "qtd": None}
                continue
            if m["chave"] not in aplicaveis[empresa]:
                modulos[m["chave"]] = {"situacao": NAO_SE_APLICA, "ultima": None, "dias": None, "qtd": None}
                continue
            dados = por_modulo[m["chave"]].get(empresa)
            ultima = dados["ultima"] if dados else None
            dias = (fim - ultima).days if ultima else None
            situacao = classificar(dias)
            amplitude += situacao != "SEM MOVIMENTO"
            vitalidade += situacao in ("ATIVO", "ATENCAO")
            modulos[m["chave"]] = {"situacao": situacao, "ultima": ultima, "dias": dias,
                                   "qtd": dados["qtd"] if dados else 0}
            if por_mes:
                modulos[m["chave"]]["por_mes"] = dados["por_mes"] if dados else {}
        resultado[empresa] = {"modulos": modulos, "amplitude": amplitude, "vitalidade": vitalidade,
                              "total": len(aplicaveis[empresa]), "aplicaveis": aplicaveis[empresa]}
    return resultado


def modulos_considerados():
    return sum(1 for m in MODULOS if not m.get("pendente"))


def descrever_modulos():
    return [{"chave": m["chave"], "titulo": m["titulo"], "indicador": m["indicador"],
             "pendente": bool(m.get("pendente"))} for m in MODULOS]


def hoje():
    """Data de Brasília (o servidor roda em UTC)."""
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


def meses_entre(inicio: date, fim: date):
    """Lista 'AAAA-MM' de inicio a fim, para os gráficos mensais não pularem meses vazios."""
    meses, ano, mes = [], inicio.year, inicio.month
    while (ano, mes) <= (fim.year, fim.month):
        meses.append(f"{ano:04d}-{mes:02d}")
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return meses


# ----------------------------------------------------------------- por unidade
#
# Cada módulo diz como achar a unidade de um evento: pelo código (GED, ocorrências, estoque),
# pelo nome (agenda, vacinação, presença, atestados, plano de ação) ou pelo funcionário
# (exames e entregas de EPI: unidade atual do funcionário no cadastro) ou pelo público do questionário
# ("Configurar link"). Eventos sem unidade (ex.: documento da empresa toda) não entram.

SO_EMPRESA = "SO EMPRESA"


def _unidade_dos_funcionarios(empresa):
    """{funcionário: código da unidade}, pela versão mais recente de cada um nas fotos."""
    mapa = {}
    for dados in (Foto.objects.filter(modulo__codigo=CODIGO_FUNCIONARIOS, empresa_codigo=empresa)
                  .order_by("visto_desde").values_list("dados", flat=True)):
        mapa[str(dados.get("CODIGO"))] = str(dados.get("CODIGOUNIDADE") or "")
    return mapa


def _eventos_por_unidade(chave, empresa, fim, por_nome):
    """[(código da unidade, data, item)] do módulo na empresa, até `fim`. None = módulo sem unidade."""
    def por_codigo(qs, campo_unidade, campo_data, item=None):
        campos = [campo_unidade, campo_data] + ([item] if item else [])
        for linha in qs.values_list(*campos):
            data = linha[1].date() if isinstance(linha[1], datetime) else linha[1]
            yield linha[0], data, (linha[2] if item else None)

    def pelo_nome(qs, campo_unidade, campo_data, item=None):
        for unidade, data, valor in por_codigo(qs, campo_unidade, campo_data, item):
            yield por_nome.get(nome_busca(unidade), ""), data, valor

    filtro = {"empresa_codigo": empresa}
    if chave == "exames":
        funcionarios = _unidade_dos_funcionarios(empresa)
        return [(funcionarios.get(f, ""), d, None) for f, d in
                Ficha.objects.filter(data_ficha__lte=fim, removido_no_soc__isnull=True, **filtro).values_list("funcionario_codigo", "data_ficha")]
    if chave == "epi":
        # Desde o Exporta Dados 221732 a entrega tem funcionário: a unidade é a atual dele
        return list(por_codigo(EntregaEpi.objects.filter(data_entrega__lte=fim, removido_no_soc__isnull=True, **filtro),
                               "unidade_codigo", "data_entrega"))
    if chave in ("ordem_servico", "evidencias"):
        tipo = "9" if chave == "ordem_servico" else "40"
        return list(por_codigo(Documento.objects.filter(tipo_ged=tipo, data_upload__lte=fim, **filtro),
                               "unidade_codigo", "data_upload"))
    if chave == "vacinacao":
        return list(pelo_nome(DoseVacina.objects.filter(data_aplicacao__lte=fim, **filtro), "unidade_nome", "data_aplicacao"))
    if chave in ("agenda", "ambulatorio"):
        qs = Compromisso.objects.filter(data_compromisso__lte=fim, **filtro)
        if chave == "ambulatorio":
            qs = qs.exclude(hora_chegada="")
        return list(pelo_nome(qs, "unidade_nome", "data_compromisso"))
    if chave == "ocorrencias":
        return list(por_codigo(Ocorrencia.objects.filter(data_ocorrencia__lte=fim, **filtro), "unidade_codigo", "data_ocorrencia"))
    if chave in ("estoque_epi", "estoque_medicamentos"):
        tipo = "EPI" if chave == "estoque_epi" else "MEDICAMENTO"
        qs = LancamentoEstoque.objects.filter(tipo_item=tipo, data__lte=fim, **filtro)
        return list(por_codigo(qs, "unidade_codigo", "data"))
    if chave == "atestados":
        return list(pelo_nome(AtestadoRecebido.objects.filter(data_envio__lte=fim, **filtro), "unidade_nome", "data_envio"))
    if chave == "treinamentos":
        return list(pelo_nome(PresencaTreinamento.objects.filter(data_lista__lte=fim, **filtro),
                              "unidade_nome", "data_lista", "nome_turma"))
    if chave == "plano_acao":
        return [(por_nome.get(nome_busca(u), ""), d, None) for _, u, d in _eventos_plano_acao([empresa]) if u]
    if chave == "questionarios":
        # Unidade = público do "Configurar link" (todos os funcionários = todas as unidades ativas)
        from .questionarios import unidades_do_questionario
        ativas = list(Unidade.objects.filter(empresa_codigo=empresa, ativa=True).values_list("codigo", flat=True))
        eventos = []
        for q in Questionario.objects.filter(previsto=False, data_inicio__lte=fim, **filtro):
            for unidade in unidades_do_questionario(q, por_nome, ativas) or ():
                eventos.append((unidade, q.data_inicio, q.codigo))
        return eventos
    return None


def modulos_por_unidade():
    return [m["chave"] for m in MODULOS if not m.get("pendente")]


def calcular_adocao_unidades(empresa, inicio, fim, unidades=None, por_mes=False):
    """
    Situação de cada módulo por unidade da empresa. `unidades` (códigos) restringe o resultado -
    usado no acesso por unidade. Entram as unidades ativas e as inativas que tiveram movimento.
    Devolve {código: {"unidade": {...}, "modulos": {...}, "amplitude", "vitalidade", "usados_no_periodo"}}.
    """
    cadastro = {u["codigo"]: u for u in Unidade.objects.filter(empresa_codigo=empresa)
                .values("codigo", "nome", "cnpj", "cidade", "uf", "ativa")}
    por_nome = mapa_por_nome(empresa)
    aplicaveis = modulos_aplicaveis([empresa])[empresa]

    eventos = {}  # chave do módulo -> {unidade: [(data, item)]}
    for m in MODULOS:
        if m.get("pendente") or m["chave"] not in aplicaveis:
            continue
        lista = _eventos_por_unidade(m["chave"], empresa, fim, por_nome)
        if lista is None:
            continue
        por_unidade = defaultdict(list)
        for unidade, data, item in lista:
            if unidade:
                por_unidade[str(unidade)].append((data, item))
        eventos[m["chave"]] = por_unidade

    com_movimento = {u for por_unidade in eventos.values() for u in por_unidade}
    codigos = {c for c, u in cadastro.items() if u["ativa"]} | (com_movimento & set(cadastro))
    if unidades is not None:
        codigos &= set(unidades)

    resultado = {}
    for codigo in codigos:
        modulos, amplitude, vitalidade, usados = {}, 0, 0, 0
        for m in MODULOS:
            chave = m["chave"]
            if m.get("pendente"):
                modulos[chave] = {"situacao": "PENDENTE", "ultima": None, "dias": None, "qtd": None}
                continue
            if chave not in aplicaveis:
                modulos[chave] = {"situacao": NAO_SE_APLICA, "ultima": None, "dias": None, "qtd": None}
                continue
            if chave not in eventos:
                modulos[chave] = {"situacao": SO_EMPRESA, "ultima": None, "dias": None, "qtd": None}
                continue
            resumo = _resumir(eventos[chave].get(codigo, []), inicio, fim, por_mes)
            dias = (fim - resumo["ultima"]).days if resumo["ultima"] else None
            situacao = classificar(dias)
            amplitude += situacao != "SEM MOVIMENTO"
            vitalidade += situacao in ("ATIVO", "ATENCAO")
            usados += resumo["qtd"] > 0
            modulos[chave] = {"situacao": situacao, "ultima": resumo["ultima"], "dias": dias, "qtd": resumo["qtd"]}
            if por_mes:
                modulos[chave]["por_mes"] = resumo["por_mes"]
        resultado[codigo] = {"unidade": {**cadastro[codigo], "codigo": codigo}, "modulos": modulos,
                             "amplitude": amplitude, "vitalidade": vitalidade, "usados_no_periodo": usados,
                             "total": len(aplicaveis)}
    return resultado


def percentual_alcance(unidade):
    return unidade["usados_no_periodo"] / unidade["total"] * 100 if unidade["total"] else 0


def alcance(unidades):
    """
    Índice "alcance" do relatório antigo: média, entre as unidades ativas, do % dos módulos
    aplicáveis que tiveram movimento no período (unidade que usa 1 de 10 pesa 10%, não 100%).
    """
    ativas = [u for u in unidades.values() if u["unidade"]["ativa"]]
    if not ativas or not ativas[0]["total"]:
        return None
    return sum(percentual_alcance(u) for u in ativas) / len(ativas)
