"""Postgres implementation of the small repository connection contract.

Only the repository's fixed SQL statements are adapted; values stay parameterized.
Explicit SQLite writer transactions use a Postgres advisory transaction lock.
"""
from contextlib import contextmanager
import os
import re
import sqlite3

import psycopg

WRITER_LOCK = 7265619571


class Row(dict):
    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def rows(cursor):
    names = [column.name for column in cursor.description] if cursor.description else []
    return lambda values: Row(zip(names, values))


def parameter_sql(statement):
    # Preserve question marks inside SQL literals and quoted identifiers.
    return re.sub(r"('(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|\?)",
                  lambda match: '%s' if match[0] == '?' else match[0], statement)


class EmptyCursor:
    def __iter__(self): return iter(())
    def fetchone(self): return None
    def fetchall(self): return []


class Connection:
    def __init__(self, connection):
        self.raw = connection

    def execute(self, statement, parameters=()):
        statement = statement.strip().rstrip(';')
        if statement.upper().startswith('PRAGMA TABLE_INFO('):
            table = re.fullmatch(r'PRAGMA table_info\(([a-z_]+)\)', statement, re.I)
            if not table:
                raise ValueError('Unsupported repository schema query')
            return self.raw.execute('SELECT column_name AS name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s ORDER BY ordinal_position', (table[1],))
        if statement.upper().startswith('PRAGMA '):
            return EmptyCursor()
        if statement.upper() == 'BEGIN IMMEDIATE':
            return self.raw.execute('SELECT pg_advisory_xact_lock(%s)', (WRITER_LOCK,))
        statement = statement.replace('INTEGER PRIMARY KEY AUTOINCREMENT', 'BIGSERIAL PRIMARY KEY')
        if re.match(r'INSERT OR IGNORE\b', statement, re.I):
            statement = re.sub(r'INSERT OR IGNORE\b', 'INSERT', statement, count=1, flags=re.I) + ' ON CONFLICT DO NOTHING'
        statement = parameter_sql(statement)
        if statement.upper().startswith('INSERT '):
            # Unique conflicts are recoverable in Store.create. A savepoint keeps
            # the enclosing transaction usable for the existing duplicate lookup.
            try:
                with self.raw.transaction():
                    return self.raw.execute(statement, parameters or None)
            except psycopg.IntegrityError as error:
                raise sqlite3.IntegrityError('Repository integrity constraint failed') from error
        return self.raw.execute(statement, parameters or None)

    def executescript(self, script):
        self.raw.execute('SELECT pg_advisory_xact_lock(%s)', (WRITER_LOCK,))
        for statement in script.split(';'):
            if statement.strip():
                self.execute(statement)


@contextmanager
def connection(url):
    # Render internal connections support sslmode=require. Never log the URL.
    schema = os.getenv('RELAY_PG_SCHEMA', 'public')
    if not re.fullmatch(r'[a-z][a-z0-9_]{0,62}', schema):
        raise ValueError('Invalid repository schema name')
    with psycopg.connect(url, connect_timeout=10, sslmode='require', row_factory=rows,
                         options=f'-c statement_timeout=15000 -c lock_timeout=10000 -c search_path={schema}') as raw:
        with raw.transaction():
            yield Connection(raw)
