import base64
import hashlib

from fastapi.testclient import TestClient
import pytest

from app.auth import DuplicateUserError
from app.database import get_user_repository
from app.main import app


class FakeUserRepository:
    def __init__(self):
        self.users = {}
        self.race_on_create = False
        self.fail_on_lookup = False
        self.closed = False

    def username_exists(self, username):
        if self.fail_on_lookup:
            raise RuntimeError("database unavailable")
        return username in self.users

    def create_user(self, username, password_hash, nickname):
        if self.race_on_create:
            raise DuplicateUserError("该账号已存在")
        user_id = len(self.users) + 1
        self.users[username] = (user_id, password_hash, nickname)
        return user_id

    def close(self):
        self.closed = True


@pytest.fixture
def registration():
    repository = FakeUserRepository()
    app.dependency_overrides[get_user_repository] = lambda: lambda: repository
    try:
        yield TestClient(app, raise_server_exceptions=False), repository
    finally:
        app.dependency_overrides.clear()


def test_register_rejects_short_password_with_java_envelope(registration):
    client, repository = registration
    response = client.post(
        "/user/register",
        json={"username": "alice", "password": "short", "nickname": "Alice"},
    )

    assert response.status_code == 400
    assert response.json()["code"] == 40001
    assert response.json()["data"] is None
    assert "password" in response.json()["message"]
    assert repository.users == {}


def test_register_creates_compatible_password_hash_and_returns_user_without_token(registration):
    client, repository = registration
    response = client.post(
        "/user/register",
        json={"username": "  alice  ", "password": "correct horse", "nickname": " Alice "},
    )

    assert response.status_code == 200
    assert response.json() == {
        "code": 0,
        "message": "success",
        "data": {
            "userInfo": {
                "id": 1,
                "username": "alice",
                "nickname": "Alice",
                "avatar": None,
                "role": "USER",
            },
            "token": None,
        },
    }
    _, stored_hash, _ = repository.users["alice"]
    prefix, rounds, salt_text, hash_text = stored_hash.split("$")
    salt = base64.b64decode(salt_text + "==")
    derived = base64.b64decode(hash_text + "==")
    assert prefix == "pbkdf2"
    assert rounds == "210000"
    assert len(salt) == 16
    assert derived == hashlib.pbkdf2_hmac("sha256", b"correct horse", salt, 210_000, 32)


def test_register_duplicate_username_returns_conflict(registration):
    client, repository = registration
    repository.users["alice"] = (1, "old-hash", "Alice")
    response = client.post(
        "/user/register",
        json={"username": "alice", "password": "correct horse"},
    )

    assert response.status_code == 409
    assert response.json() == {"code": 40900, "message": "该账号已存在", "data": None}


def test_register_duplicate_insert_race_returns_conflict(registration):
    client, repository = registration
    repository.race_on_create = True
    response = client.post(
        "/user/register",
        json={"username": "alice", "password": "correct horse"},
    )

    assert response.status_code == 409
    assert response.json()["code"] == 40900


def test_register_database_error_is_hidden_in_envelope(registration):
    client, repository = registration
    repository.fail_on_lookup = True
    response = client.post(
        "/user/register",
        json={"username": "alice", "password": "correct horse"},
    )

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert repository.closed


def test_register_rejects_wrong_method_with_java_envelope():
    response = TestClient(app).get("/user/register")

    assert response.status_code == 405
    assert response.json() == {"code": 40000, "message": "请求方法不被支持", "data": None}
