"""
Agenda de treinamentos: o que está marcado e o que foi feito, mês a mês, e o comprovante de cada chamada.
Uma linha é uma chamada: mesma instituição, dia, horário e quem realiza, com as unidades e os treinamentos dela.
Previsto = data marcada; Agendado = a unidade confirmou; atrasado = passou o dia e não foi registrado.
"""
import re
from pathlib import Path

from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import asana_agenda
from .acesso import INCLUSAO
from .adocao import hoje
from .carteira import na_carteira
from .homologacao import nomes_das_unidades
from .models import CartaoAsana, ComprovanteTreinamento, PrevisaoTreinamento, RegistroTreinamento
from .views_homologacao import Base, Erro, TAMANHO_MAXIMO, comprovantes_de, da_carteira, hora, realizados_visiveis, texto
from .views_previsao import data_e_hora, em_aberto, marcar, previsoes_em

# Imagem ou PDF, conferido pela extensão e pelos primeiros bytes do arquivo
ASSINATURAS = {".pdf": b"%PDF-", ".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}


def situacao_da(previsao):
    return "agendado" if previsao.confirmada_em else "previsto"


def linhas_marcadas(previsoes):
    grupos = {}
    for p in previsoes:
        chave = (p.data, hora(p.horario), p.empresa_codigo, p.instrutor, situacao_da(p))
        grupos.setdefault(chave, []).append(p)
    nomes = nomes_das_unidades({(p.empresa_codigo, p.unidade_codigo) for p in previsoes})
    linhas = []
    for (data, horario, empresa, instrutor, situacao), itens in grupos.items():
        linhas.append({
            "data": data, "horario": horario, "empresa_codigo": empresa,
            "empresa": nomes[(empresa, itens[0].unidade_codigo)][0], "instrutor": instrutor, "situacao": situacao,
            "atrasado": data < hoje(),
            # Cada previsão separada, para agendar só parte da chamada
            "itens": [{"id": p.id, "unidade": nomes[(p.empresa_codigo, p.unidade_codigo)][1],
                       "treinamento": p.treinamento.nome} for p in itens],
            "unidades": sorted({nomes[(p.empresa_codigo, p.unidade_codigo)][1] for p in itens}),
            "treinamentos": sorted({p.treinamento.nome for p in itens}),
            "previsoes": [p.id for p in itens], "registros": [], "comprovantes": [], "sem_comprovante": False,
            "asana": asana_agenda.situacao_das_previsoes(itens, situacao == "agendado")})
    return linhas


def linhas_realizadas(registros):
    grupos = {}
    for r in registros:
        grupos.setdefault((r.data, hora(r.horario), r.empresa_codigo, r.instrutor), []).append(r)
    nomes = nomes_das_unidades({(r.empresa_codigo, r.unidade_codigo) for r in registros})
    comprovantes = comprovantes_de(registros)
    cartoes = {}
    if asana_agenda.ligada():
        for p in PrevisaoTreinamento.objects.filter(cancelado_em__isnull=True, ano__in={r.data.year for r in registros}) \
                .exclude(cartao=None).select_related("cartao"):
            cartoes[(p.empresa_codigo, p.unidade_codigo, p.treinamento_id, p.ano)] = p.cartao
    linhas = []
    for (data, horario, empresa, instrutor), itens in grupos.items():
        arquivos = {c["id"]: c for r in itens for c in comprovantes.get(r.id, [])}
        linhas.append({
            "data": data, "horario": horario, "empresa_codigo": empresa,
            "empresa": nomes[(empresa, itens[0].unidade_codigo)][0], "instrutor": instrutor, "situacao": "realizado",
            "atrasado": False, "itens": [],
            "unidades": sorted({nomes[(r.empresa_codigo, r.unidade_codigo)][1] for r in itens}),
            "treinamentos": sorted({r.treinamento.nome for r in itens}),
            "previsoes": [], "registros": [r.id for r in itens], "comprovantes": list(arquivos.values()),
            "sem_comprovante": any(r.id not in comprovantes for r in itens), "asana": None})
        cartao = next((c for r in itens if (c := cartoes.get((r.empresa_codigo, r.unidade_codigo, r.treinamento_id, r.data.year)))), None)
        if cartao:
            linhas[-1]["asana"] = asana_agenda.situacao_do(cartao)
    return linhas


def em_ordem(linhas):
    return sorted(linhas, key=lambda l: (l["data"], l["horario"] or "99", l["empresa"]))


class AgendaView(Base):
    tela = "consulta_treinamentos"

    def get(self, request):
        """Tudo que está marcado, de qualquer mês (a busca da tela procura em todos), e o que foi feito no mês."""
        mes = str(request.query_params.get("mes") or hoje().strftime("%Y-%m"))
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", mes):
            raise Erro("Mês no formato AAAA-MM")
        ano, numero = int(mes[:4]), int(mes[5:])
        feitos = da_carteira(request.user, list(realizados_visiveis(request.user)
                                                .filter(da_planilha=False, data__year=ano, data__month=numero)))
        return Response({"mes": mes, "hoje": hoje(), "marcados": em_ordem(linhas_marcadas(em_aberto(request.user))),
                         "realizados": em_ordem(linhas_realizadas(feitos))})


def previsoes_pedidas(request):
    """As previsões em aberto que o pedido cita, todas da carteira da pessoa. Se alguma mudou, a tela está velha."""
    ids = request.data.get("previsoes")
    ids = {i for i in ids if isinstance(i, int)} if isinstance(ids, list) else set()
    previsoes = [p for p in PrevisaoTreinamento.objects.filter(pk__in=ids, cancelado_em__isnull=True)
                 if na_carteira(request.user, p.empresa_codigo, p.unidade_codigo)]
    if not previsoes or len(previsoes) != len(ids):
        raise Erro("A agenda mudou. Atualize a tela e tente de novo.")
    return previsoes


class ConfirmarView(Base):
    tela = "registro_treinamento"
    acoes = {"post": INCLUSAO}

    def post(self, request):
        """A unidade confirmou a data (ou a confirmação foi marcada por engano)."""
        ids = [p.id for p in previsoes_pedidas(request)]
        confirmar = request.data.get("confirmar") is not False
        PrevisaoTreinamento.objects.filter(pk__in=ids, confirmada_em__isnull=confirmar).update(
            confirmada_em=timezone.now() if confirmar else None, confirmada_por=request.user if confirmar else None)
        asana_agenda.enviar_previsoes(ids)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReagendarView(Base):
    tela = "registro_treinamento"
    acoes = {"post": INCLUSAO}

    def post(self, request):
        data, horario = data_e_hora(request.data)
        instrutor = texto(request.data, "instrutor", 150, "Escolha quem vai realizar.")
        confirmada = request.data.get("confirmada") is True
        novas, substituidos = {}, set()
        try:
            with transaction.atomic():
                for anterior in previsoes_pedidas(request):
                    local = (anterior.empresa_codigo, anterior.unidade_codigo, anterior.treinamento_id)
                    do_mesmo = dict(empresa_codigo=local[0], unidade_codigo=local[1], treinamento_id=local[2])
                    if RegistroTreinamento.objects.filter(cancelado_em__isnull=True, data__year=data.year, **do_mesmo).exists():
                        raise Erro(f"Há treinamento desta lista já registrado em {data.year}.")
                    if data.year != anterior.data.year:  # passou de ano: a que houver no ano novo dá lugar a esta
                        do_ano_novo = PrevisaoTreinamento.objects.filter(cancelado_em__isnull=True, ano=data.year, **do_mesmo)
                        substituidos.update(do_ano_novo.exclude(cartao=None).values_list("cartao_id", flat=True))
                        do_ano_novo.update(cancelado_em=timezone.now(), cancelado_por=request.user)
                    marcar(anterior, local, data, horario, instrutor, confirmada, request.user)
                    novas.setdefault(local[0], []).append(local[1:])
        except IntegrityError:
            raise Erro("Outra pessoa salvou ao mesmo tempo. Tente de novo.")
        asana_agenda.enviar_previsoes([i for empresa, locais in novas.items() for i in previsoes_em(empresa, data.year, locais)])
        for cartao_id in sorted(substituidos):
            asana_agenda.reenviar_cartao(cartao_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class EnviarAsanaView(Base):
    """O botão "Enviar ao Asana": para o que falhou ou foi agendado antes de o Asana ser ligado."""
    tela = "registro_treinamento"
    acoes = {"post": INCLUSAO}

    def post(self, request):
        if not asana_agenda.ligada():
            raise Erro("O Asana não está configurado neste servidor.")
        if request.data.get("cartao"):
            cartao = CartaoAsana.objects.filter(pk=str(request.data["cartao"]) if str(request.data["cartao"]).isdigit() else 0).first()
            locais = list(cartao.previsoes.filter(cancelado_em__isnull=True)) if cartao else []
            if not locais or any(not na_carteira(request.user, p.empresa_codigo, p.unidade_codigo) for p in locais):
                raise Erro("A agenda mudou. Atualize a tela e tente de novo.")
            asana_agenda.sincronizar(cartao.pk)
            cartoes = [cartao.pk]
        else:
            ids = [p.id for p in previsoes_pedidas(request)]
            asana_agenda.enviar_previsoes(ids)
            cartoes = PrevisaoTreinamento.objects.filter(pk__in=ids).exclude(cartao=None).values_list("cartao_id", flat=True)
        falhas = [c.erro for c in CartaoAsana.objects.filter(pk__in=cartoes) if c.erro]
        if falhas:
            raise Erro(falhas[0])
        return Response(status=status.HTTP_204_NO_CONTENT)


def conferir_arquivo(arquivo):
    if not arquivo:
        raise Erro("Escolha o arquivo do comprovante.")
    assinatura = ASSINATURAS.get(Path(arquivo.name).suffix.lower())
    inicio = arquivo.read(8)
    arquivo.seek(0)
    if not assinatura or not inicio.startswith(assinatura):
        raise Erro("O comprovante precisa ser uma imagem (PNG ou JPG) ou um PDF.")
    if arquivo.size > TAMANHO_MAXIMO:
        raise Erro("O comprovante tem mais de 10 MB.")


class ComprovantesView(Base):
    tela = "registro_treinamento"
    acoes = {"post": INCLUSAO}

    def post(self, request):
        """Um arquivo para os treinamentos da mesma chamada."""
        ids = {int(i) for i in str(request.data.get("registros") or "").split(",") if i.isdigit()}
        registros = da_carteira(request.user, list(RegistroTreinamento.objects.filter(
            pk__in=ids, cancelado_em__isnull=True, da_planilha=False)))
        if not registros or len(registros) != len(ids):
            raise Erro("Os registros mudaram. Atualize a tela e tente de novo.")
        arquivo = request.FILES.get("arquivo")
        conferir_arquivo(arquivo)
        with transaction.atomic():
            comprovante = ComprovanteTreinamento.objects.create(
                nome=arquivo.name[-200:], arquivo=arquivo, criado_por=request.user)
            comprovante.registros.set(registros)
        asana_agenda.reenviar_dos_registros(registros)
        return Response({"id": comprovante.id}, status=status.HTTP_201_CREATED)


def comprovante_visivel(usuario, comprovante_id):
    """O comprovante, se não foi retirado e algum registro dele ainda vale e é da carteira da pessoa."""
    comprovante = ComprovanteTreinamento.objects.filter(pk=comprovante_id, cancelado_em__isnull=True).first()
    if not comprovante or not da_carteira(usuario, list(comprovante.registros.filter(cancelado_em__isnull=True))):
        raise Http404
    return comprovante


class ComprovanteView(Base):
    tela = "consulta_treinamentos"

    def get(self, request, comprovante_id):
        comprovante = comprovante_visivel(request.user, comprovante_id)
        if not comprovante.arquivo.storage.exists(comprovante.arquivo.name):
            raise Http404
        # Sempre como download: o navegador não abre o conteúdo dentro do site
        return FileResponse(comprovante.arquivo.open("rb"), as_attachment=True, filename=comprovante.nome,
                            content_type="application/octet-stream")


class RetirarComprovanteView(Base):
    """Arquivo errado: quem registra treinamento retira. O arquivo continua guardado."""
    tela = "registro_treinamento"
    acoes = {"post": INCLUSAO}

    def post(self, request, comprovante_id):
        comprovante = comprovante_visivel(request.user, comprovante_id)
        comprovante.cancelado_em, comprovante.cancelado_por = timezone.now(), request.user
        comprovante.save(update_fields=["cancelado_em", "cancelado_por"])
        asana_agenda.reenviar_dos_registros(list(comprovante.registros.all()))
        return Response(status=status.HTTP_204_NO_CONTENT)
