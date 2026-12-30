"""
Backend do Django para o SQLite cifrado: o mesmo backend do SQLite, trocando o módulo `sqlite3` da biblioteca
padrão pelo `sqlcipher3` e aplicando a chave logo que a conexão abre. Ativado em config/settings.py quando há
BANCO_CHAVE no .env.
"""
import sqlite3
from collections.abc import Mapping
from itertools import tee

from django.core.exceptions import ImproperlyConfigured
from django.db.backends.sqlite3 import base as sqlite_base
from django.db.backends.sqlite3._functions import register as registrar_funcoes
from sqlcipher3 import dbapi2 as Database

from . import aplicar_chave, validar_chave

# Os mesmos conversores que o Django registra no sqlite3 da biblioteca padrão (cada módulo tem os seus)
Database.register_converter("bool", b"1".__eq__)
Database.register_converter("date", sqlite_base.decoder(sqlite_base.parse_date))
Database.register_converter("time", sqlite_base.decoder(sqlite_base.parse_time))
Database.register_converter("datetime", sqlite_base.decoder(sqlite_base.parse_datetime))
Database.register_converter("timestamp", sqlite_base.decoder(sqlite_base.parse_datetime))
Database.register_adapter(sqlite_base.decimal.Decimal, str)
Database.register_adapter(sqlite_base.datetime.date, sqlite_base.adapt_date)
Database.register_adapter(sqlite_base.datetime.datetime, sqlite_base.adapt_datetime)


class ConexaoCifrada(Database.Connection):
    """O sqlcipher3 não tem `getlimit`, que o Django usa para dividir consultas grandes: devolve os padrões do SQLite."""

    LIMITES = {sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER: 32766, sqlite3.SQLITE_LIMIT_COLUMN: 2000}

    def getlimit(self, categoria):
        return self.LIMITES[categoria]


class CursorCifrado(Database.Cursor):
    """Igual ao SQLiteCursorWrapper do Django ("%s" -> "?"), mas sobre o cursor do sqlcipher3."""

    convert_query = sqlite_base.SQLiteCursorWrapper.convert_query

    def execute(self, query, params=None):
        if params is None:
            return super().execute(query)
        nomes = list(params) if isinstance(params, Mapping) else None
        return super().execute(self.convert_query(query, param_names=nomes), params)

    def executemany(self, query, param_list):
        espiar, param_list = tee(iter(param_list))
        primeiro = next(espiar, None)
        nomes = list(primeiro) if primeiro and isinstance(primeiro, Mapping) else None
        return super().executemany(self.convert_query(query, param_names=nomes), param_list)


class DatabaseWrapper(sqlite_base.DatabaseWrapper):
    Database = Database

    def get_connection_params(self):
        parametros = super().get_connection_params()
        chave = parametros.pop("chave", "")
        if not chave:
            raise ImproperlyConfigured("O banco cifrado precisa da chave (OPTIONS['chave'], vinda da BANCO_CHAVE).")
        self.chave = validar_chave(chave)
        return parametros

    def get_new_connection(self, conn_params):
        conexao = aplicar_chave(Database.connect(**conn_params, factory=ConexaoCifrada), self.chave)  # a chave antes de tudo
        registrar_funcoes(conexao)
        conexao.execute("PRAGMA foreign_keys = ON")
        conexao.execute("PRAGMA legacy_alter_table = OFF")
        for comando in self.init_commands:
            if comando := comando.strip():
                conexao.execute(comando)
        return conexao

    def create_cursor(self, name=None):
        return self.connection.cursor(factory=CursorCifrado)
