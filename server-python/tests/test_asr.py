import io
import json
from pathlib import Path
import subprocess
from urllib.error import HTTPError, URLError

import pytest


@pytest.fixture
def asr_http(tmp_path, monkeypatch):
    from app.asr import AsrClient

    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    monkeypatch.setenv("ASR_URL", "https://asr.test/audio/transcriptions")
    monkeypatch.setenv("ASR_MODEL", "test-asr")
    calls, responses, sleeps = [], [], []
    audio = tmp_path / "audio_000.mp3"
    audio.write_bytes(b"audio-bytes")

    def request(req, timeout):
        calls.append((req, timeout))
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return io.BytesIO(json.dumps(response).encode())

    monkeypatch.setattr("app.asr.urlopen", request)
    monkeypatch.setattr("app.asr.time.sleep", sleeps.append)
    return AsrClient(), audio, calls, responses, sleeps


def test_asr_uses_original_multipart_fields_provider_and_trimmed_text(asr_http):
    client, audio, calls, responses, _ = asr_http
    responses.append({"text": "  转写文字\n第二行  "})
    assert client.audio_to_text(audio) == "转写文字\n第二行"
    req, timeout = calls[0]
    assert req.full_url == "https://asr.test/audio/transcriptions" and timeout == 180
    assert req.get_header("Authorization") == "Bearer test-key"
    assert "multipart/form-data; boundary=" in req.get_header("Content-type")
    assert b'name="file"; filename="audio_000.mp3"' in req.data
    assert b'application/octet-stream' in req.data and b'audio-bytes' in req.data
    assert b'name="model"' in req.data and b'test-asr' in req.data


@pytest.mark.parametrize("status,attempts", [(400, 1), (401, 1), (408, 1), (429, 3), (500, 3)])
def test_asr_retries_only_retryable_http_failures(asr_http, status, attempts):
    client, audio, calls, responses, sleeps = asr_http
    responses.extend(HTTPError("https://asr.test", status, "error", {}, io.BytesIO()) for _ in range(attempts))
    with pytest.raises((RuntimeError, ValueError)):
        client.audio_to_text(audio)
    assert len(calls) == attempts and sleeps == [1, 2][:attempts - 1]


def test_asr_network_failure_retries_and_then_succeeds(asr_http):
    client, audio, calls, responses, sleeps = asr_http
    responses.extend([URLError("temporary"), {"text": "成功"}])
    assert client.audio_to_text(audio) == "成功" and len(calls) == 2 and sleeps == [1]


@pytest.mark.parametrize("text", [None, "", " \n", []])
def test_asr_blank_or_invalid_text_fails_without_retrying(asr_http, text):
    client, audio, calls, responses, sleeps = asr_http
    responses.append({"text": text})
    with pytest.raises((RuntimeError, ValueError)):
        client.audio_to_text(audio)
    assert len(calls) == 1 and sleeps == []


@pytest.fixture
def segmented(tmp_path, monkeypatch):
    from app.asr import SegmentedTranscriber

    monkeypatch.setenv("FFMPEG_DIR", "")
    calls, asr_calls = [], []

    class Client:
        def audio_to_text(self, path):
            asr_calls.append(Path(path).name)
            if Path(path).name == "audio_001.mp3":
                raise ValueError("rejected segment")
            return " 第一段 "

    def convert(command, **kwargs):
        calls.append((command, kwargs))
        pattern = Path(command[-1])
        for index in (1, 0):
            pattern.with_name(f"audio_{index:03d}.mp3").write_bytes(b"audio")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("app.asr.subprocess.run", convert)
    return SegmentedTranscriber(client_factory=Client, temp_dir=tmp_path), calls, asr_calls, tmp_path


def test_segmented_transcription_preserves_successful_segments_and_cleans_work_directory(segmented):
    transcriber, calls, asr_calls, directory = segmented
    assert transcriber.transcribe("https://media.test/video") == "第一段"
    assert asr_calls == ["audio_000.mp3", "audio_001.mp3"]
    command, kwargs = calls[0]
    assert command[command.index("-segment_time") + 1] == "60"
    assert command[command.index("-reset_timestamps") + 1] == "1"
    assert command[command.index("-acodec") + 1] == "libmp3lame"
    assert kwargs["timeout"] == 900 and kwargs.get("shell", False) is False
    assert list(directory.iterdir()) == []


def test_all_failed_segments_fail_whole_transcription_and_cleanup(segmented):
    transcriber, _, _, directory = segmented

    class FailingClient:
        def audio_to_text(self, path):
            raise RuntimeError("ASR failed")

    transcriber.client_factory = FailingClient
    with pytest.raises(RuntimeError, match="所有 ASR 分片均处理失败"):
        transcriber.transcribe("https://media.test/video")
    assert list(directory.iterdir()) == []


@pytest.mark.parametrize("failure", ["exit", "timeout", "cancel"])
def test_segmentation_failure_cleans_partial_output(segmented, monkeypatch, failure):
    transcriber, _, asr_calls, directory = segmented

    def fail(command, **kwargs):
        Path(command[-1]).with_name("audio_000.mp3").write_bytes(b"partial")
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 900)
        if failure == "cancel":
            raise KeyboardInterrupt()
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr("app.asr.subprocess.run", fail)
    with pytest.raises(KeyboardInterrupt if failure == "cancel" else RuntimeError):
        transcriber.transcribe("https://media.test/video")
    assert list(directory.iterdir()) == [] and asr_calls == []


def test_segmented_transcription_joins_segments_in_filename_order(segmented):
    transcriber, _, _, _ = segmented

    class Client:
        def audio_to_text(self, path):
            return "第一段" if Path(path).name == "audio_000.mp3" else "第二段"

    transcriber.client_factory = Client
    assert transcriber.transcribe("https://media.test/video") == "第一段\n第二段"


def test_transcript_segments_preserve_failed_segment_timestamps(segmented):
    transcriber, _, _, directory = segmented
    assert transcriber.transcribe_segments("https://media.test/video") == [
        {"startMs": 0, "endMs": 60000, "text": "第一段"}
    ]
    assert list(directory.iterdir()) == []


def test_transcript_segments_assign_each_successful_slice_its_original_window(segmented):
    transcriber, _, _, _ = segmented

    class Client:
        def audio_to_text(self, path):
            if Path(path).name == "audio_000.mp3":
                raise RuntimeError("first slice failed")
            return " 第二段 "

    transcriber.client_factory = Client
    assert transcriber.transcribe_segments("https://media.test/video") == [
        {"startMs": 60000, "endMs": 120000, "text": "第二段"}
    ]
