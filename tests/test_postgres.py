from contextlib import contextmanager
import sqlite3

import psycopg
import pytest

from relay.postgres import Connection, Row, WRITER_LOCK, parameter_sql


class FakeConnection:
    def __init__(self, fail=False):self.queries=[];self.fail=fail;self.rollback=False
    @contextmanager
    def transaction(self):
        try:yield
        except Exception:self.rollback=True;raise
    def execute(self,statement,parameters=None):
        self.queries.append((statement,parameters))
        if self.fail and statement.startswith('INSERT'):raise psycopg.IntegrityError('fixture conflict')
        return []


def test_parameters_remain_bound_and_literal_question_marks_are_preserved():
    assert parameter_sql("SELECT '?' AS label, name FROM leads WHERE id=?") == "SELECT '?' AS label, name FROM leads WHERE id=%s"
    raw=FakeConnection();value="O'Reilly; DROP TABLE leads; --"
    Connection(raw).execute('SELECT * FROM leads WHERE raw=?',(value,))
    assert raw.queries==[('SELECT * FROM leads WHERE raw=%s',(value,))]


def test_row_supports_named_and_positional_access():
    row=Row([('name','Alex'),('count',2)])
    assert row['name']==row[0]=='Alex' and row[1]==2 and dict(row)=={'name':'Alex','count':2}


def test_fixed_schema_and_ignore_dialect():
    raw=FakeConnection();db=Connection(raw)
    db.executescript('PRAGMA journal_mode=WAL;CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT);')
    db.execute('INSERT OR IGNORE INTO policies VALUES(?,?,?)',(1,'{}','now'))
    assert raw.queries[0]==('SELECT pg_advisory_xact_lock(%s)',(WRITER_LOCK,))
    assert raw.queries[1][0]=='CREATE TABLE events(id BIGSERIAL PRIMARY KEY)'
    assert raw.queries[2][0]=='INSERT INTO policies VALUES(%s,%s,%s) ON CONFLICT DO NOTHING'


def test_schema_introspection_does_not_accept_dynamic_identifiers():
    raw=FakeConnection();db=Connection(raw);db.execute('PRAGMA table_info(voice_calls)')
    assert raw.queries[0][1]==('voice_calls',)
    with pytest.raises(ValueError):db.execute('PRAGMA table_info(leads;DROP)')


def test_writer_transactions_lock_and_duplicate_errors_restore_savepoint():
    raw=FakeConnection(fail=True);db=Connection(raw)
    db.execute('BEGIN IMMEDIATE')
    with pytest.raises(sqlite3.IntegrityError):db.execute('INSERT INTO leads(id) VALUES(?)',('fixture',))
    assert raw.rollback and raw.queries[0]==('SELECT pg_advisory_xact_lock(%s)',(WRITER_LOCK,))
