import subprocess


def test_run_checks_reports_failures_without_exposing_secrets(capsys):
    from app.doctor import run_checks, render_results

    def fail():
        raise ValueError('http://user:secret@internal?token=hidden')

    checks = [('mysql', fail, True), ('pi', fail, False), ('redis', lambda: 'PING succeeded', True)]
    results = run_checks(checks)
    assert [item['status'] for item in results] == ['fail', 'warning', 'pass']
    render_results(results, as_json=True)
    output = capsys.readouterr().out
    assert 'secret' not in output and 'hidden' not in output and 'internal' not in output


def test_mysql_readiness_executes_only_select_and_closes(monkeypatch):
    from app import doctor

    class Cursor:
        def execute(self, sql):
            assert sql.startswith('SELECT ') and 'LIMIT 0' in sql
            statements.append(sql)
        def fetchall(self):
            return []
        def close(self):
            pass

    class Connection:
        def cursor(self):
            return Cursor()
        def close(self):
            closed.append(True)

    statements, closed = [], []
    monkeypatch.setattr(doctor, 'connect_mysql', Connection)
    assert doctor.check_mysql()
    assert len(statements) == 4
    assert closed == [True]


def test_tesseract_readiness_requires_both_chinese_and_english(monkeypatch):
    from app import doctor
    import pytest

    monkeypatch.setattr(doctor.subprocess, 'run', lambda *a, **kw: subprocess.CompletedProcess(a, 0, 'List of available languages (1):\neng\n', ''))
    with pytest.raises(doctor.ReadinessError, match='chi_sim'):
        doctor.check_tesseract()


def test_tesseract_readiness_accepts_installed_languages(monkeypatch):
    from app import doctor

    monkeypatch.setattr(doctor.subprocess, 'run', lambda *a, **kw: subprocess.CompletedProcess(a, 0, 'List of available languages (2):\neng\nchi_sim\n', ''))
    assert doctor.check_tesseract()


def test_rocketmq_check_queries_route_and_connects_broker_without_publishing(monkeypatch):
    from app import doctor

    calls = []
    class Publisher:
        def _route(self):
            calls.append('route')
            return {'brokerDatas': [{'brokerAddrs': {'0': '127.0.0.1:10911'}}]}, False

    class Connection:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    monkeypatch.setattr(doctor, 'RocketMQPublisher', Publisher)
    monkeypatch.setattr(doctor.socket, 'create_connection', lambda address, timeout: calls.append(address) or Connection())
    assert doctor.check_rocketmq()
    assert calls == ['route', ('127.0.0.1', 10911)]


def test_doctor_cli_returns_failure_for_required_checks(monkeypatch, capsys):
    from app import doctor

    def fail():
        raise RuntimeError('private token')
    monkeypatch.setattr(doctor, 'configured_checks', lambda: [('mysql', fail, True)])
    assert doctor.main(['--json']) == 1
    assert 'private token' not in capsys.readouterr().out


def test_missing_tesseract_has_actionable_sanitized_diagnostic(monkeypatch):
    from app import doctor

    def missing(*args, **kwargs):
        raise FileNotFoundError('private-path-containing-secret')
    monkeypatch.setattr(doctor.subprocess, 'run', missing)
    results = doctor.run_checks([('tesseract', doctor.check_tesseract, True)])
    assert results[0]['status'] == 'fail'
    assert 'OCR_COMMAND' in results[0]['detail']
    assert 'private-path' not in results[0]['detail']


def test_disabled_qdrant_performs_no_network_request(monkeypatch):
    from app import doctor
    import pytest

    monkeypatch.setenv('QDRANT_ENABLED', 'false')
    monkeypatch.setattr(doctor, 'urlopen', lambda *a, **kw: pytest.fail('Unexpected network call'))
    assert doctor.check_qdrant() == 'Disabled by configuration'


def test_minio_does_not_create_missing_bucket(monkeypatch):
    from app import doctor
    import minio
    import pytest

    class Client:
        def __init__(self, *args, **kwargs):
            pass
        def bucket_exists(self, bucket):
            return False

    monkeypatch.setattr(minio, 'Minio', Client)
    monkeypatch.setenv('MINIO_ACCESS_KEY', 'test')
    monkeypatch.setenv('MINIO_SECRET_KEY', 'test')
    with pytest.raises(doctor.ReadinessError, match='bucket is missing'):
        doctor.check_minio()
