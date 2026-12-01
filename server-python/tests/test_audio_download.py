import asyncio
from pathlib import Path
import subprocess

import pytest
from fastapi.testclient import TestClient

from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store
from app.storage import get_source_resolver


MP3 = b"ID3" + b"audio-data" * 9000


@pytest.fixture
def download_client(tmp_path):
    from app.audio_export import get_audio_exporter

    class Repository:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "filename": "课程 01.mp4",
                        "file_path": "http://minio/media/video.mp4"}
            self.closed = False

        def get_by_id(self, media_id):
            return self.row

        def close(self):
            self.closed = True

    class Redis:
        def __init__(self):
            self.values = {}

        def set(self, key, value, ex=None):
            self.values[key] = value

        def get(self, key):
            return self.values.get(key)

        def close(self):
            pass

    class Resolver:
        def __init__(self):
            self.sources = []

        def readable_source(self, source):
            assert repository.closed, "database must close before MinIO/ffmpeg work"
            self.sources.append(source)
            return "http://minio/media/video.mp4?signed=test"

    class Exporter:
        def __init__(self):
            self.inputs = []
            self.path = tmp_path / "download.mp3"
            self.failure = None

        def export_mp3(self, source):
            self.inputs.append(source)
            if self.failure:
                raise self.failure
            self.path.write_bytes(MP3)
            return self.path

    repository, redis, resolver, exporter = Repository(), Redis(), Resolver(), Exporter()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    app.dependency_overrides[get_source_resolver] = lambda: lambda: resolver
    app.dependency_overrides[get_audio_exporter] = lambda: lambda: exporter
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), repository, resolver, exporter, token
    finally:
        app.dependency_overrides.clear()


def download(context, **params):
    client, *_, token = context
    return client.get("/analysis/download", params={"id": 8, **params}, headers={"Authorization": f"Bearer {token}"})


def test_audio_download_requires_login():
    response = TestClient(app).get("/analysis/download?id=8")
    assert response.status_code == 401


def test_audio_download_returns_mp3_bytes_java_filename_and_removes_temporary_file(download_client):
    _, repository, resolver, exporter, _ = download_client
    response = download(download_client)
    assert response.status_code == 200 and response.content == MP3
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.headers["content-disposition"] == "attachment; filename*=UTF-8''%E8%AF%BE%E7%A8%8B+01.mp3"
    assert resolver.sources == ["http://minio/media/video.mp4"]
    assert exporter.inputs == ["http://minio/media/video.mp4?signed=test"]
    assert not exporter.path.exists() and repository.closed


@pytest.mark.parametrize("filename,encoded", [
    (None, "audio.mp3"), ("", ".mp3"), ("lesson", "lesson.mp3"),
    ("lesson.part.MOV", "lesson.part.mp3"), ("a+b.mp4", "a%2Bb.mp3"),
    ("trailing.", "trailing..mp3"), ("new\r\nline.mp4", "new%0D%0Aline.mp3"),
])
def test_audio_download_preserves_java_filename_rules(download_client, filename, encoded):
    _, repository, _, _, _ = download_client
    repository.row["filename"] = filename
    response = download(download_client)
    assert response.status_code == 200
    assert response.headers["content-disposition"] == "attachment; filename*=UTF-8''" + encoded


@pytest.mark.parametrize("row,status", [(None, 404), ({"user_id": 9, "file_path": "private"}, 403)])
def test_audio_download_checks_owner_before_signing_or_exporting(download_client, row, status):
    _, repository, resolver, exporter, _ = download_client
    repository.row = row
    assert download(download_client).status_code == status
    assert resolver.sources == exporter.inputs == [] and repository.closed


