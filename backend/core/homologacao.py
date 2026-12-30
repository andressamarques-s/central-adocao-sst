"""
Regras das telas de treinamento e da ficha da unidade. Nada é marcado à mão como "em uso": o status da unidade
(Ativo, Atenção ou Ocioso) vem dos dados do SOC; o andamento de cada frente vem dos passos (core/frentes.py).
"""
from .acesso import AREAS_ATUACAO
from .adocao import hoje, tipo_da_empresa
from django.utils import timezone

from .frentes import ORIGEM, frentes_da_unidade, nome_da_frente, texto_do_passo, treinamentos_por_frente, uso_da_unidade
from .models import (DispensaTreinamento, Empresa, EtapaAcompanhamento, PassoFrente, RegistroAcompanhamento,
                     RegistroTreinamento, Treinamento, Unidade)

NIVEIS = ["Implantação", "Adoção inicial", "Adoção plena", "Autonomia"]
PIPELINE = ["Contato inicial", "Treinamento", "Validação de uso", "Homologação", "Acompanhamento contínuo"]
METODOS = ["E-mail", "WhatsApp", "Ligação"]
AREAS = dict(AREAS_ATUACAO)


def exigencia(treinamento, tipo_empresa):
    return treinamento.hospital if tipo_empresa == "hospital" else treinamento.sede


def da_unidade(modelo, empresa, unidade):
    return modelo.objects.filter(empresa_codigo=empresa, unidade_codigo=unidade, cancelado_em__isnull=True)


def nomes_das_unidades(chaves):
    """{(empresa, unidade): (nome da empresa, nome da unidade)} para as chaves pedidas."""
    empresas = {e for e, _ in chaves}
    nomes_emp = dict(Empresa.objects.filter(codigo__in=empresas).values_list("codigo", "nome"))
    nomes_uni = {(e, c): n for e, c, n in
                 Unidade.objects.filter(empresa_codigo__in=empresas).values_list("empresa_codigo", "codigo", "nome")}
    return {(e, u): (nomes_emp.get(e, e), nomes_uni.get((e, u), u)) for e, u in chaves}


def treinamentos_da_unidade(empresa, unidade, tipo_empresa, ano):
    """Os treinamentos que valem para a unidade, cada um com a última vez em que foi feito nela (ou None)."""
    dispensados = set(DispensaTreinamento.objects.filter(empresa_codigo=empresa, unidade_codigo=unidade, cancelado_em__isnull=True)
                      .values_list("treinamento_id", flat=True))
    ultimos = {}
    for r in da_unidade(RegistroTreinamento, empresa, unidade).filter(data__year=ano).order_by("data", "id"):
        ultimos[r.treinamento_id] = r.data
    itens = []
    for t in Treinamento.objects.filter(ativo=True):
        como = exigencia(t, tipo_empresa)
        if como == Treinamento.NAO_SE_APLICA or t.id in dispensados:
            continue
        itens.append({"id": t.id, "nome": t.nome, "obrigatorio": como == Treinamento.OBRIGATORIO, "data": ultimos.get(t.id)})
    return itens


def serializar_etapa(e):
    return {"id": e.id, "data": e.data, "area": e.area, "area_nome": AREAS.get(e.area, "Sem área"), "autor": e.autor,
            "resultado": e.resultado, "observacao": e.observacao, "proximo_passo": e.proximo_passo,
            "responsavel": e.responsavel, "sobre_uso": e.sobre_uso}


def serializar_registro(r):
    return {"id": r.id, "data": r.data, "area": r.area, "area_nome": AREAS.get(r.area, ""), "autor": r.autor,
            "tipo": r.tipo, "texto": r.texto, "metodo": r.metodo, "valor": r.valor, "frente": r.frente,
            "frente_nome": nome_da_frente(r.frente),
            "anexos": [{"id": a.id, "nome": a.nome} for a in r.anexos.all()]}


def nivel_e_pipeline(registros):
    """O valor atual é o do último registro de cada tipo (cancelado não conta)."""
    atual = {}
    for r in sorted(registros, key=lambda r: r.id):
        if r.tipo in (RegistroAcompanhamento.NIVEL, RegistroAcompanhamento.PIPELINE):
            atual[r.tipo] = r.valor
    return atual.get(RegistroAcompanhamento.NIVEL, 1), atual.get(RegistroAcompanhamento.PIPELINE, 0)


