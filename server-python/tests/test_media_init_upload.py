import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session import RedisSessionStore, get_session_store


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.hashes = {}
        self.expirations = {}
        self.fail_hset = False
        self.closed = False

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value

    def hset(self, key, mapping):
        if self.fail_hset:
            raise RuntimeError("Redis unavailable")
        self.hashes[key] = mapping.copy()

    def expire(self, key, seconds):
        self.expirations[key] = seconds

    def close(self):
        self.closed = True


@pytest.fixture
def init_client():
    redis = FakeRedis()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, token
    finally:
        app.dependency_overrides.clear()


def test_init_upload_requires_login():
    response = TestClient(app).post("/media/init-upload?filename=video.mp4&totalChunks=2")

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_init_upload_creates_java_compatible_redis_metadata(init_client):
    client, redis, token = init_client

    response = client.post(
        "/media/init-upload", params={"filename": "folder\\Clip.MP4", "totalChunks": "2"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    upload_id = response.json()["data"]
    assert response.json() == {"code": 0, "message": "success", "data": upload_id}
    assert str(uuid.UUID(upload_id)) == upload_id
    key = f"upload:chunked:{upload_id}"
    assert redis.hashes[key] == {"filename": "Clip.MP4", "totalChunks": "2", "userId": "7"}
    assert redis.expirations[key] == 24 * 60 * 60
    assert redis.closed


def test_init_upload_generates_distinct_sessions(init_client):
    client, redis, token = init_client
    headers = {"Authorization": f"Bearer {token}"}

    first = client.post("/media/init-upload?filename=a.mp4&totalChunks=1", headers=headers)
    second = client.post("/media/init-upload?filename=a.mp4&totalChunks=1", headers=headers)

    assert first.status_code == second.status_code == 200
    assert first.json()["data"] != second.json()["data"]
    assert len(redis.hashes) == 2


def test_init_upload_accepts_form_parameters_like_spring_request_param(init_client):
    client, redis, token = init_client

    response = client.post("/media/init-upload", data={"filename": "form.mov", "totalChunks": "3"},
                           headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    key = f"upload:chunked:{response.json()['data']}"
    assert redis.hashes[key] == {"filename": "form.mov", "totalChunks": "3", "userId": "7"}


@pytest.mark.parametrize(("filename", "message"), [
    ("", "视频文件名不能为空"),
    ("movie.txt", "仅支持 MP4、MOV、MKV、AVI、WEBM 和 M4V 视频"),
    ("a" * 256 + ".mp4", "视频文件名无效或过长"),
])
def test_init_upload_rejects_bad_filename_before_redis(init_client, filename, message):
    client, redis, token = init_client

    response = client.post("/media/init-upload", params={"filename": filename, "totalChunks": 2},
                           headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": message, "data": None}
    assert redis.hashes == {}


@pytest.mark.parametrize("total_chunks", [0, -1, 411])
def test_init_upload_rejects_chunk_count_out_of_range(init_client, total_chunks):
    client, redis, token = init_client

    response = client.post("/media/init-upload", params={"filename": "video.mp4", "totalChunks": total_chunks},
                           headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {
        "code": 40000, "message": "totalChunks must be between 1 and 410", "data": None,
    }
    assert redis.hashes == {}


@pytest.mark.parametrize("params", [
    {"filename": "video.mp4"}, {"totalChunks": 2},
    {"filename": "video.mp4", "totalChunks": "abc"},
])
def test_init_upload_rejects_missing_or_malformed_query(init_client, params):
    client, redis, token = init_client

    response = client.post("/media/init-upload", params=params,
                           headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert redis.hashes == {}


def test_init_upload_redis_failure_returns_server_error(init_client):
    client, redis, token = init_client
    redis.fail_hset = True

    response = client.post("/media/init-upload?filename=video.mp4&totalChunks=2",
                           headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert redis.closed
