"""
Liga a Agenda ao Asana. Cada chamada confirmada (instituição, dia, horário e quem realiza) tem um cartão, e a Central
é quem manda: o cartão é montado de novo a partir do que está gravado aqui.

- Agendado: coluna Agendados. Data nova ainda sem confirmação, ou confirmação desfeita: coluna Reagendar.
- Registrado como realizado: coluna Finalizados, marcado como concluído.
- Comprovante anexado na Central: vai para o cartão; a imagem também aparece na descrição.
- Se o Asana falhar, o que foi feito na Central continua salvo e o cartão fica "Falta enviar ao Asana".

Os pedidos ao Asana saem um de cada vez, depois que a Central já gravou.
"""
import logging
import unicodedata
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import asana_cliente
from .contatos import normalizar
from .homologacao import nomes_das_unidades
from .models import (CartaoAsana, ComprovanteTreinamento, DispensaTreinamento, PessoaAsana, PrevisaoTreinamento,
                     RegistroTreinamento)

log = logging.getLogger(__name__)

# Um envio que ficou "em andamento" por mais que isso foi interrompido e pode ser tentado de novo
TEMPO_DE_ENVIO = timedelta(minutes=2)


def ligada():
    return bool(settings.ASANA_TOKEN and settings.ID_PROJETO_ASANA)


def endereco(gid):
    return f"https://app.asana.com/0/0/{gid}"


def _visita(p):
    return dict(empresa_codigo=p.empresa_codigo, data=p.data, horario=p.horario, instrutor=p.instrutor)


def vincular(ids):
    """
    Diz a qual cartão pertence cada previsão mexida. Mesma instituição, dia, horário e pessoa: mesmo cartão. Se a
    chamada inteira mudou de data, leva o cartão junto; se só parte dela mudou, essa parte ganha outro. Cartão novo só
    para o que a unidade confirmou. Devolve os cartões que precisam ser enviados.
    """
    validas = PrevisaoTreinamento.objects.filter(cancelado_em__isnull=True)
    mexidas = set()
    with transaction.atomic():
        grupos = {}
        for p in validas.filter(pk__in=ids):
            grupos.setdefault(tuple(_visita(p).values()), []).append(p)
        for itens in grupos.values():
            mesma_visita = validas.filter(**_visita(itens[0]))
            alvo = (mesma_visita.exclude(pk__in=[p.pk for p in itens]).exclude(cartao=None)
                    .values_list("cartao_id", flat=True).first())
            proprios = sorted({p.cartao_id for p in itens if p.cartao_id})
            if not alvo:
                alvo = next((c for c in proprios
                             if not validas.filter(cartao_id=c).exclude(pk__in=mesma_visita).exists()), None)
            if not alvo and any(p.confirmada_em for p in itens):
                alvo = CartaoAsana.objects.create().pk
            validas.filter(pk__in=[p.pk for p in itens]).update(cartao_id=alvo)
            mexidas.update(proprios)
            if alvo:
                mexidas.add(alvo)
        CartaoAsana.objects.filter(pk__in=mexidas).update(pendente=True)
    return mexidas


def _conteudo(da_visita, data, horario):
    """Título, descrição e data do cartão, a partir das previsões que ele representa."""
    nomes = nomes_das_unidades({(p.empresa_codigo, p.unidade_codigo) for p in da_visita})
    instituicao = nomes[(da_visita[0].empresa_codigo, da_visita[0].unidade_codigo)][0]
    treinamentos = sorted({p.treinamento.nome for p in da_visita})
    unidades = sorted({nomes[(p.empresa_codigo, p.unidade_codigo)][1] for p in da_visita})
    instrutor = da_visita[0].instrutor
    return {
        # Sem o nome de quem realiza: no cartão ele já aparece como responsável
        "titulo": f"TREINAMENTO SOC - {', '.join(treinamentos)} / {instituicao}"[:1000],
        "descricao": "\n".join([f"Quem realiza: {instrutor}", "", "Unidades:", *[f"- {u}" for u in unidades], "", "Treinamentos:",
                                *[f"- {t}" for t in treinamentos], "",
                                "Criado pela Central de Homologações: mude a data por lá."]),
        "data": data.isoformat(),
        "quando": timezone.make_aware(datetime.combine(data, horario)).isoformat() if horario else None,
        "instrutor": instrutor,
    }


