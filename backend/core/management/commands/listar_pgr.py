"""
Lista os PGR (tipo 14 do SOCGED) enviados no ano: data do upload, empresa e CNPJ. Só lê o que a sincronização já
guardou (Exporta Dados 219635); não chama o SOC nem grava nada. No fim mostra quantos documentos de cada tipo do
SOCGED existem no ano, para conferir se a sincronização traz todos os tipos.

    venv/bin/python manage.py listar_pgr
    venv/bin/python manage.py listar_pgr --ano 2026 --csv pgr_2026.csv
    venv/bin/python manage.py listar_pgr --empresa 123
"""
import csv
from collections import Counter
from datetime import date

from django.core.management.base import BaseCommand

from core.adocao import hoje
from core.models import Documento, Empresa, Unidade

TIPO_PGR = "14"


class Command(BaseCommand):
    help = "Lista os PGR enviados ao SOCGED no ano (data do upload, empresa, CNPJ) e resume os tipos de documento."

    def add_arguments(self, parser):
        parser.add_argument("--ano", type=int, help="Ano do upload (padrão: o ano atual)")
        parser.add_argument("--empresa", help="Código da empresa (padrão: todas)")
        parser.add_argument("--csv", help="Grava a lista neste arquivo CSV (abre no Excel); sem isso, só mostra na tela")
        parser.add_argument("--removidos", action="store_true", help="Inclui os que sumiram do SOC numa nova busca")

    def handle(self, *args, **opcoes):
        ano = opcoes["ano"] or hoje().year
        docs = Documento.objects.filter(data_upload__gte=date(ano, 1, 1), data_upload__lte=date(ano, 12, 31))
        if opcoes["empresa"]:
            docs = docs.filter(empresa_codigo=opcoes["empresa"])
        if not opcoes["removidos"]:
            docs = docs.filter(removido_no_soc__isnull=True)

        empresas = {e.codigo: e for e in Empresa.objects.all()}
        unidades = {(u.empresa_codigo, u.codigo): u.nome for u in Unidade.objects.all()}

        linhas = []
        for d in docs.filter(tipo_ged=TIPO_PGR).order_by("data_upload", "empresa_codigo"):
            e = empresas.get(d.empresa_codigo)
            linhas.append([
                d.data_upload.strftime("%d/%m/%Y") if d.data_upload else "",
                d.empresa_codigo,
                (e.nome or e.razao_social) if e else "(empresa não cadastrada)",
                e.cnpj if e else "",
                unidades.get((d.empresa_codigo, d.unidade_codigo), "") if d.unidade_codigo else "Empresa toda",
                d.nome_ged,
                d.data_validade.strftime("%d/%m/%Y") if d.data_validade else "",
                "sim" if d.removido_no_soc else "",
            ])
        cabecalho = ["Data do upload", "Código da empresa", "Empresa", "CNPJ", "Unidade", "Nome no GED", "Validade", "Removido no SOC"]

        escrever = self.stdout.write
        escrever(f"PGR enviados em {ano}: {len(linhas)} documento(s) de {len({l[1] for l in linhas})} empresa(s)\n")
        for l in linhas:
            escrever(f"  {l[0]}  {l[2][:45]:<45}  {l[3]:<18}  {l[4][:35]}")

        if opcoes["csv"]:
            with open(opcoes["csv"], "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: o Excel acerta os acentos
                w = csv.writer(f, delimiter=";")
                w.writerow(cabecalho)
                w.writerows(linhas)
            escrever(f"\nGravado em {opcoes['csv']}")

        por_tipo = Counter(docs.values_list("tipo_ged", flat=True))
        escrever(f"\nDocumentos do SOCGED com upload em {ano}, por tipo (código do SOC):")
        for tipo, qtd in sorted(por_tipo.items(), key=lambda x: -x[1]):
            escrever(f"  {qtd:>7}  tipo {tipo or '(vazio)'}{'  <- PGR' if tipo == TIPO_PGR else ''}")
