from django.core.management.base import BaseCommand, CommandError

from core.models import Modulo
from core.prestadores import CODIGO_PRESTADORES, gravar_prestadores
from core.soc_cliente import SocCliente


class Command(BaseCommand):
    help = "Grava o cadastro de prestadores ativos do SOC (222802): a lista de clínicas da tela de Exames in company."

    def handle(self, *args, **options):
        modulo = Modulo.objects.filter(codigo=CODIGO_PRESTADORES).first()
        if not modulo:
            raise CommandError(f"Prestadores ({CODIGO_PRESTADORES}) não cadastrado no admin")
        registros = SocCliente(timeout=180).consultar(modulo)
        self.stdout.write(f"Prestadores: {gravar_prestadores(registros)} gravados")
