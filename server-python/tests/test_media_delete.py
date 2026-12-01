import json

import pytest
from fastapi.testclient import TestClient

from app.database import MysqlMediaRepository, get_media_repository
from app.main import app
from app.media_delete import QdrantMediaCleaner, get_vector_cleaner
from app.session import RedisSessionStore, get_session_store
from app.storage import MinioSourceResolver, get_source_resolver


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.hashes = {}
        self.sets = {}
        self.deleted = []
        self.fail_delete = False

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value

    def hget(self, key, field):
        return self.hashes.get(key, {}).get(field)

    def smembers(self, key):
        return self.sets.get(key, set())

    def delete(self, *keys):
        if self.fail_delete:
            raise RuntimeError("Redis unavailable")
        self.deleted.extend(keys)
        for key in keys:
            self.values.pop(key, None)
            self.hashes.pop(key, None)
            self.sets.pop(key, None)

    def close(self):
        pass


class FakeRepository:
    def __init__(self):
        self.row = None
        self.events = []
        self.context_payload = None
        self.fail_delete = False
        self.closed = False

    def get_by_id(self, media_id):
        self.events.append(("read", media_id))
        return self.row

    def delete_owned(self, media_id, user_id):
        self.events.append(("delete", media_id, user_id))
        if self.fail_delete:
            raise RuntimeError("database unavailable")

    def get_context_payload(self, media_id):
        self.events.append(("context", media_id))
        return self.context_payload

    def delete_checkpoints(self, media_id):
        self.events.append(("checkpoints", media_id))

    def close(self):
        self.closed = True


class FakeStorage:
    def __init__(self):
        self.removed = []
        self.fail = False
        self.resolver = MinioSourceResolver(
            endpoint="http://localhost:9000", bucket="media", client=object()
        )

    def is_managed_file(self, source, prefix=None):
        return self.resolver.is_managed_file(source, prefix)

    def remove_file(self, source):
        if self.fail:
            raise RuntimeError("MinIO unavailable")
        if self.is_managed_file(source):
            self.removed.append(source)


class FakeVectors:
    def __init__(self):
        self.deleted = []

    def delete_media(self, media_id):
        self.deleted.append(media_id)


@pytest.fixture
def deletion_client():
    redis = FakeRedis()
    repository = FakeRepository()
    storage = FakeStorage()
    vectors = FakeVectors()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    app.dependency_overrides[get_source_resolver] = lambda: lambda: storage
    app.dependency_overrides[get_vector_cleaner] = lambda: lambda: vectors
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), repository, redis, storage, vectors, token
    finally:
        app.dependency_overrides.clear()


def test_delete_requires_login():
    response = TestClient(app).delete("/media/delete?id=1")

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


