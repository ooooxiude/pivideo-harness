from datetime import datetime

from fastapi.testclient import TestClient
import pytest

from app.database import MysqlMediaRepository, get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


class FakeRedis:
    def __init__(self):
        self.values = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value

    def delete(self, key):
        self.values.pop(key, None)

    def close(self):
        pass


class FakeMediaRepository:
    def __init__(self):
        self.requested_user_id = None
        self.rows = []
        self.closed = False
        self.fail = False

    def list_by_user(self, user_id):
        self.requested_user_id = user_id
        if self.fail:
            raise RuntimeError("database unavailable")
        return self.rows

    def close(self):
        self.closed = True


@pytest.fixture
def media_client():
    redis = FakeRedis()
    repository = FakeMediaRepository()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    try:
        yield TestClient(app, raise_server_exceptions=False), repository, make_store
    finally:
        app.dependency_overrides.clear()


def test_media_list_requires_login():
    response = TestClient(app).get("/media/list")

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_media_list_returns_java_summary_for_authenticated_user(media_client):
    client, repository, make_store = media_client
    token = make_store().create_session(7)
    repository.rows = [
        {
            "id": 12,
            "filename": "video.mp4",
            "status": "COMPLETED",
            "cover_url": None,
            "upload_time": datetime(2026, 10, 28, 13, 14, 15, 120000),
        },
        {
            "id": 4,
            "filename": "older.mp4",
            "status": "PROCESSING",
            "cover_url": "https://example.test/cover.jpg",
            "upload_time": datetime(2026, 10, 27, 9, 0, 0),
        },
    ]

    response = client.get("/media/list?_t=123", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {
        "code": 0,
        "message": "success",
        "data": [
            {
                "id": 12,
                "filename": "video.mp4",
                "status": "COMPLETED",
                "coverUrl": None,
                "uploadTime": "2026-10-28T13:14:15.120",
            },
            {
                "id": 4,
                "filename": "older.mp4",
                "status": "PROCESSING",
                "coverUrl": "https://example.test/cover.jpg",
                "uploadTime": "2026-10-27T09:00:00",
            },
        ],
    }
    assert repository.requested_user_id == 7
    assert repository.closed


def test_media_list_empty_and_logout_revokes_access(media_client):
    client, repository, make_store = media_client
    token = make_store().create_session(7)
    headers = {"Authorization": f"Bearer {token}"}

    response = client.get("/media/list", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"] == []

    assert client.post("/user/logout", headers=headers).status_code == 200
    response = client.get("/media/list", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "登录状态已失效", "data": None}


def test_media_list_database_failure_is_enveloped(media_client):
    client, repository, make_store = media_client
    repository.fail = True
    token = make_store().create_session(7)

    response = client.get("/media/list", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert repository.closed


class FakeCursor:
    def __init__(self):
        self.query = None
        self.parameters = None
        self.closed = False

    def execute(self, query, parameters):
        self.query = query
        self.parameters = parameters

    def fetchall(self):
        return []

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self):
        self.result_cursor = FakeCursor()

    def cursor(self, dictionary=False):
        assert dictionary
        return self.result_cursor


def test_media_repository_filters_by_user_and_orders_newest_first():
    connection = FakeConnection()
    repository = object.__new__(MysqlMediaRepository)
    repository.connection = connection

    assert repository.list_by_user(7) == []

    cursor = connection.result_cursor
    assert "WHERE user_id = %s ORDER BY id DESC" in cursor.query
    assert cursor.parameters == (7,)
    assert cursor.closed
