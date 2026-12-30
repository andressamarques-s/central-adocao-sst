"""
Sino de notificações: os recados escritos pela equipe e os avisos automáticos (robô parado, dados atrasados, cópia de
segurança e unidade para classificar), com o que cada pessoa já leu.

- Cliente só recebe recado marcado "Todos". Aviso automático é só para a equipe (o da cópia, só para superusuário).
- Recado de manutenção também aparece numa faixa no topo, desde o envio até o fim informado.
- Os textos dos recados não devem ter dado de pessoa.
"""
import hashlib
from datetime import datetime

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .acesso import pode_enviar_avisos, recusa
from .atualizacao import avisos as atrasos, copia_atrasada
from .instituicoes import a_classificar
from .models import Aviso, AvisoLido
from .robo.controle import captcha_pendente
from .views import eh_equipe
from .views_homologacao import nome_de

SEM_PERMISSAO = "Seu cadastro não está liberado para enviar avisos."


def _quando(momento):
    momento = datetime.fromisoformat(momento) if isinstance(momento, str) else momento
    if timezone.is_aware(momento):
        momento = timezone.localtime(momento)
    return momento.strftime("%d/%m/%Y às %H:%M")


def _automaticos(usuario):
    """Os mesmos avisos da faixa do topo, para aparecerem também no sino. A chave muda quando o problema é outro."""
    itens = []
    if eh_equipe(usuario):
        captcha = captcha_pendente()
        if captcha:
            itens.append({"chave": f"captcha:{captcha['desde']}", "titulo": "O robô precisa de você",
                          "texto": f"O SOC pediu a verificação por imagem em {_quando(captcha['desde'])}."})
        for a in atrasos():
            ultima = a["ultima"]
            itens.append({"chave": f"atraso:{a['origem']}:{(ultima or timezone.now()):%Y-%m-%d}",
                          "titulo": f"Dados atrasados: {a['origem']}",
                          "texto": a.get("detalhe") or f"Última atualização em {_quando(ultima)}."})
    if usuario.is_superuser:
        copia = copia_atrasada()
        if copia:
            ultima = copia["ultima"]
            itens.append({"chave": f"copia:{ultima:%Y-%m-%d}" if ultima else "copia:sem", "titulo": "Cópia de segurança atrasada",
                          "texto": f"A última é de {_quando(ultima)}." if ultima else "Não há uma cópia completa guardada."})
    if usuario.is_staff and usuario.has_perm("core.add_unidadeclassificada"):  # quem classifica na Administração
        pendentes = sorted(f"{u.empresa_codigo}/{u.codigo}" for u, _ in a_classificar())
        if pendentes:
            marca = hashlib.sha1("|".join(pendentes).encode()).hexdigest()[:16]  # unidade nova volta a ficar sem ler
            quantas = "1 unidade" if len(pendentes) == 1 else f"{len(pendentes)} unidades"
            itens.append({"chave": f"classificar:{marca}", "titulo": f"{quantas} para classificar",
                          "texto": "Ainda não entram no painel de implantação. Classifique em Administração, "
                                   "Instituições acompanhadas."})
    return [{**i, "automatico": True} for i in itens]


def _recado(aviso):
    return {"chave": f"aviso:{aviso.id}", "id": aviso.id, "titulo": aviso.titulo, "texto": aviso.texto, "publico": aviso.publico,
            "manutencao": aviso.manutencao, "inicio": aviso.inicio, "fim": aviso.fim, "enviado_em": aviso.criado_em,
            "enviado_por": nome_de(aviso.criado_por) if aviso.criado_por else "", "automatico": False}


def _recados(usuario):
    ativos = Aviso.objects.filter(Q(fim__isnull=True) | Q(fim__gt=timezone.now()), retirado_em__isnull=True)
    if not eh_equipe(usuario):
        ativos = ativos.filter(publico=Aviso.TODOS)
    return [_recado(a) for a in ativos.select_related("criado_por")[:50]]


def _momento(valor):
    """"2026-12-23T22:00" do campo de data e hora, no fuso do sistema. None se não der para ler."""
    try:
        momento = datetime.fromisoformat(str(valor or ""))
    except ValueError:
        return None
    return momento if timezone.is_aware(momento) else timezone.make_aware(momento)


class NotificacoesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        lidas = set(AvisoLido.objects.filter(usuario=request.user).values_list("chave", flat=True))
        envia = pode_enviar_avisos(request.user)
        recados = _recados(request.user)
        itens = [{**i, "lido": i["chave"] in lidas} for i in _automaticos(request.user) + recados]
        return Response({"itens": itens, "nao_lidos": sum(not i["lido"] for i in itens), "pode_enviar": envia,
                         "manutencao": [i for i in recados if i["manutencao"]]})

    def post(self, request):
        if not pode_enviar_avisos(request.user):
            return Response(recusa(SEM_PERMISSAO), status=status.HTTP_403_FORBIDDEN)

        def recusar(mensagem):
            return Response({"erro": mensagem}, status=status.HTTP_400_BAD_REQUEST)

        titulo = " ".join(str(request.data.get("titulo") or "").split())
        texto = str(request.data.get("texto") or "").strip()
        publico = request.data.get("publico") or Aviso.EQUIPE
        manutencao = request.data.get("manutencao") is True
        inicio = fim = None
        if not titulo:
            return recusar("Escreva o título do aviso.")
        if len(titulo) > 100 or len(texto) > 1000:
            return recusar("Texto longo demais (título até 100 e mensagem até 1000 caracteres).")
        if publico not in (Aviso.EQUIPE, Aviso.TODOS):
            return recusar("Escolha quem recebe o aviso.")
        if manutencao:
            inicio, fim = _momento(request.data.get("inicio")), _momento(request.data.get("fim"))
            if not inicio or not fim:
                return recusar("Informe quando a manutenção começa e termina.")
            if fim <= inicio:
                return recusar("O fim precisa ser depois do início.")
            if fim <= timezone.now():
                return recusar("Essa manutenção já terminou: confira as datas.")
        aviso = Aviso.objects.create(titulo=titulo, texto=texto, publico=publico, manutencao=manutencao,
                                     inicio=inicio, fim=fim, criado_por=request.user)
        AvisoLido.objects.create(usuario=request.user, chave=f"aviso:{aviso.id}")  # quem escreveu já leu
        return Response({"id": aviso.id}, status=status.HTTP_201_CREATED)


class LidasView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        chaves = request.data.get("chaves")
        chaves = {str(c) for c in chaves[:200] if len(str(c)) <= 80} if isinstance(chaves, list) else set()
        AvisoLido.objects.bulk_create([AvisoLido(usuario=request.user, chave=c) for c in chaves], ignore_conflicts=True)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AvisoView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, aviso_id):
        """Retira o recado do sino e da faixa. Fica guardado com quem retirou."""
        if not pode_enviar_avisos(request.user):
            return Response(recusa(SEM_PERMISSAO), status=status.HTTP_403_FORBIDDEN)
        if not Aviso.objects.filter(pk=aviso_id, retirado_em__isnull=True).update(
                retirado_em=timezone.now(), retirado_por=request.user):
            return Response({"erro": "Esse aviso não existe mais."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
