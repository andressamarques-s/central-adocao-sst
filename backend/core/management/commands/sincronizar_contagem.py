import time
from datetime import date
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import ContagemEmpresa, ContagemVida, Modulo
from core.registros import para_data
from core.soc_cliente import SocCliente, SocErro
from core.trava import trava

CODIGO_CONTAGEM_EMPRESAS = "193434"
CODIGO_CONTAGEM_FUNCIONARIOS = "222914"


class Command(BaseCommand):
    help = ("Grava a contagem de vidas do mês (a base do faturamento): o número de vidas por empresa (193434) e a "
            "lista de funcionários de cada uma (222914). A lista é uma chamada por empresa: leva alguns minutos.")

    def add_arguments(self, parser):
        parser.add_argument("--mes", help="AAAA-MM da contagem. Padrão: o mês atual")
        parser.add_argument("--empresa", action="append", default=[], help="Código da empresa (pode repetir). Padrão: todas da contagem")
        parser.add_argument("--uma-vez-no-mes", action="store_true",
                            help="Sai sem fazer nada se a contagem deste mês já terminou sem erro (agendamento do dia 25)")
        parser.add_argument("--pausa", type=float, default=0.3, help="Segundos de pausa entre chamadas ao SOC")

    def handle(self, *args, **opcoes):
        marcador = Path(settings.BASE_DIR) / "logs" / "ultima_contagem.txt"
        este_mes = f"{date.today():%Y-%m}"
        if opcoes["uma_vez_no_mes"] and marcador.exists() and marcador.read_text().strip() == este_mes:
            return
        with trava("contagem") as livre:
            if not livre:
                self.stdout.write("Já há uma contagem rodando: esta não começa.")
                return
            completa = self.contar(opcoes)
            # Só marca o mês quando veio tudo: com erro, a tentativa seguinte do dia 25 repete
            if completa and opcoes["uma_vez_no_mes"]:
                marcador.write_text(este_mes)

    def contar(self, opcoes):
        hoje = date.today()
        try:
            ano, mes = (int(p) for p in opcoes["mes"].split("-")) if opcoes["mes"] else (hoje.year, hoje.month)
        except ValueError:
            raise CommandError("--mes no formato AAAA-MM")
        primeiro = date(ano, mes, 1)
        modulos = {m.codigo: m for m in Modulo.objects.filter(codigo__in=[CODIGO_CONTAGEM_EMPRESAS, CODIGO_CONTAGEM_FUNCIONARIOS])}
        faltando = {CODIGO_CONTAGEM_EMPRESAS, CODIGO_CONTAGEM_FUNCIONARIOS} - set(modulos)
        if faltando:
            raise CommandError(f"Módulos não cadastrados no admin: {', '.join(sorted(faltando))}")

        cliente = SocCliente(timeout=180)
        empresas = cliente.consultar(modulos[CODIGO_CONTAGEM_EMPRESAS])
        if not empresas or "NUMERO_VIDAS" not in empresas[0]:
            raise CommandError(f"Resposta inesperada do SOC: {str(empresas)[:200]}")
        for e in empresas:
            ContagemEmpresa.objects.update_or_create(
                empresa_codigo=e["CODIGO"], mes=primeiro,
                defaults={"nome": e["NOME"], "cnpj": e["CNPJ"], "numero_vidas": int(e["NUMERO_VIDAS"] or 0)})
        escolhidas = set(opcoes["empresa"])
        alvo = [e for e in empresas if not escolhidas or e["CODIGO"] in escolhidas]
        self.stdout.write(f"{len(empresas)} empresas na contagem de {mes:02d}/{ano}; buscando {len(alvo)}")

        divergencias, total = [], 0
        for i, e in enumerate(alvo, start=1):
            try:
                registros = cliente.consultar(modulos[CODIGO_CONTAGEM_FUNCIONARIOS], {"empresa": e["CODIGO"], "mes": str(mes), "ano": str(ano)})
            except (SocErro, requests.RequestException) as erro:
                self.stderr.write(f"[{i}/{len(alvo)}] empresa {e['CODIGO']}: {erro}")
                divergencias.append(e["CODIGO"])
                continue
            linhas = [ContagemVida(
                empresa_codigo=e["CODIGO"], mes=primeiro, funcionario_codigo=str(r.get("codigoFuncionario") or ""),
                nome=r.get("nomeFuncionario") or "", unidade_codigo=str(r.get("codigoUnidade") or ""),
                unidade_nome=r.get("nomeUnidade") or "", situacao=r.get("situacaoFuncionario") or "",
                data_admissao=para_data(r.get("dataAdmissao")), data_inativacao=para_data(r.get("dataInativacao")))
                for r in registros]
            with transaction.atomic():
                ContagemVida.objects.filter(empresa_codigo=e["CODIGO"], mes=primeiro).delete()
                ContagemVida.objects.bulk_create(linhas)
            total += len(linhas)
            esperado = int(e["NUMERO_VIDAS"] or 0)
            marca = "" if esperado == len(linhas) else f"  <- esperado {esperado}"
            self.stdout.write(f"[{i}/{len(alvo)}] empresa {e['CODIGO']}: {len(linhas)} vidas{marca}")
            time.sleep(opcoes["pausa"])
        self.stdout.write(f"Pronto: {total} vidas gravadas; {len(divergencias)} empresas com erro {divergencias}")
        return not divergencias
