"""
Botão Editar do painel de treinamentos: quem tem a tela vê os gráficos como foram salvos; só quem tem Alteração em
Consultar treinamentos salva para todos (ou volta ao original). Só o formato do gráfico é guardado, nenhum dado.
"""
from rest_framework.response import Response

from .acesso import ALTERACAO, CONSULTA, permissoes_do_usuario
from .models import PainelGrafico
from .views_homologacao import Base, Erro

GRAFICOS = ("mapa", "uniao", "treino", "geral", "mes", "carteiras", "tecGeral", "tecFeitos", "tecPrevistos",
            "porResponsavel", "pendentesUniao")
OPCOES = {
    "tipo": ("colunas", "barras", "linhas", "rosca", "medidor", "mapa", "tabela"),
    "grupo": ("uniao", "associacao", "instituicao", "estado", "cidade", "treino", "resp", "quem", "mes", "nenhum"),
    "dividir": ("", "treino"),
    "paleta": ("semaforo", "azul", "contraste"),
    "de": tuple(range(12)),
    "ate": tuple(range(12)),
    "col": (4, 5, 6, 7, 8, 12),
    "empilhar": (True, False),
    "rotulos": (True, False),
}
METRICAS = ("previstos", "realizados", "pendentes", "atrasados", "comdata", "semdata")
TEXTOS = {"titulo": 80, "uniao": 60}


def limpar(config):
    """Só os campos conhecidos, com valores que a tela sabe desenhar. Qualquer outra coisa recusa o pedido."""
    if not isinstance(config, dict):
        raise ValueError
    limpo = {}
    for campo, valor in config.items():
        if campo in OPCOES:
            # o tipo confere junto: para o Python, True == 1 e 1.0 == 1
            if not any(type(valor) is type(o) and valor == o for o in OPCOES[campo]):
                raise ValueError
        elif campo == "metricas":
            if not isinstance(valor, list) or not valor or any(m not in METRICAS for m in valor):
                raise ValueError
            valor = list(dict.fromkeys(valor))
        elif campo in TEXTOS:
            if not isinstance(valor, str) or len(valor) > TEXTOS[campo]:
                raise ValueError
        else:
            raise ValueError
        limpo[campo] = valor
    return limpo


class PainelGraficosView(Base):
    tela = "consulta_treinamentos"
    acoes = {"get": CONSULTA, "post": ALTERACAO, "delete": ALTERACAO}

    def get(self, request):
        pode = ALTERACAO in permissoes_do_usuario(request.user).get(self.tela, [])
        return Response({"graficos": dict(PainelGrafico.objects.values_list("chave", "config")), "pode_salvar": pode})

    def post(self, request):
        chave = request.data.get("chave")
        if chave not in GRAFICOS:
            raise Erro("Gráfico não encontrado.")
        try:
            config = limpar(request.data.get("config"))
        except (ValueError, TypeError):
            raise Erro("Não deu para salvar esse ajuste.")
        PainelGrafico.objects.update_or_create(chave=chave, defaults={"config": config, "atualizado_por": request.user})
        return Response({"config": config})

    def delete(self, request):
        PainelGrafico.objects.filter(chave=request.query_params.get("chave", "")).delete()
        return Response({})
