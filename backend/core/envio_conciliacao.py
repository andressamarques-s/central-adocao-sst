"""
Envio por e-mail da Conciliação de vidas às unidades/RHs: só a equipe (o anexo leva nome e CPF).

- Quem envia: só as caixas com chave (acesso SMTP em MAILERS e endereço em CAIXAS_EMAIL, ver settings). O e-mail do perfil do
  usuário entra na lista como sugestão, mas só envia se for o endereço de uma caixa com chave; sem chave, só copia o texto.
- Cada e-mail leva em anexo a mesma planilha que o ZIP traz para a empresa (com CPF, buscado no SOC na hora; uma aba por unidade, com
  as três listas). O texto é da lista escolhida (1 = sem retorno, 2 = exame avulso, 3 = inativados com exame) e cita os nomes repetidos num bloco à parte.
- O e-mail pode ser da empresa inteira ou de uma unidade (o "Para" vem dos e-mails ligados à unidade, os mesmos da convocação).
"""
import re
from datetime import date

from django.conf import settings
from django.core.mail import EmailMessage

from .exportacao import _nome_arquivo

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LISTAS = {1: "Vidas sem retorno", 2: "Exame avulso", 3: "Exame de inativados"}
MAX_MENSAGENS = 120


def caixas():
    """{endereço em minúsculas: nome do acesso} das caixas com chave: acesso configurado em MAILERS e endereço preenchido."""
    return {r.lower(): alias for alias, r in getattr(settings, "CAIXAS_EMAIL", {}).items() if r and alias in getattr(settings, "MAILERS", {})}


def remetentes(usuario):
    """
    Opções de "quem envia": [{email, chave, origem}]. As caixas com chave vêm primeiro; o e-mail do perfil do usuário entra
    se tiver (com chave só quando for o endereço de uma caixa).
    """
    saida = [{"email": r, "chave": True, "origem": "caixa"} for alias, r in settings.CAIXAS_EMAIL.items() if r.lower() in caixas()]
    perfil = (getattr(usuario, "email", "") or "").strip()
    if perfil and perfil.lower() not in {s["email"].lower() for s in saida}:
        saida.append({"email": perfil, "chave": False, "origem": "perfil"})
    return saida


def acesso_do_remetente(email):
    """Nome do acesso (em MAILERS) que envia por esse endereço, ou None se ele não tem chave."""
    return caixas().get((email or "").strip().lower())


def nome_arquivo(empresa, codigo, unidade=""):
    """Mesmo nome do arquivo da empresa no ZIP; no e-mail de uma unidade, com o nome dela."""
    return f"{_nome_arquivo(empresa)}{' - ' + _nome_arquivo(unidade) if unidade else ''} ({codigo}).xlsx"


def da_lista(resultado, lista, inativados_exame, empresa_codigo, unidade_codigo=None):
    """
    (divergentes, inativados com exame) da empresa (e da unidade, se pedida) que o texto do e-mail `lista` cita, inclusive os de nome
    repetido (que vão num bloco à parte): 1 = sem retorno, 2 = exame avulso, 3 = inativados com exame na competência.
    """
    def daqui(d):
        return d["empresa_codigo"] == empresa_codigo and (unidade_codigo is None or (d.get("unidade_codigo") or "") == unidade_codigo)

    if lista == 1:
        return [d for d in resultado["avisar"] if daqui(d)], []
    if lista == 2:
        return [d for d in resultado["avulso"] if daqui(d)], []
    return [], [f for f in inativados_exame if daqui(f)]


def do_zip(resultado, inativados_exame, empresa_codigo, unidade_codigo=None):
    """
    (divergentes, inativados com exame) do anexo: as mesmas pessoas do arquivo da empresa no ZIP (todas as divergências, inclusive
    nomes repetidos, e os inativados com exame), ou só as da unidade quando o e-mail é de uma unidade.
    """
    def daqui(d):
        return d["empresa_codigo"] == empresa_codigo and (unidade_codigo is None or (d.get("unidade_codigo") or "") == unidade_codigo)

    return [d for d in resultado["avisar"] + resultado["avulso"] if daqui(d)], [f for f in inativados_exame if daqui(f)]


def enviar(acesso, remetente, destinatarios, assunto, corpo, anexos, responder_para=None):
    """Um e-mail pela caixa `acesso`, com uma planilha por anexo: `anexos` = [(nome do arquivo, bytes do .xlsx)]."""
    mensagem = EmailMessage(subject=assunto, body=corpo, from_email=remetente, to=destinatarios,
                            reply_to=[responder_para] if responder_para and responder_para.lower() != remetente.lower() else None)
    for arquivo, conteudo in anexos:
        mensagem.attach(arquivo, conteudo, XLSX)
    mensagem.send(using=acesso)
