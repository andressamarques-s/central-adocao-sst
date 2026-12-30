from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import ExecucaoSincronizacao, Modulo
from core.planilha_suporte import gravar, ler_abas

CODIGO = "planilha-suporte"


class Command(BaseCommand):
    help = ("Lê a planilha \"Controles Suporte de Sistemas\" (Google Sheets, só leitura): treinamentos de implantação "
            "e chamados do suporte. Leve (2 chamadas ao Google): roda várias vezes por dia.")

    def handle(self, *args, **options):
        modulo, _ = Modulo.objects.get_or_create(codigo=CODIGO, defaults={
            "nome": "Planilha Controles Suporte de Sistemas (Google Sheets)", "chave": "-", "ativo": True})
        execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=timezone.now())
        try:
            total = gravar(ler_abas(), execucao.iniciado_em)
        except Exception as erro:
            execucao.status, execucao.mensagem, execucao.finalizado_em = "erro", str(erro)[:2000], timezone.now()
            execucao.save()
            raise
        execucao.finalizado_em, execucao.chamadas = timezone.now(), 2
        execucao.registros = total["treinamentos"] + total["chamados"]
        execucao.mensagem = f"{total['treinamentos']} treinamentos e {total['chamados']} chamados | abas: {', '.join(total['abas'])}"
        execucao.save()
        self.stdout.write(f"Planilha do suporte: {execucao.mensagem}")
