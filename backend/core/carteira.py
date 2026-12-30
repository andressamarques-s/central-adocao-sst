"""
Minha carteira: o conjunto de empresas e unidades que uma dupla (suporte e segurança) acompanha. O administrador monta
as carteiras na Administração; quem está nelas liga o filtro no menu do site e as telas passam a mostrar só esses locais.
É só um filtro: nunca libera nada que a pessoa já não veria, e desligado não muda coisa alguma.

O site avisa que o filtro está ligado pelo cookie "carteira" (vai junto também nos downloads). O middleware marca o
usuário do pedido e as funções de acesso de core/views.py recortam o resultado.
"""
from .models import Carteira, Unidade

COOKIE = "carteira"
# Conferência de faturamento: compara a planilha inteira da Contabilidade, então a carteira geraria falsas diferenças
SEM_FILTRO = ("/api/vidas/conciliacao/", "/api/vidas/comparativo/", "/api/vidas/competencia/")


class FiltroDaCarteira:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        caminho = request.path_info
        if (request.COOKIES.get(COOKIE) == "1" and caminho.startswith("/api/") and not caminho.startswith(SEM_FILTRO)
                and request.GET.get(COOKIE) != "nao"  # listas das telas em que o filtro não se aplica
                and request.user.is_authenticated):
            request.user.carteira_ligada = True
        return self.get_response(request)


def locais_do_usuario(usuario):
    """
    {empresa: None (inteira) | {códigos de unidade}} juntando todas as carteiras da pessoa; {} = não está em nenhuma.
    """
    locais = {}
    for carteira in Carteira.objects.filter(usuarios=usuario.pk).prefetch_related("empresas", "unidades"):
        for empresa in carteira.empresas.all():
            locais[empresa.codigo] = None
        for unidade in carteira.unidades.all():
            if locais.get(unidade.empresa_codigo, set()) is not None:
                locais.setdefault(unidade.empresa_codigo, set()).add(unidade.codigo)
    return locais


def total_de_unidades(locais):
    """Quantas unidades a carteira cobre: as ativas das empresas inteiras mais as escolhidas uma a uma."""
    inteiras = [empresa for empresa, unidades in locais.items() if unidades is None]
    return (Unidade.objects.filter(empresa_codigo__in=inteiras, ativa=True).count()
            + sum(len(unidades) for unidades in locais.values() if unidades is not None))


def carteira_ativa(usuario):
    """Os locais da carteira quando o filtro está ligado neste pedido; None = sem filtro."""
    if not getattr(usuario, "carteira_ligada", False):
        return None
    if not hasattr(usuario, "_locais_carteira"):
        usuario._locais_carteira = locais_do_usuario(usuario) or None  # sem carteira, o cookie não filtra nada
    return usuario._locais_carteira


def na_carteira(usuario, empresa, unidade=None):
    """O local passa no filtro? Sem unidade, basta a empresa ter algo na carteira."""
    locais = carteira_ativa(usuario)
    if locais is None:
        return True
    if empresa not in locais:
        return False
    return unidade is None or locais[empresa] is None or unidade in locais[empresa]
