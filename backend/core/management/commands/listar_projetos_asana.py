import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):

    help = "Mostra o ID e o nome dos projetos do Asana que o token enxerga (só lê, não altera nada)"

    def handle(self, *args, **options):
        if not settings.ASANA_TOKEN:
            raise CommandError("ASANA_TOKEN não está definido no arquivo .env")

        headers = {"Authorization": f"Bearer {settings.ASANA_TOKEN}"}
        base = "https://app.asana.com/api/1.0"
        try:
            eu = requests.get(f"{base}/users/me", headers=headers, timeout=10)
            eu.raise_for_status()
            # Um pedido por área de trabalho e por página, sempre um de cada vez
            for area in eu.json()["data"]["workspaces"]:
                filtro = {"workspace": area["gid"], "archived": "false", "limit": 100}
                while True:
                    resposta = requests.get(f"{base}/projects", headers=headers, params=filtro, timeout=30)
                    resposta.raise_for_status()
                    pagina = resposta.json()
                    for projeto in pagina["data"]:
                        self.stdout.write(f"{projeto['gid']}  {projeto['name']}")
                    if not pagina.get("next_page"):
                        break
                    filtro["offset"] = pagina["next_page"]["offset"]
        except requests.exceptions.RequestException as erro:
            raise CommandError(f"Erro ao chamar a API do Asana: {erro}")
