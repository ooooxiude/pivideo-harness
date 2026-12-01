import base64
import hashlib
from collections import defaultdict

from fastapi.testclient import TestClient
import pytest

from app.auth import hash_password, password_matches
from app.database import get_user_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


class FakeUserRepository:
    def __init__(self):
        self.users = {}
        self.closed = False
        self.updated_password = None

    def get_user_by_username(self, username):
        return self.users.get(username)

    def update_password(self, user_id, password_hash):
        self.updated_password = (user_id, password_hash)

    def close(self):
        self.closed = True


class FakeSessionStore:
    def __init__(self):
        self.failures = defaultdict(int)
        self.issued_to = None
        self.closed = False
        self.fail_on_lookup = False

    def login_attempt_allowed(self, username):
        if self.fail_on_lookup:
            raise RuntimeError("redis unavailable")
        return self.failures[username] < 8

    def record_login_failure(self, username):
        self.failures[username] += 1

    def clear_login_failures(self, username):
        self.failures.pop(username, None)

    def create_session(self, user_id):
        self.issued_to = user_id
        return "test-session-token"

    def close(self):
        self.closed = True


@pytest.fixture
def login_client():
    repository = FakeUserRepository()
    session_store = FakeSessionStore()
    app.dependency_overrides[get_user_repository] = lambda: lambda: repository
    app.dependency_overrides[get_session_store] = lambda: lambda: session_store
    try:
        yield TestClient(app, raise_server_exceptions=False), repository, session_store
    finally:
        app.dependency_overrides.clear()


def user(password):
    return {
        "id": 7,
        "username": "alice",
        "password": password,
        "nickname": "Alice",
        "avatar": None,
        "role": "USER",
    }


def test_login_rejects_blank_password_with_java_envelope():
    response = TestClient(app).post(
        "/user/login", json={"username": "alice", "password": ""}
    )

    assert response.status_code == 400
    assert response.json()["code"] == 40001
    assert response.json()["data"] is None


def test_login_accepts_java_pbkdf2_hash_and_returns_existing_user(login_client):
    client, repository, session_store = login_client
    repository.users["alice"] = user(hash_password("correct horse"))

    response = client.post(
        "/user/login", json={"username": " alice ", "password": "correct horse"}
    )

    assert response.status_code == 200
    assert response.json() == {
        "code": 0,
        "message": "success",
        "data": {
            "userInfo": {"id": 7, "username": "alice", "nickname": "Alice", "avatar": None, "role": "USER"},
            "token": "test-session-token",
        },
    }
    assert session_store.issued_to == 7
    assert repository.updated_password is None
    assert repository.closed and session_store.closed


def test_password_matches_hash_generated_by_java_pbkdf2():
    java_hash = "pbkdf2$210000$AAECAwQFBgcICQoLDA0ODw$g7Or7jtu66u5EEVQaTtxsxtf6AueLT83Aa38qIUJuFM"

    assert password_matches("中文pass7", java_hash)
    assert not password_matches("wrong", java_hash)


def test_password_matches_rejects_corrupted_iteration_count():
    malformed = "pbkdf2$" + "9" * 100 + "$AAECAwQFBgcICQoLDA0ODw$AAECAwQFBgcICQoLDA0ODw"

    assert not password_matches("password", malformed)


def test_login_accepts_short_legacy_password_and_upgrades_hash(login_client):
    client, repository, session_store = login_client
    repository.users["alice"] = user("old")

    response = client.post("/user/login", json={"username": "alice", "password": "old"})

    assert response.status_code == 200
    assert repository.updated_password[0] == 7
    assert password_matches("old", repository.updated_password[1])
    assert session_store.issued_to == 7


def test_login_wrong_password_counts_failures_then_limits(login_client):
    client, repository, session_store = login_client
    repository.users["alice"] = user("correct")

    for _ in range(8):
        response = client.post("/user/login", json={"username": "alice", "password": "wrong"})
        assert response.status_code == 401
        assert response.json() == {"code": 40100, "message": "账号或密码错误", "data": None}

    response = client.post("/user/login", json={"username": "alice", "password": "correct"})
    assert response.status_code == 429
    assert response.json() == {"code": 42900, "message": "登录尝试过于频繁，请稍后再试", "data": None}
    assert session_store.issued_to is None


def test_login_rejects_invalid_username_as_business_error(login_client):
    client, repository, session_store = login_client
    response = client.post("/user/login", json={"username": "a!", "password": "old"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请输入账号和密码", "data": None}
    assert session_store.issued_to is None


def test_login_redis_failure_is_hidden_in_envelope(login_client):
    client, repository, session_store = login_client
    session_store.fail_on_lookup = True
    response = client.post("/user/login", json={"username": "alice", "password": "old"})

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert session_store.closed


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.expiration = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value
        self.expiration[key] = ex

    def delete(self, key):
        self.values.pop(key, None)

    def incr(self, key):
        value = int(self.values.get(key, 0)) + 1
        self.values[key] = str(value)
        return value

    def expire(self, key, seconds):
        self.expiration[key] = seconds

    def close(self):
        pass


def test_redis_session_key_and_ttl_match_java_auth_service():
    store = object.__new__(RedisSessionStore)
    store.client = FakeRedis()

    token = store.create_session(7)
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    java_key = "auth:session:" + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

    assert len(token) == 43
    assert store.client.values[java_key] == "7"
    assert store.client.expiration[java_key] == 86_400


def test_redis_failure_counter_keeps_java_ten_minute_window():
    store = object.__new__(RedisSessionStore)
    store.client = FakeRedis()

    for _ in range(8):
        assert store.login_attempt_allowed("alice")
        store.record_login_failure("alice")

    assert store.client.values["auth:login-failures:alice"] == "8"
    assert store.client.expiration["auth:login-failures:alice"] == 600
    assert not store.login_attempt_allowed("alice")
