from io import BytesIO

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient

from app.chunk_upload import ChunkUploadService
from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store
from app.storage import MinioSourceResolver, get_source_resolver


UPLOAD_ID = "1bd4f411-f4d2-4e4b-8b6e-07e032ae3bd2"
UPLOAD_KEY = f"upload:chunked:{UPLOAD_ID}"


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.hashes = {UPLOAD_KEY: {"filename": "sample.mp4", "totalChunks": "2", "userId": "7"}}
        self.sets = {}
        self.expirations = {}
        self.events = []
        self.fail_sadd = False
        self.closed = False

    def get(self, key):
        self.events.append(("get", key))
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value

    def hgetall(self, key):
        self.events.append(("hgetall", key))
        return self.hashes.get(key, {}).copy()

    def sadd(self, key, value):
        self.events.append(("sadd", key, value))
        if self.fail_sadd:
            raise RuntimeError("Redis unavailable")
        self.sets.setdefault(key, set()).add(value)

    def smembers(self, key):
        return self.sets.get(key, set()).copy()

    def expire(self, key, seconds):
        self.events.append(("expire", key, seconds))
        self.expirations[key] = seconds

    def delete(self, key):
        self.events.append(("delete", key))
        self.values.pop(key, None)

    def close(self):
        self.closed = True


class FakeRepository:
    def __init__(self):
        self.row = None
        self.read_ids = []
        self.closed = False

    def get_by_id(self, media_id):
        self.read_ids.append(media_id)
        return self.row

    def close(self):
        self.closed = True


class FakeStorage:
    def __init__(self):
        self.uploaded = []
        self.fail = False

    def upload_object(self, name, stream, size, content_type):
        if self.fail:
            raise RuntimeError("MinIO unavailable")
        self.uploaded.append((name, stream.read(), size, content_type))


@pytest.fixture
def chunk_client():
    redis = FakeRedis()
    repository = FakeRepository()
    storage = FakeStorage()
    repository_calls = []

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    def make_repository():
        repository_calls.append(True)
        return repository

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: make_repository
    app.dependency_overrides[get_source_resolver] = lambda: lambda: storage
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, repository, repository_calls, storage, token
    finally:
        app.dependency_overrides.clear()


def post_chunk(client, token, data=None, content=b"chunk data"):
    fields = {"uploadId": UPLOAD_ID, "chunkIndex": "1", "totalChunks": "2"}
    if data is not None:
        fields.update(data)
    return client.post("/media/upload-chunk", data=fields,
                       files={"file": ("blob", content, "video/mp4")},
                       headers={"Authorization": f"Bearer {token}"})


def test_upload_chunk_requires_login():
    response = TestClient(app).post("/media/upload-chunk", data={
        "uploadId": UPLOAD_ID, "chunkIndex": "0", "totalChunks": "2",
    }, files={"file": ("blob", b"data")})

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_upload_chunk_writes_java_object_and_redis_index(chunk_client):
    client, redis, repository, repository_calls, storage, token = chunk_client

    response = post_chunk(client, token)

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert storage.uploaded == [(
        f"chunk-uploads/{UPLOAD_ID}/part-1", b"chunk data", 10, "application/octet-stream"
    )]
    assert redis.sets[UPLOAD_KEY + ":parts"] == {"1"}
    assert redis.expirations == {UPLOAD_KEY: 86400, UPLOAD_KEY + ":parts": 86400}
    assert repository_calls == []
    assert redis.closed


def test_upload_chunk_duplicate_retry_overwrites_same_object_and_keeps_set_index(chunk_client):
    client, redis, _, _, storage, token = chunk_client

    first = post_chunk(client, token)
    second = post_chunk(client, token)

    assert first.status_code == second.status_code == 200
    assert [call[0] for call in storage.uploaded] == [
        f"chunk-uploads/{UPLOAD_ID}/part-1", f"chunk-uploads/{UPLOAD_ID}/part-1"
    ]
    assert redis.sets[UPLOAD_KEY + ":parts"] == {"1"}


def test_uploaded_chunk_is_visible_to_status_endpoint(chunk_client):
    client, _, _, _, _, token = chunk_client

    assert post_chunk(client, token).status_code == 200
    status = client.get(f"/media/upload-status?uploadId={UPLOAD_ID}",
                        headers={"Authorization": f"Bearer {token}"})

    assert status.status_code == 200
    assert status.json() == {"code": 0, "message": "success", "data": [1]}


def test_upload_chunk_accepts_query_metadata_with_multipart_file(chunk_client):
    client, redis, _, _, storage, token = chunk_client

    response = client.post(
        "/media/upload-chunk",
        params={"uploadId": UPLOAD_ID, "chunkIndex": 0, "totalChunks": 2},
        files={"file": ("blob", b"abc")},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert storage.uploaded[0][0] == f"chunk-uploads/{UPLOAD_ID}/part-0"
    assert redis.sets[UPLOAD_KEY + ":parts"] == {"0"}


def test_upload_chunk_empty_file_precedes_upload_lookup(chunk_client):
    client, redis, _, _, storage, token = chunk_client

    response = post_chunk(client, token, content=b"")

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "chunk is empty", "data": None}
    assert storage.uploaded == []
    assert ("hgetall", UPLOAD_KEY) not in redis.events


