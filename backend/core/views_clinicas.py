"""
Treinamento das clínicas credenciadas: o registro (Registrar treinamento) e a consulta (Consultar treinamentos).
A clínica vem da lista de prestadores do SOC ou é digitada. Só a equipe; nada é apagado.
"""
from datetime import date

from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .acesso import INCLUSAO
from .adocao import hoje
from .models import Prestador, TreinamentoClinica
from .views_agenda import conferir_arquivo
from .views_homologacao import Base, Erro, hora, ler_horario, nomes_sem_repetir, texto

ASSUNTO_PADRAO = "Utilização do sistema SOC"


def serializar(t):
    return {"id": t.id, "clinica": t.clinica_nome, "assunto": t.assunto, "data": t.data, "horario": hora(t.horario),
            "instrutor": t.instrutor, "participantes": t.participantes, "comprovante": t.comprovante_nome}


def validos():
    return TreinamentoClinica.objects.filter(cancelado_em__isnull=True)


class RegistrarClinicaView(Base):
    tela = "registro_treinamento"

    def get(self, request):
        clinicas = [{"codigo": p.codigo, "nome": p.nome, "local": "/".join(x for x in (p.cidade, p.uf) if x)}
                    for p in Prestador.objects.all()]
        return Response({"clinicas": clinicas, "assunto": ASSUNTO_PADRAO,
                         "ultimos": [serializar(t) for t in validos().order_by("-criado_em")[:4]]})

    def post(self, request):
        codigo = str(request.data.get("clinica_codigo") or "").strip()
        if codigo:
            prestador = Prestador.objects.filter(codigo=codigo).first()
            if not prestador:
                raise Erro("Essa clínica não está mais na lista do SOC. Atualize a tela.")
            nome = prestador.nome
        else:
            nome = texto(request.data, "clinica_nome", 255, "Escolha ou digite a clínica.")
        try:
            data = date.fromisoformat(str(request.data.get("data") or ""))
        except ValueError:
            raise Erro("Informe a data.")
        if data > hoje():
            raise Erro("A data não pode ser futura.")
        participantes = nomes_sem_repetir(request.data.get("participantes"))
        if not participantes:
            raise Erro("Adicione pelo menos um participante.")
        registro = TreinamentoClinica.objects.create(
            clinica_codigo=codigo, clinica_nome=nome, data=data, horario=ler_horario(request.data), participantes=participantes,
            assunto=texto(request.data, "assunto", 150, "Informe o assunto."),
            instrutor=texto(request.data, "instrutor", 150, "Escolha quem realizou."), criado_por=request.user)
        return Response({"id": registro.id}, status=status.HTTP_201_CREATED)


class ConsultarClinicasView(Base):
    tela = "consulta_treinamentos"

    def get(self, request):
        return Response([serializar(t) for t in validos()])


class CancelarClinicaView(Base):
    tela = "consulta_treinamentos"

    def delete(self, request, registro_id):
        registro = validos().filter(pk=registro_id).first()
        if not registro:
            raise Http404
        registro.cancelado_em, registro.cancelado_por = timezone.now(), request.user
        registro.save(update_fields=["cancelado_em", "cancelado_por"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class AnexarClinicaView(Base):
    """Print ou PDF. Anexar de novo troca o arquivo mostrado; o anterior continua guardado no servidor."""
    tela = "registro_treinamento"
    acoes = {"post": INCLUSAO}

    def post(self, request, registro_id):
        registro = validos().filter(pk=registro_id).first()
        if not registro:
            raise Http404
        arquivo = request.FILES.get("arquivo")
        conferir_arquivo(arquivo)
        registro.comprovante, registro.comprovante_nome = arquivo, arquivo.name[-200:]
        registro.save(update_fields=["comprovante", "comprovante_nome"])
        return Response(status=status.HTTP_201_CREATED)


class BaixarClinicaView(Base):
    tela = "consulta_treinamentos"

    def get(self, request, registro_id):
        registro = validos().filter(pk=registro_id).first()
        if not registro or not registro.comprovante or not registro.comprovante.storage.exists(registro.comprovante.name):
            raise Http404
        return FileResponse(registro.comprovante.open("rb"), as_attachment=True, filename=registro.comprovante_nome,
                            content_type="application/octet-stream")