def _quando(momento):
    """(data, "HH:MM") na hora local; (None, "") sem momento."""
    if not momento:
        return None, ""
    local = timezone.localtime(momento)
    return local.date(), local.strftime("%H:%M")


def serializar_passo(p):
    """Para o histórico: marcado (à mão ou confirmado), desmarcado depois e quando o dado confirmado sumiu."""
    criado_dia, hora = _quando(p.criado_em)
    hora = hora if criado_dia == p.data else ""  # passo trazido da ficha antiga: só a data
    desmarcado_em, desmarcado_hora = _quando(p.cancelado_em)
    sumiu_em, sumiu_hora = _quando(p.sumiu_em)
    cancelou = p.cancelado_por
    return {"id": p.id, "data": p.data, "hora": hora, "autor": p.autor, "area": p.area, "area_nome": AREAS.get(p.area, ""),
            "frente": p.frente, "frente_nome": nome_da_frente(p.frente), "passo": p.passo,
            "passo_texto": texto_do_passo(p.frente, p.passo), "origem": p.origem, "origem_nome": ORIGEM.get(p.origem, ""),
            "achado": p.achado, "desmarcado_em": desmarcado_em, "desmarcado_hora": desmarcado_hora,
            "desmarcado_por": (cancelou.get_full_name() or cancelou.username) if cancelou else "",
            "sumiu_em": None if p.cancelado_em else sumiu_em, "sumiu_hora": sumiu_hora}


def ficha(empresa, unidade, ano=None):
    """`empresa` e `unidade` são os objetos do cadastro. Cada ano tem a sua ficha."""
    ano = ano or hoje().year
    tipo = tipo_da_empresa(empresa)
    treinamentos = treinamentos_da_unidade(empresa.codigo, unidade.codigo, tipo, ano)
    obrigatorios = [t for t in treinamentos if t["obrigatorio"]]
    etapas = list(da_unidade(EtapaAcompanhamento, empresa.codigo, unidade.codigo).filter(data__year=ano).order_by("-data", "-id"))
    registros = list(da_unidade(RegistroAcompanhamento, empresa.codigo, unidade.codigo)
                     .filter(data__year=ano).prefetch_related("anexos").order_by("-data", "-id"))
    por_frente = treinamentos_por_frente(empresa.codigo, unidade.codigo, ano)
    uso = uso_da_unidade(empresa.codigo, unidade.codigo)
    frentes = frentes_da_unidade(empresa.codigo, unidade.codigo, uso, por_frente, ano)  # antes dos passos: anota o que sumiu
    # Todos os passos, também os desmarcados: o histórico mostra quem marcou, confirmou e desmarcou
    passos = list(PassoFrente.objects.filter(empresa_codigo=empresa.codigo, unidade_codigo=unidade.codigo, data__year=ano)
                  .select_related("cancelado_por").order_by("-data", "-id"))
    nivel, pipeline = nivel_e_pipeline(registros)  # nível e etapa recomeçam a cada ano, como o resto da ficha
    anos = {hoje().year} | {data.year for modelo in (PassoFrente, RegistroAcompanhamento, EtapaAcompanhamento, RegistroTreinamento)
                            for data in da_unidade(modelo, empresa.codigo, unidade.codigo).values_list("data", flat=True) if data.year <= hoje().year}
    return {
        "ano": ano, "anos": sorted(anos, reverse=True), "atual": ano == hoje().year,
        "empresa": {"codigo": empresa.codigo, "nome": empresa.nome, "tipo": tipo},
        "unidade": {"codigo": unidade.codigo, "nome": unidade.nome},
        "uso": uso, "frentes": frentes,
        "treinamentos": treinamentos, "obrigatorios": len(obrigatorios),
        "faltam": [t["nome"] for t in obrigatorios if not t["data"]],
        "nivel": nivel, "pipeline": pipeline,
        "etapas": [serializar_etapa(e) for e in etapas],  # histórico de antes das frentes (só leitura)
        "passos": [serializar_passo(p) for p in passos],
        "registros": [serializar_registro(r) for r in registros],
    }