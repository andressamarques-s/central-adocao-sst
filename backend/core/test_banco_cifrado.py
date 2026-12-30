"""Banco cifrado (core/banco_cifrado), cifrar_banco e cópia protegida, com arquivos de mentira numa pasta temporária."""
import secrets
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from .banco_cifrado import conectar, validar_chave
from .copia_seguranca import ARQUIVOS, BANCO, extrair_arquivos, fazer_copia
from .management.commands.cifrar_banco import SUFIXO_SEM_CIFRA, abre_sem_chave, cifrar


class BancoCifradoTests(SimpleTestCase):

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.chave = secrets.token_hex(32)
        self.banco = self.base / "banco_de_teste"
        c = sqlite3.connect(self.banco)
        c.execute("PRAGMA journal_mode=WAL")  # como o banco de verdade
        c.execute("CREATE TABLE t (texto)")
        c.executemany("INSERT INTO t VALUES (?)", [("Fulana",), ("CID J11",)])
        c.commit()
        c.close()

    def lido(self, caminho, chave):
        c = conectar(caminho, chave)
        try:
            return [linha[0] for linha in c.execute("SELECT texto FROM t ORDER BY rowid")]
        finally:
            c.close()

    def test_cifrar_troca_o_arquivo_e_guarda_a_versao_sem_cifra(self):
        self.assertEqual(cifrar(self.banco, self.chave)[:2], (1, 2))
        self.assertFalse(abre_sem_chave(self.banco))
        self.assertNotIn(b"Fulana", self.banco.read_bytes())
        self.assertEqual(self.lido(self.banco, self.chave), ["Fulana", "CID J11"])
        self.assertTrue(Path(str(self.banco) + SUFIXO_SEM_CIFRA).exists())
        self.assertFalse(Path(str(self.banco) + "-wal").exists())
        self.assertEqual(self.banco.stat().st_mode & 0o777, 0o600)

    def test_cifrar_de_novo_nao_faz_nada(self):
        cifrar(self.banco, self.chave)
        Path(str(self.banco) + SUFIXO_SEM_CIFRA).unlink()
        with self.assertRaisesMessage(CommandError, "já está cifrado"):
            cifrar(self.banco, self.chave)
        self.assertEqual(self.lido(self.banco, self.chave), ["Fulana", "CID J11"])

    def test_chave_errada_ou_invalida(self):
        cifrar(self.banco, self.chave)
        with self.assertRaisesMessage(ImproperlyConfigured, "não abriu"):
            conectar(self.banco, secrets.token_hex(32))
        for ruim in ("", "123", "z" * 64):
            with self.assertRaises(ImproperlyConfigured):
                validar_chave(ruim)
        self.assertEqual(validar_chave(" " + self.chave.upper() + "\n"), self.chave)

    def test_copia_protegida_so_abre_com_a_chave(self):
        cifrar(self.banco, self.chave)
        anexos = self.base / "dados" / "anexos"
        anexos.mkdir(parents=True)
        (anexos / "atestado.pdf").write_bytes(b"conteudo do anexo")
        destino = self.base / "copia"
        self.assertEqual(fazer_copia(self.banco, [(anexos, "dados/anexos")], destino, self.chave), 1)

        self.assertFalse(abre_sem_chave(destino / BANCO))
        self.assertEqual(self.lido(destino / BANCO, self.chave), ["Fulana", "CID J11"])
        with zipfile.ZipFile(destino / ARQUIVOS) as z, self.assertRaises(RuntimeError):
            z.read("dados/anexos/atestado.pdf")  # sem a senha, o zip comum não lê
        restaurado = self.base / "restaurado"
        self.assertEqual(extrair_arquivos(destino / ARQUIVOS, restaurado, self.chave), 1)
        self.assertEqual((restaurado / "dados" / "anexos" / "atestado.pdf").read_bytes(), b"conteudo do anexo")
