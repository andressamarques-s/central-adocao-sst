"""
Cópia de segurança do que só existe no servidor: o banco, os anexos e os cursos e layouts da certificação.

Fica uma cópia só. A nova é montada ao lado, conferida, e só então substitui a anterior: se algo der errado no meio,
a anterior continua lá. O arquivo de configuração com as senhas não entra.

Com BANCO_CHAVE (banco cifrado), a cópia também é protegida: o banco copiado continua cifrado com a mesma chave e o
zip dos anexos é cifrado (AES) com a chave como senha (abre no 7-Zip ou com `copia_de_seguranca --extrair-arquivos`).
Sem a chave, nada abre: guarde a BANCO_CHAVE também fora da VM.
"""
import os
import sqlite3
import zipfile
from datetime import date
from pathlib import Path

from django.conf import settings

BANCO, ARQUIVOS = "banco.sqlite3", "arquivos.zip"


def pasta_da_copia():
    return Path(settings.BASE_DIR) / "dados" / "copia_de_seguranca"


def dias_desde_a_ultima(destino, hoje=None):
    """Há quantos dias foi feita a cópia que está guardada; None se não houver uma completa."""
    banco = Path(destino) / BANCO
    if not banco.exists() or not (Path(destino) / ARQUIVOS).exists():
        return None
    return ((hoje or date.today()) - date.fromtimestamp(banco.stat().st_mtime)).days


def _conectar(caminho, chave, **opcoes):
    if not chave:
        return sqlite3.connect(caminho, **opcoes)
    from .banco_cifrado import conectar
    return conectar(caminho, chave, **opcoes)


def copiar_banco(origem, novo, chave=""):
    """Cópia íntegra mesmo com o site no ar. Só lê a origem (e falha se ela não existir)."""
    de = _conectar(Path(origem).resolve().as_uri() + "?mode=ro", chave, uri=True)
    try:
        para = _conectar(str(novo), chave)
        try:
            de.backup(para)
            para.execute("PRAGMA journal_mode=DELETE")  # um arquivo só, sem os auxiliares ao lado
            conferencia = para.execute("PRAGMA quick_check").fetchone()[0]
            if conferencia != "ok":
                raise RuntimeError(f"A cópia do banco não passou na conferência: {conferencia}")
        finally:
            para.close()
    finally:
        de.close()


def abrir_zip(caminho, modo="r", senha=""):
    """Zip comum, ou cifrado com AES quando há senha (a BANCO_CHAVE)."""
    if not senha:
        return zipfile.ZipFile(caminho, modo, zipfile.ZIP_DEFLATED)
    import pyzipper
    zip_ = pyzipper.AESZipFile(caminho, modo, compression=pyzipper.ZIP_DEFLATED,
                               encryption=pyzipper.WZ_AES if modo == "w" else None)
    zip_.setpassword(senha.encode())
    return zip_


def compactar(pastas, novo, senha=""):
    """`pastas` = [(pasta, nome dela dentro do zip)]. Devolve quantos arquivos entraram."""
    quantos = 0
    with abrir_zip(novo, "w", senha) as zip_:
        for pasta, nome in pastas:
            for caminho in sorted(Path(pasta).rglob("*")):
                if caminho.is_file():
                    zip_.write(caminho, Path(nome) / caminho.relative_to(pasta))
                    quantos += 1
    with abrir_zip(novo, "r", senha) as zip_:
        if zip_.testzip():
            raise RuntimeError("A cópia dos arquivos não passou na conferência.")
    return quantos


def extrair_arquivos(zip_, destino, senha=""):
    """Restauração: devolve os anexos e a certificação da cópia para dentro de `destino` (a pasta backend)."""
    with abrir_zip(zip_, "r", senha) as arquivo:
        arquivo.extractall(destino)
        return len(arquivo.namelist())


def fazer_copia(banco, pastas, destino, chave=""):
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    os.chmod(destino, 0o700)  # tem dados de clientes: só o próprio usuário lê
    novo_banco, novos_arquivos = destino / (BANCO + ".novo"), destino / (ARQUIVOS + ".novo")
    anterior = os.umask(0o077)
    try:
        novo_banco.unlink(missing_ok=True)  # sobra de uma tentativa interrompida
        copiar_banco(banco, novo_banco, chave)
        quantos = compactar(pastas, novos_arquivos, chave)
        os.replace(novos_arquivos, destino / ARQUIVOS)
        os.replace(novo_banco, destino / BANCO)  # o banco por último: a data dele é a data da cópia
    finally:
        novo_banco.unlink(missing_ok=True)
        novos_arquivos.unlink(missing_ok=True)
        os.umask(anterior)
    return quantos
