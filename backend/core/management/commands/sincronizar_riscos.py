import time

import requests
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import CoberturaRisco, Empresa, Modulo
from core.soc_cliente import SocCliente, SocErro
from core.trava import trava

CODIGO_HIERARQUIA_RISCOS = "226291"  # Exporta Dados "Hierarquia da Empresa Por Riscos"
CODIGO_GHE = "207666"  # Exporta Dados "GHE": os GHEs cadastrados na empresa
MAXIMO_SEM_RISCO = 300  # cargos sem risco guardados por unidade (só para a equipe saber quais corrigir)
NAO = {"não", "nao", "n", "0", "false", "inativo", "inativa"}
COLUNAS_ATIVO = ("ATIVO_UNIDADE", "ATIVO_SETOR", "ATIVO_CARGO", "ATIVO_HIERAQUIA")


def _texto(valor):
    return str(valor or "").strip()


def _sim(valor):
    return _texto(valor).lower() in {"sim", "s", "1", "true"}


def _ativa(linha):
    """Só descarta a linha quando o SOC diz claramente que unidade, setor, cargo ou hierarquia estão inativos."""
    return all(_texto(linha.get(coluna)).lower() not in NAO for coluna in COLUNAS_ATIVO)


def resumir_por_unidade(linhas):
    """{código da unidade: contadores} das linhas de hierarquia ativas (uma linha por unidade, setor e cargo)."""
    unidades = {}
    for linha in linhas:
        if not _ativa(linha):
            continue
        codigo = _texto(linha.get("CODIGO_UNIDADE"))
        if not codigo:
            continue
        u = unidades.setdefault(codigo, {"nome": _texto(linha.get("NOME_UNIDADE")), "usa_ghe": False, "ativos": 0, "com_risco": 0,
                                         "sem_risco": []})
        u["usa_ghe"] = u["usa_ghe"] or _sim(linha.get("USA_GHE"))
        u["ativos"] += 1
        if _sim(linha.get("POSSUI_RISCO")):
            u["com_risco"] += 1
        elif len(u["sem_risco"]) < MAXIMO_SEM_RISCO:
            u["sem_risco"].append({"setor": _texto(linha.get("NOME_SETOR")), "cargo": _texto(linha.get("NOME_CARGO")),
                                   "setor_codigo": _texto(linha.get("CODIGO_SETOR")),
                                   "cargo_codigo": _texto(linha.get("CODIGO_CARGO"))})
    return unidades


def contar_ghes(cliente, modulo, empresa):
    """Quantos GHEs ativos a empresa tem cadastrados. Neste módulo a empresa vai no parâmetro "empresa"."""
    linhas = cliente.buscar_dados(modulo, parametros_extras={"empresa": empresa, "situacaoghe": "ativo"})
    return len({_texto(linha.get("codigoGhe")) for linha in linhas} - {""})


@transaction.atomic
def gravar_cobertura(empresa, unidades, agora, ghes=None):
    """Troca a cobertura da empresa pelo que o SOC devolveu agora. Devolve quantas unidades ficaram gravadas."""
    extra = {} if ghes is None else {"ghes_ativos": ghes}  # sem leitura agora, fica o número anterior
    for codigo, u in unidades.items():
        CoberturaRisco.objects.update_or_create(
            empresa_codigo=empresa, unidade_codigo=codigo,
            defaults={"unidade_nome": u["nome"], "usa_ghe": u["usa_ghe"], "cargos_ativos": u["ativos"],
                      "cargos_com_risco": u["com_risco"], "sem_risco": u["sem_risco"], "lido_em": agora, **extra})
    CoberturaRisco.objects.filter(empresa_codigo=empresa).exclude(unidade_codigo__in=list(unidades)).delete()
    return len(unidades)


class Command(BaseCommand):
    help = ("Lê a hierarquia por riscos de cada empresa (Exporta Dados 226291) e grava, por unidade, quantos cargos ativos têm "
            "risco e quais ainda não têm. Para quem usa GHE, conta os GHEs ativos (207666). Uma chamada de cada vez, sem dados "
            "de pessoas.")

    def add_arguments(self, parser):
        parser.add_argument("--empresa", action="append", default=[], help="Código da empresa (pode repetir). Padrão: todas as ativas")
        parser.add_argument("--pausa", type=float, default=0.3, help="Segundos de pausa entre chamadas ao SOC")

    def handle(self, *args, **opcoes):
        modulo = Modulo.objects.filter(codigo=CODIGO_HIERARQUIA_RISCOS).first()
        if modulo is None:
            raise CommandError(f"Módulo {CODIGO_HIERARQUIA_RISCOS} (Hierarquia da Empresa Por Riscos) não está cadastrado no admin")
        if modulo.campo_filtro_empresa != "empresaTrabalho":
            raise CommandError("No módulo da hierarquia por riscos, o campo 'campo filtro empresa' deve ser empresaTrabalho")
        with trava("riscos") as livre:
            if not livre:
                self.stdout.write("Já há uma leitura de riscos rodando: esta não começa.")
                return
            self.ler(modulo, opcoes)

    def ler(self, modulo, opcoes):
        empresas = opcoes["empresa"] or list(Empresa.objects.filter(ativo=True).order_by("codigo").values_list("codigo", flat=True))
        cliente = SocCliente(timeout=180)
        filtros = {"statusUnidade": "1", "statusHierarquia": "1", "statusSetor": "1", "statusCargo": "1"}
        erros = unidades = sem_hierarquia = lidas_ghe = erros_ghe = 0
        modulo_ghe = Modulo.objects.filter(codigo=CODIGO_GHE).first()
        for posicao, empresa in enumerate(empresas, start=1):
            try:
                linhas = cliente.buscar_dados(modulo, empresa_alvo=empresa, parametros_extras=filtros)
            except (SocErro, requests.RequestException) as erro:
                erros += 1
                self.stderr.write(f"[{posicao}/{len(empresas)}] empresa {empresa}: {str(erro)[:150]}")
                continue
            resumo = resumir_por_unidade(linhas)
            sem_hierarquia += not resumo
            ghes = None
            if modulo_ghe and any(u["usa_ghe"] for u in resumo.values()):
                time.sleep(opcoes["pausa"])
                try:
                    ghes = contar_ghes(cliente, modulo_ghe, empresa)
                    lidas_ghe += 1
                except (SocErro, requests.RequestException) as erro:
                    erros_ghe += 1
                    self.stderr.write(f"[{posicao}/{len(empresas)}] GHE da empresa {empresa}: {str(erro)[:150]}")
            unidades += gravar_cobertura(empresa, resumo, timezone.now(), ghes)
            time.sleep(opcoes["pausa"])
        self.stdout.write(f"Riscos: {unidades} unidades em {len(empresas)} empresas ({sem_hierarquia} sem hierarquia ativa, {erros} com erro)")
        if modulo_ghe:
            self.stdout.write(f"GHE: contados em {lidas_ghe} empresas que usam GHE ({erros_ghe} com erro)")
        else:
            self.stdout.write(f"GHE não lido: o módulo {CODIGO_GHE} não está cadastrado no admin")
        if erros or erros_ghe:  # a rotina diária entende como etapa não concluída e tenta de novo
            raise CommandError(f"{erros + erros_ghe} leitura(s) com erro nos riscos e GHEs")