@pytest.mark.parametrize("params", [{}, {"id": "bad"}, {"id": 2**63}])
def test_audio_download_rejects_missing_or_bad_id(download_client, params):
    client, _, resolver, exporter, token = download_client
    response = client.get("/analysis/download", params=params, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert resolver.sources == exporter.inputs == []


def test_audio_export_failure_returns_json_before_audio_headers(download_client):
    _, _, _, exporter, _ = download_client
    exporter.failure = RuntimeError("音频转换失败")
    response = download(download_client)
    assert response.status_code == 500 and response.headers["content-type"].startswith("application/json")
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert not exporter.path.exists()


@pytest.fixture
def conversion(tmp_path, monkeypatch):
    from app.audio_export import AudioExporter

    monkeypatch.setenv("FFMPEG_DIR", "")
    exporter = AudioExporter(temp_dir=tmp_path)
    calls = []

    def convert(command, **kwargs):
        calls.append((command, kwargs))
        Path(command[-1]).write_bytes(MP3)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("app.audio_export.subprocess.run", convert)
    return exporter, calls, tmp_path


def test_audio_export_uses_ffmpeg_mp3_quality_flags_without_a_shell(conversion):
    exporter, calls, _ = conversion
    path = exporter.export_mp3("https://source.test/video.mp4?signed=token")
    assert path.read_bytes() == MP3
    command, kwargs = calls[0]
    assert command[0] == "ffmpeg" and command[-1] == str(path)
    assert command[command.index("-i") + 1] == "https://source.test/video.mp4?signed=token"
    assert "-vn" in command
    assert command[command.index("-acodec") + 1] == "libmp3lame"
    assert command[command.index("-q:a") + 1] == "2"
    assert kwargs["timeout"] == 900 and kwargs.get("shell", False) is False
    assert kwargs["stdout"] == subprocess.DEVNULL and kwargs["stderr"] == subprocess.STDOUT
    path.unlink()


def test_audio_export_accepts_existing_local_video(conversion):
    exporter, calls, directory = conversion
    source = directory / "local input.mp4"
    source.write_bytes(b"video")
    path = exporter.export_mp3(str(source))
    assert calls[0][0][calls[0][0].index("-i") + 1] == str(source)
    assert source.exists()
    path.unlink()


@pytest.mark.parametrize("source", [None, "", " ", "missing.mp4"])
def test_audio_export_missing_source_is_404_without_creating_files(conversion, source):
    from app.media import MediaAccessError

    exporter, calls, directory = conversion
    with pytest.raises(MediaAccessError) as raised:
        exporter.export_mp3(source)
    assert raised.value.status_code == 404 and str(raised.value) == "视频源文件不存在"
    assert calls == [] and list(directory.iterdir()) == []


@pytest.mark.parametrize("failure", ["exit", "timeout", "launch", "cancel"])
def test_audio_export_removes_partial_files_for_all_failure_paths(conversion, monkeypatch, failure):
    exporter, _, directory = conversion

    def fail(command, **kwargs):
        Path(command[-1]).write_bytes(b"partial")
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 900)
        if failure == "launch":
            raise FileNotFoundError("ffmpeg not installed")
        if failure == "cancel":
            raise KeyboardInterrupt()
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr("app.audio_export.subprocess.run", fail)
    with pytest.raises(KeyboardInterrupt if failure == "cancel" else RuntimeError):
        exporter.export_mp3("https://source.test/video")
    assert list(directory.iterdir()) == []


def test_audio_export_supports_existing_ffmpeg_directory_config(conversion, monkeypatch):
    from app.audio_export import AudioExporter

    _, calls, directory = conversion
    monkeypatch.setenv("FFMPEG_DIR", str(directory / "ffmpeg-bin"))
    exporter = AudioExporter(temp_dir=directory)
    path = exporter.export_mp3("https://source.test/video")
    assert Path(calls[0][0][0]).parent == directory / "ffmpeg-bin"
    assert Path(calls[0][0][0]).stem == "ffmpeg"
    path.unlink()


@pytest.mark.parametrize("case", ["send_failure", "disconnect", "disconnect_before_body"])
def test_audio_response_cleans_file_on_failed_send_or_client_disconnect(tmp_path, case):
    from app.audio_export import TemporaryAudioResponse

    path = tmp_path / "result.mp3"
    path.write_bytes(MP3)

    async def run():
        first_body = asyncio.Event()
        response = TemporaryAudioResponse(path, "file.mp3")

        async def send(message):
            if message["type"] == "http.response.start" and case == "disconnect_before_body":
                raise OSError("connection closed before body")
            if message["type"] == "http.response.body" and message.get("body"):
                first_body.set()
                if case == "send_failure":
                    raise OSError("connection closed during body")
                await asyncio.Event().wait()

        async def receive():
            if case == "disconnect":
                await first_body.wait()
                return {"type": "http.disconnect"}
            await asyncio.Event().wait()

        try:
            await asyncio.wait_for(response({"type": "http", "asgi": {"spec_version": "2.3"}}, receive, send), 2)
        except OSError:
            assert case != "disconnect"
        except ExceptionGroup as errors:
            assert case != "disconnect" and any(isinstance(error, OSError) for error in errors.exceptions)

    asyncio.run(run())
    assert not path.exists()
