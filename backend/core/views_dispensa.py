"""
"Não se aplica": treinamento que uma unidade não precisa fazer. Fica fora da conta de previstos até alguém desfazer;
nada é apagado.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import asana_agenda
from .acesso import INCLUSAO
from .adocao import hoje, tipo_da_empresa
from .carteira import na_carteira
from .homologacao import exigencia, nomes_das_unidades
from .models import DispensaTreinamento, Empresa, RegistroTreinamento, Treinamento, Unidade
from .views_homologacao import Base, Erro, nome_de
from .views_previsao import lista_pedida


def vigentes(usuario, empresa=""):
    marcadas = (DispensaTreinamento.objects.filter(cancelado_em__isnull=True)
                .select_related("treinamento", "criado_por").order_by("-criado_em", "-id"))
    if empresa:
        marcadas = marcadas.filter(empresa_codigo=empresa)
    return [d for d in marcadas if na_carteira(usuario, d.empresa_codigo, d.unidade_codigo)]


def serializar(marcadas):
    nomes = nomes_das_unidades({(d.empresa_codigo, d.unidade_codigo) for d in marcadas})
    return [{"id": d.id, "unidade_codigo": d.unidade_codigo, "unidade": nomes[(d.empresa_codigo, d.unidade_codigo)][1],
             "treinamento_id": d.treinamento_id, "treinamento": d.treinamento.nome, "marcado_em": d.criado_em,
             "marcado_por": nome_de(d.criado_por) if d.criado_por else ""}
            for d in marcadas]


def marcar(dados, usuario):
    """Marca "não se aplica" para cada unidade e treinamento escolhidos. Devolve o que foi feito com cada combinação."""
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

    tipo = tipo_da_empresa(empresa)
    feitos = set(RegistroTreinamento.objects.filter(cancelado_em__isnull=True, empresa_codigo=empresa.codigo, data__year=hoje().year)
                 .values_list("unidade_codigo", "treinamento_id"))
    resumo = {"salvas": 0, "ja_marcadas": 0, "ja_feitos": 0, "do_tipo": 0}
    with transaction.atomic():
        atuais = set(DispensaTreinamento.objects.filter(cancelado_em__isnull=True, empresa_codigo=empresa.codigo)
                     .values_list("unidade_codigo", "treinamento_id"))
        for unidade in unidades:
            for treinamento in treinamentos:
                chave = (unidade.codigo, treinamento.id)
                if exigencia(treinamento, tipo) == Treinamento.NAO_SE_APLICA:
                    resumo["do_tipo"] += 1  # já não vale para esse tipo de empresa
                elif chave in atuais:
                    resumo["ja_marcadas"] += 1
                elif chave in feitos:
                    resumo["ja_feitos"] += 1
                else:
                    DispensaTreinamento.objects.create(
                        empresa_codigo=empresa.codigo, unidade_codigo=unidade.codigo, treinamento=treinamento, criado_por=usuario)
                    resumo["salvas"] += 1
    asana_agenda.reenviar_dos_locais(empresa.codigo, [(u.codigo, t.id) for u in unidades for t in treinamentos])
    return resumo


class DispensaView(Base):
    tela = "registro_treinamento"

    def get(self, request):
        """Com a instituição, todas as dela; sem, as 8 marcadas por último."""
        empresa = request.query_params.get("empresa") or ""
        marcadas = vigentes(request.user, empresa)
        return Response({"total": len(marcadas), "dispensas": serializar(marcadas if empresa else marcadas[:8])})

    def post(self, request):
        try:
            resumo = marcar(request.data, request.user)
        except IntegrityError:
            raise Erro("Outra pessoa salvou ao mesmo tempo. Tente de novo.")
        return Response(resumo, status=status.HTTP_201_CREATED)


class DesfazerDispensaView(Base):
    tela = "registro_treinamento"
    acoes = {"delete": INCLUSAO}  # quem marca também pode desfazer

    def delete(self, request, dispensa_id):
        mudou = DispensaTreinamento.objects.filter(pk=dispensa_id, cancelado_em__isnull=True).update(
            cancelado_em=timezone.now(), cancelado_por=request.user)
        if not mudou:
            raise Erro("Essa marcação não existe mais.")
        d = DispensaTreinamento.objects.get(pk=dispensa_id)
        asana_agenda.reenviar_dos_locais(d.empresa_codigo, [(d.unidade_codigo, d.treinamento_id)])
        return Response(status=status.HTTP_204_NO_CONTENT)
