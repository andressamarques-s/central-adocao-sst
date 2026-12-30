import json
import re

import requests
from django.conf import settings


# Respostas em texto que o SOC usa para "chamada aceita, nenhum dado"
RESPOSTAS_VAZIAS = ("sem resultado", "[]", "")


class SocErro(Exception):
    """O SOC respondeu com uma mensagem de erro em texto (ex.: "Período de datas maior que o permitido")."""


def _sem_chave(texto, chave):
    """O endereço chamado leva a chave e entra nas mensagens de erro, que ficam gravadas no banco e nos registros."""
    texto = re.sub(r"parametro=[^\s)'\"]+", "parametro=(oculto)", str(texto))
    return texto.replace(chave, "(oculto)") if chave else texto


class SocCliente:

    def __init__(self, timeout=120):
        self.timeout = timeout

    def consultar(self, modulo, parametros=None):
        """
        Chama o Exporta Dados do módulo e devolve a lista de registros.
        `parametros` é enviado por cima dos parâmetros fixos do módulo.
        """
        dados = {
            'empresa': settings.SOC_EMPRESA_CONTA,
            'codigo': modulo.codigo,
            'chave': modulo.chave,
            'tipoSaida': modulo.tipo_saida,
        }
        dados.update(modulo.parametros_fixos)
        if parametros:
            dados.update(parametros)

        try:
            resposta = requests.get(
                settings.SOC_URL_WEBSERVICE,
                params={"parametro": json.dumps(dados)},
                timeout=self.timeout,
            )
            resposta.raise_for_status()
        except requests.RequestException as erro:
            # O mesmo tipo de erro, sem o endereço; "from None" para o original não aparecer no rastro
            raise type(erro)(_sem_chave(erro, modulo.chave)) from None

        try:
            registros = resposta.json()
        except ValueError:
            texto = resposta.text.strip()
            if texto.rstrip('.').lower() in RESPOSTAS_VAZIAS:
                return []
            raise SocErro(_sem_chave(texto, modulo.chave)[:300])

        if not isinstance(registros, list):
            raise SocErro(f"Resposta inesperada: {_sem_chave(registros, modulo.chave)[:300]}")
        return registros

    def buscar_dados(self, modulo, data_inicio=None, data_fim=None, empresa_alvo=None, parametros_extras=None):
        """
        Busca os dados de um módulo específico para uma empresa específica.
        """
        parametros = {}

        if modulo.campo_data_inicio and data_inicio:
            parametros[modulo.campo_data_inicio] = data_inicio.strftime('%d/%m/%Y')
        if modulo.campo_data_fim and data_fim:
            parametros[modulo.campo_data_fim] = data_fim.strftime('%d/%m/%Y')

        if modulo.campo_filtro_empresa and empresa_alvo:
            parametros[modulo.campo_filtro_empresa] = empresa_alvo

        if parametros_extras:
            parametros.update(parametros_extras)

        return self.consultar(modulo, parametros)
