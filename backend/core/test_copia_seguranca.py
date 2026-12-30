"""Cópia de segurança (core/copia_seguranca.py), com banco e arquivos de mentira numa pasta temporária."""
import io
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from .copia_seguranca import ARQUIVOS, BANCO, dias_desde_a_ultima, fazer_copia


class CopiaTests(SimpleTestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.banco = self.base / "banco_de_teste"
        self.anexos = self.base / "dados" / "anexos"
        (self.anexos / "2026").mkdir(parents=True)
        (self.anexos / "2026" / "a.pdf").write_bytes(b"um")
        self.destino = self.base / "copia"
        self.gravar("primeiro")

    def gravar(self, texto):
        c = sqlite3.connect(self.banco)
        c.execute("PRAGMA journal_mode=WAL")  # como o banco de verdade
        c.execute("CREATE TABLE IF NOT EXISTS t (texto)")
        c.execute("INSERT INTO t VALUES (?)", [texto])
        c.commit()
        c.close()

    def lido(self):
        c = sqlite3.connect(self.destino / BANCO)
        linhas = [l[0] for l in c.execute("SELECT texto FROM t")]
        c.close()
        return linhas

    def copiar(self, banco=None):
        return fazer_copia(banco or self.banco, [(self.anexos, "dados/anexos")], self.destino)

    def test_copia_e_substitui_a_anterior(self):
        self.assertEqual(self.copiar(), 1)
        self.gravar("segundo")
        (self.anexos / "b.pdf").write_bytes(b"dois")
        self.assertEqual(self.copiar(), 2)
        self.assertEqual(self.lido(), ["primeiro", "segundo"])
        self.assertEqual(sorted(p.name for p in self.destino.iterdir()), [ARQUIVOS, BANCO])  # uma cópia só
        with zipfile.ZipFile(self.destino / ARQUIVOS) as z:
            self.assertEqual(sorted(z.namelist()), ["dados/anexos/2026/a.pdf", "dados/anexos/b.pdf"])

    def test_falha_no_meio_nao_perde_a_anterior(self):
        self.copiar()
        with self.assertRaises(sqlite3.Error):
            self.copiar(self.base / "nao_existe")
        self.assertFalse((self.base / "nao_existe").exists())
        self.gravar("segundo")
        with mock.patch("core.copia_seguranca.compactar", side_effect=OSError("disco cheio")), self.assertRaises(OSError):
            self.copiar()
        self.assertEqual(self.lido(), ["primeiro"])
        self.assertEqual(sorted(p.name for p in self.destino.iterdir()), [ARQUIVOS, BANCO])

    def test_comando_so_copia_quando_chega_o_dia(self):
        destino = self.base / "dados" / "copia_de_seguranca"
        with override_settings(BASE_DIR=self.base, ANEXOS_DIR=self.anexos, BANCO_CHAVE=""), \
                mock.patch.dict(settings.DATABASES["default"], NAME=self.banco):
            def rodar():
                saida = io.StringIO()
                call_command("copia_de_seguranca", a_cada_dias=7, stdout=saida)
                return saida.getvalue()

            self.assertIn("cópia feita", rodar())  # ainda não havia
            self.assertEqual(rodar(), "")
            for dias, copia in ((6, False), (7, True)):
                quando = time.time() - dias * 86400
                os.utime(destino / BANCO, (quando, quando))
                self.assertEqual(dias_desde_a_ultima(destino), dias)
                self.assertEqual("cópia feita" in rodar(), copia, dias)
            self.assertEqual(dias_desde_a_ultima(destino), 0)
