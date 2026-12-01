import hashlib
from datetime import datetime
from io import BytesIO

import pytest
from fastapi.testclient import TestClient

from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store
from app.storage import MinioSourceResolver, get_source_resolver


UPLOAD_ID = "1bd4f411-f4d2-4e4b-8b6e-07e032ae3bd2"
UPLOAD_KEY = f"upload:chunked:{UPLOAD_ID}"
PARTS_KEY = UPLOAD_KEY + ":parts"
RECEIPT_KEY = UPLOAD_KEY + ":completed"
LOCK_KEY = f"lock:upload:merge:{UPLOAD_ID}"


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.hashes = {UPLOAD_KEY: {"filename": "movie.mp4", "totalChunks": "2", "userId": "7"}}
        self.sets = {PARTS_KEY: {"0", "1"}}
        self.ttls = {}
        self.fail_receipt = False
        self.closed = False
        self.lock_events = []

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        if self.fail_receipt and key == RECEIPT_KEY:
            raise RuntimeError("Redis unavailable")
        self.values[key] = value
        if ex is not None:
            self.ttls[key] = ex

    def hgetall(self, key):
        return self.hashes.get(key, {}).copy()

    def smembers(self, key):
        return self.sets.get(key, set()).copy()

    def expire(self, key, seconds):
        self.ttls[key] = seconds

    def delete(self, key):
        self.values.pop(key, None)

    def eval(self, script, numkeys, key, *args):
        assert numkeys == 1
        if "-- acquire merge lock" in script:
            self.lock_events.append("acquire")
            if key in self.hashes or key in self.values:
                return 0
            self.hashes[key] = {args[0]: "1"}
            self.ttls[key] = int(args[1]) / 1000
            return 1
        if "-- renew merge lock" in script:
            self.lock_events.append("renew")
            if key not in self.hashes or args[0] not in self.hashes[key]:
                return 0
            self.ttls[key] = int(args[1]) / 1000
            return 1
        if "-- release merge lock" in script:
            self.lock_events.append("release")
            if key in self.hashes and args[0] in self.hashes[key]:
                del self.hashes[key]
                self.ttls.pop(key, None)
                return 1
            return 0
        raise AssertionError("unexpected lock script")

    def close(self):
        self.closed = True


class FakeRepository:
    def __init__(self):
        self.row = None
        self.created = []
        self.read_ids = []
        self.fail_create = False
        self.closed = False

    def create_media(self, filename, file_path, user_id, content_hash):
        self.created.append((filename, file_path, user_id, content_hash))
        if self.fail_create:
            raise RuntimeError("database unavailable")
        self.row = {
            "id": 42, "user_id": user_id, "file_path": file_path, "filename": filename,
            "status": "COMPLETED", "cover_url": None,
            "upload_time": datetime(2026, 10, 28, 13, 0),
        }
        return self.row

    def get_by_id(self, media_id):
        self.read_ids.append(media_id)
        return self.row

    def close(self):
        self.closed = True


class FakeStorage:
    def __init__(self):
        self.parts = {
            f"chunk-uploads/{UPLOAD_ID}/part-0": b"hello ",
            f"chunk-uploads/{UPLOAD_ID}/part-1": b"world",
        }
        self.copied = []
        self.uploaded = []
        self.removed_objects = []
        self.removed_files = []
        self.fail_copy = False
        self.fail_cleanup_index = None

    def copy_object_to(self, name, output):
        self.copied.append(name)
        if self.fail_copy:
            raise RuntimeError("MinIO unavailable")
        output.write(self.parts[name])

    def upload_local_file(self, path):
        self.uploaded.append((path, path.read_bytes()))
        return "http://localhost:9000/media/merged.mp4"

    def remove_object(self, name):
        self.removed_objects.append(name)
        if self.fail_cleanup_index is not None and name.endswith(f"part-{self.fail_cleanup_index}"):
            raise RuntimeError("MinIO cleanup unavailable")

    def remove_file(self, url):
        self.removed_files.append(url)


