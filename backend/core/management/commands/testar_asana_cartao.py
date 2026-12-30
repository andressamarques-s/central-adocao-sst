import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from core.asana_cliente import criar_cartao_asana, mover_cartao


class Command(BaseCommand):

    help = "Cria um cartão de teste no projeto do Asana"

    def add_arguments(self, parser):
        parser.add_argument("--projeto", help="ID do projeto de atividades de quem vai realizar")

    def handle(self, *args, **options):
        if not settings.ASANA_TOKEN:
            raise CommandError("ASANA_TOKEN não está definido no arquivo .env")
        if not settings.ID_PROJETO_ASANA:
            raise CommandError("ID_PROJETO_ASANA não está definido no arquivo .env")

        headers = {
            "Authorization": f"Bearer {settings.ASANA_TOKEN}",
        }
        try:
            response_projeto = requests.get(f"https://app.asana.com/api/1.0/projects/{settings.ID_PROJETO_ASANA}", headers=headers, timeout=10)
            response_projeto.raise_for_status()
            self.stdout.write(f"Projeto: {response_projeto.json()['data']['name']}")

            cartao_id = criar_cartao_asana("TESTE - EMPRESA EXEMPLO", "2026-12-30", "Descrição de teste",
                                           responsavel="me", projeto_pessoa=options["projeto"])
            self.stdout.write(self.style.SUCCESS(f"Cartão criado: {cartao_id, response_projeto.json()['data']['name']}"))

            mover_cartao(cartao_id, settings.ID_COLUNA_AGENDADOS)
            self.stdout.write(self.style.SUCCESS("Cartão movido para Agendados"))
        except ValueError as e:
            raise CommandError(str(e))
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 401:
                raise CommandError("Erro de autenticação: verifique se o ASANA_TOKEN é válido.")
            elif e.response.status_code == 404:
                raise CommandError("Projeto não encontrado: verifique se o ID_PROJETO_ASANA é válido.")
            else:
                raise CommandError(f"Erro HTTP ao chamar a API do Asana: {e} - {e.response.text}")
        except requests.exceptions.RequestException as e:
            raise CommandError(f"Erro ao chamar a API do Asana: {e}")