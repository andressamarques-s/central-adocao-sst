"""
Previsão de treinamento: a data marcada para cada treinamento em cada unidade. Sai da lista quando o treinamento é
registrado como feito no mesmo ano; o que não for feito até o fim do ano não passa para o seguinte.
"""
from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import asana_agenda
from .acesso import INCLUSAO
from .adocao import hoje, tipo_da_empresa
from .carteira import na_carteira
from .homologacao import exigencia, nomes_das_unidades
from .models import (DispensaTreinamento, Empresa, PrevisaoTreinamento, RegistroTreinamento, Treinamento, Unidade)
from .views_homologacao import Base, Erro, hora, ler_horario, texto


def em_aberto(usuario, empresa=""):
    """Previsões deste ano em diante que ainda não foram feitas nem marcadas como "não se aplica"."""
    previsoes = PrevisaoTreinamento.objects.filter(cancelado_em__isnull=True, ano__gte=hoje().year).select_related("treinamento", "cartao")
    if empresa:
        previsoes = previsoes.filter(empresa_codigo=empresa)
    feitos = {(e, u, t, data.year) for e, u, t, data in RegistroTreinamento.objects
              .filter(cancelado_em__isnull=True, data__year__gte=hoje().year)
              .values_list("empresa_codigo", "unidade_codigo", "treinamento_id", "data")}
    dispensados = set(DispensaTreinamento.objects.filter(cancelado_em__isnull=True)
                      .values_list("empresa_codigo", "unidade_codigo", "treinamento_id"))
    return [p for p in previsoes if (p.empresa_codigo, p.unidade_codigo, p.treinamento_id, p.ano) not in feitos
            and (p.empresa_codigo, p.unidade_codigo, p.treinamento_id) not in dispensados
            and na_carteira(usuario, p.empresa_codigo, p.unidade_codigo)]


def data_e_hora(dados):
    """Data (obrigatória, de hoje até o fim do ano que vem) e horário (opcional) de um treinamento marcado."""
    try:
        data = date.fromisoformat(str(dados.get("data") or ""))
    except ValueError:
        raise Erro("Informe a data prevista.")
    if data < hoje():
        raise Erro("A data prevista não pode ser no passado.")
    if data.year > hoje().year + 1:
        raise Erro("Confira o ano da data prevista.")
    return data, ler_horario(dados)


def marcar(anterior, local, data, horario, instrutor, confirmada, usuario):
    """
    Grava a previsão de um treinamento numa unidade. Mudar a data, o horário ou quem realiza cancela a anterior, que
    fica guardada. Mudar o dia ou o horário é reagendar: volta para "Previsto", salvo se a unidade já confirmou.
    Devolve True quando uma previsão foi trocada.
    """
    agora = timezone.now()
    mesma_data = bool(anterior) and anterior.data == data and (anterior.horario in (None, horario))
    if confirmada:
        confirmacao = ((anterior.confirmada_em, anterior.confirmada_por) if mesma_data and anterior.confirmada_em
                       else (agora, usuario))
    else:
        confirmacao = (anterior.confirmada_em, anterior.confirmada_por) if mesma_data else (None, None)
    if anterior and (anterior.data, anterior.horario, anterior.instrutor) == (data, horario, instrutor):
        if anterior.confirmada_em != confirmacao[0]:  # só a confirmação mudou: não é outra previsão
            anterior.confirmada_em, anterior.confirmada_por = confirmacao
            anterior.save(update_fields=["confirmada_em", "confirmada_por"])
        return False
    if anterior:
        anterior.cancelado_em, anterior.cancelado_por = agora, usuario
        anterior.save(update_fields=["cancelado_em", "cancelado_por"])
    PrevisaoTreinamento.objects.create(
        empresa_codigo=local[0], unidade_codigo=local[1], treinamento_id=local[2], data=data, horario=horario,
        instrutor=instrutor, confirmada_em=confirmacao[0], confirmada_por=confirmacao[1], criado_por=usuario,
        cartao_id=anterior.cartao_id if anterior else None)  # o cartão do Asana acompanha a previsão
    return bool(anterior)


def previsoes_em(empresa, ano, locais):
    """Os ids das previsões em aberto desses pares (unidade, treinamento) no ano."""
    locais = set(locais)
    return [pk for pk, u, t in PrevisaoTreinamento.objects.filter(cancelado_em__isnull=True, empresa_codigo=empresa, ano=ano)
            .values_list("id", "unidade_codigo", "treinamento_id") if (u, t) in locais]


