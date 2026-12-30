"""Tela "Tentativas de login erradas" da Administração: mostra quem está bloqueado; remover o registro desbloqueia."""
from axes.models import AccessAttempt
from django.conf import settings
from django.contrib import admin
from django.utils import timezone

AccessAttempt._meta.app_config.verbose_name = "Acessos"  # aparece no caminho do topo, em vez de "Axes"
AccessAttempt._meta.verbose_name = "tentativa de login errada"
AccessAttempt._meta.verbose_name_plural = "Tentativas de login erradas"


@admin.register(AccessAttempt)
class TentativaDeLoginAdmin(admin.ModelAdmin):
    list_display = ("usuario", "computador", "erros", "ultima_tentativa", "situacao")
    fields = list_display
    readonly_fields = list_display
    search_fields = ("username", "ip_address")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Usuário", ordering="username")
    def usuario(self, obj):
        return obj.username

    @admin.display(description="Computador (IP)", ordering="ip_address")
    def computador(self, obj):
        return obj.ip_address

    @admin.display(description="Erros", ordering="failures_since_start")
    def erros(self, obj):
        return obj.failures_since_start

    @admin.display(description="Última tentativa", ordering="attempt_time")
    def ultima_tentativa(self, obj):
        return timezone.localtime(obj.attempt_time).strftime("%d/%m/%Y %H:%M")

    @admin.display(description="Situação")
    def situacao(self, obj):
        vencido = timezone.now() >= obj.attempt_time + settings.AXES_COOLOFF_TIME
        return "Bloqueado" if obj.failures_since_start >= settings.AXES_FAILURE_LIMIT and not vencido else "Liberado"