def test_upload_chunk_rejects_more_than_five_megabytes_before_lookup(chunk_client):
    _, redis, repository, _, storage, _ = chunk_client
    file = UploadFile(file=BytesIO(b"small"), filename="blob", size=5 * 1024 * 1024 + 1)

    with pytest.raises(ValueError, match="chunk size cannot exceed 5MB"):
        ChunkUploadService(redis, storage, lambda: repository).upload_chunk(
            UPLOAD_ID, 0, 2, file, 7
        )

    assert storage.uploaded == []
    assert ("hgetall", UPLOAD_KEY) not in redis.events


@pytest.mark.parametrize(("data", "message"), [
    ({"uploadId": "bad-id"}, "invalid uploadId"),
    ({"chunkIndex": "2"}, "invalid chunk index or totalChunks"),
    ({"chunkIndex": "-1"}, "invalid chunk index or totalChunks"),
    ({"totalChunks": "3"}, "invalid chunk index or totalChunks"),
])
def test_upload_chunk_rejects_invalid_parameters_without_storage(chunk_client, data, message):
    client, redis, _, _, storage, token = chunk_client

    response = post_chunk(client, token, data=data)

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": message, "data": None}
    assert storage.uploaded == []
    assert redis.sets == {}


def test_upload_chunk_rejects_expired_or_foreign_session(chunk_client):
    client, redis, _, _, storage, token = chunk_client
    redis.hashes.clear()

    expired = post_chunk(client, token)
    redis.hashes[UPLOAD_KEY] = {"filename": "sample.mp4", "totalChunks": "2", "userId": "9"}
    foreign = post_chunk(client, token)

    assert expired.status_code == 400
    assert expired.json()["message"] == "uploadId does not exist or has expired"
    assert foreign.status_code == 403
    assert foreign.json() == {"code": 40300, "message": "无权访问该上传任务", "data": None}
    assert storage.uploaded == []


def test_late_retry_after_completion_skips_storage_and_index_changes(chunk_client):
    client, redis, repository, repository_calls, storage, token = chunk_client
    redis.values[UPLOAD_KEY + ":completed"] = "42"
    repository.row = {"user_id": 7, "file_path": "http://localhost:9000/media/video.mp4"}

    response = post_chunk(client, token)

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert repository_calls == [True]
    assert repository.read_ids == [42]
    assert repository.closed
    assert storage.uploaded == []
    assert redis.sets == {}
    assert redis.expirations == {}


def test_completed_receipt_still_checks_media_ownership(chunk_client):
    client, redis, repository, _, storage, token = chunk_client
    redis.values[UPLOAD_KEY + ":completed"] = "42"
    repository.row = {"user_id": 9, "file_path": "http://localhost:9000/media/video.mp4"}

    response = post_chunk(client, token)

    assert response.status_code == 403
    assert response.json() == {"code": 40300, "message": "无权访问该文件", "data": None}
    assert repository.closed
    assert storage.uploaded == []


def test_completed_receipt_with_deleted_media_returns_not_found(chunk_client):
    client, redis, repository, _, storage, token = chunk_client
    redis.values[UPLOAD_KEY + ":completed"] = "42"

    response = post_chunk(client, token)

    assert response.status_code == 404
    assert response.json() == {"code": 40400, "message": "文件不存在", "data": None}
    assert repository.closed
    assert storage.uploaded == []


def test_bad_completed_receipt_is_removed_then_chunk_uploads(chunk_client):
    client, redis, repository, repository_calls, storage, token = chunk_client
    redis.values[UPLOAD_KEY + ":completed"] = "not-an-id"

    response = post_chunk(client, token)

    assert response.status_code == 200
    assert ("delete", UPLOAD_KEY + ":completed") in redis.events
    assert repository_calls == []
    assert len(storage.uploaded) == 1


def test_storage_failure_does_not_mark_part_uploaded(chunk_client):
    client, redis, _, _, storage, token = chunk_client
    storage.fail = True

    response = post_chunk(client, token)

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert redis.sets == {}
    assert redis.expirations == {}


def test_redis_index_failure_returns_error_for_safe_retry(chunk_client):
    client, redis, _, _, storage, token = chunk_client
    redis.fail_sadd = True

    response = post_chunk(client, token)

    assert response.status_code == 500
    assert len(storage.uploaded) == 1
    assert redis.sets == {}
    assert redis.expirations == {}


def test_minio_upload_object_uses_fixed_name_and_content_type():
    class Client:
        def __init__(self):
            self.calls = []

        def put_object(self, bucket, name, stream, size, content_type):
            self.calls.append((bucket, name, stream.read(), size, content_type))

    minio = Client()
    storage = MinioSourceResolver(endpoint="http://localhost:9000", bucket="media", client=minio)

    storage.upload_object(f"chunk-uploads/{UPLOAD_ID}/part-1", BytesIO(b"abc"), 3,
                          "application/octet-stream")

    assert minio.calls == [(
        "media", f"chunk-uploads/{UPLOAD_ID}/part-1", b"abc", 3, "application/octet-stream"
    )]
    with pytest.raises(ValueError):
        storage.upload_object("../bad", BytesIO(b"abc"), 3, "application/octet-stream")
