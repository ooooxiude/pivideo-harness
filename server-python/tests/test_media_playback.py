from datetime import timedelta

from fastapi.testclient import TestClient
import pytest

from app.database import MysqlMediaRepository, get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store
from app.storage import MinioSourceResolver, get_source_resolver


class FakeRedis:
    def __init__(self):
        self.values = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value

    def close(self):
        pass


class FakeMediaRepository:
    def __init__(self):
        self.row = None
        self.requested_id = None
        self.closed = False

    def get_by_id(self, media_id):
        self.requested_id = media_id
        return self.row

    def close(self):
        self.closed = True


class FakeResolver:
    def __init__(self):
        self.source = None
        self.fail = False

    def readable_source(self, source):
        self.source = source
        if self.fail:
            raise RuntimeError("MinIO unavailable")
        return source


@pytest.fixture
def playback_client():
    redis = FakeRedis()
    repository = FakeMediaRepository()
    resolver = FakeResolver()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    app.dependency_overrides[get_source_resolver] = lambda: lambda: resolver
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), repository, resolver, token
    finally:
        app.dependency_overrides.clear()


def test_playback_requires_login():
    response = TestClient(app).get("/media/playback?id=1")

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


@pytest.mark.parametrize("path", ["/media/playback", "/media/playback?id=abc"])
def test_playback_rejects_missing_or_bad_id(playback_client, path):
    client, repository, resolver, token = playback_client

    response = client.get(path, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert resolver.source is None


def test_playback_returns_not_found_before_signing(playback_client):
    client, repository, resolver, token = playback_client

    response = client.get("/media/playback?id=8", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 404
    assert response.json() == {"code": 40400, "message": "文件不存在", "data": None}
    assert repository.requested_id == 8
    assert repository.closed
    assert resolver.source is None


def test_playback_rejects_other_users_media_before_signing(playback_client):
    client, repository, resolver, token = playback_client
    repository.row = {"user_id": 9, "file_path": "http://localhost:9000/media/private.mp4"}

    response = client.get("/media/playback?id=8", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert response.json() == {"code": 40300, "message": "无权访问该文件", "data": None}
    assert resolver.source is None


def test_playback_returns_external_source_unchanged(playback_client):
    client, repository, resolver, token = playback_client
    source = "https://example.test/video.mp4?x=1"
    repository.row = {"user_id": 7, "file_path": source}

    response = client.get("/media/playback?id=8", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": source}
    assert resolver.source == source
    assert repository.closed


def test_playback_signing_failure_uses_server_error_envelope(playback_client):
    client, repository, resolver, token = playback_client
    repository.row = {"user_id": 7, "file_path": "http://localhost:9000/media/video.mp4"}
    resolver.fail = True

    response = client.get("/media/playback?id=8", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert repository.closed


class FakeMinioClient:
    def __init__(self):
        self.call = None
        self.fail = False

    def presigned_get_object(self, bucket, object_name, expires):
        self.call = (bucket, object_name, expires)
        if self.fail:
            raise RuntimeError("signing failed")
        return "http://localhost:9000/media/signed.mp4?X-Amz-Expires=3600"


def test_managed_source_gets_one_hour_presigned_url():
    client = FakeMinioClient()
    resolver = MinioSourceResolver(endpoint="http://localhost:9000/", bucket="media", client=client)

    result = resolver.readable_source("http://localhost:9000/media/videos/test.mp4")

    assert result == "http://localhost:9000/media/signed.mp4?X-Amz-Expires=3600"
    assert client.call == ("media", "videos/test.mp4", timedelta(hours=1))


def test_non_managed_source_skips_minio_client():
    client = FakeMinioClient()
    resolver = MinioSourceResolver(endpoint="http://localhost:9000", bucket="media", client=client)

    assert resolver.readable_source("https://example.test/video.mp4") == "https://example.test/video.mp4"
    assert client.call is None


def test_managed_source_rejects_parent_directory():
    client = FakeMinioClient()
    resolver = MinioSourceResolver(endpoint="http://localhost:9000", bucket="media", client=client)

    with pytest.raises(ValueError, match="invalid MinIO object name"):
        resolver.readable_source("http://localhost:9000/media/videos/%2e%2e/secret.mp4")
    assert client.call is None


class FakeCursor:
    def __init__(self):
        self.query = None
        self.parameters = None
        self.closed = False

    def execute(self, query, parameters):
        self.query = query
        self.parameters = parameters

    def fetchone(self):
        return {"user_id": 7, "file_path": "https://example.test/video.mp4"}

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self):
        self.result_cursor = FakeCursor()

    def cursor(self, dictionary=False):
        assert dictionary
        return self.result_cursor


def test_playback_repository_reads_media_by_parameterized_id():
    connection = FakeConnection()
    repository = object.__new__(MysqlMediaRepository)
    repository.connection = connection

    assert repository.get_by_id(8)["user_id"] == 7

    cursor = connection.result_cursor
    assert "FROM media_files WHERE id = %s LIMIT 1" in cursor.query
    assert cursor.parameters == (8,)
    assert cursor.closed
