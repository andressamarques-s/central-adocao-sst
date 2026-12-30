from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        from . import registro_acessos  # noqa: F401  (liga os sinais de login e da Administração)
