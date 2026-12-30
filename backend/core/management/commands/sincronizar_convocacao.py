from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.convocacao import (CODIGO_CONVOCACAO, buscar_empresa, encerrar_ajustes_superados, encerrar_fora_da_convocacao,
                             funcionarios_ativos, gravar)
from core.models import Empresa, ExecucaoSincronizacao, Modulo
from core.soc_cliente import SocCliente
from core.unidades import mapa_por_nome


class Command(BaseCommand):
    help = ("Grava a Convocação de exames (221202) de todas as empresas ativas: exames vencidos, a vencer "
            "nos próximos 6 meses e nunca realizados. Pesado (lotes de 10 funcionários): roda uma vez por semana.")

    def add_arguments(self, parser):
        parser.add_argument("--empresa", action="append", default=[], help="Só estas empresas (pode repetir)")
        parser.add_argument("--se-passaram-dias", type=int, default=0,
                            help="Só roda se a última rodada completa tiver mais de N dias (rotina diária: 6)")
        parser.add_argument("--pausa", type=float, default=0.3, help="Segundos entre chamadas ao SOC")

    def handle(self, *args, **options):
        modulo = Modulo.objects.filter(codigo=CODIGO_CONVOCACAO).first()
        if not modulo:
            raise CommandError(f"Convocação de exames ({CODIGO_CONVOCACAO}) não cadastrada no admin")

        if options["se_passaram_dias"] and not options["empresa"]:
            ultima = (ExecucaoSincronizacao.objects.filter(modulo=modulo, empresa_codigo="", status="ok",
                                                           finalizado_em__isnull=False)
                      .order_by("-iniciado_em").first())
            if ultima and timezone.now() - ultima.iniciado_em < timedelta(days=options["se_passaram_dias"]):
                self.stdout.write(f"Convocação de exames: última rodada completa em {timezone.localtime(ultima.iniciado_em):%d/%m %H:%M}"
                                  f" - próxima depois de {options['se_passaram_dias']} dias")
                return

        empresas = options["empresa"] or list(Empresa.objects.filter(ativo=True).order_by("codigo").values_list("codigo", flat=True))
        cliente = SocCliente(timeout=180)
        hoje = timezone.localdate()
        # Execução "geral" (empresa vazia): marca a rodada completa, usada pela regra semanal
        geral = ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=timezone.now()) if not options["empresa"] else None
        total = {"registros": 0, "novos": 0, "alterados": 0, "removidos": 0, "erros": 0, "chamadas": 0}

        for posicao, empresa in enumerate(empresas, start=1):
            execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, empresa_codigo=empresa, iniciado_em=timezone.now())
            registros, consultados, erros = buscar_empresa(cliente, modulo, empresa, hoje, options["pausa"])
            novos, alterados, removidos = gravar(empresa, registros, consultados, execucao.iniciado_em, mapa_por_nome(empresa))
            # Quem saiu das situações convocadas (inativo, afastado, férias) não é mais consultado: fecha aqui
            removidos += encerrar_fora_da_convocacao(empresa, funcionarios_ativos(empresa), execucao.iniciado_em)
            encerrar_ajustes_superados(empresa, execucao.iniciado_em)
            chamadas = (len(consultados) + 9) // 10 + len(erros)
            execucao.finalizado_em = timezone.now()
            execucao.chamadas, execucao.registros = chamadas, len(registros)
            execucao.novos, execucao.alterados, execucao.removidos = novos, alterados, removidos
            if erros:
                execucao.status, execucao.mensagem = "erro", "; ".join(erros)[:2000]
            execucao.save()
            for chave, valor in (("registros", len(registros)), ("novos", novos), ("alterados", alterados),
                                 ("removidos", removidos), ("erros", len(erros)), ("chamadas", chamadas)):
                total[chave] += valor
            if consultados or erros:
                self.stdout.write(f"  [{posicao}/{len(empresas)}] empresa {empresa}: {len(consultados)} funcionários, "
                                  f"{len(registros)} exames | {novos} novos, {alterados} alterados, {removidos} removidos"
                                  f"{self.style.ERROR(f' | {len(erros)} lote(s) com erro') if erros else ''}")

        if geral:
            geral.finalizado_em = timezone.now()
            geral.chamadas, geral.registros = total["chamadas"], total["registros"]
            geral.novos, geral.alterados, geral.removidos = total["novos"], total["alterados"], total["removidos"]
            if total["erros"]:
                geral.mensagem = f"{total['erros']} lote(s) com erro - ver as execuções por empresa"
            geral.save()
        self.stdout.write(f"Convocação de exames: {total['registros']} exames em {total['chamadas']} chamadas | "
                          f"{total['novos']} novos, {total['alterados']} alterados, {total['removidos']} removidos"
                          f"{f', {total['erros']} lote(s) com erro' if total['erros'] else ''}")
