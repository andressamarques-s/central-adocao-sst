import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
    
    
    
class Command(BaseCommand):
    
        help = "Testa a chamada crua à API do Asana, mostrando diagnóstico, não sendo necessário ter URLS"
    
        def handle(self, *args, **options):
            url = "https://app.asana.com/api/1.0/users/me"
            headers = {
                "Authorization": f"Bearer {settings.ASANA_TOKEN}",
            }
            
    
            try:
                if not settings.ASANA_TOKEN:
                    raise CommandError("ASANA_TOKEN não está definido no arquivo .env")
                response = requests.get(url, headers=headers, timeout=10)
                response.raise_for_status()
                data = response.json()
                self.stdout.write(self.style.SUCCESS("Chamada à API do Asana bem-sucedida!"))
                self.stdout.write(f"Resposta: {data['data']['name']}")
                if not settings.ID_PROJETO_ASANA:
                    raise CommandError("ID_PROJETO_ASANA não está definido no arquivo .env")
                url = f"https://app.asana.com/api/1.0/projects/{settings.ID_PROJETO_ASANA}/sections"
                response = requests.get(url, headers=headers, timeout=10)
                response.raise_for_status()
                data = response.json()
                self.stdout.write(self.style.SUCCESS("Chamada à API do Asana para listar colunas bem-sucedida!"))
                self.stdout.write(f"Colunas do projeto {settings.ID_PROJETO_ASANA}:")
                for coluna in data['data']:
                    self.stdout.write(f"- {coluna['name']} (ID: {coluna['gid']})")
            except requests.exceptions.HTTPError as e:
                if e.response.status_code == 401:
                    raise CommandError("Erro de autenticação: verifique se o ASANA_TOKEN é válido.")
                elif e.response.status_code == 404:
                    raise CommandError("Projeto não encontrado: verifique se o ID_PROJETO_ASANA é válido.")
                else:
                    raise CommandError(f"Erro HTTP ao chamar a API do Asana: {e} - {e.response.text}")
                
            except requests.exceptions.RequestException as e:
                raise CommandError(f"Erro ao chamar a API do Asana: {e}")
    
        