def _cancelado(cartao, dispensadas):
    """Não sobrou nada marcado: o cartão é encerrado com CANCELADO no título, sem mudar de coluna."""
    da_visita = dispensadas
    if not da_visita:  # excluídas: valem as do último dia marcado, uma vez cada
        todas = list(cartao.previsoes.select_related("treinamento").order_by("-cancelado_em", "-id"))
        da_visita = list({(p.unidade_codigo, p.treinamento_id): p for p in todas if p.data == todas[0].data}.values())
    if not da_visita:
        return None
    estado = _conteudo(da_visita, da_visita[0].data, da_visita[0].horario)
    estado["titulo"] = f"CANCELADO - {estado['titulo']}"[:1000]
    estado["descricao"] += "\n\nCancelado na Central."
    return {**estado, "coluna": cartao.coluna, "concluido": True, "cancelado": True}


def _estado(cartao):
    """O que o cartão deve mostrar agora. None quando não há o que mostrar."""
    previsoes = list(cartao.previsoes.filter(cancelado_em__isnull=True).select_related("treinamento"))
    if not previsoes:
        return _cancelado(cartao, [])
    empresa = previsoes[0].empresa_codigo
    feitos = {(u, t, data.year): (data, horario) for u, t, data, horario in RegistroTreinamento.objects
              .filter(cancelado_em__isnull=True, empresa_codigo=empresa)
              .values_list("unidade_codigo", "treinamento_id", "data", "horario")}
    dispensados = set(DispensaTreinamento.objects.filter(cancelado_em__isnull=True, empresa_codigo=empresa)
                      .values_list("unidade_codigo", "treinamento_id"))
    feitas = [p for p in previsoes if (p.unidade_codigo, p.treinamento_id, p.ano) in feitos]
    abertas = [p for p in previsoes if p not in feitas and (p.unidade_codigo, p.treinamento_id) not in dispensados]
    if abertas:
        coluna = (settings.ID_COLUNA_AGENDADOS if any(p.confirmada_em for p in abertas)
                  else settings.ID_COLUNA_REAGENDAR)
        data, horario, concluido = abertas[0].data, abertas[0].horario, False
    elif feitas:
        p = feitas[0]
        data, horario = feitos[(p.unidade_codigo, p.treinamento_id, p.ano)]
        coluna, concluido = settings.ID_COLUNA_FINALIZADO, True
    else:
        return _cancelado(cartao, previsoes)
    return {**_conteudo(abertas + feitas, data, horario), "coluna": coluna, "concluido": concluido, "cancelado": False}


def _pessoa(instrutor):
    """E-mail no Asana e projeto de atividades de quem realiza; vazios quando a pessoa não está cadastrada."""
    procurado = normalizar(instrutor)
    for pessoa in PessoaAsana.objects.select_related("usuario"):
        if normalizar(pessoa.usuario.get_full_name() or pessoa.usuario.username) == procurado:
            return pessoa.email or pessoa.usuario.email, pessoa.projeto.strip()
    return "", ""


def _criar(cartao, estado, responsavel, projeto):
    cartao.gid = asana_cliente.criar_cartao_asana(
        estado["titulo"], estado["data"], estado["descricao"], responsavel=responsavel or None,
        projeto_pessoa=projeto or None, quando=estado["quando"])
    cartao.responsavel, cartao.projeto_pessoa, cartao.coluna = responsavel, projeto, ""
    # Gravado na hora: se o próximo pedido falhar, o reenvio atualiza este cartão em vez de criar outro
    cartao.save(update_fields=["gid", "responsavel", "projeto_pessoa", "coluna"])


def _atualizar(cartao, estado, responsavel, projeto):
    campos = {"name": estado["titulo"], "notes": estado["descricao"], "completed": estado["concluido"]}
    campos["due_at" if estado["quando"] else "due_on"] = estado["quando"] or estado["data"]
    if responsavel != cartao.responsavel:
        campos["assignee"] = responsavel or None
    asana_cliente.atualizar_cartao(cartao.gid, campos)
    if projeto != cartao.projeto_pessoa:
        if cartao.projeto_pessoa:
            asana_cliente.tirar_do_projeto(cartao.gid, cartao.projeto_pessoa)
        if projeto:
            asana_cliente.por_no_projeto(cartao.gid, projeto)
    cartao.responsavel, cartao.projeto_pessoa = responsavel, projeto
    cartao.save(update_fields=["responsavel", "projeto_pessoa"])


