import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session import RedisSessionStore, get_session_store


UPLOAD_ID = "1bd4f411-f4d2-4e4b-8b6e-07e032ae3bd2"
UPLOAD_KEY = f"upload:chunked:{UPLOAD_ID}"


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.hashes = {}
        self.sets = {}
        self.read_keys = []
        self.fail_read = False
        self.closed = False

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value

    def hgetall(self, key):
        self.read_keys.append(key)
        if self.fail_read:
            raise RuntimeError("Redis unavailable")
        return self.hashes.get(key, {}).copy()

    def smembers(self, key):
        self.read_keys.append(key)
        if self.fail_read:
            raise RuntimeError("Redis unavailable")
        return self.sets.get(key, set()).copy()

    def close(self):
        self.closed = True


@pytest.fixture
def status_client():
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


def get_status(client, token, upload_id=UPLOAD_ID):
    return client.get("/media/upload-status", params={"uploadId": upload_id},
                      headers={"Authorization": f"Bearer {token}"})


def test_upload_status_requires_login():
    response = TestClient(app).get(f"/media/upload-status?uploadId={UPLOAD_ID}")

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_upload_status_returns_sorted_java_part_indexes(status_client):
    client, redis, token = status_client
    redis.hashes[UPLOAD_KEY] = {"filename": "clip.mp4", "totalChunks": "4", "userId": "7"}
    redis.sets[UPLOAD_KEY + ":parts"] = {"3", "0", "2"}

    response = get_status(client, token)

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": [0, 2, 3]}
    assert redis.read_keys == [UPLOAD_KEY, UPLOAD_KEY + ":parts"]
    assert redis.closed


def test_upload_status_returns_empty_array_when_no_parts(status_client):
    client, redis, token = status_client
    redis.hashes[UPLOAD_KEY] = {"filename": "clip.mp4", "totalChunks": "4", "userId": "7"}

    response = get_status(client, token)

    assert response.status_code == 200
    assert response.json()["data"] == []


@pytest.mark.parametrize("upload_id", ["bad-id", "", "../other", uuid.UUID(UPLOAD_ID).hex])
def test_upload_status_rejects_invalid_id_before_redis(status_client, upload_id):
    client, redis, token = status_client

    response = get_status(client, token, upload_id)

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "invalid uploadId", "data": None}
    assert redis.read_keys == []


def test_upload_status_missing_parameter_is_bad_request(status_client):
    client, redis, token = status_client

    response = client.get("/media/upload-status", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert redis.read_keys == []


def test_upload_status_expired_metadata_is_bad_request(status_client):
    client, redis, token = status_client

    response = get_status(client, token)

    assert response.status_code == 400
    assert response.json() == {
        "code": 40000, "message": "uploadId does not exist or has expired", "data": None,
    }
    assert redis.read_keys == [UPLOAD_KEY]


def test_upload_status_rejects_other_user_before_reading_parts(status_client):
    client, redis, token = status_client
    redis.hashes[UPLOAD_KEY] = {"filename": "clip.mp4", "totalChunks": "4", "userId": "9"}

    response = get_status(client, token)

    assert response.status_code == 403
    assert response.json() == {"code": 40300, "message": "无权访问该上传任务", "data": None}
    assert redis.read_keys == [UPLOAD_KEY]


def test_upload_status_redis_failure_uses_server_error(status_client):
    client, redis, token = status_client
    redis.fail_read = True

    response = get_status(client, token)

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert redis.closed
