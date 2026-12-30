from django.core.management.base import BaseCommand

from core.registro_acessos import RETENCAO_DIAS, apagar_vencidos


class Command(BaseCommand):
    help = f"Tira do registro de acessos o que passou de {RETENCAO_DIAS} dias. É o único caminho de apagar linhas dele."

    def handle(self, *args, **opcoes):
        quantas = apagar_vencidos()
        if quantas:
            self.stdout.write(f"{quantas} linhas do registro de acessos passaram de {RETENCAO_DIAS} dias e saíram.")
