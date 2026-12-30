"""
Sincronização dos Exporta Dados que têm histórico (registros com data própria).

Cada fonte diz: qual módulo chamar, o tamanho máximo de período que o SOC aceita,
como montar os parâmetros e como converter uma linha do SOC nas tabelas. A gravação
é um upsert pela chave natural do SOC - buscar o mesmo período de novo atualiza as
linhas, nunca duplica.
"""
import calendar
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from typing import Callable
from zoneinfo import ZoneInfo

from django.db import transaction

from .models import (Aso, Atestado, Compromisso, Documento, EntregaEpi, ExameDaFicha, Ficha, Foto, Ocorrencia,
                     ParecerFicha, PresencaTreinamento)

TAMANHO_LOTE = 500
FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")


# ----------------------------------------------------------------- conversões

def para_data(valor):
    """Aceita dd/mm/aaaa e aaaa-mm-dd (com ou sem hora). Datas impossíveis (ex.: 2218) viram None."""
    texto = str(valor or "").strip()[:10]
    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            data = datetime.strptime(texto, formato).date()
        except ValueError:
            continue
        return data if 1900 <= data.year <= 2100 else None
    return None


def para_inteiro(valor):
    try:
        return int(float(str(valor).replace(",", ".")))
    except (TypeError, ValueError):
        return None


def texto(valor):
    return str(valor if valor is not None else "").strip()


def verdadeiro(valor):
    return texto(valor).lower() in ("1", "s", "sim", "true", "t")


def linha_completa(r):
    """A linha do SOC como veio, para `dados_soc` (sem os campos internos que começam com "_")."""
    return {k: (v if v is None or isinstance(v, (str, int, float, bool)) else str(v))
            for k, v in r.items() if not str(k).startswith("_")}


def formatar(data, formato):
    return data.strftime("%Y-%m-%d") if formato == "iso" else data.strftime("%d/%m/%Y")


# ----------------------------------------------------------------- janelas

