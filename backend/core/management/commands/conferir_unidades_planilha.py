from collections import Counter

from django.core.management.base import BaseCommand

from core import presenca


class Command(BaseCommand):
    help = ("Compara as unidades que aparecem na planilha do Suporte (presenças já lidas) com a lista oficial "
            "(core/dados/unidades_esperadas.txt). Mostra o que está na planilha e não está na lista, e o que está na lista "
            "e nunca apareceu na planilha. A comparação ignora acento, maiúscula e espaço duplo, como o Painel.")

    def add_arguments(self, parser):
        parser.add_argument("--csv", metavar="ARQUIVO", help="Grava também o resultado neste arquivo CSV (abre no Excel).")

    def handle(self, *args, **opcoes):
        esperadas = presenca.unidades_esperadas()
        if not esperadas:
            self.stderr.write("A lista core/dados/unidades_esperadas.txt está vazia ou não foi encontrada.")
            return

        # O que a planilha tem: nome como escrito -> (campo, quantidade de presenças).
        na_planilha, campos = {}, {}
        contagem = Counter()
        for campo, unidade in presenca.ativos().exclude(unidade="").values_list("campo", "unidade"):
            chave = presenca.chave_da_unidade(unidade)
            na_planilha.setdefault(chave, unidade.strip())
            campos.setdefault(chave, campo)
            contagem[chave] += 1

        so_na_planilha = sorted(set(na_planilha) - set(esperadas), key=lambda c: na_planilha[c])
        so_na_lista = sorted(set(esperadas) - set(na_planilha), key=lambda c: esperadas[c]["nome"])

        self.stdout.write(f"\nNa planilha e NÃO na lista oficial ({len(so_na_planilha)}):")
        for chave in so_na_planilha:
            self.stdout.write(f"  {contagem[chave]:>5} presenças | campo {campos[chave] or '—':<8} | {na_planilha[chave]}")

        self.stdout.write(f"\nNa lista oficial e NUNCA na planilha ({len(so_na_lista)}):")
        for chave in so_na_lista:
            item = esperadas[chave]
            self.stdout.write(f"        {'':>9} | campo {item['sigla'] or '—':<8} | {item['nome']}")

        self.stdout.write(f"\nEm comum: {len(set(na_planilha) & set(esperadas))} | planilha: {len(na_planilha)} | lista: {len(esperadas)}")

        if opcoes.get("csv"):
            import csv
            with open(opcoes["csv"], "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["situação", "campo", "presenças", "unidade"])
                for chave in so_na_planilha:
                    w.writerow(["só na planilha", campos[chave], contagem[chave], na_planilha[chave]])
                for chave in so_na_lista:
                    w.writerow(["só na lista oficial", esperadas[chave]["sigla"], 0, esperadas[chave]["nome"]])
            self.stdout.write(f"CSV gravado em {opcoes['csv']}")