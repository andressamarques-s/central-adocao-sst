import os
import shutil
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from playwright.sync_api import Error as PlaywrightErro
from playwright.sync_api import sync_playwright

from core.models import Empresa, ExecucaoSincronizacao, Modulo, SaldoEstoque
from core.notificacao import notificar
from core.registros import janelas, para_data
from core.robo.controle import Vigia, captcha_pendente, limpar_captcha, marcar_captcha, sinal
from core.robo.gravacao import (gravar_atestados, gravar_estoque, gravar_lancamentos, gravar_lista_questionarios,
                                gravar_totais_questionario, gravar_vacinas)
from core.robo.navegador import (Aba, CaptchaNecessario, RoboErro, abrir_chrome, chrome_aberto, fazer_login,
                                 fechar_chrome_do_robo, ja_logado)
from core.robo.planilhas import ler_atestados_recebidos, ler_estoque, ler_vacinacao
from core.robo.telas import (LIMITE_LINHAS_1063, baixar_da_271, buscar_movimentacoes, detalhar_questionario,
                             gerar_atestados, gerar_estoque,
                             gerar_vacinacao, listar_questionarios, reabrir_se_caiu, recuperar, situacoes_dos_pedidos,
                             trocar_empresa)
from core.trava import trava

RELATORIOS = {
    "atestados": ("robo-1239", "Robô - Atestados recebidos (tela 1239)"),
    "estoque": ("robo-1066", "Robô - Saldo do estoque (tela 1066)"),
    "movimentacao": ("robo-1063", "Robô - Movimentação do estoque (tela 1063)"),
    "vacinacao": ("robo-348", "Robô - Vacinação (tela 348)"),
    "questionarios": ("robo-1626", "Robô - Questionários digitais (tela 1626)"),
}
PASTA_DOWNLOADS = Path(settings.BASE_DIR) / "downloads"
# Na rotina diária a movimentação é relida nos últimos 90 dias (lançamentos com data retroativa ou corrigidos)
DIAS_MOVIMENTACAO = 90


