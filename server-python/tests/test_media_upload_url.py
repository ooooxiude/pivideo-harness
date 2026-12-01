import hashlib
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.database import MysqlMediaRepository, get_media_repository
from app.main import app
from app.media_ingest import VideoUrlDownloader, get_video_downloader
from app.session import RedisSessionStore, get_session_store
from app.storage import MinioSourceResolver, get_source_resolver


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.deleted = []
        self.fail_cache = False

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        if self.fail_cache and not key.startswith("auth:session:"):
            raise RuntimeError("Redis unavailable")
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
        self.closed = False
        self.fail = False

    def create_media(self, filename, file_path, user_id, content_hash):
        self.created = (filename, file_path, user_id, content_hash)
        if self.fail:
            raise RuntimeError("DB unavailable")
        return {
            "id": 42, "filename": filename, "status": "COMPLETED",
            "cover_url": None, "upload_time": datetime(2026, 10, 28, 12, 30, 0),
        }

    def close(self):
        self.closed = True


class FakeStorage:
    def __init__(self):
        self.uploaded = None
        self.removed = []

    def upload_local_file(self, path):
        self.uploaded = path
        return "http://localhost:9000/media/new.mp4"

    def remove_file(self, url):
        self.removed.append(url)


class FakeDownloader:
    def __init__(self, tmp_path):
        self.path = tmp_path / "downloaded.mp4"
        self.path.write_bytes(b"sample video")
        self.url = None
        self.fail = False

    def download(self, url):
        self.url = url
        if self.fail:
            raise RuntimeError("download failed")
        return self.path


@pytest.fixture
def upload_client(tmp_path):
    redis = FakeRedis()
    repository = FakeRepository()
    storage = FakeStorage()
    downloader = FakeDownloader(tmp_path)

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    app.dependency_overrides[get_source_resolver] = lambda: lambda: storage
    app.dependency_overrides[get_video_downloader] = lambda: lambda: downloader
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), repository, redis, storage, downloader, token
    finally:
        app.dependency_overrides.clear()


def post_url(client, token, url):
    return client.post("/media/upload-url", data={"url": url},
                       headers={"Authorization": f"Bearer {token}"})


def test_upload_url_requires_login():
    response = TestClient(app).post("/media/upload-url", data={"url": "https://example.org/video"})

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


def test_upload_url_downloads_uploads_and_saves_summary(upload_client):
    client, repository, redis, storage, downloader, token = upload_client
    redis.values["media:list:v3:user:7:generation"] = "old"
    redis.values["media:list:v3:user:7:old"] = "cached"

    response = post_url(client, token, "https://example.org/video")

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {
        "id": 42, "filename": "WEB_downloaded.mp4", "status": "COMPLETED",
        "coverUrl": None, "uploadTime": "2026-10-28T12:30:00",
    }}
    assert downloader.url == "https://example.org/video"
    assert storage.uploaded == downloader.path
    assert repository.created == (
        "WEB_downloaded.mp4", "http://localhost:9000/media/new.mp4", 7,
        hashlib.md5(b"sample video").hexdigest(),
    )
    assert not downloader.path.exists()
    assert repository.closed
    assert redis.values["media:md5:42"] == hashlib.md5(b"sample video").hexdigest()
    assert redis.values["media:list:v3:user:7:generation"] != "old"
    assert "media:list:v3:user:7:old" in redis.deleted


