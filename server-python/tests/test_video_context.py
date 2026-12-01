from collections import Counter
from pathlib import Path
import subprocess
import threading

from PIL import Image
import pytest


class Storage:
    def __init__(self):
        self.uploaded = []
        self.removed = []

    def readable_source(self, source):
        return "https://signed.test/video?secret=hidden"

    def upload_object(self, name, stream, size, content_type):
        body = stream.read()
        assert len(body) == size and content_type == "image/jpeg"
        assert name.startswith("evidence-frames/")
        url = "https://minio.test/media/" + name
        self.uploaded.append(url)
        return url

    def is_managed_file(self, source, prefix=None):
        return source.startswith("https://minio.test/media/" + (prefix + "/" if prefix else ""))

    def remove_file(self, source):
        self.removed.append(source)


class Trace:
    def __init__(self):
        self.counters = Counter()

    def increment(self, name, amount=1):
        self.counters[name] += amount


@pytest.fixture
def context_setup(tmp_path, monkeypatch):
    from app.video_context import VideoContextBuilder

    calls, ocr_calls = [], []
    storage, trace = Storage(), Trace()

    class Transcriber:
        def transcribe_segments(self, source, trace=None):
            calls.append(source)
            return [{"startMs": 1000, "endMs": 9000, "text": "语音一"},
                    {"startMs": 8000, "endMs": 59000, "text": "语音二"}]

    class Ocr:
        def recognize(self, path):
            ocr_calls.append(path.name)
            return " 画面文字 "

    def extract(command, **kwargs):
        calls.append(command)
        output = Path(command[-1])
        for index in range(3):
            image = Image.new("L", (9, 8))
            image.putdata([x * 25 if index < 2 else (8 - x) * 25 for y in range(8) for x in range(9)])
            image.save(output.with_name(f"frame_{index + 1:06d}.jpg"))
        return subprocess.CompletedProcess(command, 0, stderr="\n".join(
            f"[Parsed_showinfo_1] n: {index} pts_time:{stamp}" for index, stamp in enumerate((0, 30, 61.25))))

    monkeypatch.setattr("app.video_context.subprocess.run", extract)
    builder = VideoContextBuilder(storage, transcriber_factory=Transcriber, ocr_factory=Ocr, temp_dir=tmp_path)
    return builder, storage, trace, calls, ocr_calls, tmp_path


def test_context_merges_timestamp_windows_and_deduplicates_frames(context_setup):
    builder, storage, trace, calls, ocr_calls, directory = context_setup
    result = builder.build("https://minio.test/media/original.mp4", "找出目标", trace)
    assert result == {"source": "https://minio.test/media/original.mp4", "userGoal": "找出目标", "segments": [
        {"startMs": 0, "endMs": 60000, "transcript": "语音一\n语音二", "ocrTexts": ["画面文字"],
         "evidenceFrames": [storage.uploaded[0]]},
        {"startMs": 60000, "endMs": 120000, "transcript": "", "ocrTexts": ["画面文字"],
         "evidenceFrames": [storage.uploaded[1]]},
    ]}
    assert "https://signed.test/video?secret=hidden" in calls
    command = next(call for call in calls if isinstance(call, list))
    assert command[command.index("-vf") + 1] == "select=eq(n\\,0)+gt(scene\\,0.35)+gte(t-prev_selected_t\\,30),showinfo"
    assert command[command.index("-fps_mode") + 1] == "vfr"
    assert ocr_calls == ["frame_000001.jpg", "frame_000003.jpg"]
    assert trace.counters["ocrCalls"] == 2 and list(directory.iterdir()) == []


def test_branches_execute_concurrently(context_setup):
    builder, _, _, _, _, _ = context_setup
    barrier = threading.Barrier(2)
    original_extract = builder._extract_key_frames

    class Transcriber:
        def transcribe_segments(self, source, trace=None):
            barrier.wait(timeout=2)
            return []

    def extract(*args):
        barrier.wait(timeout=2)
        return original_extract(*args)

    builder.transcriber_factory = Transcriber
    builder._extract_key_frames = extract
    assert builder.build("video", "goal")["segments"]


def test_asr_failure_keeps_ocr_and_uses_original_source_when_upload_fails(context_setup):
    builder, storage, trace, _, _, _ = context_setup

    class BrokenAsr:
        def transcribe_segments(self, source, trace=None):
            raise RuntimeError("ASR unavailable")

    def upload(*args):
        raise OSError("MinIO unavailable")

    builder.transcriber_factory = BrokenAsr
    storage.upload_object = upload
    result = builder.build("original", "goal", trace)
    assert [segment["evidenceFrames"] for segment in result["segments"]] == [
        ["original#timestampMs=0"], ["original#timestampMs=61250"]]
    assert trace.counters["asrBranchFailures"] == 1 and trace.counters["frameUploadFailures"] == 2


def test_ocr_failure_keeps_transcript_and_reports_failure(context_setup):
    builder, _, trace, _, _, directory = context_setup

    class BrokenOcr:
        def recognize(self, path):
            raise RuntimeError("Tesseract unavailable")

    builder.ocr_factory = BrokenOcr
    result = builder.build("video", "goal", trace)
    assert result["segments"][0]["transcript"] == "语音一\n语音二"
    assert result["segments"][0]["evidenceFrames"] == []
    assert trace.counters["ocrBranchFailures"] == 1 and trace.counters["ocrFrameFailures"] == 2
    assert list(directory.iterdir()) == []


