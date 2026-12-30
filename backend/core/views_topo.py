"""Barra do topo: a foto da própria pessoa e a pesquisa de empresas e unidades (as telas o navegador já conhece)."""
from io import BytesIO

from django.http import HttpResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .acesso import permissoes_do_usuario
from .models import Empresa, FotoUsuario, Unidade
from .unidades import nome_busca
from .views import todas_do_usuario, unidades_restritas, versao_da_foto

LADO = 160
MAXIMO_BYTES = 5 * 1024 * 1024
MAXIMO_PIXELS = 40_000_000


def preparar(arquivo):
    """
    JPEG quadrado e pequeno a partir do que foi enviado. A imagem é refeita do zero: sai sem data, local do
    aparelho ou qualquer outro dado que viesse escondido no arquivo.
    """
    with Image.open(arquivo, formats=["JPEG", "PNG", "WEBP"]) as original:
        if original.width * original.height > MAXIMO_PIXELS:
            raise ValueError("A imagem é grande demais")
        em_pe = ImageOps.exif_transpose(original).convert("RGBA")
    fundo = Image.new("RGB", em_pe.size, "white")
    fundo.paste(em_pe, mask=em_pe.getchannel("A"))
    saida = BytesIO()
    ImageOps.fit(fundo, (LADO, LADO)).save(saida, "JPEG", quality=85)
    return saida.getvalue()


def recusar(mensagem):
    return Response({"erro": mensagem}, status=status.HTTP_400_BAD_REQUEST)


class FotoView(APIView):
    """A foto de quem está logado: ver, trocar e apagar. Não há caminho para a foto de outra pessoa."""

    def get(self, request):
        imagem = FotoUsuario.objects.filter(usuario=request.user).values_list("imagem", flat=True).first()
        if not imagem:
            return Response(status=status.HTTP_404_NOT_FOUND)
        resposta = HttpResponse(bytes(imagem), content_type="image/jpeg")
        resposta["Cache-Control"] = "private, no-store"
        return resposta

    def post(self, request):
        arquivo = request.FILES.get("foto")
        if not arquivo:
            return recusar("Escolha uma imagem")
        if arquivo.size > MAXIMO_BYTES:
            return recusar("A imagem passa de 5 MB")
        try:
            imagem = preparar(arquivo)
        except ValueError as erro:
            return recusar(str(erro))
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
            return recusar("Envie uma foto em JPG, PNG ou WEBP")
        FotoUsuario.objects.update_or_create(usuario=request.user, defaults={"imagem": imagem})
        return Response({"foto": versao_da_foto(request.user)})

    def delete(self, request):
        FotoUsuario.objects.filter(usuario=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PesquisaView(APIView):
    """
    Empresas e unidades pelo nome, só as que a pessoa já pode abrir (mesmas regras das telas, inclusive a
    "Minha carteira"). Sem a tela de Acompanhamento liberada não devolve nada.
    """

    def get(self, request):
        termo = nome_busca(request.query_params.get("q", "")[:80])
        if len(termo) < 2 or "adocao" not in permissoes_do_usuario(request.user):
            return Response({"empresas": [], "unidades": []})
        inteiras = dict(todas_do_usuario(request.user).values_list("codigo", "nome"))
        parciais = unidades_restritas(request.user)
        nomes = {**inteiras, **dict(Empresa.objects.filter(codigo__in=parciais, ativo=True).values_list("codigo", "nome"))}
        empresas = sorted(({"codigo": c, "nome": n} for c, n in nomes.items() if termo in nome_busca(n)),
                          key=lambda e: nome_busca(e["nome"]))
        achadas = Unidade.objects.filter(ativa=True, empresa_codigo__in=nomes, nome_busca__contains=termo).order_by("nome_busca")
        unidades = [{"empresa": u.empresa_codigo, "empresa_nome": nomes[u.empresa_codigo], "codigo": u.codigo, "nome": u.nome}
                    for u in achadas if u.empresa_codigo in inteiras or u.codigo in parciais.get(u.empresa_codigo, [])]
        return Response({"empresas": empresas[:6], "unidades": unidades[:12]})
