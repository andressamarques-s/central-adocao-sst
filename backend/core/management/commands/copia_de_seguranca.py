from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from core.copia_seguranca import ARQUIVOS, BANCO, dias_desde_a_ultima, extrair_arquivos, fazer_copia, pasta_da_copia


class Command(BaseCommand):
    help = "Cópia de segurança do banco e dos anexos em dados/copia_de_seguranca (substitui a anterior)."

    def add_arguments(self, parser):
        parser.add_argument("--a-cada-dias", type=int, help="Só copia se a cópia guardada tiver essa idade (para o cron).")
        parser.add_argument("--extrair-arquivos", action="store_true",
                            help="Restauração: devolve os anexos e a certificação da cópia guardada (não faz cópia nova).")

    def handle(self, *args, **opcoes):
        destino = pasta_da_copia()
        chave = getattr(settings, "BANCO_CHAVE", "")
        if opcoes["extrair_arquivos"]:
            quantos = extrair_arquivos(destino / ARQUIVOS, settings.BASE_DIR, chave)
            self.stdout.write(f"{quantos} arquivo(s) devolvido(s) a {settings.BASE_DIR}.")
            return
        if opcoes["a_cada_dias"]:
            dias = dias_desde_a_ultima(destino)
            if dias is not None and dias < opcoes["a_cada_dias"]:
                return  # ainda não é dia: sem mensagem, para o registro não encher
        pastas = [(settings.ANEXOS_DIR, "dados/anexos"), (Path(settings.BASE_DIR) / "certificacao" / "dados", "certificacao/dados")]
        quantos = fazer_copia(settings.DATABASES["default"]["NAME"], pastas, destino, chave)
        megas = (destino / BANCO).stat().st_size / 1024 / 1024
        self.stdout.write(f"{datetime.now():%d/%m/%Y %H:%M} cópia feita em {destino}: "
                          f"banco com {megas:.1f} MB e {quantos} arquivo(s)"
                          f"{', protegida pela BANCO_CHAVE' if chave else ', SEM proteção (falta a BANCO_CHAVE)'}.")
