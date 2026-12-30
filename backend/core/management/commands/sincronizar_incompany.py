from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import sincronizacao_incompany as sinc
from core.models import AtendimentoInCompany


class Command(BaseCommand):
    help = ("Lê do SOC as fichas, os exames e o parecer dos atendimentos in company que já aconteceram: a 1ª leitura no próprio dia "
            "e a 2ª no dia seguinte (o SOC recebe as datas e o parecer dias depois). Rotina diária.")

    def add_arguments(self, parser):
        parser.add_argument("--atendimento", type=int, action="append", default=[],
                            help="Força a leitura destes atendimentos (id), mesmo sem estar vencida")

    def handle(self, *args, **options):
        if options["atendimento"]:
            lista = list(AtendimentoInCompany.objects.filter(id__in=options["atendimento"], cancelado_em__isnull=True))
        else:
            lista = sinc.devidos(timezone.localdate())
        if not lista:
            self.stdout.write("Nenhum atendimento in company com leitura devida.")
            return
        resultado = sinc.sincronizar(lista)
        for a in resultado["ok"]:
            self.stdout.write(f"  {a}: leitura {a.sincronizacoes}")
        for a, mensagem in resultado["erros"]:
            self.stdout.write(self.style.ERROR(f"  {a}: {mensagem}"))
        self.stdout.write(f"{len(resultado['ok'])} atendimento(s) lido(s), {len(resultado['erros'])} com erro")
        if resultado["erros"]:
            raise CommandError(f"{len(resultado['erros'])} atendimento(s) com erro na leitura do SOC")
