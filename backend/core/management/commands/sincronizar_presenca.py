from django.core.management.base import BaseCommand, CommandError

from core import presenca


class Command(BaseCommand):
    help = ("Lê a aba \"Base de dados (Suporte)\" da planilha (Google Sheets, só leitura) e atualiza as presenças em treinamento "
            "que alimentam o Painel de presença e o Relatório de presença em treinamentos. Uma chamada ao Google: roda várias vezes por dia. "
            "É a mesma rotina do botão \"Sincronizar dados\" do Painel.")

    def handle(self, *args, **options):
        try:
            r = presenca.sincronizar()
        except (presenca.SincronizacaoEmAndamento, presenca.FalhaNaSincronizacao) as erro:
            raise CommandError(str(erro))
        self.stdout.write(f"Presença em treinamento: {r['mensagem']} (novos {r['novos']}, alterados {r['alterados']}, "
                          f"removidos {r['removidos']})")