@pytest.fixture
def completion_client():
    redis = FakeRedis()
    repository = FakeRepository()
    storage = FakeStorage()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    app.dependency_overrides[get_source_resolver] = lambda: lambda: storage
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, repository, storage, token
    finally:
        app.dependency_overrides.clear()


def complete(client, token, upload_id=UPLOAD_ID):
    return client.post("/media/complete-upload", params={"uploadId": upload_id},
                       headers={"Authorization": f"Bearer {token}"})


def test_complete_upload_requires_login():
    response = TestClient(app).post(f"/media/complete-upload?uploadId={UPLOAD_ID}")

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_complete_upload_requires_upload_id(completion_client):
    client, redis, repository, storage, token = completion_client

    response = client.post("/media/complete-upload", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert repository.created == []
    assert storage.copied == []


def test_complete_upload_accepts_form_upload_id(completion_client):
    client, _, repository, _, token = completion_client

    response = client.post("/media/complete-upload", data={"uploadId": UPLOAD_ID},
                           headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert len(repository.created) == 1


def test_complete_upload_merges_saves_receipt_and_cleans_chunks(completion_client):
    client, redis, repository, storage, token = completion_client

    response = complete(client, token)

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {
        "id": 42, "filename": "movie.mp4", "status": "COMPLETED",
        "coverUrl": None, "uploadTime": "2026-10-28T13:00:00",
    }}
    assert storage.copied == [f"chunk-uploads/{UPLOAD_ID}/part-{i}" for i in range(2)]
    assert len(storage.uploaded) == 1
    assert storage.uploaded[0][1] == b"hello world"
    assert not storage.uploaded[0][0].exists()
    assert repository.created == [(
        "movie.mp4", "http://localhost:9000/media/merged.mp4", 7,
        hashlib.md5(b"hello world").hexdigest(),
    )]
    assert redis.values[RECEIPT_KEY] == "42"
    assert redis.ttls[RECEIPT_KEY] == 25 * 60 * 60
    assert redis.ttls[UPLOAD_KEY] == redis.ttls[PARTS_KEY] == 24 * 60 * 60
    assert storage.removed_objects == storage.copied
    assert redis.hashes[UPLOAD_KEY]["userId"] == "7"
    assert redis.sets[PARTS_KEY] == {"0", "1"}
    assert redis.lock_events[0] == "acquire"
    assert redis.lock_events[-1] == "release"
    assert LOCK_KEY not in redis.hashes
    assert repository.closed and redis.closed


def test_complete_upload_retry_returns_receipt_without_duplicate_write(completion_client):
    client, redis, repository, storage, token = completion_client
    first = complete(client, token)
    redis.hashes.pop(UPLOAD_KEY)
    redis.sets.pop(PARTS_KEY)

    second = complete(client, token)

    assert first.status_code == second.status_code == 200
    assert second.json() == first.json()
    assert len(repository.created) == 1
    assert len(storage.uploaded) == 1
    assert len(storage.copied) == 2
    assert repository.read_ids == [42]


def test_complete_upload_receipt_checks_media_owner(completion_client):
    client, redis, repository, storage, token = completion_client
    redis.values[RECEIPT_KEY] = "42"
    repository.row = {
        "id": 42, "user_id": 9, "file_path": "http://localhost:9000/media/video.mp4",
        "filename": "movie.mp4", "status": "COMPLETED", "cover_url": None,
        "upload_time": datetime(2026, 10, 28, 13, 0),
    }

    response = complete(client, token)

    assert response.status_code == 403
    assert response.json() == {"code": 40300, "message": "无权访问该文件", "data": None}
    assert storage.copied == []
    assert repository.created == []


def test_complete_upload_incomplete_parts_returns_conflict(completion_client):
    client, redis, repository, storage, token = completion_client
    redis.sets[PARTS_KEY] = {"0"}

    response = complete(client, token)

    assert response.status_code == 409
    assert response.json() == {
        "code": 40900, "message": "分片尚未全部上传完成（已传 1/2）", "data": None,
    }
    assert repository.created == []
    assert storage.copied == []
    assert redis.lock_events == ["acquire", "release"]


def test_complete_upload_busy_java_lock_returns_conflict(completion_client):
    client, redis, repository, storage, token = completion_client
    redis.hashes[LOCK_KEY] = {"java-client:thread": "1"}

    response = complete(client, token)

    assert response.status_code == 409
    assert response.json() == {
        "code": 40900, "message": "该上传任务正在合并中，请稍后重试", "data": None,
    }
    assert repository.created == []
    assert storage.copied == []
    assert redis.hashes[LOCK_KEY] == {"java-client:thread": "1"}


def test_complete_upload_rejects_bad_or_expired_id(completion_client):
    client, redis, _, storage, token = completion_client

    invalid = complete(client, token, "not-a-uuid")
    redis.hashes.pop(UPLOAD_KEY)
    expired = complete(client, token)

    assert invalid.status_code == expired.status_code == 400
    assert invalid.json()["message"] == "invalid uploadId"
    assert expired.json()["message"] == "uploadId does not exist or has expired"
    assert storage.copied == []


def test_complete_upload_rejects_other_users_task(completion_client):
    client, redis, _, storage, token = completion_client
    redis.hashes[UPLOAD_KEY]["userId"] = "9"

    response = complete(client, token)

    assert response.status_code == 403
    assert response.json() == {"code": 40300, "message": "无权访问该上传任务", "data": None}
    assert storage.copied == []


def test_complete_upload_missing_part_object_releases_lock_and_temp_file(completion_client):
    client, redis, repository, storage, token = completion_client
    storage.fail_copy = True

    response = complete(client, token)

    assert response.status_code == 500
    assert repository.created == []
    assert storage.uploaded == []
    assert redis.lock_events[-1] == "release"
    assert LOCK_KEY not in redis.hashes


def test_complete_upload_database_failure_removes_final_object(completion_client):
    client, redis, repository, storage, token = completion_client
    repository.fail_create = True

    response = complete(client, token)

    assert response.status_code == 500
    assert storage.removed_files == ["http://localhost:9000/media/merged.mp4"]
    assert not storage.uploaded[0][0].exists()
    assert RECEIPT_KEY not in redis.values
    assert LOCK_KEY not in redis.hashes


def test_complete_upload_cleanup_failure_keeps_receipt_and_success(completion_client):
    client, redis, repository, storage, token = completion_client
    storage.fail_cleanup_index = 0

    response = complete(client, token)

    assert response.status_code == 200
    assert redis.values[RECEIPT_KEY] == "42"
    assert storage.removed_objects == [f"chunk-uploads/{UPLOAD_ID}/part-{i}" for i in range(2)]
    assert len(repository.created) == 1


def test_complete_upload_invalid_receipt_is_removed_before_fresh_merge(completion_client):
    client, redis, repository, storage, token = completion_client
    redis.values[RECEIPT_KEY] = "not-a-media-id"

    response = complete(client, token)

    assert response.status_code == 200
    assert redis.values[RECEIPT_KEY] == "42"
    assert len(repository.created) == 1
    assert len(storage.uploaded) == 1


def test_minio_copy_object_streams_and_closes_response():
    class Response(BytesIO):
        def __init__(self):
            super().__init__(b"chunk contents")
            self.released = False

        def release_conn(self):
            self.released = True

    class Client:
        def __init__(self):
            self.response = Response()
            self.requested = None

        def get_object(self, bucket, name):
            self.requested = (bucket, name)
            return self.response

    client = Client()
    storage = MinioSourceResolver(endpoint="http://localhost:9000", bucket="media", client=client)
    output = BytesIO()

    storage.copy_object_to(f"chunk-uploads/{UPLOAD_ID}/part-0", output)

    assert output.getvalue() == b"chunk contents"
    assert client.requested == ("media", f"chunk-uploads/{UPLOAD_ID}/part-0")
    assert client.response.closed
    assert client.response.released
