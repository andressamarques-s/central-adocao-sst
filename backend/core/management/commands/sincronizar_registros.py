import time
from datetime import timedelta

import requests
from django.core.management.base import BaseCommand, CommandError
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone

from core.models import Empresa, ExecucaoSincronizacao, Modulo
from core.notificacao import notificar
from core.registros import FONTES, gravar, janelas, para_data
from core.soc_cliente import SocCliente, SocErro


MIGRACAO_LINHA_COMPLETA = "0048_dados_completos_do_soc"


class Command(BaseCommand):
    help = ("Grava os Exporta Dados com histórico (exames, GED, agenda, ocorrências, entregas de EPI, "
            "atestados, ASO, parecer por atendimento, lista de presença). Diário: últimos N dias. Carga histórica: --desde, retomando de onde parou.")

    def add_arguments(self, parser):
        parser.add_argument("--desde", help="Carga histórica a partir desta data (dd/mm/aaaa). Janelas já concluídas são puladas")
        parser.add_argument("--reler", action="store_true",
                            help="Com --desde: relê as janelas lidas antes de a Central guardar a linha completa do SOC "
                                 "(migração 0048). Pode ser interrompido e rodado de novo: continua de onde parou")
        parser.add_argument("--dias", type=int, default=7, help="Sem --desde: busca os últimos N dias (diário: 7, revisão semanal: 90)")
        parser.add_argument("--revisao", action="store_true",
                            help="Revisão semanal: além dos --dias, relê o período maior de cada fonte que precisa (exames: 12 meses)")
        parser.add_argument("--fonte", action="append", default=[], choices=sorted(FONTES), help="Só estas fontes (pode repetir). Padrão: todas")
        parser.add_argument("--empresa", action="append", default=[], help="Só estas empresas (pode repetir). Padrão: todas as ativas")
        parser.add_argument("--pausa", type=float, default=0.3, help="Segundos de pausa entre chamadas ao SOC")
        parser.add_argument("--notificar", action="store_true", help="Abre um aviso na tela do Windows ao terminar (com o resumo e os erros)")

    def handle(self, *args, **options):
        inicio_execucao = timezone.localtime()
        self.resumo, self.erros = [], 0
        try:
            self.executar(options)
        except BaseException as falha:
            # KeyboardInterrupt também: quem parou a carga fica sabendo que dá para retomar
            if options["notificar"]:
                notificar("Central de Adoção SOC - sincronização INTERROMPIDA",
                          f"Início: {inicio_execucao:%d/%m %H:%M} | Parou: {timezone.localtime():%d/%m %H:%M}\n"
                          f"Motivo: {type(falha).__name__}: {str(falha)[:300]}\n\n"
                          "Rode o mesmo comando de novo: a carga histórica continua de onde parou.")
            raise

        if options["notificar"]:
            situacao = f"CONCLUÍDA COM {self.erros} ERRO(S)" if self.erros else "CONCLUÍDA"
            notificar(f"Central de Adoção SOC - sincronização {situacao}",
                      f"Início: {inicio_execucao:%d/%m %H:%M} | Fim: {timezone.localtime():%d/%m %H:%M}\n\n"
                      + "\n".join(self.resumo)
                      + ("\n\nErros: admin > Execucao sincronizacaos > Status = Erro" if self.erros else ""))

    def executar(self, options):
        cliente = SocCliente(timeout=300)
        hoje = timezone.localdate()

        if options["desde"]:
            inicio = para_data(options["desde"])
            if not inicio:
                raise CommandError("--desde precisa ser uma data dd/mm/aaaa")
            historico = True
        elif options["reler"]:
            raise CommandError("--reler só funciona junto com --desde")
        else:
            inicio = hoje - timedelta(days=options["dias"] - 1)
            historico = False
        releitura_desde = None
        if options["reler"]:
            releitura_desde = (MigrationRecorder.Migration.objects
                               .filter(app="core", name=MIGRACAO_LINHA_COMPLETA).values_list("applied", flat=True).first())
            if not releitura_desde:
                raise CommandError(f"Rode antes: python manage.py migrate (falta a {MIGRACAO_LINHA_COMPLETA})")

        empresas = options["empresa"] or list(
            Empresa.objects.filter(ativo=True).order_by("codigo").values_list("codigo", flat=True))
        if not empresas:
            raise CommandError("Nenhuma empresa na tabela Empresa - rode antes: python manage.py sincronizar_fotos --so-funcionarios")

        self.stdout.write(f"Período: {inicio:%d/%m/%Y} a {hoje:%d/%m/%Y} | {len(empresas)} empresa(s)"
                          f"{' | carga histórica (retomável)' if historico else ''}")

        for chave in options["fonte"] or list(FONTES):
            fonte = FONTES[chave]
            modulo = Modulo.objects.filter(codigo=fonte.codigo_modulo).first()
            if not modulo:
                self.stdout.write(self.style.WARNING(f"\n{fonte.nome}: módulo {fonte.codigo_modulo} não cadastrado no admin - pulado"))
                continue

            self.stdout.write(f"\n{fonte.nome} ({fonte.codigo_modulo})")
            alvos = empresas if fonte.por_empresa else [""]
            totais = {"chamadas": 0, "puladas": 0, "gravados": 0, "removidos": 0, "erros": 0}
            inicio_fonte = inicio
            if fonte.dias_minimos and not historico:
                inicio_fonte = min(inicio, hoje - timedelta(days=fonte.dias_minimos - 1))
            if fonte.dias_revisao and options["revisao"] and not historico:
                inicio_fonte = min(inicio_fonte, hoje - timedelta(days=fonte.dias_revisao - 1))

            for empresa in alvos:
                gravados_empresa = erros_empresa = 0
                for a, b in janelas(inicio_fonte, hoje, fonte.janela):
                    # Com --reler, só pula o que foi lido depois que a linha completa passou a ser guardada
                    feitas = ExecucaoSincronizacao.objects.filter(
                        modulo=modulo, empresa_codigo=empresa, janela_inicio=a, janela_fim=b,
                        status="ok", finalizado_em__isnull=False)
                    if options["reler"]:
                        feitas = feitas.filter(iniciado_em__gte=releitura_desde)
                    if historico and b < hoje and feitas.exists():
                        totais["puladas"] += 1
                        continue

                    execucao = ExecucaoSincronizacao.objects.create(
                        modulo=modulo, empresa_codigo=empresa, janela_inicio=a, janela_fim=b, iniciado_em=timezone.now())
                    totais["chamadas"] += 1
                    try:
                        registros = cliente.consultar(modulo, fonte.parametros(empresa, a, b))
                    except (SocErro, requests.RequestException) as erro:
                        self.finalizar(execucao, erro=erro)
                        totais["erros"] += 1
                        erros_empresa += 1
                        self.stdout.write(self.style.ERROR(f"  {empresa or 'todas'} {a:%d/%m/%Y}-{b:%d/%m/%Y}: {erro}"))
                        continue
                    finally:
                        time.sleep(options["pausa"])

                    gravados, removidos = gravar(fonte, registros, empresa, a, b, execucao.iniciado_em)
                    self.finalizar(execucao, registros=len(registros), gravados=gravados, removidos=removidos)
                    totais["gravados"] += gravados
                    totais["removidos"] += removidos
                    gravados_empresa += gravados

                if fonte.por_empresa and (gravados_empresa or erros_empresa):
                    self.stdout.write(f"  empresa {empresa}: {gravados_empresa} registros"
                                      f"{f' | {erros_empresa} janela(s) com erro' if erros_empresa else ''}")

            self.erros += totais["erros"]
            self.resumo.append(f"{fonte.nome}: {totais['gravados']} registros, {totais['chamadas']} chamadas"
                               f"{f', {totais['erros']} erro(s)' if totais['erros'] else ''}")
            self.stdout.write(
                f"  total: {totais['chamadas']} chamadas, {totais['gravados']} registros gravados/atualizados, "
                f"{totais['removidos']} marcados como removidos no SOC"
                f"{f', {totais['puladas']} janelas já concluídas puladas' if totais['puladas'] else ''}"
                f"{f', {totais['erros']} com erro' if totais['erros'] else ''}")

    def finalizar(self, execucao, registros=0, gravados=0, removidos=0, erro=None):
        execucao.finalizado_em = timezone.now()
        execucao.chamadas = 1
        execucao.registros = registros
        execucao.novos = gravados  # upsert: novos + atualizados juntos
        execucao.removidos = removidos
        if erro:
            execucao.status = "erro"
            execucao.mensagem = str(erro)[:2000]
        execucao.save()
