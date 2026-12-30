import calendar
import time
from collections import Counter
from datetime import date, timedelta

import requests
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.fotos import gravar_foto
from core.models import Empresa, ExecucaoSincronizacao, Foto, Modulo
from core.soc_cliente import SocCliente, SocErro
from core.unidades import gravar_unidades

CODIGO_EMPRESAS = "221261"
CODIGO_FUNCIONARIOS = "193228"
CODIGO_CONVOCACAO_EPI = "221323"
CODIGO_PLANO_ACAO = "221344"
CODIGO_TURMAS = "219639"
CODIGO_UNIDADES = "221150"

# Campos que as telas usam e que decidem quando nasce versão nova. O cadastro inteiro (CPF, contatos...)
# fica em Foto.dados_soc, para consulta (core/fotos.py).
CAMPOS_FUNCIONARIO = [
    "CODIGOEMPRESA", "CODIGO", "NOME", "CODIGOUNIDADE", "NOMEUNIDADE", "CODIGOSETOR", "NOMESETOR",
    "CODIGOCARGO", "NOMECARGO", "SITUACAO", "DATA_NASCIMENTO", "DATA_ADMISSAO", "DATA_DEMISSAO",
    "DATAULTALTERACAO",
]

# Cadastro de turmas: liga o nome da turma (único dado da lista de presença) ao curso.
# PERIODICIDADECURSO (meses, 0 = sem reciclagem), CARGAHORARIAPREVISTA (hh:mm:ss) e ADMISSIONAL (Sim/Não)
# ficam gravados para calcular reciclagem vencida por funcionário.
CAMPOS_TURMA = ["CODIGOTURMA", "NOMETURMA", "CODIGOCURSO", "NOMECURSO", "STATUSCURSO", "CODIGOTIPOCURSO", "DESCRICAOTIPOCURSO",
                "PERIODICIDADECURSO", "CARGAHORARIAPREVISTA", "ADMISSIONAL"]

CAMPOS_CONVOCACAO_EPI = [
    "emp", "codigoUnidade", "nomeUnidade", "codigoSetor", "nomeSetor", "codigoFuncionario",
    "codigoEpi", "nomeEpi", "quantidade", "dataEntrega", "dataTroca", "codigoCa", "epiDanificado",
]

# O Exporta Dados de Plano de Ação não tem código da ação: ela é identificada por estes campos.
# A SITUACAO fica de fora de propósito - é a mudança dela que mede a adoção.
CHAVE_PLANO_ACAO = [
    "NOME_ACAO", "DESCRICAO", "DATA_LIMITE", "RESPONSAVEL", "UNIDADE", "SETOR", "CARGO", "CATEGORIA",
]
CAMPOS_PLANO_ACAO = CHAVE_PLANO_ACAO + [
    "CODIGO_EMPRESA", "SITUACAO", "DATA_CONCLUSAO", "PRIORIDADE", "PERIODO", "TIPO_RESPONSAVEL",
]


def chavear_plano_acao(registros_por_ano):
    """
    Junta as ações de todos os anos consultados, cada uma com uma chave estável.

    A mesma ação pode vir em mais de um ano (comportamento do SOC em investigação):
    fica uma só. Ações idênticas em todos os campos da chave viram "#1", "#2"...
    pelo maior número de repetições visto num mesmo ano.
    """
    maximo = Counter()
    exemplo = {}
    for registros in registros_por_ano:
        por_ano = Counter()
        for registro in registros:
            base = "|".join(str(registro.get(campo) or "") for campo in CHAVE_PLANO_ACAO)
            por_ano[base] += 1
            exemplo.setdefault((base, por_ano[base]), registro)
        for base, quantidade in por_ano.items():
            maximo[base] = max(maximo[base], quantidade)

    return [
        {**exemplo[(base, numero)], "_chave": f"{base}#{numero}"}
        for base, quantidade in maximo.items()
        for numero in range(1, quantidade + 1)
    ]


def janelas_mensais(hoje, meses_antes, meses_depois):
    """Meses de calendário (1º ao último dia) - o Exporta Dados de Convocação de EPI aceita ~1 mês por chamada."""
    for deslocamento in range(-meses_antes, meses_depois + 1):
        indice = hoje.year * 12 + (hoje.month - 1) + deslocamento
        ano, mes = divmod(indice, 12)
        mes += 1
        yield date(ano, mes, 1), date(ano, mes, calendar.monthrange(ano, mes)[1])


