"""
Contatos das unidades - PASSO 1: normalização e validação (funções puras, sem banco).

Substitui os auxiliares do Apps Script (txt_, soDigitos_, norm_, validarEPadronizar_).
Rode os testes com:

    python manage.py test core.test_contatos

Dica: já existe `core.unidades.nome_busca` (sem acento, maiúsculo). Aqui a versão é em minúsculo.
"""
import re
import unicodedata

# Setores usados na detecção de e-mails genéricos (parte antes do @) e no nome padronizado
# "[Setor] – [Sigla]". Lista fixa: ajuste conforme a realidade das unidades.
# Chave = como aparece no e-mail (minúsculo); valor = rótulo exibido.
SETORES_GENERICOS = {
    "rh": "RH",
    "financeiro": "Financeiro",
    "ti": "TI",
    "secretaria": "Secretaria",
    "contato": "Contato geral",
}


def texto(valor):
    """Equivale a txt_(): None vira '', o resto vira str sem espaços nas pontas."""
    return "" if valor is None else str(valor).strip()


def so_digitos(valor):
    """Equivale a soDigitos_(): '11.222.333/0001-81' -> '11222333000181'."""
    return re.sub(r"\D", "", texto(valor))  # remove tudo que não é dígito


def normalizar(valor):
    """Equivale a norm_(): minúsculo e sem acento ('Conceição' -> 'conceicao'). Serve para busca e comparação."""
    valor = unicodedata.normalize("NFKD", texto(valor))  # separa a letra do acento
    valor = "".join(c for c in valor if unicodedata.category(c) != "Mn")  # remove os acentos
    return re.sub(r"\s+", " ", valor).strip().lower()  # tira espaços extras e deixa minúsculo


def email_normalizado(valor):
    """E-mail em minúsculo e sem espaços. É a CHAVE da Pessoa. Não valida o formato."""
    return re.sub(r"\s+", "", texto(valor).lower())  # remove TODOS os espaços, inclusive os do meio


def email_valido(valor):
    """True se tem o formato algo@algo.algo (mesma regra do script: /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/)."""
    # Valida o texto só sem as pontas: normalizar tiraria o espaço do meio e "a b@c.com" passaria.
    return re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", texto(valor)) is not None


def telefone_valido(valor):
    """True se, só com dígitos, tem 10 ou mais (DDD + número). Regra do script: < 10 é inválido."""
    return len(so_digitos(valor)) >= 10


def cnpj_valido(valor):
    """
    True se o CNPJ tem 14 dígitos E os dois dígitos verificadores batem.
    Vazio NÃO é tratado aqui (o CNPJ é opcional: quem chama decide).
    Algoritmo: pesos [5,4,3,2,9,8,7,6,5,4,3,2] para o 1º dígito e [6,5,4,3,2,9,8,7,6,5,4,3,2] para o 2º;
    resto = soma % 11; dígito = 0 se resto < 2, senão 11 - resto. Rejeite sequências repetidas (00000000000000).
    """
    cnpj = so_digitos(valor)
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False

    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1

    def digito(parte, pesos):
        resto = sum(int(d) * p for d, p in zip(parte, pesos)) % 11
        return "0" if resto < 2 else str(11 - resto)

    digito1 = digito(cnpj[:12], pesos1)
    digito2 = digito(cnpj[:12] + digito1, pesos2)
    return cnpj[-2:] == digito1 + digito2


def setor_generico(email):
    """
    Detecção automática de contato genérico: olha a parte antes do @ e devolve o setor
    ('RH', 'Financeiro'...) ou None se parecer uma pessoa. Só SUGERE: quem cadastra confirma.
    'rh.ax1@exemplo.org' -> 'RH'; 'joao.silva@exemplo.org' -> None.
    Cuidado: 'ti' não pode casar com 'tiago' nem 'patricia'. Compara o PRIMEIRO pedaço da parte local
    (separada por . _ - ou números) inteiro, nunca com 'in' ou 'startswith'.
    """
    email = email_normalizado(email)
    if "@" not in email:
        return None
    local = email.split("@")[0]
    primeiro = re.split(r"[._\-\d]+", local)[0]
    return SETORES_GENERICOS.get(primeiro)  # .get devolve None quando não é um setor


def nome_generico(setor, sigla_unidade):
    """Convenção '[Setor] – [Sigla]': ('RH', 'AX1') -> 'RH – AX1' (travessão, com espaços)."""
    return f"{texto(setor)} – {texto(sigla_unidade)}"