TIPOS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf"}


def _comprovantes(cartao):
    """Os comprovantes, não retirados, dos registros desta chamada."""
    previsoes = list(cartao.previsoes.filter(cancelado_em__isnull=True))
    if not previsoes:
        return []
    locais = {(p.unidade_codigo, p.treinamento_id, p.ano) for p in previsoes}
    registros = [pk for pk, u, t, data in RegistroTreinamento.objects
                 .filter(cancelado_em__isnull=True, empresa_codigo=previsoes[0].empresa_codigo)
                 .values_list("id", "unidade_codigo", "treinamento_id", "data") if (u, t, data.year) in locais]
    return list(ComprovanteTreinamento.objects.filter(cancelado_em__isnull=True, registros__in=registros)
                .distinct().order_by("id"))


def _anexar(cartao):
    """Deixa os anexos do cartão iguais aos comprovantes da Central. Devolve True se algum mudou."""
    querem = {str(c.id): c for c in _comprovantes(cartao)}
    mudou = False
    for chave in [c for c in cartao.anexos if c not in querem]:
        try:
            asana_cliente.apagar_anexo(cartao.anexos[chave][0])
        except requests.HTTPError as erro:
            if erro.response is None or erro.response.status_code != 404:  # já tinham apagado no Asana
                raise
        del cartao.anexos[chave]
        cartao.save(update_fields=["anexos"])
        mudou = True
    for chave, comprovante in querem.items():
        if chave in cartao.anexos:
            continue
        extensao = Path(comprovante.nome).suffix.lower()
        nome = unicodedata.normalize("NFKD", comprovante.nome).encode("ascii", "ignore").decode() or f"comprovante{extensao}"
        with comprovante.arquivo.open("rb") as arquivo:
            gid = asana_cliente.anexar_arquivo(cartao.gid, nome, arquivo, TIPOS.get(extensao, "application/octet-stream"))
        cartao.anexos[chave] = [gid, TIPOS.get(extensao, "").startswith("image/")]
        cartao.save(update_fields=["anexos"])  # na hora: um erro adiante não manda o mesmo arquivo duas vezes
        mudou = True
    return mudou


def _mostrar_na_descricao(cartao, descricao):
    """As imagens dentro da descrição. Se o Asana recusar, elas continuam nos anexos do cartão."""
    imagens = "".join(f'<img data-asana-gid="{escape(gid)}"/>' for gid, imagem in cartao.anexos.values() if imagem)
    if not imagens:
        return
    corpo = f"<body>{escape(descricao, quote=False)}\n\nComprovante:\n{imagens}</body>"
    try:
        asana_cliente.atualizar_cartao(cartao.gid, {"html_notes": corpo})
    except requests.HTTPError as erro:
        log.warning("Cartão %s: o Asana não aceitou a imagem na descrição (%s)", cartao.pk,
                    getattr(erro.response, "status_code", ""))


def _enviar(cartao):
    estado = _estado(cartao)
    if not estado or (estado["cancelado"] and not cartao.gid):
        return  # nunca foi para o Asana: não há o que encerrar
    responsavel, projeto = _pessoa(estado["instrutor"])
    if cartao.gid:
        try:
            _atualizar(cartao, estado, responsavel, projeto)
        except requests.HTTPError as erro:
            if erro.response is None or erro.response.status_code != 404:
                raise
            cartao.gid = ""  # apagaram o cartão no Asana: a Central cria de novo
            cartao.anexos = {}
            cartao.save(update_fields=["anexos"])
            if estado["cancelado"]:  # cancelado e já apagado: nada a fazer
                cartao.save(update_fields=["gid"])
                return
    if not cartao.gid:
        _criar(cartao, estado, responsavel, projeto)
        if estado["concluido"]:
            asana_cliente.atualizar_cartao(cartao.gid, {"completed": True})
    _anexar(cartao)
    _mostrar_na_descricao(cartao, estado["descricao"])
    if cartao.coluna != estado["coluna"]:
        asana_cliente.mover_cartao(cartao.gid, estado["coluna"])
        cartao.coluna = estado["coluna"]
        cartao.save(update_fields=["coluna"])


