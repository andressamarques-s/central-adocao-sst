"""
Lê a planilha de hierarquia (colunas: União, Instituição, CNPJ) e grava a união em cada unidade com aquele CNPJ.

    manage.py importar_hierarquia "Pasta de Trabalho1.xlsx"            # só mostra o que faria
    manage.py importar_hierarquia "Pasta de Trabalho1.xlsx" --aplicar  # grava

Uniões que ainda não existem são criadas (em MAIÚSCULAS). Nenhuma Empresa/Unidade é criada ou apagada.
"""
import collections

import openpyxl
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import contatos as c
from core.models import Uniao, Unidade


class Command(BaseCommand):
    help = "Define a união de cada unidade a partir da planilha de hierarquia (por CNPJ)."

    def add_arguments(self, parser):
        parser.add_argument("arquivo")
        parser.add_argument("--aplicar", action="store_true", help="grava (sem isso só mostra o resultado)")

    def handle(self, *args, arquivo, aplicar, **opcoes):
        try:
            aba = openpyxl.load_workbook(arquivo, data_only=True).active
        except Exception as erro:
            raise CommandError(f"Não consegui abrir {arquivo}: {erro}")
        uniao_do_cnpj, conflitos = {}, []
        for uniao, _instituicao, cnpj in list(aba.iter_rows(min_row=2, values_only=True)):
            cnpj, uniao = c.so_digitos(cnpj), c.texto(uniao).upper()
            if not cnpj or not uniao:
                continue
            if uniao_do_cnpj.setdefault(cnpj, uniao) != uniao:
                conflitos.append((cnpj, uniao_do_cnpj[cnpj], uniao))
        por_cnpj = collections.defaultdict(list)
        for u in Unidade.objects.all():
            por_cnpj[c.so_digitos(u.cnpj)].append(u)
        sem_unidade = [k for k in uniao_do_cnpj if k not in por_cnpj]
        mudancas = [(u, uniao) for cnpj, uniao in uniao_do_cnpj.items() for u in por_cnpj.get(cnpj, [])]

        self.stdout.write(f"{len(uniao_do_cnpj)} CNPJs na planilha | {len(mudancas)} unidades receberão união | "
                          f"CNPJs sem unidade no banco: {len(sem_unidade)} | CNPJs em duas uniões: {len(conflitos)}")
        for cnpj, a, b in conflitos[:10]:
            self.stdout.write(f"  conflito {cnpj}: {a} x {b} (vale a primeira)")
        novas = sorted({n for _, n in mudancas if not Uniao.objects.filter(nome_busca=c.normalizar(n)).exists()})
        self.stdout.write(f"Uniões novas: {', '.join(novas) or 'nenhuma'}")
        if not aplicar:
            self.stdout.write("Simulação: nada foi gravado. Use --aplicar para gravar.")
            return
        with transaction.atomic():
            unioes = {n: Uniao.objects.get_or_create(nome_busca=c.normalizar(n), defaults={"nome": n})[0]
                      for n in {n for _, n in mudancas}}
            for unidade, nome in mudancas:
                if unidade.uniao_id != unioes[nome].id:
                    unidade.uniao = unioes[nome]
                    unidade.save(update_fields=["uniao"])
        self.stdout.write(self.style.SUCCESS("Gravado."))