@pytest.mark.parametrize(("data", "message"), [({}, "请求参数不合法"), ({"url": "  "}, "视频链接不能为空")])
def test_upload_url_rejects_missing_or_blank_url_before_download(upload_client, data, message):
    client, repository, _, storage, downloader, token = upload_client

    response = client.post("/media/upload-url", data=data,
                           headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": message, "data": None}
    assert downloader.url is None
    assert storage.uploaded is None
    assert repository.created is None


def test_upload_url_removes_minio_object_if_database_write_fails(upload_client):
    client, repository, _, storage, downloader, token = upload_client
    repository.fail = True

    response = post_url(client, token, "https://example.org/video")

    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert storage.removed == ["http://localhost:9000/media/new.mp4"]
    assert not downloader.path.exists()
    assert repository.closed


def test_upload_url_cache_failure_does_not_undo_saved_media(upload_client):
    client, repository, redis, storage, downloader, token = upload_client
    redis.fail_cache = True

    response = post_url(client, token, "https://example.org/video")

    assert response.status_code == 200
    assert repository.created is not None
    assert storage.removed == []
    assert not downloader.path.exists()


def test_download_failure_still_closes_repository(upload_client):
    client, repository, _, storage, downloader, token = upload_client
    downloader.fail = True

    response = post_url(client, token, "https://example.org/video")

    assert response.status_code == 500
    assert repository.closed
    assert storage.uploaded is None


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "http://127.0.0.1/video", "http://169.254.169.254/latest",
    "http://10.0.0.1/video", "http://192.168.1.1/video", "http://[::1]/video",
    "http://100.64.0.1/video", "http://240.0.0.1/video", " https://example.org/video",
    "https://example.org/a b", "https://example.org/video\n",
])
def test_downloader_rejects_nonpublic_urls_before_process(url, monkeypatch):
    monkeypatch.setattr("app.media_ingest.subprocess.run", lambda *args, **kwargs: pytest.fail("process started"))

    with pytest.raises(ValueError):
        VideoUrlDownloader().download(url)


def test_downloader_rejects_host_whose_dns_has_private_address(monkeypatch):
    monkeypatch.setattr("app.media_ingest.socket.getaddrinfo", lambda *args, **kwargs: [
        (None, None, None, None, ("8.8.8.8", 0)),
        (None, None, None, None, ("10.1.2.3", 0)),
    ])

    with pytest.raises(ValueError, match="不允许访问本机、内网或保留网段地址"):
        VideoUrlDownloader().validate_public_http_url("https://example.org/video")


def test_downloader_passes_url_as_single_process_argument(monkeypatch, tmp_path):
    import subprocess
    import sys

    seen = {}
    monkeypatch.setattr("app.media_ingest.socket.getaddrinfo", lambda *args, **kwargs: [
        (None, None, None, None, ("8.8.8.8", 0)),
    ])

    def fake_run(command, **kwargs):
        seen["command"] = command
        seen["timeout"] = kwargs["timeout"]
        output = command[command.index("-o") + 1]
        from pathlib import Path
        Path(output).write_bytes(b"video")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("app.media_ingest.subprocess.run", fake_run)
    monkeypatch.setattr("app.media_ingest.shutil.which", lambda _: None)
    monkeypatch.setenv("YTDLP_PATH", "yt-dlp")

    downloader = VideoUrlDownloader(temp_dir=tmp_path)
    path = downloader.download("https://example.org/video?a=1&b=2")

    assert seen["command"][-1] == "https://example.org/video?a=1&b=2"
    assert seen["command"][:3] == [sys.executable, "-m", "yt_dlp"]
    assert "--no-playlist" in seen["command"]
    assert seen["timeout"] == 30 * 60
    assert path.read_bytes() == b"video"
    path.unlink()


def test_storage_upload_uses_new_mp4_object_name(tmp_path):
    class Client:
        def __init__(self):
            self.call = None

        def put_object(self, bucket, name, stream, size, content_type):
            self.call = (bucket, name, stream.read(), size, content_type)

    client = Client()
    storage = MinioSourceResolver(endpoint="http://localhost:9000", bucket="media", client=client)
    path = tmp_path / "source.mp4"
    path.write_bytes(b"video")

    url = storage.upload_local_file(path)

    assert url.startswith("http://localhost:9000/media/")
    assert url.endswith(".mp4")
    assert client.call[0] == "media"
    assert client.call[2:] == (b"video", 5, "video/mp4")


def test_repository_insert_uses_parameterized_values_and_commits():
    class Cursor:
        lastrowid = 42

        def execute(self, query, parameters):
            self.query = query
            self.parameters = parameters

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.result_cursor = Cursor()
            self.commits = 0

        def cursor(self):
            return self.result_cursor

        def commit(self):
            self.commits += 1

    repository = object.__new__(MysqlMediaRepository)
    repository.connection = Connection()

    row = repository.create_media("WEB_video.mp4", "http://localhost:9000/media/x.mp4", 7, "abc")

    cursor = repository.connection.result_cursor
    assert "INSERT INTO media_files" in cursor.query
    assert cursor.parameters[:4] == ("WEB_video.mp4", "http://localhost:9000/media/x.mp4", 7, "abc")
    assert repository.connection.commits == 1
    assert row["id"] == 42
    assert cursor.closed