def _motivo(erro):
    """Mensagem para a tela. O token vai no cabeçalho do pedido e não aparece em nenhuma delas."""
    if isinstance(erro, requests.HTTPError) and erro.response is not None:
        try:
            detalhe = erro.response.json()["errors"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError):
            detalhe = ""
        return f"O Asana recusou ({erro.response.status_code}). {detalhe}"[:300]
    if isinstance(erro, requests.RequestException):
        return "Não foi possível falar com o Asana."
    if isinstance(erro, ValueError):
        return str(erro)[:300]
    return "Erro inesperado ao enviar. Avise quem cuida do sistema."


def sincronizar(cartao_id):
    """Envia um cartão. Nunca derruba quem chamou: a falha fica gravada no cartão."""
    agora = timezone.now()
    livre = Q(enviando_em=None) | Q(enviando_em__lt=agora - TEMPO_DE_ENVIO)
    # Quem chega enquanto outro envia o mesmo cartão não envia junto: evita cartão repetido
    if not CartaoAsana.objects.filter(livre, pk=cartao_id).update(enviando_em=agora, pendente=False):
        return
    cartao = CartaoAsana.objects.get(pk=cartao_id)
    try:
        _enviar(cartao)
    except Exception as erro:
        log.warning("Cartão %s não foi para o Asana: %s", cartao_id, type(erro).__name__)
        CartaoAsana.objects.filter(pk=cartao_id).update(pendente=True, erro=_motivo(erro), enviando_em=None)
    else:
        CartaoAsana.objects.filter(pk=cartao_id).update(erro="", enviando_em=None, enviado_em=timezone.now())


def _encerrar_pendentes(ja_enviados):
    """
    Um encerramento que falhou não tem linha na agenda com botão de reenviar: vai junto no próximo envio.
    """
    validas = PrevisaoTreinamento.objects.filter(cancelado_em__isnull=True).exclude(cartao=None).values("cartao_id")
    pendentes = (CartaoAsana.objects.filter(pendente=True).exclude(gid="").exclude(pk__in=validas)
                 .exclude(pk__in=ja_enviados).values_list("pk", flat=True)[:5])
    for cartao_id in list(pendentes):
        sincronizar(cartao_id)


def enviar_previsoes(ids):
    """Depois de agendar, reagendar ou desfazer a confirmação."""
    if ligada():
        cartoes = sorted(vincular(ids))
        for cartao_id in cartoes:
            sincronizar(cartao_id)
        _encerrar_pendentes(cartoes)


def reenviar_cartao(cartao_id):
    """Depois de excluir uma previsão marcada por engano: o que sobrou no cartão é enviado de novo."""
    if ligada() and cartao_id:
        CartaoAsana.objects.filter(pk=cartao_id).update(pendente=True)
        sincronizar(cartao_id)
        _encerrar_pendentes([cartao_id])


def reenviar_dos_locais(empresa, locais):
    """Depois de registrar, apagar um registro ou marcar "não se aplica": `locais` são pares (unidade, treinamento)."""
    if not ligada() or not locais:
        return
    filtro = Q()
    for unidade, treinamento in locais:
        filtro |= Q(unidade_codigo=unidade, treinamento_id=treinamento)
    cartoes = set(PrevisaoTreinamento.objects.filter(filtro, cancelado_em__isnull=True, empresa_codigo=empresa)
                  .exclude(cartao=None).values_list("cartao_id", flat=True))
    CartaoAsana.objects.filter(pk__in=cartoes).update(pendente=True)
    for cartao_id in sorted(cartoes):
        sincronizar(cartao_id)


def reenviar_dos_registros(registros):
    """Depois de anexar ou retirar um comprovante."""
    por_empresa = {}
    for r in registros:
        por_empresa.setdefault(r.empresa_codigo, []).append((r.unidade_codigo, r.treinamento_id))
    for empresa, locais in por_empresa.items():
        reenviar_dos_locais(empresa, locais)


def situacao_das_previsoes(previsoes, agendada):
    """Para uma linha da agenda: o cartão dela, ou "falta enviar" quando é agendada e ainda não tem."""
    if not ligada():
        return None
    cartao = next((p.cartao for p in previsoes if p.cartao), None)
    return situacao_do(cartao) if cartao or agendada else None


def situacao_do(cartao):
    """O que a tela mostra de um cartão. `cartao` None = agendado que ainda não foi enviado."""
    if not cartao:
        return {"cartao": None, "falta": True, "url": "", "erro": ""}
    return {"cartao": cartao.pk, "falta": cartao.pendente or not cartao.gid,
            "url": endereco(cartao.gid) if cartao.gid else "", "erro": cartao.erro}