def test_failed_ocr_branch_cleans_previously_uploaded_frames(context_setup, monkeypatch):
    builder, storage, _, _, _, directory = context_setup
    original_hash = builder._difference_hash

    def fail_second(path):
        if path.name == "frame_000003.jpg":
            raise ValueError("corrupt frame")
        return original_hash(path)

    monkeypatch.setattr(builder, "_difference_hash", fail_second)
    assert builder.build("video", "goal")["segments"][0]["evidenceFrames"] == []
    assert storage.removed == storage.uploaded and storage.uploaded
    assert list(directory.iterdir()) == []


def test_delete_evidence_only_removes_owned_prefix_and_deduplicates(context_setup):
    builder, storage, _, _, _, _ = context_setup
    owned = "https://minio.test/media/evidence-frames/job/frame.jpg"
    builder.delete_evidence_frames({"segments": [{"evidenceFrames": [owned, owned, "video#timestampMs=0",
        "https://minio.test/media/original.mp4", "https://other.test/evidence-frames/f.jpg"]}]})
    assert storage.removed == [owned]
    builder.delete_evidence_frames(None)


def test_both_branch_failures_raise_and_cleanup(context_setup, monkeypatch):
    builder, _, _, _, _, directory = context_setup

    class BrokenAsr:
        def transcribe_segments(self, source, trace=None):
            raise RuntimeError("ASR unavailable")

    def fail(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, stderr="ffmpeg failed")

    builder.transcriber_factory = BrokenAsr
    monkeypatch.setattr("app.video_context.subprocess.run", fail)
    with pytest.raises(RuntimeError, match="ASR 和 OCR 分支均失败"):
        builder.build("video", "goal")
    assert list(directory.iterdir()) == []


def test_tesseract_uses_chinese_and_english_and_returns_trimmed_text(tmp_path, monkeypatch):
    from app.video_context import TesseractOcr
    image = tmp_path / "frame.jpg"
    image.write_bytes(b"image")
    calls = []

    def recognize(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout=" 中文 English \n", stderr="")

    monkeypatch.setattr("app.video_context.subprocess.run", recognize)
    assert TesseractOcr(command="tesseract-test").recognize(image) == "中文 English"
    command, kwargs = calls[0]
    assert command == ["tesseract-test", str(image), "stdout", "-l", "chi_sim+eng"]
    assert kwargs["timeout"] == 120 and kwargs.get("shell", False) is False


@pytest.mark.parametrize("failure", ["exit", "timeout", "missing-command"])
def test_tesseract_failures_are_reported_without_process_output(tmp_path, monkeypatch, failure):
    from app.video_context import TesseractOcr
    image = tmp_path / "frame.jpg"
    image.write_bytes(b"image")

    def recognize(command, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 120)
        if failure == "missing-command":
            raise FileNotFoundError("tool missing")
        return subprocess.CompletedProcess(command, 1, stdout="private OCR output", stderr="failed")

    monkeypatch.setattr("app.video_context.subprocess.run", recognize)
    with pytest.raises(RuntimeError, match="OCR 执行") as error:
        TesseractOcr().recognize(image)
    assert "private" not in str(error.value)


def test_empty_successful_branches_fail_instead_of_emitting_empty_context(context_setup, monkeypatch):
    builder, _, _, _, _, directory = context_setup

    class SilentAsr:
        def transcribe_segments(self, source, trace=None):
            return []

    def extract(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stderr="")

    builder.transcriber_factory = SilentAsr
    monkeypatch.setattr("app.video_context.subprocess.run", extract)
    with pytest.raises(RuntimeError, match="视频未解析出有效语音或画面文字"):
        builder.build("video", "goal")
    assert list(directory.iterdir()) == []


def test_blank_ocr_still_preserves_visual_evidence_with_timestamp_fallback(context_setup, monkeypatch):
    builder, _, _, calls, _, _ = context_setup
    original_extract = subprocess.run

    class BlankOcr:
        def recognize(self, path):
            return " \n "

    def extract(command, **kwargs):
        result = original_extract(command, **kwargs)
        return subprocess.CompletedProcess(command, result.returncode, stderr="")

    builder.ocr_factory = BlankOcr
    monkeypatch.setattr("app.video_context.subprocess.run", extract)
    result = builder.build("video", "goal")
    assert [segment["startMs"] for segment in result["segments"]] == [0, 60000]
    assert all(segment["ocrTexts"] == [] for segment in result["segments"])
    assert all(segment["evidenceFrames"] for segment in result["segments"])


def test_one_failed_ocr_frame_preserves_other_successful_frames(context_setup):
    builder, _, trace, _, _, _ = context_setup

    class PartialOcr:
        def recognize(self, path):
            if path.name == "frame_000001.jpg":
                raise RuntimeError("one frame failed")
            return "目标"

    builder.ocr_factory = PartialOcr
    result = builder.build("video", "goal", trace)
    assert result["segments"][0]["evidenceFrames"] == []
    assert result["segments"][1]["ocrTexts"] == ["目标"]
    assert trace.counters["ocrFrameFailures"] == 1 and trace.counters["ocrBranchFailures"] == 0
