def test_account_readiness_is_scoped_and_redacts_dependency_errors(monkeypatch):
    from app import readiness
    monkeypatch.setattr(readiness, 'check_mysql', lambda: 'ok')
    monkeypatch.setattr(readiness, 'check_redis', lambda: 'ok')
    assert readiness.check_account_readiness() == {
        'scope': 'account-library', 'ready': True,
        'checks': [{'name': 'mysql', 'ready': True}, {'name': 'redis', 'ready': True}],
    }
    def broken():
        raise RuntimeError('fake-private-password')
    monkeypatch.setattr(readiness, 'check_redis', broken)
    result = readiness.check_account_readiness()
    assert result['ready'] is False
    assert result['checks'][1] == {'name': 'redis', 'ready': False}
    assert 'fake-private' not in str(result)


def test_readiness_route_has_the_existing_response_envelope(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.readiness import check_account_readiness
    expected = {'scope': 'account-library', 'ready': False, 'checks': [{'name': 'mysql', 'ready': False}, {'name': 'redis', 'ready': True}]}
    app.dependency_overrides[check_account_readiness] = lambda: expected
    try:
        response = TestClient(app).get('/health/ready')
        assert response.status_code == 200
        assert response.json() == {'code': 0, 'message': 'success', 'data': expected}
    finally:
        app.dependency_overrides.pop(check_account_readiness, None)