def serializar(previsoes):
    nomes = nomes_das_unidades({(p.empresa_codigo, p.unidade_codigo) for p in previsoes})
    return [{"id": p.id, "empresa_codigo": p.empresa_codigo, "unidade_codigo": p.unidade_codigo,
             "unidade": nomes[(p.empresa_codigo, p.unidade_codigo)][1], "treinamento_id": p.treinamento_id,
             "treinamento": p.treinamento.nome, "data": p.data, "horario": hora(p.horario), "instrutor": p.instrutor,
             "confirmada": p.confirmada_em is not None, "atrasada": p.data < hoje()}
            for p in previsoes]


def lista_pedida(dados, campo):
    valor = dados.get(campo)
    return [str(v) for v in valor] if isinstance(valor, list) else []


def salvar(dados, usuario):
    """Marca a mesma data para cada unidade e treinamento escolhidos. Devolve o que foi feito com cada combinação."""
    empresa = Empresa.objects.filter(ativo=True, codigo=str(dados.get("empresa") or "")).first()
    if not empresa:
        raise Erro("Escolha a instituição.")
    unidades = list(Unidade.objects.filter(empresa_codigo=empresa.codigo, ativa=True, codigo__in=lista_pedida(dados, "unidades")))
    if not unidades:
        raise Erro("Marque pelo menos uma unidade.")
    ids = [i for i in lista_pedida(dados, "treinamentos") if i.isdigit()]
    treinamentos = list(Treinamento.objects.filter(ativo=True, pk__in=ids))
    if not treinamentos:
        raise Erro("Marque pelo menos um treinamento.")
    data, horario = data_e_hora(dados)
    instrutor = texto(dados, "instrutor", 150, "Escolha quem vai realizar.")
    confirmada = dados.get("confirmada") is True

    tipo = tipo_da_empresa(empresa)
    dispensados = set(DispensaTreinamento.objects.filter(cancelado_em__isnull=True, empresa_codigo=empresa.codigo)
                      .values_list("unidade_codigo", "treinamento_id"))
    feitos = set(RegistroTreinamento.objects.filter(cancelado_em__isnull=True, empresa_codigo=empresa.codigo, data__year=data.year)
                 .values_list("unidade_codigo", "treinamento_id"))
    resumo = {"salvas": 0, "trocadas": 0, "ja_feitos": 0, "nao_se_aplica": 0}
    salvas = []
    with transaction.atomic():
        atuais = {(p.unidade_codigo, p.treinamento_id): p for p in PrevisaoTreinamento.objects.filter(
            cancelado_em__isnull=True, empresa_codigo=empresa.codigo, ano=data.year)}
        for unidade in unidades:
            for treinamento in treinamentos:
                chave = (unidade.codigo, treinamento.id)
                if exigencia(treinamento, tipo) == Treinamento.NAO_SE_APLICA or chave in dispensados:
                    resumo["nao_se_aplica"] += 1
                    continue
                if chave in feitos:
                    resumo["ja_feitos"] += 1
                    continue
                resumo["salvas"] += 1
                salvas.append(chave)
                anterior = atuais.get(chave)
                # Sem horário no formulário e mesmo dia: o horário já marcado continua
                mantido = anterior.horario if anterior and not horario and anterior.data == data else horario
                if marcar(anterior, (empresa.codigo, unidade.codigo, treinamento.id), data, mantido, instrutor,
                          confirmada, usuario):
                    resumo["trocadas"] += 1
    asana_agenda.enviar_previsoes(previsoes_em(empresa.codigo, data.year, salvas))
    return resumo


class PrevisaoView(Base):
    tela = "registro_treinamento"

    def get(self, request):
        """Com a instituição, todas as dela; sem, as 8 mais próximas."""
        empresa = request.query_params.get("empresa") or ""
        previsoes = em_aberto(request.user, empresa)
        return Response({"total": len(previsoes), "previsoes": serializar(previsoes if empresa else previsoes[:8])})

    def post(self, request):
        try:
            resumo = salvar(request.data, request.user)
        except IntegrityError:
            raise Erro("Outra pessoa salvou ao mesmo tempo. Tente de novo.")
        return Response(resumo, status=status.HTTP_201_CREATED)


class CancelarPrevisaoView(Base):
    tela = "registro_treinamento"
    acoes = {"delete": INCLUSAO}

    def delete(self, request, previsao_id):
        """Previsão marcada por engano: sai da lista, mas fica guardada."""
        mudou = PrevisaoTreinamento.objects.filter(pk=previsao_id, cancelado_em__isnull=True).update(
            cancelado_em=timezone.now(), cancelado_por=request.user)
        if not mudou:
            raise Erro("Essa previsão não existe mais.")
        p = PrevisaoTreinamento.objects.get(pk=previsao_id)
        asana_agenda.reenviar_cartao(p.cartao_id)
        return Response(status=status.HTTP_204_NO_CONTENT)