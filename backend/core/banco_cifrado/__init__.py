"""
Banco SQLite cifrado (SQLCipher). Decisão de 11/12/2026: o banco guarda dados pessoais e de saúde.

Com `BANCO_CHAVE` no backend/.env, o Django usa o backend deste pacote (`base.py`) e o arquivo do banco
só abre com a chave. Sem a chave (computador de desenvolvimento, testes), continua o SQLite comum.

A chave é uma sequência de 64 letras e números (0-9, a-f), usada direto como chave do AES, sem senha
intermediária: abrir o banco não fica mais lento. Gere com:
    python -c "import secrets; print(secrets.token_hex(32))"
Guarde a chave também FORA da VM (cofre de senhas): sem ela, nem o banco nem a cópia de segurança abrem.
"""
import re

from django.core.exceptions import ImproperlyConfigured

FORMATO_CHAVE = re.compile(r"[0-9a-f]{64}")


def validar_chave(chave):
    chave = (chave or "").strip().lower()
    if not FORMATO_CHAVE.fullmatch(chave):
        raise ImproperlyConfigured(
            "BANCO_CHAVE precisa ter 64 letras e números (0-9, a-f). Gere com: "
            "python -c \"import secrets; print(secrets.token_hex(32))\"")
    return chave


def pragma_da_chave(chave):
    return f"PRAGMA key = \"x'{validar_chave(chave)}'\""


def aplicar_chave(conexao, chave):
    """Abre a conexão com a chave e confere na hora (a chave errada só aparece na primeira leitura)."""
    conexao.execute(pragma_da_chave(chave))
    try:
        conexao.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except Exception as erro:  # sqlcipher3.DatabaseError: "file is not a database"
        conexao.close()
        raise ImproperlyConfigured(
            "O banco não abriu com a BANCO_CHAVE: a chave está errada, ou o banco ainda não foi cifrado "
            "(rode: python manage.py cifrar_banco).") from erro
    return conexao


def conectar(caminho, chave, **opcoes):
    """Conexão direta ao arquivo cifrado (fora do Django: cópia de segurança, cifrar_banco)."""
    from sqlcipher3 import dbapi2
    return aplicar_chave(dbapi2.connect(str(caminho), **opcoes), chave)
