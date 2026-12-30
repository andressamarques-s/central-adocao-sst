import requests
from django.conf import settings


def criar_cartao_asana(nome_cartao, data, descricao=None, responsavel=None, projeto_pessoa=None, quando=None):
    if not settings.ASANA_TOKEN:
        raise ValueError("ASANA_TOKEN não está definido no arquivo .env")
    if not settings.ID_PROJETO_ASANA:
        raise ValueError("ID_PROJETO_ASANA não está definido no arquivo .env")

    headers = {
        "Authorization": f"Bearer {settings.ASANA_TOKEN}",
    }
    cartao = {
        "data": {
            "name": nome_cartao,
            "projects": [settings.ID_PROJETO_ASANA],
            "due_on": data,
        }
    }
    # Com horário, o Asana recebe data e hora juntas (due_at) no lugar da data (due_on)
    if quando:
        del cartao["data"]["due_on"]
        cartao["data"]["due_at"] = quando
    if descricao:
        cartao["data"]["notes"] = descricao
    # "me" (o dono do token) ou o e-mail da pessoa no Asana
    if responsavel:
        cartao["data"]["assignee"] = responsavel
    # O mesmo cartão aparece também no projeto de atividades de quem vai realizar
    if projeto_pessoa:
        cartao["data"]["projects"].append(projeto_pessoa)

    response = requests.post("https://app.asana.com/api/1.0/tasks", headers=headers, json=cartao, timeout=10)
    response.raise_for_status()
    return response.json()["data"]["gid"]

def mover_cartao(id_cartao, id_coluna):
    """Põe o cartão numa coluna (section) do projeto de implantações."""
    if not settings.ASANA_TOKEN:
        raise ValueError("ASANA_TOKEN não está definido no arquivo .env")
    if not settings.ID_PROJETO_ASANA:
        raise ValueError("ID_PROJETO_ASANA não está definido no arquivo .env")
    if not id_coluna:
        raise ValueError("O ID da coluna não está definido no arquivo .env")

    headers = {
        "Authorization": f"Bearer {settings.ASANA_TOKEN}",
    }
    # O Asana pede o projeto e a coluna em campos separados
    destino = {"data": {"project": settings.ID_PROJETO_ASANA, "section": id_coluna}}

    response = requests.post(f"https://app.asana.com/api/1.0/tasks/{id_cartao}/addProject", headers=headers, json=destino, timeout=10)
    response.raise_for_status()


def _chamar(metodo, caminho, dados):
    if not settings.ASANA_TOKEN:
        raise ValueError("ASANA_TOKEN não está definido no arquivo .env")
    headers = {"Authorization": f"Bearer {settings.ASANA_TOKEN}"}
    response = metodo(f"https://app.asana.com/api/1.0/{caminho}", headers=headers, json={"data": dados}, timeout=10)
    response.raise_for_status()


def atualizar_cartao(id_cartao, campos):
    """Muda o título, a descrição, a data, o responsável ou o "concluído" de um cartão que já existe."""
    _chamar(requests.put, f"tasks/{id_cartao}", campos)


def por_no_projeto(id_cartao, id_projeto):
    _chamar(requests.post, f"tasks/{id_cartao}/addProject", {"project": id_projeto})


def tirar_do_projeto(id_cartao, id_projeto):
    _chamar(requests.post, f"tasks/{id_cartao}/removeProject", {"project": id_projeto})


def anexar_arquivo(id_cartao, nome, arquivo, tipo):
    """Envia um arquivo para o cartão e devolve o código do anexo."""
    if not settings.ASANA_TOKEN:
        raise ValueError("ASANA_TOKEN não está definido no arquivo .env")
    headers = {"Authorization": f"Bearer {settings.ASANA_TOKEN}"}
    response = requests.post("https://app.asana.com/api/1.0/attachments", headers=headers, data={"parent": id_cartao},
                             files={"file": (nome, arquivo, tipo)}, timeout=60)
    response.raise_for_status()
    return response.json()["data"]["gid"]


def apagar_anexo(id_anexo):
    if not settings.ASANA_TOKEN:
        raise ValueError("ASANA_TOKEN não está definido no arquivo .env")
    headers = {"Authorization": f"Bearer {settings.ASANA_TOKEN}"}
    response = requests.delete(f"https://app.asana.com/api/1.0/attachments/{id_anexo}", headers=headers, timeout=10)
    response.raise_for_status()
