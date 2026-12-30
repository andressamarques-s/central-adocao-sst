"""
Traz para o sistema, uma vez, o que já foi realizado segundo a antiga planilha "Treinamentos unidades" (lida pela
sincronização em TreinamentoImplantacao) e os "Não se aplica" da aba mais recente.

    python manage.py importar_treinamentos_planilha --simular   # só mostra o que faria
    python manage.py importar_treinamentos_planilha

Pode ser rodado de novo: o que já está no sistema não é repetido. A unidade é achada pelo CNPJ, com as mesmas regras
da tela Implantação; o que não der para ligar com segurança a uma única unidade é listado e fica de fora.
"""
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction

from core.implantacao import _unidades_por_cnpj, empresa_da_unidade
from core.models import (CorrespondenciaInstituicao, DispensaTreinamento, Empresa, RegistroTreinamento, Treinamento,
                         TreinamentoImplantacao)
from core.unidades import nome_busca


class Command(BaseCommand):
    help = "Importa o histórico de treinamentos da antiga planilha"

    def add_arguments(self, parser):
        parser.add_argument("--simular", action="store_true", help="Não grava nada")

    def handle(self, *args, **opcoes):
        with transaction.atomic():
            resumo = self.importar()
            if opcoes["simular"]:
                transaction.set_rollback(True)
        self.stdout.write("SIMULAÇÃO: nada foi gravado." if opcoes["simular"] else "Importação concluída.")
        self.stdout.write(f"Treinamentos realizados trazidos: {resumo['novos']} (já estavam no sistema: {resumo['repetidos']})")
        self.stdout.write(f"\"Não se aplica\" por unidade: {resumo['dispensas']}")
        if resumo["fora"]:
            self.stdout.write(f"\nInstituições que não deu para ligar a uma única unidade ({len(resumo['fora'])}), com os registros que ficaram de fora:")
            for nome, total in sorted(resumo["fora"].items()):
                self.stdout.write(f"  - {nome}: {total}")

    def importar(self):
        catalogo = {t.modulo: t for t in Treinamento.objects.exclude(modulo="")}
        por_cnpj = _unidades_por_cnpj()
        nomes_emp = dict(Empresa.objects.values_list("codigo", "nome"))
        ativas = set(Empresa.objects.filter(ativo=True).values_list("codigo", flat=True))
        manual = {c.nome_busca: c.empresa_codigo
                  for c in CorrespondenciaInstituicao.objects.filter(nao_cliente=False).exclude(empresa_codigo="")}

        def unidade_de(linha):
            candidatas = por_cnpj.get(linha.cnpj, [])
            empresas, _ = empresa_da_unidade(linha, {e for e, _, _ in candidatas}, nomes_emp, ativas, manual)
            unidades = [u for u in candidatas if u[0] in empresas]
            if len(unidades) > 1:  # mais de uma unidade com o mesmo CNPJ: só se o nome for igual
                unidades = [u for u in unidades if nome_busca(u[2]) == nome_busca(linha.instituicao)]
            return unidades[0][:2] if len(unidades) == 1 else None

        resumo = {"novos": 0, "repetidos": 0, "dispensas": 0, "fora": defaultdict(int)}
        linhas = list(TreinamentoImplantacao.objects.all().order_by("ano", "id"))
        ano_atual = max((t.ano for t in linhas), default=0)
        for linha in linhas:
            treinamento = catalogo.get(linha.modulo)
            dispensa = linha.ano == ano_atual and nome_busca(linha.situacao_planilha) == "NAO SE APLICA"
            if not treinamento or not (linha.data_realizacao or dispensa):
                continue
            unidade = unidade_de(linha)
            if not unidade:
                resumo["fora"][linha.instituicao] += 1
                continue
            chave = {"treinamento": treinamento, "empresa_codigo": unidade[0], "unidade_codigo": unidade[1]}
            if dispensa:
                if not DispensaTreinamento.objects.filter(**chave).exists():  # o que a equipe desfez não volta
                    DispensaTreinamento.objects.create(**chave)
                    resumo["dispensas"] += 1
            elif RegistroTreinamento.objects.filter(data=linha.data_realizacao, da_planilha=True, **chave).exists():
                resumo["repetidos"] += 1
            else:
                RegistroTreinamento.objects.create(data=linha.data_realizacao, instrutor=linha.responsavel_realizacao[:150],
                                                   da_planilha=True, **chave)
                resumo["novos"] += 1
        return resumo
