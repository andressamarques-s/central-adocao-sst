"""
Conferência do "Parecer pendente" da tela Exames: separa os atendimentos pendentes pelo motivo, só com números
(não mostra nome, CPF nem código de funcionário). Não grava nada.

    venv/bin/python manage.py conferir_pendencias_exames
    venv/bin/python manage.py conferir_pendencias_exames --inicio 2025-12-10 --fim 2026-12-10 --empresa 123
"""
from collections import Counter
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError

from core.adocao import hoje
from core.exames import painel_exames
from core.models import Empresa, ParecerFicha


def _data(texto):
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise CommandError(f"Data inválida: {texto} (use AAAA-MM-DD)")


def _menos_12_meses(dia):
    try:
        return dia.replace(year=dia.year - 1)
    except ValueError:  # 29/02
        return dia - timedelta(days=365)


class Command(BaseCommand):
    help = "Separa o 'Parecer pendente' da tela Exames pelo motivo (só números). Mesmo período padrão da tela: 12 meses."

    def add_arguments(self, parser):
        parser.add_argument("--inicio", help="AAAA-MM-DD (padrão: 12 meses atrás)")
        parser.add_argument("--fim", help="AAAA-MM-DD (padrão: hoje)")
        parser.add_argument("--empresa", help="Código da empresa (padrão: todas, como a tela sem empresa escolhida)")

    def handle(self, *args, **opcoes):
        fim = _data(opcoes["fim"]) if opcoes["fim"] else hoje()
        inicio = _data(opcoes["inicio"]) if opcoes["inicio"] else _menos_12_meses(fim)
        if opcoes["empresa"]:
            empresas = [opcoes["empresa"]]
        else:  # o que um superusuário vê na tela sem empresa escolhida
            empresas = list(Empresa.objects.filter(ativo=True, fora_das_telas_gerais=False).values_list("codigo", flat=True))
        dados = painel_exames(empresas, inicio, fim, limite_pendencias=None)
        ind = dados["indicadores"]
        pendentes = [p for p in dados["pendencias"]["linhas"] if p["situacao"] == "Pendente"]

        # O parecer da ficha no 222203, procurado sem o filtro de data que a tela usa
        chaves = {(p["empresa_codigo"], p["ficha"]) for p in pendentes}
        parecer = {}
        for e, s, texto, data_ficha in (ParecerFicha.objects.filter(empresa_codigo__in={e for e, _ in chaves},
                                                                   sequencia_ficha__in={s for _, s in chaves})
                                        .values_list("empresa_codigo", "sequencia_ficha", "parecer", "data_ficha")):
            if (e, s) in chaves:
                parecer[(e, s)] = (texto, data_ficha)

        motivo, idade, tipo, mes, ged = Counter(), Counter(), Counter(), Counter(), Counter()
        for p in pendentes:
            chave = (p["empresa_codigo"], p["ficha"])
            if chave not in parecer:
                motivo["Ficha não aparece no Parecer por atendimento (222203)"] += 1
            else:
                texto, data_ficha = parecer[chave]
                if data_ficha != p["data_ficha"]:
                    motivo[f"Parecer existe, mas com outra data de ficha ({texto or 'sem texto'})"] += 1
                else:
                    motivo[f"No 222203 o parecer está como: {texto or '(vazio)'}"] += 1
            dias = (fim - p["data_ficha"]).days
            idade["até 30 dias" if dias <= 30 else "31 a 90 dias" if dias <= 90 else "mais de 90 dias"] += 1
            tipo[p["tipo"]] += 1
            mes[p["data_ficha"].strftime("%Y-%m")] += 1
            ged[p["pendencia"]] += 1

        escrever = self.stdout.write
        escrever(f"Período {inicio:%d/%m/%Y} a {fim:%d/%m/%Y} · {len(empresas)} empresa(s)")
        escrever(f"Atendimentos: {ind['atendimentos']} · Parecer pendente (card): {ind['pendentes']} · "
                 f"Exame não realizado: {ind['nao_realizados']} · Lista de pendências (Excel sem filtro): {dados['pendencias']['total']}")
        for titulo, contagem in (("Por motivo", motivo), ("Pelo SOCGED da ficha", ged), ("Por tipo de ficha", tipo),
                                 ("Por idade do atendimento", idade)):
            escrever(f"\n{titulo}:")
            for nome, qtd in contagem.most_common():
                escrever(f"  {qtd:>6}  {nome}")
        escrever("\nPor mês da ficha:")
        for nome in sorted(mes):
            escrever(f"  {mes[nome]:>6}  {nome}")