class Command(BaseCommand):
    help = ("Robô dos relatórios sem Exporta Dados: atestados recebidos (1239), estoque (1066), "
            "movimentação do estoque (1063), vacinação (348) e questionários digitais (1626)")

    def add_arguments(self, parser):
        parser.add_argument("--testar-login", action="store_true", help="Só abre o Chrome do robô e entra no SOC")
        parser.add_argument("--relatorio", action="append", default=[], choices=sorted(RELATORIOS), help="Padrão: todos")
        parser.add_argument("--empresa", action="append", default=[], help="Só estas empresas (atestados e vacinação)")
        parser.add_argument("--ano", type=int, help="Atestados: busca este ano inteiro (carga histórica). Padrão: últimos 365 dias")
        parser.add_argument("--desde", help="Movimentação do estoque: busca desde esta data (dd/mm/aaaa, carga histórica). "
                                            f"Padrão: últimos {DIAS_MOVIMENTACAO} dias")
        parser.add_argument("--reler-questionarios", action="store_true",
                            help="Questionários: abre também os encerrados (uma vez, para preencher campos novos)")
        parser.add_argument("--se-esperando-captcha", action="store_true",
                            help="Só faz algo se o robô parou no captcha hoje e alguém já entrou no SOC (agendamento)")
        parser.add_argument("--notificar", action="store_true", help="Aviso na tela do Windows ao terminar ou se precisar de uma pessoa")

    def handle(self, *args, **options):
        pendente = captcha_pendente()
        if options["se_esperando_captcha"] and not pendente:
            return  # o agendamento chama de hora em hora: sem nada esperando, não escreve nada
        with trava("robo") as livre:
            if not livre:
                self.stdout.write("Já há um robô rodando: esta rodada não começa.")
                return
            self.rodar(options, pendente)

    def rodar(self, options, pendente):
        # O sync_playwright mantém um loop assíncrono aberto na thread, e o Django bloqueia o banco
        # nessa situação. Aqui é seguro: o robô roda numa thread só, um passo de cada vez.
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        self.resumo, self.erros = [], 0
        self.pasta = PASTA_DOWNLOADS / timezone.localtime().strftime("%Y%m%d-%H%M%S")
        # Quem estava esperando o captcha continua pelo que faltou
        esperados = pendente["relatorios"] if pendente else []
        faltam = list(options["relatorio"] or [r for r in esperados if r in RELATORIOS] or RELATORIOS)
        # O Chrome fecha ao terminar: um Chrome que ficou aberto de uma rodada anterior já travou o robô.
        # Só fica aberto quando precisa de uma pessoa (captcha) ou no --testar-login.
        manter_chrome = bool(options["testar_login"])
        try:
            # Esperando o captcha, o Chrome aberto é o que a pessoa está usando: só olha se já entraram
            esperando = bool(pendente) and not options["testar_login"] and chrome_aberto()
            abrir_chrome()
            with sync_playwright() as playwright, Vigia(self.ao_travar):
                pagina = Aba(playwright)
                if esperando and not ja_logado(pagina):
                    manter_chrome = True
                    self.stdout.write(f"{timezone.localtime():%H:%M} ainda esperando alguém resolver o captcha no Chrome do robô.")
                    return
                fazer_login(pagina)
                limpar_captcha()
                if options["testar_login"]:
                    self.stdout.write(self.style.SUCCESS("Login no SOC feito. O Chrome do robô continua aberto."))
                    return
                for relatorio in list(faltam):
                    # Erro num relatório não impede os outros (só o captcha para tudo)
                    try:
                        reabrir_se_caiu(pagina)
                        getattr(self, f"rodar_{relatorio}")(pagina, options)
                    except CaptchaNecessario:
                        raise
                    except (RoboErro, PlaywrightErro) as erro:
                        self.erros += 1
                        self.resumo.append(f"{relatorio}: INTERROMPIDO - {str(erro).splitlines()[0][:150]}")
                        self.stdout.write(self.style.ERROR(f"  {relatorio} interrompido: {erro}"))
                    faltam.remove(relatorio)
        except CaptchaNecessario as erro:
            manter_chrome = True
            marcar_captcha(faltam)
            self.avisar(options, "robô precisa de você", str(erro))
            raise CommandError(str(erro))
        except (RoboErro, PlaywrightErro) as erro:
            self.avisar(options, "robô INTERROMPIDO", f"{erro}\n\nResumo até aqui:\n" + "\n".join(self.resumo))
            raise CommandError(str(erro))
        finally:
            # Os arquivos têm dados de funcionários: não ficam no disco depois de lidos
            shutil.rmtree(self.pasta, ignore_errors=True)
            if not manter_chrome:
                fechar_chrome_do_robo()

        if not options["testar_login"]:
            self.stdout.write("\n" + "\n".join(self.resumo))
            situacao = f"CONCLUÍDO COM {self.erros} ERRO(S)" if self.erros else "CONCLUÍDO"
            self.avisar(options, f"robô {situacao}", "\n".join(self.resumo))

    def ao_travar(self):
        """Chamado pelo vigia (outra thread): fecha o Chrome para a chamada presa dar erro e a recuperação agir."""
        self.stdout.write(self.style.WARNING(f"{timezone.localtime():%H:%M} robô sem andar há muito tempo: fechando o Chrome"))
        fechar_chrome_do_robo()

    # ------------------------------------------------------------- relatórios

    def rodar_atestados(self, pagina, options):
        if options["ano"]:
            inicio, fim = date(options["ano"], 1, 1), min(date(options["ano"], 12, 31), timezone.localdate())
        else:
            fim = timezone.localdate()
            inicio = fim - timedelta(days=364)
        empresas = self.empresas_do_robo(pagina, options)
        self.stdout.write(f"\nAtestados recebidos (1239): {len(empresas)} empresa(s), {inicio:%d/%m/%Y} a {fim:%d/%m/%Y}")
        pedidos = self.gerar_pedidos(pagina, "atestados", empresas, lambda emp: gerar_atestados(pagina, emp, inicio, fim))
        total = self.baixar_e_gravar(pagina, pedidos,
                                     ler=lambda arq, emp: list(ler_atestados_recebidos(arq, emp)),
                                     gravar=gravar_atestados)
        self.resumo.append(f"Atestados: {total['lidos']} lidos, {total['novos']} novos, {total['alterados']} mudaram"
                           f" de status ({total['com_dados']} de {len(empresas)} empresas com dados)")

    def rodar_estoque(self, pagina, options):
        self.stdout.write("\nSaldo do estoque (1066): todas as empresas")
        pedidos = self.gerar_pedidos(pagina, "estoque", [""], lambda _: gerar_estoque(pagina))
        total = self.baixar_e_gravar(pagina, pedidos,
                                     ler=lambda arq, _: list(ler_estoque(arq)),
                                     gravar=lambda _, registros, agora: gravar_estoque(registros, agora))
        self.resumo.append(f"Estoque: {total['lidos']} itens, {total['alterados']} movimentações de saldo detectadas")

    def rodar_movimentacao(self, pagina, options):
        """
        Tela 1063: entradas e saídas de EPI e medicamentos, empresa por empresa (a tela exige uma
        empresa cliente). Só as empresas que aparecem no saldo do estoque (1066) usam o módulo.
        """
        hoje = timezone.localdate()
        inicio = para_data(options["desde"]) if options["desde"] else hoje - timedelta(days=DIAS_MOVIMENTACAO)
        if not inicio:
            raise RoboErro("--desde precisa ser uma data dd/mm/aaaa")
        empresas = options["empresa"] or sorted(set(SaldoEstoque.objects.exclude(empresa_codigo=settings.SOC_EMPRESA_CONTA)
                                                     .values_list("empresa_codigo", flat=True)))
        self.stdout.write(f"\nMovimentação do estoque (1063): {len(empresas)} empresa(s), {inicio:%d/%m/%Y} a {hoje:%d/%m/%Y}")
        total = {"lidos": 0, "com_dados": 0}
        for empresa in empresas:
            try:
                self.com_nova_tentativa(pagina, lambda: trocar_empresa(pagina, empresa))
            except (RoboErro, PlaywrightErro) as erro:
                if isinstance(erro, CaptchaNecessario):
                    raise
                self.falha(self.nova_execucao("movimentacao", empresa), empresa, erro)
                recuperar(pagina)
                continue
            resumo = []
            for tipo in ("EPI", "MEDICAMENTO"):
                execucao = self.nova_execucao("movimentacao", empresa)
                execucao.janela_inicio, execucao.janela_fim = inicio, hoje
                try:
                    registros = buscar_movimentacoes(pagina, tipo, inicio, hoje)
                    if len(registros) >= LIMITE_LINHAS_1063:
                        # A tela pode estar cortando: busca de novo mês a mês
                        registros = [r for a, b in janelas(inicio, hoje, "mes") for r in buscar_movimentacoes(pagina, tipo, a, b)]
                    gravados, antes = gravar_lancamentos(empresa, tipo, inicio, hoje, registros, execucao.iniciado_em)
                except (RoboErro, PlaywrightErro) as erro:
                    if isinstance(erro, CaptchaNecessario):
                        raise
                    self.falha(execucao, empresa, f"{tipo}: {erro}")
                    recuperar(pagina)
                    pagina = reabrir_se_caiu(pagina)
                    trocar_empresa(pagina, empresa)
                    continue
                self.finalizar(execucao, registros=gravados, novos=max(gravados - antes, 0))
                total["lidos"] += gravados
                if gravados:
                    resumo.append(f"{gravados} de {'EPI' if tipo == 'EPI' else 'medicamentos'}")
            total["com_dados"] += bool(resumo)
            self.stdout.write(f"  empresa {empresa}: {', '.join(resumo) or 'sem movimentação'}")
        self.resumo.append(f"Movimentação do estoque: {total['lidos']} lançamentos ({total['com_dados']} de {len(empresas)} empresas)")

    def rodar_vacinacao(self, pagina, options):
        empresas = self.empresas_do_robo(pagina, options)
        self.stdout.write(f"\nVacinação (348): {len(empresas)} empresa(s), histórico completo")
        vacinas_oferecidas = {}

        def gerar(empresa):
            pedido, vacinas = gerar_vacinacao(pagina, empresa)
            vacinas_oferecidas[empresa] = sorted(vacinas)
            return pedido

        pedidos = self.gerar_pedidos(pagina, "vacinacao", empresas, gerar)
        total = self.baixar_e_gravar(pagina, pedidos,
                                     ler=lambda arq, emp: list(ler_vacinacao(arq, emp)),
                                     gravar=gravar_vacinas)
        self.resumo.append(f"Vacinação: {total['lidos']} doses lidas, {total['novos']} novas"
                           f" ({total['com_dados']} de {len(empresas)} empresas com dados)")
        self.conferir_lista_de_vacinas(vacinas_oferecidas)

    def rodar_questionarios(self, pagina, options):
        """Sem pedido na 271: os números são lidos direto na tela, empresa por empresa."""
        empresas = self.empresas_do_robo(pagina, options)
        self.stdout.write(f"\nQuestionários digitais (1626): {len(empresas)} empresa(s)")
        total = {"questionarios": 0, "lidos": 0, "mudaram": 0, "com_dados": 0, "previstos": 0}
        for posicao, empresa in enumerate(empresas, start=1):
            execucao = self.nova_execucao("questionarios", empresa)
            erros = []
            try:
                itens = self.com_nova_tentativa(pagina, lambda: listar_questionarios(pagina, empresa))
                para_detalhar = gravar_lista_questionarios(empresa, itens, execucao.iniciado_em, options["reler_questionarios"])
            except (RoboErro, PlaywrightErro) as erro:
                if isinstance(erro, CaptchaNecessario):
                    raise
                self.falha(execucao, empresa, erro)
                recuperar(pagina)
                pagina = reabrir_se_caiu(pagina)
                continue
            mudaram = previstos = 0
            for questionario in para_detalhar:
                try:
                    detalhe = detalhar_questionario(pagina, questionario.codigo)
                    mudaram += gravar_totais_questionario(questionario, detalhe, execucao.iniciado_em)
                    previstos += detalhe["previsto"]
                except (RoboErro, PlaywrightErro) as erro:
                    if isinstance(erro, CaptchaNecessario):
                        raise
                    erros.append(f"questionário {questionario.codigo}: {str(erro).splitlines()[0][:120]}")
                    recuperar(pagina)
                    trocar_empresa(pagina, empresa)
            self.finalizar(execucao, registros=len(itens), novos=len(para_detalhar) - len(erros), alterados=mudaram,
                           erro="; ".join(erros) if erros else None)
            if erros:
                self.erros += 1
            total["questionarios"] += len(itens)
            total["lidos"] += len(para_detalhar) - len(erros)
            total["mudaram"] += mudaram
            total["previstos"] += previstos
            total["com_dados"] += bool(itens)
            # Uma linha por empresa, com ou sem questionário: o registro mostra que o robô está andando
            situacao = "sem questionários" if not itens else (
                f"{len(itens)} questionários, {len(para_detalhar)} lidos agora"
                f"{f', {previstos} previstos' if previstos else ''}{f', {len(erros)} com erro' if erros else ''}")
            self.stdout.write(f"  [{posicao}/{len(empresas)}] empresa {empresa}: {situacao}")
        self.resumo.append(f"Questionários: {total['questionarios']} em {total['com_dados']} de {len(empresas)} empresas,"
                           f" {total['lidos']} lidos ({total['previstos']} previstos, {total['mudaram']} com totais novos)")

    # ------------------------------------------------------------- apoio

    def empresas_do_robo(self, pagina, options):
        """
        Empresas ativas do cadastro de Empresas (vem da API, todo dia). A lista da 1239 não serve:
        ela só mostra parte das empresas até alguém digitar o código.
        """
        if options["empresa"]:
            return options["empresa"]
        empresas = list(Empresa.objects.filter(ativo=True).order_by("codigo").values_list("codigo", flat=True))
        if not empresas:
            raise RoboErro("Cadastro de Empresas vazio - rode antes: python manage.py sincronizar_fotos --so-funcionarios")
        return empresas

    def com_nova_tentativa(self, pagina, acao):
        """
        Falhas do SOC costumam ser passageiras (19/10/2026: a busca de empresa do topo e o número do pedido
        deixaram de aparecer em algumas empresas): recupera a tela e tenta mais uma vez. Se falhar de novo, o
        erro segue para quem chamou, como antes. Captcha não se repete.
        """
        try:
            return acao()
        except (RoboErro, PlaywrightErro) as erro:
            if isinstance(erro, CaptchaNecessario):
                raise
            self.stdout.write(f"    nova tentativa ({str(erro).splitlines()[0][:110]})")
            recuperar(pagina)
            return acao()

    def gerar_pedidos(self, pagina, relatorio, empresas, gerar):
        """Primeiro gera todos (o SOC processa em paralelo), depois baixa."""
        pedidos = {}
        for posicao, empresa in enumerate(empresas, start=1):
            execucao = self.nova_execucao(relatorio, empresa)
            try:
                pedidos[empresa] = (self.com_nova_tentativa(pagina, lambda: gerar(empresa)), execucao)
                self.stdout.write(f"  [{posicao}/{len(empresas)}] empresa {empresa}: pedido {pedidos[empresa][0]}")
            except (RoboErro, PlaywrightErro) as erro:
                if isinstance(erro, CaptchaNecessario):
                    raise
                self.falha(execucao, empresa, erro)
                recuperar(pagina)  # sem isso, um erro deixa a tela travada e derruba as empresas seguintes
        return pedidos

    def baixar_e_gravar(self, pagina, pedidos, ler, gravar):
        """
        Abre a 271 uma vez, lê a situação de todos os pedidos e só baixa os que têm "Download"
        (a maioria das empresas volta "Sem Resultado"). ler(arquivo, empresa) -> registros;
        gravar(empresa, registros, agora) -> (novos, alterados, ...).
        """
        total = {"lidos": 0, "novos": 0, "alterados": 0, "com_dados": 0}
        if not pedidos:
            return total
        situacoes = situacoes_dos_pedidos(pagina, [pedido for pedido, _ in pedidos.values()])
        for empresa, (pedido, execucao) in pedidos.items():
            situacao = situacoes.get(pedido)
            if situacao == "sem resultado":
                self.finalizar(execucao)
                continue
            if situacao != "download":
                self.falha(execucao, empresa, RoboErro(f"O pedido {pedido} não ficou pronto na tela 271 ({situacao})"))
                continue
            try:
                arquivo = baixar_da_271(pagina, pedido, self.pasta)
                try:
                    registros = ler(arquivo, empresa)
                finally:
                    arquivo.unlink(missing_ok=True)
                novos, alterados = gravar(empresa, registros, execucao.iniciado_em)[:2]
                self.finalizar(execucao, registros=len(registros), novos=novos, alterados=alterados)
                total["lidos"] += len(registros)
                total["novos"] += novos
                total["alterados"] += alterados
                total["com_dados"] += bool(registros)
            except (RoboErro, PlaywrightErro, ValueError) as erro:
                if isinstance(erro, CaptchaNecessario):
                    raise
                self.falha(execucao, empresa, erro)
                recuperar(pagina)
                situacoes_dos_pedidos(pagina, [])  # volta para a 271 na empresa principal
        return total

    def conferir_lista_de_vacinas(self, vacinas_oferecidas):
        """
        A 348 só lista parte dos cadastros de vacina (ex.: 24 e 25 ficam de fora), e a lista muda
        de empresa para empresa. Guarda a lista de cada empresa e avisa quando a de alguma mudar.
        """
        modulo = self.modulo("vacinacao")
        anteriores = modulo.parametros_fixos.get("vacinas_por_empresa", {})
        mudaram = [emp for emp, lista in vacinas_oferecidas.items() if emp in anteriores and anteriores[emp] != lista]
        if mudaram:
            self.resumo.append(f"ATENÇÃO: a lista de vacinas da tela 348 mudou em {len(mudaram)} empresa(s): "
                               f"{', '.join(mudaram[:5])} - conferir cadastros de vacina")
        parametros = {k: v for k, v in modulo.parametros_fixos.items() if k != "vacinas_oferecidas_pela_tela"}
        modulo.parametros_fixos = {**parametros, "vacinas_por_empresa": {**anteriores, **vacinas_oferecidas}}
        modulo.save(update_fields=["parametros_fixos"])

    def modulo(self, relatorio):
        codigo, nome = RELATORIOS[relatorio]
        modulo, _ = Modulo.objects.get_or_create(codigo=codigo, defaults={
            "nome": nome, "chave": "-", "campo_data_inicio": "", "campo_data_fim": ""})
        return modulo

    def nova_execucao(self, relatorio, empresa):
        sinal()
        return ExecucaoSincronizacao.objects.create(modulo=self.modulo(relatorio), empresa_codigo=empresa,
                                                    iniciado_em=timezone.now())

    def finalizar(self, execucao, registros=0, novos=0, alterados=0, removidos=0, erro=None):
        sinal()
        execucao.finalizado_em = timezone.now()
        execucao.chamadas = 1
        execucao.registros, execucao.novos, execucao.alterados, execucao.removidos = registros, novos, alterados, removidos
        if erro:
            execucao.status = "erro"
            execucao.mensagem = str(erro)[:2000]
        execucao.save()

    def falha(self, execucao, empresa, erro):
        self.erros += 1
        self.finalizar(execucao, erro=erro)
        self.stdout.write(self.style.ERROR(f"  empresa {empresa}: {erro}"))

    def avisar(self, options, titulo, texto):
        if options["notificar"]:
            notificar(f"Central de Adoção SOC - {titulo}", texto)
