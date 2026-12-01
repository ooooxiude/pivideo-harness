from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.session import RedisSessionStore, get_session_store


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.deleted = []
        self.fail_on_delete = False

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value

    def delete(self, key):
        if self.fail_on_delete:
            raise RuntimeError("redis unavailable")
        self.deleted.append(key)
        self.values.pop(key, None)

    def close(self):
        pass


@pytest.fixture
def logout_client():
    redis = FakeRedis()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    try:
        yield TestClient(app, raise_server_exceptions=False), redis, make_store
    finally:
        app.dependency_overrides.clear()


def test_logout_requires_bearer_token_with_java_envelope():
    response = TestClient(app).post("/user/logout")

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_logout_revokes_session_and_rejects_reuse(logout_client):
    client, redis, make_store = logout_client
    token = make_store().create_session(7)
    key = next(iter(redis.values))
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post("/user/logout", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert key not in redis.values
    assert redis.deleted == [key]

    response = client.post("/user/logout", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "登录状态已失效", "data": None}
    assert redis.deleted == [key]


@pytest.mark.parametrize(
    ("authorization", "message"),
    [
        ("Basic abc", "请先登录"),
        ("Bearer short", "无效的登录凭证"),
        ("Bearer " + "x" * 43, "登录状态已失效"),
    ],
)
def test_logout_rejects_invalid_or_expired_token(logout_client, authorization, message):
    client, redis, _ = logout_client

    response = client.post("/user/logout", headers={"Authorization": authorization})

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": message, "data": None}
    assert redis.deleted == []


def test_logout_redis_failure_uses_server_error_envelope(logout_client):
    client, redis, make_store = logout_client
    token = make_store().create_session(7)
    redis.fail_on_delete = True

    response = client.post("/user/logout", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert len(redis.values) == 1
