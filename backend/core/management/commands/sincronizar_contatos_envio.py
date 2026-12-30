"""
Leva os e-mails do cadastro de contatos (vínculos ativos) para as telas de envio de e-mail (ContatoUnidade), que
preenchem o "Para" da convocação e da conciliação.

    python manage.py sincronizar_contatos_envio            # simulação: só conta o que entraria
    python manage.py sincronizar_contatos_envio --aplicar  # grava

Só ACRESCENTA o que falta (nunca remove nem altera o que já está nas telas de envio). Daqui para frente, incluir,
trocar e-mail e inativar contatos já mantém as telas de envio em dia sozinho; este comando é para a carga inicial.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import ContatoUnidade, Vinculo


class Command(BaseCommand):
    help = "Acrescenta aos destinatários das telas de envio os e-mails dos contatos ativos (simulação por padrão)."

    def add_arguments(self, parser):
        parser.add_argument("--aplicar", action="store_true", help="Grava de verdade (sem isso é só simulação)")

    def handle(self, *args, **opcoes):
        existentes = set(ContatoUnidade.objects.values_list("empresa_codigo", "unidade_codigo", "email"))
        faltando = []
        vinculos = (Vinculo.objects.filter(status=Vinculo.ATIVO, pessoa__ativa=True).select_related("pessoa", "unidade"))
        for v in vinculos:
            chave = (v.unidade.empresa_codigo, v.unidade.codigo, v.pessoa.email)
            if chave not in existentes:
                existentes.add(chave)
                faltando.append(chave)
        self.stdout.write(f"Vínculos ativos: {vinculos.count()}  |  destinatários a acrescentar: {len(faltando)}")
        if not opcoes["aplicar"]:
            self.stdout.write("Simulação: nada foi gravado. Rode com --aplicar para gravar.")
            return
        with transaction.atomic():
            ContatoUnidade.objects.bulk_create(
                [ContatoUnidade(empresa_codigo=e, unidade_codigo=u, email=m) for e, u, m in faltando])
        self.stdout.write(f"Gravado: {len(faltando)} destinatários.")