def janelas(inicio, fim, tamanho):
    """Divide [inicio, fim] em períodos de calendário: 'mes', 'trimestre', 'semestre' ou 'ano'."""
    passo = {"mes": 1, "trimestre": 3, "semestre": 6, "ano": 12}[tamanho]
    ano, mes = inicio.year, inicio.month
    if passo > 1:
        mes = ((mes - 1) // passo) * passo + 1
    while date(ano, mes, 1) <= fim:
        mes_final = mes + passo - 1
        ano_final = ano + (mes_final - 1) // 12
        mes_final = (mes_final - 1) % 12 + 1
        a = max(date(ano, mes, 1), inicio)
        b = min(date(ano_final, mes_final, calendar.monthrange(ano_final, mes_final)[1]), fim)
        yield a, b
        mes += passo
        ano += (mes - 1) // 12
        mes = (mes - 1) % 12 + 1


# ----------------------------------------------------------------- linhas do SOC -> tabelas

def linha_exames(r, empresa):
    emp = texto(r.get("EMPRESA"))
    data_ficha = para_data(r.get("DATAFICHA"))
    ficha = {
        "empresa_codigo": emp, "sequencia_ficha": texto(r.get("SEQUENCIAFICHA")),
        "funcionario_codigo": texto(r.get("CODFUNCIONARIO")), "data_ficha": data_ficha,
        "tipo_ficha": texto(r.get("TIPOFICHA")),
    }
    exame = {
        "empresa_codigo": emp, "sequencia_resultado": texto(r.get("SEQUENCIARESULTADOEXAME")),
        "sequencia_ficha": ficha["sequencia_ficha"], "data_ficha": data_ficha,
        "data_exame": para_data(r.get("DATAEXAME")), "codigo_exame": texto(r.get("CODEXAME")),
        "nome_exame": texto(r.get("NOMEEXAME")),
        "dados_soc": linha_completa(r),  # a ficha não repete a linha: ela fica em cada exame
    }
    return [(Ficha, ficha), (ExameDaFicha, exame)]


# Documentos da empresa (PCMSO, LTCAT, laudos, OS, PGR, evidências): o nome do GED é útil (ex.: excluir
# "Gestão Interna" das evidências). Nos demais tipos (ASO, atestado, ficha...) a coluna fica vazia; o nome
# completo continua em `dados_soc`.
TIPOS_GED_COM_NOME = {"4", "5", "6", "7", "9", "14", "40"}


def conteudo_do_arquivo(nome):
    """
    O que o arquivo parece ser, pelo nome (a clínica às vezes anexa o ASO com outro tipo de SOCGED).
    A coluna guarda só a categoria; o nome do arquivo fica em `dados_soc`.
    """
    nome = unicodedata.normalize("NFKD", texto(nome)).encode("ascii", "ignore").decode().upper()
    if not nome:
        return ""
    if re.search(r"(?<![A-Z])ASO", nome):  # "ASO", "- ASO.pdf", "ASOO" - mas não "ROSA", "BARBOSA"
        return "ASO"
    for palavra, conteudo in (("TERMO", "TERMO"), ("ACEITE", "TERMO"), ("PEDIDO", "PEDIDO"), ("FICHA", "FICHA")):
        if palavra in nome:
            return conteudo
    return "OUTRO"


def linha_ged(r, empresa):
    tipo = texto(r.get("CD_TIPO_GED"))
    return [(Documento, {
        "empresa_codigo": texto(r.get("CD_EMPRESA")) or empresa, "codigo_arquivo": texto(r.get("CD_ARQUIVO_GED")),
        "codigo_ged": texto(r.get("CD_GED")), "nome_ged": texto(r.get("NM_GED")) if tipo in TIPOS_GED_COM_NOME else "",
        "tipo_ged": tipo, "unidade_codigo": texto(r.get("CD_UNIDADE")),
        "funcionario_codigo": texto(r.get("CD_FUNCIONARIO")), "data_upload": para_data(r.get("DT_UPLOAD_ARQUIVO")),
        "data_emissao": para_data(r.get("DT_EMISSAO")), "data_validade": para_data(r.get("DT_VALIDADE")),
        "assinado_digitalmente": verdadeiro(r.get("ASSINADO_DIGITALMENTE")),
        "criado_socnet": verdadeiro(r.get("IC_CRIADO_SOCNET")),
        "sequencia_ficha": texto(r.get("SEQUENCIAL_FICHA")),
        "conteudo_arquivo": conteudo_do_arquivo(r.get("NM_ARQUIVOS_GED")),
        "dados_soc": linha_completa(r),
    })]


def linha_agenda(r, empresa):
    return [(Compromisso, {
        "empresa_codigo": texto(r.get("codigoEmpresa")) or empresa, "codigo_agendamento": texto(r.get("codigoAgendamento")),
        "funcionario_codigo": texto(r.get("codigoFuncionario")), "unidade_nome": texto(r.get("unidadeFuncionario")),
        "tipo_compromisso": texto(r.get("tipoCompromisso")), "nome_tipo_compromisso": texto(r.get("nomeTipoCompromisso")),
        "data_compromisso": para_data(r.get("dataCompromisso")), "hora_inicio": texto(r.get("horaInicio")),
        "hora_chegada": texto(r.get("horaChegada")), "hora_saida": texto(r.get("horaSaida")),
        "situacao": texto(r.get("situacao")), "remarcado": verdadeiro(r.get("compromissoRemarcado")),
        "data_inclusao": para_data(r.get("dataInclusao")),
        "dados_soc": linha_completa(r),
    })]


def linha_ocorrencia(r, empresa):
    tipo = texto(r.get("TIPO_REGISTRO"))
    return [(Ocorrencia, {
        "empresa_codigo": texto(r.get("CODIGO_EMPRESA")), "codigo_ocorrencia": texto(r.get("CODIGO_OCORRENCIA")),
        "tipo_registro": tipo, "eh_acidente": tipo.upper().startswith(("ACDP", "ASDP")),
        "data_ocorrencia": para_data(r.get("DATA_OCORRENCIA")), "unidade_codigo": texto(r.get("CODIGO_UNIDADE")),
        "setor_codigo": texto(r.get("CODIGO_SETOR")), "dias_perdidos": para_inteiro(r.get("DIAS_PERDIDOS")),
        "dias_debitados": para_inteiro(r.get("DIAS_DEBITADOS")),
        "dados_soc": linha_completa(r),
    })]


@lru_cache(maxsize=256)
def funcionarios_por_nome(empresa):
    """
    {nome (sem acento, maiúsculo): (código, unidade atual)} da empresa, pelas fotos de Funcionários.
    Vale a versão mais recente de cada funcionário; nomes repetidos ficam com o ativo. Cada comando
    roda num processo novo, então o cache dura uma sincronização.
    """
    from .unidades import nome_busca
    ultimo = {}
    for dados in (Foto.objects.filter(modulo__codigo="193228", empresa_codigo=empresa)
                  .order_by("visto_desde").values_list("dados", flat=True)):
        ultimo[str(dados.get("CODIGO"))] = dados
    por_nome = {}
    for codigo, dados in sorted(ultimo.items(), key=lambda item: item[1].get("SITUACAO") == "Ativo"):
        por_nome[nome_busca(dados.get("NOME"))] = (codigo, str(dados.get("CODIGOUNIDADE") or ""))
    return por_nome


def para_data_hora(data, hora):
    dia = para_data(data)
    if not dia:
        return None
    try:
        h, m = (int(p) for p in (texto(hora) or "00:00").split(":")[:2])
    except ValueError:
        h, m = 0, 0
    return datetime(dia.year, dia.month, dia.day, h, m, tzinfo=FUSO_BRASILIA)


def linha_entrega_epi(r, empresa):
    from .unidades import nome_busca
    emp = texto(r.get("CODIGOEMPRESA") or r.get("EMPRESA")) or empresa
    funcionario, unidade = funcionarios_por_nome(emp).get(nome_busca(r.get("NOMEFUNCIONARIO")), ("", ""))
    return [(EntregaEpi, {
        "empresa_codigo": emp, "codigo_entrega": texto(r.get("CODIGOENTREGAEPI")),
        "data_entrega": para_data(r.get("DATAENTREGA")), "codigo_epi": texto(r.get("CODIGOEPI")),
        "nome_epi": texto(r.get("NOMEEPI")), "quantidade": para_inteiro(r.get("QTDEPIENTREGUE")),
        "data_troca": para_data(r.get("DATATROCA")), "funcionario_nome": texto(r.get("NOMEFUNCIONARIO")),
        "funcionario_codigo": funcionario, "unidade_codigo": unidade, "matricula": texto(r.get("MATRICULA")),
        "setor_codigo": texto(r.get("CODIGOSETOR")), "setor_nome": texto(r.get("NOMESETOR")),
        "cargo_codigo": texto(r.get("CODIGOCARGO")), "cargo_nome": texto(r.get("NOMECARGO")),
        "assinatura_biometrica": para_data_hora(r.get("DATAASSINATURABIOMETRICA"), r.get("HORAASSINATURABIOMETRICA")),
        "dados_soc": linha_completa(r),
    })]


def linha_atestado(r, empresa):
    return [(Atestado, {
        "empresa_codigo": empresa, "codigo_atestado": texto(r.get("CODIGO_SEQUENCIAL_ATESTADO")),
        "funcionario_codigo": texto(r.get("CODIGO_FUNCIONARIO")), "unidade_nome": texto(r.get("UNIDADE")),
        "setor_nome": texto(r.get("SETOR")), "cargo_nome": texto(r.get("CARGO")),
        "tipo_atestado": texto(r.get("TIPO_ATESTADO")), "data_ficha": para_data(r.get("DT_FICHA_ATESTADO")),
        "data_inicio": para_data(r.get("DT_INICIO_ATESTADO")), "data_fim": para_data(r.get("DT_FIM_ATESTADO")),
        "dias_afastados": para_inteiro(r.get("DIAS_AFASTADOS")), "horas_afastado": texto(r.get("HORAS_AFASTADO")),
        "tipo_licenca": texto(r.get("TIPO_LICENCA")), "data_criacao": para_data(r.get("DT_CRIACAO")),
        "dados_soc": linha_completa(r),  # inclui CID, CPF e nome: só para consulta
    })]


def linha_parecer(r, empresa):
    # Uma linha por exame da ficha: o agrupamento pela ficha deixa uma só
    return [(ParecerFicha, {
        "empresa_codigo": texto(r.get("EMPRESA")) or empresa, "sequencia_ficha": texto(r.get("CODIGOSEQUENCIALFICHA")),
        "funcionario_codigo": texto(r.get("CODFUNCIONARIO")), "data_ficha": para_data(r.get("DATAFICHA")),
        "tipo_ficha": texto(r.get("TIPOFICHA")), "parecer": texto(r.get("PARECERASO")),
        "dados_soc": linha_completa(r),
    })]


def linha_aso(r, empresa):
    return [(Aso, {
        "empresa_codigo": empresa, "funcionario_codigo": texto(r.get("CODIGOFUNCIONARIO")),
        "data_aso": para_data(r.get("DTASO")), "tipo_aso": texto(r.get("TPASO")),
        "parecer": texto(r.get("CODPARECERASO")), "validade": texto(r.get("DSVALIDADEASO")),
        "data_ficha": para_data(r.get("DATAFICHA")),
        "dados_soc": linha_completa(r),
    })]


def juntar_chamadas(registros):
    """
    Lista de presença: o SOC manda uma linha por funcionário em cada chamada, sem código da
    chamada - duas chamadas no mesmo dia vêm em linhas idênticas. Junta por funcionário + turma
    + dia, contando as chamadas e as presenças (PRESENTE = "sim").
    """
    juntos = {}
    for r in registros:
        chave = (texto(r.get("CODIGOFUNCIONARIO")), texto(r.get("NOMETURMA")), texto(r.get("DATALISTA")))
        linha = juntos.setdefault(chave, {**r, "_CHAMADAS": 0, "_PRESENCAS": 0})
        linha["_CHAMADAS"] += 1
        linha["_PRESENCAS"] += verdadeiro(r.get("PRESENTE"))
    return list(juntos.values())


def linha_presenca(r, empresa):
    return [(PresencaTreinamento, {
        "empresa_codigo": texto(r.get("CODIGOEMPRESA")) or empresa, "funcionario_codigo": texto(r.get("CODIGOFUNCIONARIO")),
        "nome_turma": texto(r.get("NOMETURMA")), "data_lista": para_data(r.get("DATALISTA")),
        "unidade_nome": texto(r.get("NOMEUNIDADE")), "setor_nome": texto(r.get("NOMESETOR")),
        "cargo_nome": texto(r.get("NOMECARGO")), "chamadas": r["_CHAMADAS"], "presencas": r["_PRESENCAS"],
        "dados_soc": linha_completa(r),  # a primeira chamada do dia
    })]


# ----------------------------------------------------------------- fontes

@dataclass
class Fonte:
    nome: str
    codigo_modulo: str
    janela: str                     # maior período que o SOC aceita: 'mes', 'semestre' ou 'ano'
    por_empresa: bool               # False = uma chamada traz todas as empresas
    parametros: Callable            # (empresa, inicio, fim) -> dict
    converter: Callable             # (linha do SOC, empresa) -> [(Modelo, campos)]
    chaves: dict                    # Modelo -> campos da chave (além da empresa)
    # Modelo -> campo de data igual ao filtro do SOC. Só nesses dá para marcar "removido no SOC"
    # com segurança; onde o filtro usa uma data que não gravamos, fica de fora.
    data_do_filtro: dict = field(default_factory=dict)
    # Opcional: trata a resposta inteira antes de converter (ex.: juntar linhas sem identificador)
    preparar: Callable = None
    # Rotina diária: busca no mínimo estes dias para trás (dado que muda depois da data do filtro)
    dias_minimos: int = 0
    # Revisão semanal (--revisao): busca no mínimo estes dias para trás
    dias_revisao: int = 0


def br(data):
    return formatar(data, "br")


FONTES = {
    "exames": Fonte(
        "Exames", "201173", "mes", False,
        lambda emp, a, b: {"dataInicio": br(a), "datafim": br(b)},
        linha_exames,
        {Ficha: ["sequencia_ficha"], ExameDaFicha: ["sequencia_resultado"]},
        {Ficha: "data_ficha", ExameDaFicha: "data_ficha"},
        # O filtro é a data da ficha, mas a data do exame pode ser lançada meses depois (ex.: lote de prestador):
        # a revisão semanal relê 12 meses (uma chamada por mês, todas as empresas juntas)
        dias_revisao=365,
    ),
    "ged": Fonte(
        "GED", "219635", "mes", True,
        lambda emp, a, b: {"empresa": emp, "dataInicio": formatar(a, "iso"), "dataFim": formatar(b, "iso")},
        linha_ged,
        {Documento: ["codigo_arquivo"]},
        {Documento: "data_upload"},
    ),
    "agenda": Fonte(
        "Agenda", "221447", "ano", True,
        lambda emp, a, b: {"codigoEmpresaBusca": emp, "dataInicial": br(a), "dataFinal": br(b)},
        linha_agenda,
        {Compromisso: ["codigo_agendamento"]},
        {Compromisso: "data_compromisso"},
    ),
    "ocorrencias": Fonte(
        "Ocorrências", "221449", "ano", False,
        # o filtro é pela data de criação, que o SOC não devolve - sem marcação de removidos
        lambda emp, a, b: {"codigoEmpresa": "", "parametroData": "1", "dataInicio": br(a), "dataFim": br(b)},
        linha_ocorrencia,
        {Ocorrencia: ["codigo_ocorrencia"]},
    ),
    # "Até 6 meses" no SOC é na prática 181 dias: semestres de 182-184 dias são recusados
    "entregas_epi": Fonte(
        "Entregas de EPI", "221732", "trimestre", True,
        lambda emp, a, b: {"empresa": emp, "dataInicio": br(a), "dataFim": br(b)},
        linha_entrega_epi,
        {EntregaEpi: ["codigo_entrega"]},
        {EntregaEpi: "data_entrega"},
    ),
    "atestados": Fonte(
        "Atestados", "220505", "mes", True,
        lambda emp, a, b: {"empresaTrabalho": emp, "dataInicio": br(a), "dataFim": br(b)},
        linha_atestado,
        {Atestado: ["codigo_atestado"]},
        {Atestado: "data_ficha"},
    ),
    "aso": Fonte(
        "ASO", "201172", "mes", True,
        # não se sabe se o filtro é pela data do ASO ou da ficha - sem marcação de removidos
        lambda emp, a, b: {"empresa": emp, "dataInicio": br(a), "dataFim": br(b)},
        linha_aso,
        {Aso: ["funcionario_codigo", "data_aso", "tipo_aso"]},
    ),
    # Filtro pela data do EXAME; 1 ano por chamada, empresa obrigatória.
    # O parecer é lançado dias ou meses depois do exame: a rotina diária relê sempre os últimos 12 meses.
    "parecer": Fonte(
        "Parecer por atendimento", "222203", "ano", True,
        lambda emp, a, b: {"empresaTrabalho": emp, "dataInicio": br(a), "dataFim": br(b)},
        linha_parecer,
        {ParecerFicha: ["sequencia_ficha"]},
        dias_minimos=365,
    ),
    # O SOC aceita vários anos numa chamada só; usamos janela anual por segurança
    "presenca": Fonte(
        "Lista de presença", "215300", "ano", True,
        lambda emp, a, b: {"empresa": emp, "dataInicio": br(a), "dataFim": br(b)},
        linha_presenca,
        {PresencaTreinamento: ["funcionario_codigo", "nome_turma", "data_lista"]},
        {PresencaTreinamento: "data_lista"},
        preparar=juntar_chamadas,
    ),
}


# ----------------------------------------------------------------- gravação

def agrupar(fonte, registros, empresa):
    """
    Converte as linhas do SOC e junta as repetidas pela chave. Quando o SOC repete o
    mesmo registro em várias linhas (ex.: agenda), fica o primeiro valor preenchido de
    cada campo - assim a hora de chegada de uma das linhas não se perde.
    """
    por_modelo = {modelo: {} for modelo in fonte.chaves}
    for registro in registros:
        for modelo, campos in fonte.converter(registro, empresa):
            chave = tuple([campos["empresa_codigo"]] + [campos[c] for c in fonte.chaves[modelo]])
            if not all(chave):
                continue  # linha sem identificador do SOC não tem como ser atualizada depois
            existente = por_modelo[modelo].get(chave)
            if existente is None:
                por_modelo[modelo][chave] = dict(campos)
            else:
                for nome, valor in campos.items():
                    if existente.get(nome) in ("", None, False) and valor not in ("", None, False):
                        existente[nome] = valor
    return por_modelo


def gravar(fonte, registros, empresa, inicio, fim, agora, marcar_removidos=True):
    """Upsert dos registros de uma janela. Devolve (gravados, removidos)."""
    gravados = removidos = 0
    if fonte.preparar:
        registros = fonte.preparar(registros)
    por_modelo = agrupar(fonte, registros, empresa)

    with transaction.atomic():
        for modelo, linhas in por_modelo.items():
            campos_chave = ["empresa_codigo"] + fonte.chaves[modelo]
            objetos = [modelo(**campos, primeira_vez_visto=agora, atualizado_em=agora) for campos in linhas.values()]
            if objetos:
                # Tudo é atualizado, menos a chave e a data em que foi visto pela primeira vez.
                # removido_no_soc volta a vazio: se reapareceu no SOC, não está mais removido.
                campos_atualizar = [f.name for f in modelo._meta.concrete_fields
                                    if f.name not in campos_chave and f.name not in ("id", "primeira_vez_visto")]
                modelo.objects.bulk_create(
                    objetos, batch_size=TAMANHO_LOTE, update_conflicts=True,
                    unique_fields=campos_chave, update_fields=campos_atualizar,
                )
                gravados += len(objetos)

            campo_data = fonte.data_do_filtro.get(modelo)
            if marcar_removidos and campo_data:
                candidatos = modelo.objects.filter(**{f"{campo_data}__range": (inicio, fim)}, removido_no_soc__isnull=True)
                if fonte.por_empresa:
                    candidatos = candidatos.filter(empresa_codigo=empresa)
                sumidos = [linha[0] for linha in candidatos.values_list("id", *campos_chave) if tuple(linha[1:]) not in linhas]
                for inicio_lote in range(0, len(sumidos), TAMANHO_LOTE):
                    modelo.objects.filter(id__in=sumidos[inicio_lote:inicio_lote + TAMANHO_LOTE]).update(removido_no_soc=agora)
                removidos += len(sumidos)

    return gravados, removidos
