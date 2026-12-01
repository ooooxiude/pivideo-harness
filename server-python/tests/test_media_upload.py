import hashlib
from datetime import datetime
from io import BytesIO

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient

from app.database import get_media_repository
from app.main import app
from app.media_ingest import MAX_UPLOAD_BYTES, MediaFileIngestService, MediaUploadTooLarge
from app.session import RedisSessionStore, get_session_store
from app.storage import MinioSourceResolver, get_source_resolver


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.deleted = []

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value

    def delete(self, *keys):
        self.deleted.extend(keys)
        for key in keys:
            self.values.pop(key, None)

    def close(self):
        pass


class FakeRepository:
    def __init__(self):
        self.created = None
        self.fail = False
        self.closed = False

    def create_media(self, filename, file_path, user_id, content_hash):
        self.created = (filename, file_path, user_id, content_hash)
        if self.fail:
            raise RuntimeError("database unavailable")
        return {
            "id": 42, "filename": filename, "status": "COMPLETED",
            "cover_url": None, "upload_time": datetime(2026, 10, 28, 13, 0),
        }

    def close(self):
        self.closed = True


class FakeStorage:
    def __init__(self):
        self.uploaded = None
        self.removed = []

    def upload_file(self, filename, stream, size, content_type):
        self.uploaded = (filename, stream.read(), size, content_type)
        return "http://localhost:9000/media/new.mp4"

    def remove_file(self, url):
        self.removed.append(url)


@pytest.fixture
def upload_client():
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
        yield TestClient(app, raise_server_exceptions=False), repository, redis, storage, token
    finally:
        app.dependency_overrides.clear()


def post_file(client, token, filename="clip.mp4", content=b"sample video", mime="video/mp4"):
    return client.post(
        "/media/upload", files={"file": (filename, content, mime)},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_upload_requires_login():
    response = TestClient(app).post(
        "/media/upload", files={"file": ("clip.mp4", b"video", "video/mp4")}
    )

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_upload_saves_file_and_returns_summary(upload_client):
    client, repository, redis, storage, token = upload_client
    redis.values["media:list:v3:user:7:generation"] = "old"
    redis.values["media:list:v3:user:7:old"] = "cached"

    response = post_file(client, token, "folder\\Clip.MP4", b"sample video", "video/mp4")

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {
        "id": 42, "filename": "Clip.MP4", "status": "COMPLETED",
        "coverUrl": None, "uploadTime": "2026-10-28T13:00:00",
    }}
    assert storage.uploaded == ("Clip.MP4", b"sample video", 12, "video/mp4")
    assert repository.created == (
        "Clip.MP4", "http://localhost:9000/media/new.mp4", 7,
        hashlib.md5(b"sample video").hexdigest(),
    )
    assert repository.closed
    assert redis.values["media:md5:42"] == hashlib.md5(b"sample video").hexdigest()
    assert redis.values["media:list:v3:user:7:generation"] != "old"
    assert "media:list:v3:user:7:old" in redis.deleted


def test_upload_rejects_missing_file(upload_client):
    client, repository, _, storage, token = upload_client

    response = client.post("/media/upload", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert repository.created is None
    assert storage.uploaded is None


def test_upload_rejects_empty_file(upload_client):
    client, repository, _, storage, token = upload_client

    response = post_file(client, token, content=b"")

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "上传文件不能为空", "data": None}
    assert repository.created is None
    assert storage.uploaded is None


@pytest.mark.parametrize("filename", ["clip.txt", "video.mp4.exe", " ", "a" * 256 + ".mp4"])
def test_upload_rejects_invalid_filename_before_minio(upload_client, filename):
    client, repository, _, storage, token = upload_client

    response = post_file(client, token, filename)

    assert response.status_code == 400
    assert response.json()["code"] == 40000
    assert repository.created is None
    assert storage.uploaded is None


def test_upload_database_failure_removes_minio_object(upload_client):
    client, repository, _, storage, token = upload_client
    repository.fail = True

    response = post_file(client, token)

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert storage.removed == ["http://localhost:9000/media/new.mp4"]
    assert repository.closed


def test_upload_rejects_more_than_java_file_limit_before_storage():
    repository = FakeRepository()
    storage = FakeStorage()
    file = UploadFile(filename="video.mp4", file=BytesIO(b"video"), size=MAX_UPLOAD_BYTES + 1)

    with pytest.raises(MediaUploadTooLarge):
        MediaFileIngestService(repository, FakeRedis(), storage).ingest(file, 7)

    assert storage.uploaded is None
    assert repository.created is None


def test_storage_upload_uses_uuid_suffix_and_preserves_mime():
    class Client:
        def __init__(self):
            self.call = None

        def put_object(self, bucket, name, stream, size, content_type):
            self.call = (bucket, name, stream.read(), size, content_type)

    client = Client()
    storage = MinioSourceResolver(endpoint="http://localhost:9000", bucket="media", client=client)

    url = storage.upload_file("Clip.MP4", BytesIO(b"video"), 5, "video/custom")

    assert url.startswith("http://localhost:9000/media/")
    assert url.endswith(".mp4")
    assert client.call[2:] == (b"video", 5, "video/custom")