class Command(BaseCommand):
    help = ("Grava as 'fotos' dos Exporta Dados que só mostram o estado atual "
            "(funcionários, turmas, convocação de EPI e plano de ação), guardando o histórico de mudanças")

    def add_arguments(self, parser):
        parser.add_argument("--empresa", action="append", default=[], help="Código da empresa (pode repetir). Padrão: todas as ativas")
        parser.add_argument("--so-funcionarios", action="store_true", help="Só funcionários (sem EPI e sem plano de ação)")
        parser.add_argument("--sem-epi", action="store_true", help="Não roda a convocação de EPI (a parte mais demorada)")
        parser.add_argument("--so-epi", action="store_true",
                            help="Só a convocação de EPI por unidade (usa os funcionários já gravados; sem empresas, unidades, turmas e plano de ação)")
        parser.add_argument("--se-passaram-dias", type=int, default=0,
                            help="Com --so-epi: só roda se a última rodada completa tiver mais de N dias (rotina diária: 6)")
        parser.add_argument("--sem-plano-acao", action="store_true", help="Não roda o plano de ação")
        parser.add_argument("--plano-desde", type=int, default=2020, help="Primeiro ano consultado no plano de ação (1 chamada por ano)")
        parser.add_argument("--meses-antes", type=int, default=6, help="Meses para trás na convocação de EPI (trocas vencidas)")
        parser.add_argument("--meses-depois", type=int, default=12, help="Meses para frente na convocação de EPI (trocas previstas)")
        parser.add_argument("--pausa", type=float, default=0.3, help="Segundos de pausa entre chamadas ao SOC")

    def handle(self, *args, **options):
        self.cliente = SocCliente()
        self.pausa = options["pausa"]

        modulos = {m.codigo: m for m in Modulo.objects.filter(
            codigo__in=[CODIGO_EMPRESAS, CODIGO_FUNCIONARIOS, CODIGO_CONVOCACAO_EPI])}
        faltando = {CODIGO_EMPRESAS, CODIGO_FUNCIONARIOS, CODIGO_CONVOCACAO_EPI} - set(modulos)
        if faltando:
            raise CommandError(f"Módulos não cadastrados no admin: {', '.join(sorted(faltando))}")

        so_epi = options["so_epi"]
        modulo_epi = modulos[CODIGO_CONVOCACAO_EPI]
        # Rodada completa de EPI = execução "geral" (empresa vazia) finalizada; marca a regra semanal
        geral = None
        if so_epi and not options["empresa"]:
            dias = options["se_passaram_dias"]
            ultima = (ExecucaoSincronizacao.objects.filter(modulo=modulo_epi, empresa_codigo="", status="ok",
                                                           finalizado_em__isnull=False)
                      .order_by("-iniciado_em").first())
            if dias and ultima and timezone.now() - ultima.iniciado_em < timedelta(days=dias):
                self.stdout.write(f"Convocação de EPI por unidade: última rodada completa em "
                                  f"{timezone.localtime(ultima.iniciado_em):%d/%m %H:%M} - próxima depois de {dias} dias")
                return
            geral = ExecucaoSincronizacao.objects.create(modulo=modulo_epi, iniciado_em=timezone.now())

        rodar_epi = so_epi or not (options["so_funcionarios"] or options["sem_epi"])
        rodar_plano = not (so_epi or options["so_funcionarios"] or options["sem_plano_acao"])
        modulo_plano = Modulo.objects.filter(codigo=CODIGO_PLANO_ACAO).first()
        if rodar_plano and not modulo_plano:
            self.stdout.write(self.style.WARNING(f"Plano de ação ({CODIGO_PLANO_ACAO}) não cadastrado no admin - pulado"))
            rodar_plano = False

        modulo_turmas = None if (so_epi or options["so_funcionarios"]) else Modulo.objects.filter(codigo=CODIGO_TURMAS).first()

        if not so_epi:
            self.sincronizar_empresas(modulos[CODIGO_EMPRESAS])
            modulo_unidades = Modulo.objects.filter(codigo=CODIGO_UNIDADES).first()
            if modulo_unidades:
                self.sincronizar_unidades(modulo_unidades)

        codigos = options["empresa"] or list(
            Empresa.objects.filter(ativo=True).order_by("codigo").values_list("codigo", flat=True))
        self.stdout.write(f"{len(codigos)} empresa(s) a sincronizar")

        for posicao, empresa in enumerate(codigos, start=1):
            # O horário de cada empresa mostra no log onde o tempo da rotina é gasto
            self.stdout.write(f"\n[{posicao}/{len(codigos)}] empresa {empresa} ({timezone.localtime():%H:%M})")
            if not so_epi:
                self.sincronizar_funcionarios(modulos[CODIGO_FUNCIONARIOS], empresa)
            if modulo_turmas:
                self.sincronizar_turmas(modulo_turmas, empresa)
            if rodar_plano:
                self.sincronizar_plano_acao(modulo_plano, empresa, options["plano_desde"])
            if rodar_epi:
                self.sincronizar_convocacao_epi(
                    modulo_epi, modulos[CODIGO_FUNCIONARIOS], empresa,
                    options["meses_antes"], options["meses_depois"])

        if geral:
            # Só marca a rodada como completa; os números ficam nas execuções por unidade (evita contar em dobro)
            geral.finalizado_em = timezone.now()
            geral.save()

    def chamar(self, modulo, parametros):
        try:
            return self.cliente.consultar(modulo, parametros)
        finally:
            time.sleep(self.pausa)

    def sincronizar_empresas(self, modulo):
        execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=timezone.now())
        try:
            registros = self.chamar(modulo, {})
        except (SocErro, requests.RequestException) as erro:
            self.finalizar(execucao, chamadas=1, erro=erro)
            raise CommandError(f"Não foi possível buscar a lista de empresas: {erro}")

        for registro in registros:
            Empresa.objects.update_or_create(
                codigo=str(registro.get("CODIGO", "")).strip(),
                defaults={
                    "nome": registro.get("NOMEABREVIADO") or "",
                    "razao_social": registro.get("RAZAOSOCIAL") or "",
                    "cnpj": registro.get("CNPJ") or "",
                    "uf": registro.get("UF") or "",
                    "ativo": str(registro.get("ATIVO")) == "1",
                },
            )
        self.finalizar(execucao, chamadas=1, registros=len(registros))
        self.stdout.write(f"Empresas: {len(registros)} recebidas")

    def sincronizar_unidades(self, modulo):
        # Com a conta principal (sem filtro de empresa) uma chamada traz as unidades de todas as empresas
        execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, iniciado_em=timezone.now())
        try:
            registros = self.chamar(modulo, {})
        except (SocErro, requests.RequestException) as erro:
            self.finalizar(execucao, chamadas=1, erro=erro)
            self.stdout.write(self.style.ERROR(f"Unidades: ERRO {erro}"))
            return
        gravadas, ativas = gravar_unidades(registros)
        self.finalizar(execucao, chamadas=1, registros=len(registros), novos=gravadas)
        self.stdout.write(f"Unidades: {gravadas} ({ativas} ativas)")

    def sincronizar_funcionarios(self, modulo, empresa):
        execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, empresa_codigo=empresa, iniciado_em=timezone.now())
        try:
            registros = self.chamar(modulo, {"empresa": empresa})
        except (SocErro, requests.RequestException) as erro:
            self.finalizar(execucao, chamadas=1, erro=erro)
            self.stdout.write(self.style.ERROR(f"  funcionários: ERRO {erro}"))
            return

        # Lista vazia numa empresa que já tinha funcionários é mais provável falha do SOC do que demissão em massa
        novos, alterados, removidos = gravar_foto(
            modulo, empresa, registros, chave_de=lambda r: str(r.get("CODIGO")),
            campos=CAMPOS_FUNCIONARIO, agora=execucao.iniciado_em, remover_ausentes=bool(registros))
        self.finalizar(execucao, chamadas=1, registros=len(registros), novos=novos, alterados=alterados, removidos=removidos)
        self.stdout.write(f"  funcionários: {len(registros)} recebidos | {novos} novos, {alterados} alterados, {removidos} removidos")

    def sincronizar_turmas(self, modulo, empresa):
        # turma=0 traz todas as turmas da empresa; o período não filtra nada (é cadastro)
        execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, empresa_codigo=empresa, iniciado_em=timezone.now())
        try:
            registros = self.chamar(modulo, {"empresa": empresa, "turma": "0"})
        except (SocErro, requests.RequestException) as erro:
            self.finalizar(execucao, chamadas=1, erro=erro)
            self.stdout.write(self.style.ERROR(f"  turmas: ERRO {erro}"))
            return
        novos, alterados, removidos = gravar_foto(
            modulo, empresa, registros, chave_de=lambda r: str(r.get("CODIGOTURMA")),
            campos=CAMPOS_TURMA, agora=execucao.iniciado_em, remover_ausentes=bool(registros))
        self.finalizar(execucao, chamadas=1, registros=len(registros), novos=novos, alterados=alterados, removidos=removidos)
        if registros:
            self.stdout.write(f"  turmas: {len(registros)} | {novos} novas, {alterados} alteradas, {removidos} removidas")

    def sincronizar_plano_acao(self, modulo, empresa, ano_inicial):
        # O Exporta Dados aceita no máximo 365 dias por chamada: uma chamada por ano, até o ano atual
        execucao = ExecucaoSincronizacao.objects.create(modulo=modulo, empresa_codigo=empresa, iniciado_em=timezone.now())
        campo_inicio = modulo.campo_data_inicio or "dataInicio"
        campo_fim = modulo.campo_data_fim or "dataFim"
        anos = range(ano_inicial, timezone.localdate().year + 1)

        registros_por_ano, erros = [], []
        for ano in anos:
            try:
                registros_por_ano.append(self.chamar(modulo, {
                    "codigoEmpresa": empresa, campo_inicio: f"01/01/{ano}", campo_fim: f"31/12/{ano}",
                }))
            except (SocErro, requests.RequestException) as erro:
                erros.append(f"{ano}: {erro}")

        acoes = chavear_plano_acao(registros_por_ano)
        novos, alterados, removidos = gravar_foto(
            modulo, empresa, acoes, chave_de=lambda r: r["_chave"],
            campos=CAMPOS_PLANO_ACAO, agora=execucao.iniciado_em, remover_ausentes=not erros)
        self.finalizar(execucao, chamadas=len(anos), registros=len(acoes), novos=novos, alterados=alterados,
                       removidos=removidos, erro="; ".join(erros) if erros else None)
        situacao = self.style.WARNING(f" | {len(erros)} ano(s) com erro") if erros else ""
        self.stdout.write(f"  plano de ação: {len(acoes)} ações | "
                          f"{novos} novas, {alterados} alteradas (situação, prazo...), {removidos} removidas{situacao}")

    def sincronizar_convocacao_epi(self, modulo, modulo_funcionarios, empresa, meses_antes, meses_depois):
        # Unidades vêm dos funcionários ativos gravados agora há pouco - o Exporta Dados exige uma unidade por chamada
        unidades = sorted({
            str(dados.get("CODIGOUNIDADE"))
            for dados in Foto.objects.filter(
                modulo=modulo_funcionarios, empresa_codigo=empresa, substituido_em__isnull=True,
            ).values_list("dados", flat=True)
            if dados.get("CODIGOUNIDADE") and dados.get("SITUACAO") != "Inativo"
        })
        campo_inicio = modulo.campo_data_inicio or "dataInicial"
        campo_fim = modulo.campo_data_fim or "dataFinal"
        janelas = list(janelas_mensais(timezone.localdate(), meses_antes, meses_depois))

        for unidade in unidades:
            execucao = ExecucaoSincronizacao.objects.create(
                modulo=modulo, empresa_codigo=empresa, iniciado_em=timezone.now())
            registros, erros = [], []
            for inicio, fim in janelas:
                try:
                    registros += self.chamar(modulo, {
                        "empresa": empresa, "empresaTrabalho": empresa, "unidade": unidade,
                        campo_inicio: inicio.strftime("%d/%m/%Y"), campo_fim: fim.strftime("%d/%m/%Y"),
                    })
                except (SocErro, requests.RequestException) as erro:
                    erros.append(f"{inicio:%m/%Y}: {erro}")

            # Cada entrega vira um registro próprio: quando o EPI é entregue de novo, a linha antiga some
            # da convocação (fica fechada aqui) e a nova entra - é isso que forma o histórico por unidade.
            novos, alterados, removidos = gravar_foto(
                modulo, empresa, registros,
                chave_de=lambda r: f"{r.get('codigoFuncionario')}:{r.get('codigoEpi')}:{r.get('dataEntrega')}",
                campos=CAMPOS_CONVOCACAO_EPI, agora=execucao.iniciado_em, escopo=unidade,
                remover_ausentes=not erros)
            self.finalizar(execucao, chamadas=len(janelas), registros=len(registros), novos=novos,
                           alterados=alterados, removidos=removidos, erro="; ".join(erros) if erros else None)
            situacao = self.style.WARNING(f" | {len(erros)} janela(s) com erro") if erros else ""
            self.stdout.write(f"  EPI unidade {unidade}: {len(registros)} recebidos | "
                              f"{novos} novos, {alterados} alterados, {removidos} removidos{situacao}")

    def finalizar(self, execucao, chamadas=0, registros=0, novos=0, alterados=0, removidos=0, erro=None):
        execucao.finalizado_em = timezone.now()
        execucao.chamadas = chamadas
        execucao.registros = registros
        execucao.novos = novos
        execucao.alterados = alterados
        execucao.removidos = removidos
        if erro:
            execucao.status = "erro"
            execucao.mensagem = str(erro)[:2000]
        execucao.save()
