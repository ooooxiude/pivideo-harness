import re

import pytest


class SchemaConnection:
    def __init__(self, tables=None):
        self.tables = {key: set(value) for key, value in (tables or {}).items()}
        self.statements = []

    def cursor(self):
        return SchemaCursor(self)

    def commit(self):
        pass


class SchemaCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rows = []

    def execute(self, sql, params=None):
        self.connection.statements.append((sql, params))
        self.rows = []
        if 'information_schema.columns' in sql:
            self.rows = [(table, column) for table, columns in self.connection.tables.items() for column in columns]
        elif 'information_schema.statistics' in sql:
            self.rows = [('media_files', 'idx_media_content_hash')]
        elif sql.startswith('CREATE TABLE'):
            table = re.search(r'EXISTS\s+`?(\w+)', sql).group(1)
            columns = re.findall(r'^\s+(\w+)\s+(?:BIGINT|VARCHAR|LONGTEXT|TIMESTAMP|INT)', sql, re.M)
            self.connection.tables.setdefault(table, set(columns))
        elif sql.startswith('ALTER TABLE') and 'ADD COLUMN' in sql:
            table, column = re.search(r'ALTER TABLE (\w+) ADD COLUMN (\w+)', sql).groups()
            self.connection.tables[table].add(column)
        elif sql.startswith('SELECT') and 'LIMIT 0' in sql:
            table = re.search(r'FROM `(\w+)`', sql).group(1)
            assert table in self.connection.tables

    def fetchall(self):
        return self.rows

    def close(self):
        pass


def test_bootstrap_initializes_schema_twice_without_data_mutation():
    from app.bootstrap import initialize_schema

    connection = SchemaConnection()
    initialize_schema(connection)
    assert set(connection.tables) == {'users', 'media_files', 'agent_checkpoints', 'failed_analysis_tasks'}
    assert {'content_hash', 'transcript_text'} <= connection.tables['media_files']
    assert 'mode' in connection.tables['failed_analysis_tasks']
    first = len(connection.statements)
    initialize_schema(connection)
    rerun = [sql for sql, _ in connection.statements[first:]]
    assert not any(sql.startswith('ALTER') for sql in rerun)
    assert not any(re.match(r'\s*(INSERT|UPDATE|DELETE|DROP|TRUNCATE)', sql, re.I) for sql, _ in connection.statements)


def test_bootstrap_upgrades_legacy_columns_only():
    from app.bootstrap import initialize_schema

    connection = SchemaConnection()
    initialize_schema(connection)
    connection.tables['media_files'].remove('content_hash')
    connection.tables['failed_analysis_tasks'].remove('mode')
    connection.statements.clear()
    initialize_schema(connection)
    alters = [sql for sql, _ in connection.statements if sql.startswith('ALTER')]
    assert len(alters) == 2
    assert 'ADD COLUMN content_hash' in alters[0]
    assert "DEFAULT 'GENERAL'" in alters[1]


def test_bootstrap_refuses_incompatible_existing_table_before_any_ddl():
    from app.bootstrap import SchemaError, initialize_schema

    connection = SchemaConnection({'users': {'id', 'username'}})
    with pytest.raises(SchemaError, match='users'):
        initialize_schema(connection)
    assert not any(sql.startswith(('CREATE', 'ALTER')) for sql, _ in connection.statements)


def test_bootstrap_cli_hides_connection_exception(monkeypatch, capsys):
    from app import bootstrap

    def fail():
        raise RuntimeError('mysql://user:private-password@internal-db')

    monkeypatch.setattr(bootstrap, 'connect_for_bootstrap', fail)
    assert bootstrap.main([]) == 1
    output = capsys.readouterr()
    assert 'private-password' not in output.out + output.err
    assert 'bootstrap failed' in output.err.lower()


def test_bootstrap_creates_only_missing_database_and_quotes_identifier(monkeypatch):
    import mysql.connector
    from app import bootstrap

    calls = []

    class Cursor:
        def execute(self, sql):
            calls.append(sql)
        def close(self):
            pass

    class ServerConnection:
        def cursor(self):
            return Cursor()
        def close(self):
            calls.append('closed')

    ready_connection = object()
    attempts = iter([mysql.connector.Error(errno=1049), ready_connection])
    def connect():
        result = next(attempts)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(bootstrap, 'connect_mysql', connect)
    monkeypatch.setattr(mysql.connector, 'connect', lambda **kwargs: ServerConnection())
    monkeypatch.setenv('DB_URL', 'mysql://localhost/test`db')
    monkeypatch.setenv('DB_USERNAME', 'test')
    monkeypatch.setenv('DB_PASSWORD', 'test')
    assert bootstrap.connect_for_bootstrap() is ready_connection
    assert calls == ['CREATE DATABASE IF NOT EXISTS `test``db` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci', 'closed']


def test_bootstrap_never_retries_database_authentication_failure(monkeypatch):
    import mysql.connector
    from app import bootstrap

    def fail():
        raise mysql.connector.Error(errno=1045)
    monkeypatch.setattr(bootstrap, 'connect_mysql', fail)
    monkeypatch.setattr(mysql.connector, 'connect', lambda **kwargs: pytest.fail('Unexpected schema creation'))
    with pytest.raises(mysql.connector.Error):
        bootstrap.connect_for_bootstrap()


def test_bootstrap_close_error_does_not_expose_connection_secrets(monkeypatch, capsys):
    from app import bootstrap

    class Connection:
        def close(self):
            raise RuntimeError('private close error')

    monkeypatch.setattr(bootstrap, 'connect_for_bootstrap', Connection)
    monkeypatch.setattr(bootstrap, 'initialize_schema', lambda connection: None)
    assert bootstrap.main([]) == 0
    output = capsys.readouterr()
    assert 'private' not in output.out + output.err
