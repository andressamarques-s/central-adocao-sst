import json
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import ExecucaoSincronizacao
from core.notificacao import notificar
from core.robo.controle import captcha_pendente
from core.trava import trava

SEXTA_FEIRA = 4  # dia da revisão semanal: 90 dias, exames 12 meses (a rotina roda todos os dias: agendamento/crontab.txt)
MAXIMO_DE_TENTATIVAS = 3  # por etapa, no mesmo dia (--uma-vez-por-dia)


def ler_estado(marcador, hoje):
    """O que a rotina diária já fez hoje. O marcador antigo (só a data) quer dizer que o dia já rodou."""
    try:
        texto = marcador.read_text().strip()
    except FileNotFoundError:
        texto = ""
    if texto == hoje:
        return {"dia": hoje, "concluida": True}
    try:
        estado = json.loads(texto)
        if estado["dia"] == hoje:
            return estado
    except (ValueError, KeyError, TypeError):
        pass
    return {"dia": hoje, "feitas": [], "tentativas": {}, "concluida": False}


class Command(BaseCommand):
    help = ("Rotina diária: fotos (funcionários, turmas, plano de ação), registros (últimos 7 dias; "
            "na sexta-feira, revisão dos últimos 90; exames, 12 meses), robô e, uma vez por semana, a convocação de exames "
            "e os usuários do SOC. "
            "Um aviso só no final.")

    def add_arguments(self, parser):
        parser.add_argument("--notificar", action="store_true", help="Aviso na tela do Windows com o resumo")
        parser.add_argument("--sem-fotos", action="store_true")
        parser.add_argument("--sem-registros", action="store_true")
        parser.add_argument("--sem-robo", action="store_true")
        parser.add_argument("--sem-convocacao", action="store_true")
        parser.add_argument("--sem-usuarios", action="store_true")
        parser.add_argument("--sem-incompany", action="store_true")
        parser.add_argument("--sem-riscos", action="store_true")
        parser.add_argument("--revisao", action="store_true", help="Força a revisão (90 dias; exames, 12 meses) mesmo fora da sexta-feira")
        parser.add_argument("--so-requisicoes", action="store_true",
                            help="Rodada extra do dia: só o que vem por requisição (fotos, prestadores, registros dos últimos "
                                 "7 dias e in company), sem robô, convocação, usuários nem a revisão de sexta")
        parser.add_argument("--uma-vez-por-dia", action="store_true",
                            help="Sai sem fazer nada se a rotina de hoje já terminou. Com etapa que falhou, a tentativa "
                                 "seguinte do cron refaz só o que faltou (até 3 vezes por etapa)")

    def handle(self, *args, **options):
        marcador = Path(settings.BASE_DIR) / "logs" / "ultima_rotina.txt"
        hoje = timezone.localdate().isoformat()
        diaria = options["uma_vez_por_dia"]
        if diaria and ler_estado(marcador, hoje)["concluida"]:
            return
        with trava("rotina") as livre:
            if not livre:
                # Sem marcar o dia: a tentativa da hora seguinte volta a tentar
                self.stdout.write(f"{timezone.localtime():%H:%M} já há uma rotina rodando: esta não começa.")
                return
            estado = ler_estado(marcador, hoje) if diaria else None
            if estado and estado["concluida"]:
                return
            self.rodar(options, marcador, estado)

    def rodar(self, options, marcador, estado):
        if options["so_requisicoes"]:
            options.update(sem_robo=True, sem_convocacao=True, sem_usuarios=True, sem_riscos=True)
        inicio = timezone.now()
        revisao = not options["so_requisicoes"] and (options["revisao"] or timezone.localdate().weekday() == SEXTA_FEIRA)
        etapas = []
        if not options["sem_fotos"]:
            # Sem a convocação de EPI por unidade (221323): fora da rotina porque nenhuma tela usa
            # (as entregas com funcionário vêm do 221732). Se precisar: sincronizar_fotos --so-epi
            etapas.append(("Fotos", "sincronizar_fotos", ["--sem-epi"]))
        if not options["sem_fotos"]:
            # Uma chamada só (lista de clínicas da tela Exames in company)
            etapas.append(("Prestadores", "sincronizar_prestadores", []))
        if not options["sem_registros"]:
            # Na revisão, os exames voltam 12 meses (a data do exame pode ser lançada meses depois da ficha)
            etapas.append((f"Registros ({'revisão de 90 dias; exames, 12 meses' if revisao else 'últimos 7 dias'})",
                           "sincronizar_registros", ["--dias", "90", "--revisao"] if revisao else ["--dias", "7"]))
        if not options["sem_riscos"]:
            # Cargos com risco por unidade (passo "Riscos incluídos nos GHEs" da ficha): uma chamada por empresa, sem robô
            etapas.append(("Riscos por unidade", "sincronizar_riscos", []))
        if not options["sem_robo"]:
            etapas.append(("Robô", "robo_soc", []))
        if not options["sem_convocacao"]:
            # Semanal: roda no primeiro dia em que a última rodada completa tiver mais de 6 dias
            etapas.append(("Convocação de exames", "sincronizar_convocacao", ["--se-passaram-dias", "6"]))
        if not options["sem_incompany"]:
            # Atendimentos in company que já aconteceram: lê fichas, exames e parecer (1ª leitura no próprio dia, 2ª no dia seguinte)
            etapas.append(("Exames in company", "sincronizar_incompany", []))
        if not options["sem_usuarios"]:
            # Semanal: uma chamada por usuário no SOC; a tela Usuários do SOC mostra a última leitura
            etapas.append(("Usuários do SOC", "auditar_usuarios_soc", ["--se-passaram-dias", "6"]))

        falhas, todas = [], etapas
        if estado is not None:
            etapas = [e for e in todas if self.falta(estado, e[1])]
        for nome, comando, argumentos in etapas:
            if estado is not None:
                # Conta a tentativa antes: se a máquina cair no meio, ela não repete para sempre
                estado["tentativas"][comando] = estado["tentativas"].get(comando, 0) + 1
                marcador.write_text(json.dumps(estado))
            antes, interrompida = timezone.now(), False
            self.stdout.write(self.style.MIGRATE_HEADING(f"\n===== {nome} ({timezone.localtime():%H:%M}) ====="))
            try:
                call_command(comando, *argumentos, stdout=self.stdout, stderr=self.stderr)
            except BaseException as erro:  # uma etapa com problema não impede as seguintes
                if isinstance(erro, KeyboardInterrupt):
                    raise
                falhas.append(f"{nome}: {str(erro).splitlines()[0][:200] if str(erro) else type(erro).__name__}")
                self.stdout.write(self.style.ERROR(f"{nome} INTERROMPIDO: {erro}"))
                interrompida = True
            if estado is not None and self.concluiu(comando, antes, interrompida):
                estado["feitas"].append(comando)
                marcador.write_text(json.dumps(estado))

        if estado is not None:
            faltam = [nome for nome, comando, _ in todas if self.falta(estado, comando)]
            estado["concluida"] = not faltam
            marcador.write_text(json.dumps(estado))
            if faltam:
                self.stdout.write(self.style.WARNING("Nova tentativa na próxima hora: " + ", ".join(faltam)))

        resumo = self.resumo_do_banco(inicio)
        self.stdout.write("\n" + "\n".join(resumo + falhas))
        if options["notificar"]:
            erros = sum(1 for linha in resumo if "erro" in linha) + len(falhas)
            situacao = f"CONCLUÍDA COM PROBLEMAS ({erros})" if erros else "CONCLUÍDA"
            notificar(f"Central de Adoção SOC - rotina diária {situacao}",
                      f"{inicio.astimezone(timezone.get_current_timezone()):%d/%m %H:%M} → {timezone.localtime():%H:%M}\n\n"
                      + "\n".join(falhas + resumo)
                      + ("\n\nDetalhes: admin > Execuções da sincronização > Status = Erro" if erros else ""))

    @staticmethod
    def falta(estado, comando):
        return comando not in estado["feitas"] and estado["tentativas"].get(comando, 0) < MAXIMO_DE_TENTATIVAS

    @staticmethod
    def concluiu(comando, desde, interrompida):
        if comando == "robo_soc":
            # Parado no captcha, quem continua é o agendamento próprio: insistir aqui pediria outro captcha
            return not interrompida or bool(captcha_pendente())
        return not interrompida and not ExecucaoSincronizacao.objects.filter(iniciado_em__gte=desde, status="erro").exists()

    def resumo_do_banco(self, inicio):
        """Uma linha por módulo, a partir do registro de execuções desta rodada."""
        por_modulo = defaultdict(lambda: {"execucoes": 0, "registros": 0, "erros": 0})
        for execucao in ExecucaoSincronizacao.objects.filter(iniciado_em__gte=inicio).select_related("modulo"):
            linha = por_modulo[execucao.modulo.nome]
            linha["execucoes"] += 1
            linha["registros"] += execucao.registros
            linha["erros"] += execucao.status == "erro"
        return [f"{nome[:45]}: {d['registros']} registros"
                f"{f', {d['erros']} erro(s)' if d['erros'] else ''}"
                for nome, d in sorted(por_modulo.items())]
