"""
Cifra o banco que já existe (feito uma vez, na VM). Pare antes o serviço e o cron: ninguém pode gravar no meio.

Monta a versão cifrada ao lado, confere (abre com a chave, confere a integridade e a quantidade de linhas de
cada tabela, e confere que sem a chave ela não abre) e só então troca os arquivos. A versão sem cifra fica
guardada ao lado, com "-sem-cifra" no nome, para voltar atrás se precisar: apague depois de conferir o site.
"""
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.banco_cifrado import conectar, validar_chave

SUFIXO_SEM_CIFRA = "-sem-cifra"


def abre_sem_chave(caminho):
    """O arquivo é um SQLite comum (sem cifra)?"""
    from sqlcipher3 import dbapi2
    conexao = dbapi2.connect(str(caminho))
    try:
        conexao.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return True
    except dbapi2.DatabaseError:
        return False
    finally:
        conexao.close()


def contar_linhas(conexao):
    tabelas = [t for (t,) in conexao.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    return {t: conexao.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tabelas}


def cifrar(origem, chave):
    """Troca o banco `origem` pela versão cifrada. Devolve (tabelas, linhas, caminho da versão sem cifra)."""
    from sqlcipher3 import dbapi2
    origem = Path(origem)
    chave = validar_chave(chave)
    if not origem.exists():
        raise CommandError(f"Banco não encontrado: {origem}")
    if not abre_sem_chave(origem):
        raise CommandError("O banco já está cifrado (ou não é um banco SQLite). Nada foi feito.")
    novo = origem.with_name(origem.name + ".cifrado-novo")
    sem_cifra = origem.with_name(origem.name + SUFIXO_SEM_CIFRA)
    if sem_cifra.exists():
        raise CommandError(f"Já existe {sem_cifra.name}: apague ou mova esse arquivo antes.")
    novo.unlink(missing_ok=True)  # sobra de uma tentativa interrompida

    anterior = os.umask(0o077)  # o arquivo novo nasce legível só pelo próprio usuário
    try:
        plano = dbapi2.connect(str(origem))
        try:
            # Leva para o arquivo principal o que estava no -wal: depois da troca, o -wal antigo não pode sobrar
            plano.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            antes = contar_linhas(plano)
            caminho = str(novo).replace("'", "''")
            plano.execute(f"ATTACH DATABASE '{caminho}' AS cifrado KEY \"x'{chave}'\"")
            plano.execute("SELECT sqlcipher_export('cifrado')")
            plano.execute("DETACH DATABASE cifrado")
            plano.execute("PRAGMA journal_mode=DELETE")  # tira o modo WAL para a troca ficar num arquivo só
        finally:
            plano.close()

        cifrado = conectar(novo, chave)
        try:
            integridade = cifrado.execute("PRAGMA integrity_check").fetchone()[0]
            depois = contar_linhas(cifrado)
        finally:
            cifrado.close()
        if integridade != "ok" or depois != antes:
            raise CommandError(f"A versão cifrada não passou na conferência ({integridade}). Nada foi trocado.")
        if abre_sem_chave(novo):
            raise CommandError("A versão nova abriu sem a chave: não está cifrada. Nada foi trocado.")

        for auxiliar in ("-wal", "-shm"):
            Path(str(origem) + auxiliar).unlink(missing_ok=True)
        os.replace(origem, sem_cifra)
        os.replace(novo, origem)
        os.chmod(origem, 0o600)
    finally:
        os.umask(anterior)
        novo.unlink(missing_ok=True)
    return len(depois), sum(depois.values()), sem_cifra


class Command(BaseCommand):
    help = "Cifra o banco atual com a BANCO_CHAVE do .env (uma vez, com o serviço e o cron parados)."
    requires_system_checks = []

    def handle(self, *args, **opcoes):
        chave = getattr(settings, "BANCO_CHAVE", "")
        if not chave:
            raise CommandError("Coloque antes a BANCO_CHAVE no backend/.env (veja env.exemplo).")
        tabelas, linhas, sem_cifra = cifrar(settings.DATABASES["default"]["NAME"], chave)
        self.stdout.write(self.style.SUCCESS(f"Banco cifrado e conferido: {tabelas} tabelas, {linhas} linhas."))
        self.stdout.write(f"A versão sem cifra ficou em {sem_cifra}.\n"
                          "Depois de conferir que o site abre, apague esse arquivo e refaça a cópia de segurança "
                          "(a cópia guardada ainda é a sem cifra).")