@pytest.mark.parametrize("path", ["/media/delete", "/media/delete?id=abc"])
def test_delete_rejects_missing_or_bad_id(deletion_client, path):
    client, repository, _, _, _, token = deletion_client

    response = client.delete(path, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert repository.events == []


@pytest.mark.parametrize(
    ("row", "status", "code", "message"),
    [
        (None, 404, 40400, "文件不存在"),
        ({"user_id": 9, "file_path": "http://localhost:9000/media/private.mp4"},
         403, 40300, "无权访问该文件"),
    ],
)
def test_delete_checks_ownership_before_mutation(deletion_client, row, status, code, message):
    client, repository, redis, storage, vectors, token = deletion_client
    repository.row = row

    response = client.delete("/media/delete?id=8", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == status
    assert response.json() == {"code": code, "message": message, "data": None}
    assert repository.events == [("read", 8)]
    assert repository.closed
    assert redis.deleted == []
    assert storage.removed == []
    assert vectors.deleted == []


def test_delete_cleans_java_runtime_artifacts_and_invalidates_list(deletion_client):
    client, repository, redis, storage, vectors, token = deletion_client
    video = "http://localhost:9000/media/videos/one.mp4"
    frame = "http://localhost:9000/media/evidence-frames/frame.jpg"
    repository.row = {"user_id": 7, "file_path": video}
    repository.context_payload = json.dumps({"segments": [{"evidenceFrames": [
        frame, frame, "https://external.test/frame.jpg",
        "http://localhost:9000/media/videos/other.mp4",
    ]}]})
    redis.values.update({
        "media:md5:8": "hash",
        "transcription:active:8": "1",
        "transcription:state:8": "running",
        "agent:trace:task:8:goal": "trace-1",
        "agent:trace:trace-1": "trace data",
        "media:list:v3:user:7:generation": "old-generation",
        "media:list:v3:user:7:old-generation": "cached list",
    })
    redis.sets["agent:checkpoint:8:goals"] = {"agent:checkpoint:8:goal:digest"}
    redis.sets["agent:trace:task:8:goals"] = {"agent:trace:task:8:goal"}

    response = client.delete("/media/delete?id=8", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert repository.events == [
        ("read", 8), ("delete", 8, 7), ("context", 8), ("checkpoints", 8)
    ]
    assert repository.closed
    assert storage.removed == [video, frame]
    assert vectors.deleted == [8]
    assert set(redis.deleted) >= {
        "media:md5:8", "transcription:active:8", "transcription:state:8",
        "agent:checkpoint:8", "agent:feedback:8", "agent:checkpoint:8:goals",
        "agent:checkpoint:8:goal:digest", "agent:trace:task:8:goals",
        "agent:trace:task:8:goal", "agent:trace:trace-1",
        "media:list:v3:user:7:old-generation",
    }
    assert redis.values["media:list:v3:user:7:generation"] != "old-generation"


def test_cleanup_failure_does_not_hide_success_or_skip_vectors(deletion_client):
    client, repository, redis, storage, vectors, token = deletion_client
    repository.row = {"user_id": 7, "file_path": "http://localhost:9000/media/one.mp4"}
    repository.context_payload = '{bad json'
    storage.fail = True
    redis.fail_delete = True

    response = client.delete("/media/delete?id=8", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": None}
    assert ("delete", 8, 7) in repository.events
    assert ("checkpoints", 8) in repository.events
    assert vectors.deleted == [8]
    assert redis.values["media:list:v3:user:7:generation"]


def test_database_delete_failure_stops_cleanup(deletion_client):
    client, repository, redis, storage, vectors, token = deletion_client
    repository.row = {"user_id": 7, "file_path": "http://localhost:9000/media/one.mp4"}
    repository.fail_delete = True

    response = client.delete("/media/delete?id=8", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert repository.events == [("read", 8), ("delete", 8, 7)]
    assert repository.closed
    assert redis.deleted == []
    assert storage.removed == []
    assert vectors.deleted == []


class FakeCursor:
    def __init__(self, rowcount=1):
        self.rowcount = rowcount
        self.query = None
        self.parameters = None
        self.closed = False

    def execute(self, query, parameters):
        self.query = query
        self.parameters = parameters

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, rowcount=1):
        self.result_cursor = FakeCursor(rowcount)
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self.result_cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def test_repository_delete_is_parameterized_and_owner_scoped():
    repository = object.__new__(MysqlMediaRepository)
    repository.connection = FakeConnection()

    repository.delete_owned(8, 7)

    cursor = repository.connection.result_cursor
    assert cursor.query == "DELETE FROM media_files WHERE id = %s AND user_id = %s"
    assert cursor.parameters == (8, 7)
    assert cursor.closed
    assert repository.connection.commits == 1


def test_repository_does_not_commit_when_owner_scoped_delete_finds_no_row():
    from app.media import MediaAccessError

    repository = object.__new__(MysqlMediaRepository)
    repository.connection = FakeConnection(rowcount=0)

    with pytest.raises(MediaAccessError) as error:
        repository.delete_owned(8, 7)

    assert error.value.status_code == 404
    assert repository.connection.commits == 0
    assert repository.connection.rollbacks >= 1


def test_storage_only_removes_managed_bucket_objects():
    class Client:
        def __init__(self):
            self.calls = []

        def remove_object(self, bucket, name):
            self.calls.append((bucket, name))

    client = Client()
    storage = MinioSourceResolver(endpoint="http://localhost:9000", bucket="media", client=client)

    storage.remove_file("https://external.test/other.mp4")
    storage.remove_file("http://localhost:9000/media/videos/one%20two.mp4")

    assert client.calls == [("media", "videos/one two.mp4")]
    with pytest.raises(ValueError):
        storage.remove_file("http://localhost:9000/media/%2e%2e/secret.mp4")


def test_qdrant_delete_uses_same_filter_as_java(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self):
            return b'{}'

    seen = {}

    def fake_open(request, timeout):
        seen.update(url=request.full_url, method=request.get_method(),
                    body=json.loads(request.data), timeout=timeout)
        return Response()

    monkeypatch.setenv("QDRANT_ENABLED", "true")
    monkeypatch.setenv("QDRANT_URL", "http://localhost:6333")
    monkeypatch.setenv("QDRANT_COLLECTION", "video_chunks")
    monkeypatch.setattr("app.media_delete.urlopen", fake_open)

    QdrantMediaCleaner().delete_media(8)

    assert seen == {
        "url": "http://localhost:6333/collections/video_chunks/points/delete?wait=true",
        "method": "POST",
        "body": {"filter": {"must": [{"key": "mediaId", "match": {"value": 8}}]}},
        "timeout": 10,
    }
