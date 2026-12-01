from fastapi.testclient import TestClient


def test_lifespan_starts_and_stops_python_analysis_worker(monkeypatch):
    from app import main
    events = []

    class Worker:
        def start(self): events.append('start')
        def shutdown(self): events.append('stop')

    monkeypatch.setattr(main, 'create_analysis_worker', Worker, raising=False)
    with TestClient(main.app) as client:
        assert client.get('/health').json()['data'] == 'UP'
        assert events == ['start']
    assert events == ['start', 'stop']


def test_disabled_worker_does_not_connect_to_external_services(monkeypatch):
    from app.analysis_worker import create_analysis_worker
    monkeypatch.setenv('ANALYSIS_WORKER_ENABLED', 'false')
    assert create_analysis_worker() is None
