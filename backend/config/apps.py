from django.contrib.admin.apps import AdminConfig
from django.db.models import fields


class AdministracaoConfig(AdminConfig):
    default_site = "config.administracao.AdministracaoCentral"

    def ready(self):
        # O Django 6.1 criou a opção vazia "- Select an option -", ainda sem tradução para o português.
        # É o próprio Django que indica trocar o texto aqui. Só a Administração mostra esse campo.
        fields.BLANK_CHOICE_LABEL = "- Selecione uma opção -"
        super().ready()
