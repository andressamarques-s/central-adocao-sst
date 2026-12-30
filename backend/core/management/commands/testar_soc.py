import json
from collections import Counter
import requests
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from core.models import Modulo


class Command(BaseCommand):
    help = "Testa a chamada crua ao Exporta Dados da SOC, mostrando diagnóstico"

    def add_arguments(self, parser):
        parser.add_argument("--codigo", type=str, required=True, help="Código do módulo a ser testado")
        parser.add_argument("--data-inicio", type=str, default=None, help="Data inicial, formato DD/MM/AAAA")
        parser.add_argument("--data-fim", type=str, default=None, help="Data final, formato DD/MM/AAAA")
        parser.add_argument("--ativo", type=str, default=None, help='Filtro de ativo ("0" ou "1")')
        parser.add_argument("--codexame", type=str, default=None, help='Código do exame, ou "todos"')
        parser.add_argument("--empresa-alvo", type=str, default=None, help="Código da empresa-alvo, se o módulo usar campo_filtro_empresa")
        parser.add_argument("--param", action="append", default=[], metavar="NOME=VALOR", help='Parâmetro extra, pode repetir. Ex.: --param periodo=10/2026 --param funcionarios=1,2')
        parser.add_argument("--mostrar", type=lambda s: s.split(','), default=[], metavar="COL1,COL2", help='Colunas a exibir por registro, ex.: --mostrar CODIGO,NOME,SITUACAO')
        parser.add_argument("--contar", type=lambda s: s.split(','), default=[], metavar="COL1,COL2", help='Colunas para contar valores, ex.: --contar ATIVO,UF (padrão: SITUACAO)')
        parser.add_argument("--limite", type=int, default=20, help="Máximo de registros exibidos com --mostrar")
        parser.add_argument("--max-caracteres", type=int, default=3000, help="Corta respostas que não são lista JSON")
        parser.add_argument("--filtrar", action="append", default=[], metavar="COLUNA=VALOR", help='Filtra a resposta antes do resumo, pode repetir. Use != para "diferente de". Ex.: --filtrar EMPRESA=1549986 --filtrar horaChegada!=')
        parser.add_argument("--distintos", type=lambda s: s.split(','), default=[], metavar="COL1,COL2", help='Conta quantos valores diferentes a coluna tem; use + para combinar colunas. Ex.: --distintos SEQUENCIAFICHA,NOME_ACAO+DESCRICAO')


    def handle(self, *args, **options):
        try:
            modulo = Modulo.objects.get(codigo=options['codigo'])
        except Modulo.DoesNotExist:
            cadastrados = "\n".join(f"  {m.codigo} - {m.nome}" for m in Modulo.objects.order_by('nome'))
            raise CommandError(f"Módulo {options['codigo']} não está cadastrado no admin. Cadastrados:\n{cadastrados}")

        dados = {
            'empresa': settings.SOC_EMPRESA_CONTA,
            'codigo': modulo.codigo,
            'chave': modulo.chave,
            'tipoSaida': modulo.tipo_saida,
        }

        dados.update(modulo.parametros_fixos)

        if options['data_inicio'] and options['data_fim'] and modulo.campo_data_inicio and modulo.campo_data_fim:
            dados[modulo.campo_data_inicio] = options['data_inicio']
            dados[modulo.campo_data_fim] = options['data_fim']

        if options['ativo']:
            dados['ativo'] = options['ativo']

        if options['codexame']:
            dados['codexame'] = options['codexame']

        if modulo.campo_filtro_empresa and options['empresa_alvo']:
            dados[modulo.campo_filtro_empresa] = options['empresa_alvo']

        for param in options['param']:
            nome, _, valor = param.partition('=')
            dados[nome] = valor

        # A chave nunca aparece: nem aqui, nem na mensagem de erro (o endereço chamado a carrega)
        self.stdout.write(f"dados enviados: { {**dados, 'chave': '***'} }")

        try:
            resposta = requests.get(
                settings.SOC_URL_WEBSERVICE,
                params={"parametro": json.dumps(dados)},
                timeout=180,
            )
        except requests.RequestException as erro:
            raise CommandError(f"Não foi possível falar com o SOC ({type(erro).__name__}).") from None

        self.stdout.write(f"status_code: {resposta.status_code}")
        self.stdout.write(f"encoding: {resposta.encoding}")
        self.stdout.write(f"tamanho do texto: {len(resposta.text)}")

        # Resposta JSON em lista: mostra só um resumo, sem despejar dados pessoais no terminal
        try:
            registros = resposta.json()
        except ValueError:
            registros = None

        if isinstance(registros, list):
            for filtro in options['filtrar']:
                # "COL=VALOR" mantém os iguais; "COL!=VALOR" mantém os diferentes (ex.: horaChegada!= -> preenchidos)
                diferente = '!=' in filtro
                coluna, _, valor = filtro.partition('!=' if diferente else '=')
                registros = [r for r in registros
                             if isinstance(r, dict) and (str(r.get(coluna) or '') == valor) != diferente]
                self.stdout.write(f"filtro {filtro} aplicado")
            self.stdout.write(f"total de registros: {len(registros)}")
            if registros and isinstance(registros[0], dict):
                self.stdout.write(f"colunas: {', '.join(registros[0].keys())}")
                for coluna in options['contar'] or ['SITUACAO']:
                    if coluna in registros[0]:
                        contagem = Counter(r.get(coluna) for r in registros)
                        self.stdout.write(f"por {coluna}: {dict(contagem)}")
                # "COL1+COL2" conta combinações distintas das colunas juntas
                for grupo in options['distintos']:
                    partes = grupo.split('+')
                    if all(p in registros[0] for p in partes):
                        combinacoes = {tuple(r.get(p) for p in partes) for r in registros}
                        self.stdout.write(f"valores distintos de {grupo}: {len(combinacoes)}")
                colunas = [c for c in options['mostrar'] if c in registros[0]]
                for registro in registros[:options['limite']] if colunas else []:
                    self.stdout.write(" | ".join(f"{c}={registro.get(c)}" for c in colunas))
            return

        texto = resposta.text
        if len(texto) > options['max_caracteres']:
            texto = texto[:options['max_caracteres']] + " [...cortado]"
        self.stdout.write(f"texto (repr): {repr(texto)}")