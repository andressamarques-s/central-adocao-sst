from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.models import ExecucaoSincronizacao, Modulo
from core.soc_cliente import SocCliente
from core.usuarios_soc import (CODIGO_EMPRESAS_ACESSO, CODIGO_PESSOAS, DIAS_PADRAO, EM_USO, INATIVAR, NUNCA_ACESSOU,
                               gerar_planilha, gravar, montar_linhas, preencher_empresas)


class Command(BaseCommand):
    help = ("Lê os usuários do SOC com as empresas de acesso e o último acesso e grava no banco (tela Usuários do SOC). "
            "Só leitura no SOC: não inativa ninguém. Uma chamada por usuário: roda uma vez por semana.")

    def add_arguments(self, parser):
        parser.add_argument("--dias", type=int, default=DIAS_PADRAO,
                            help="Dias sem acesso para sugerir inativação, no resumo e na planilha (a tela tem o próprio filtro)")
        parser.add_argument("--incluir-inativos", action="store_true", help="Inclui usuários já inativos")
        parser.add_argument("--sem-empresas", action="store_true",
                            help="Não busca as empresas de acesso (uma chamada só; mantém as empresas já gravadas)")
        parser.add_argument("--se-passaram-dias", type=int, default=0,
                            help="Só roda se a última leitura tiver mais de N dias (rotina diária: 6)")
        parser.add_argument("--pausa", type=float, default=0.3, help="Segundos entre chamadas ao SOC")
        parser.add_argument("--planilha", help="Também salva um .xlsx neste caminho")

    def handle(self, *args, **options):
        modulo = self.modulo(CODIGO_PESSOAS)
        modulo_empresas = None if options["sem_empresas"] else self.modulo(CODIGO_EMPRESAS_ACESSO)

        if options["se_passaram_dias"]:
            # Erro em alguns usuários (status "erro") também conta: senão o mesmo usuário com problema faria rodar todo dia
            ultima = (ExecucaoSincronizacao.objects.filter(modulo=modulo, finalizado_em__isnull=False)
                      .order_by("-iniciado_em").first())
            if ultima and timezone.now() - ultima.iniciado_em < timedelta(days=options["se_passaram_dias"]):
                self.stdout.write(f"Usuários do SOC: última leitura em {timezone.localtime(ultima.iniciado_em):%d/%m %H:%M}"
                                  f" - próxima depois de {options['se_passaram_dias']} dias")
                return

        execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=timezone.now())
        cliente = SocCliente()
        # ativo=1 filtra o cadastro da pessoa; o status do login (USUARIO_ATIVO) é filtrado em montar_linhas
        parametros = {} if options["incluir_inativos"] else {"ativo": "1"}
        registros = cliente.consultar(modulo, parametros)
        hoje = timezone.localdate()
        linhas = montar_linhas(registros, hoje, options["dias"], so_ativos=not options["incluir_inativos"])
        self.stdout.write(f"{len(registros)} pessoas retornadas, {len(linhas)} usuários")

        erros = []
        if modulo_empresas:
            erros = preencher_empresas(cliente, modulo_empresas, linhas, options["pausa"], progresso=self.stdout.write)
            if erros:
                self.stdout.write(self.style.WARNING(f"{len(erros)} usuário(s) sem empresas por erro: {'; '.join(erros)[:500]}"))

        gravar(linhas, execucao.iniciado_em)
        execucao.finalizado_em = timezone.now()
        execucao.registros = len(linhas)
        execucao.chamadas = 1 + sum(1 for l in linhas if l["empresas_lidas"]) + len(erros)
        if erros:
            execucao.status, execucao.mensagem = "erro", "; ".join(erros)[:2000]
        execucao.save()

        if options["planilha"]:
            gerar_planilha(linhas, options["planilha"], options["dias"])
            self.stdout.write(f"Planilha gerada: {options['planilha']}")

        contagem = {s: sum(1 for l in linhas if l["situacao"] == s) for s in (NUNCA_ACESSOU, INATIVAR, EM_USO)}
        self.stdout.write(f"Usuários do SOC: {len(linhas)} | {NUNCA_ACESSOU}: {contagem[NUNCA_ACESSOU]} | "
                          f"{INATIVAR} (> {options['dias']} dias): {contagem[INATIVAR]} | {EM_USO}: {contagem[EM_USO]}")

    def modulo(self, codigo):
        modulo = Modulo.objects.filter(codigo=codigo).first()
        if not modulo:
            raise CommandError(f"Exporta Dados {codigo} não está cadastrado no admin (Módulos)")
        return modulo
