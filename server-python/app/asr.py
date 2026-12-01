import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from dotenv import load_dotenv

from .audio_export import AudioExporter

logger = logging.getLogger(__name__)


class AsrRequestRejected(ValueError):
    pass


class AsrTransientFailure(RuntimeError):
    pass


class AsrClient:
    def __init__(self) -> None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        self.api_key = os.getenv("SILICONFLOW_API_KEY", "")
        self.url = os.getenv("ASR_URL", "https://api.siliconflow.cn/v1/audio/transcriptions")
        self.model = os.getenv("ASR_MODEL", "TeleAI/TeleSpeechASR")
        if not self.api_key:
            raise ValueError("ASR 配置不可用")

    def audio_to_text(self, path: Path) -> str:
        path = Path(path)
        if not path.is_file():
            raise RuntimeError("ASR audio file does not exist")
        boundary = "pivideo-" + uuid.uuid4().hex
        filename = quote(path.name, safe="._-")
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode()
        body += path.read_bytes()
        body += (f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n'
                 + self.model + f"\r\n--{boundary}--\r\n").encode()
        for attempt in range(3):
            request = Request(self.url, data=body, method="POST", headers={
                "Authorization": "Bearer " + self.api_key,
                "Content-Type": "multipart/form-data; boundary=" + boundary,
            })
            try:
                with urlopen(request, timeout=180) as response:
                    payload = json.load(response)
                text = payload.get("text") if isinstance(payload, dict) else None
                if not isinstance(text, str) or not text.strip():
                    raise RuntimeError("ASR 返回空文本")
                return text.strip()
            except HTTPError as exc:
                status = exc.code
                exc.close()
                if status != 429 and status < 500:
                    raise AsrRequestRejected(f"ASR request rejected with HTTP {status}") from None
                if attempt == 2:
                    raise AsrTransientFailure("ASR 调用失败，已达到最大重试次数") from None
            except (URLError, OSError, TimeoutError):
                if attempt == 2:
                    raise AsrTransientFailure("ASR 调用失败，已达到最大重试次数") from None
            time.sleep(1 << attempt)
        raise AsrTransientFailure("ASR 调用失败")


class SegmentedTranscriber:
    def __init__(self, client_factory=AsrClient, temp_dir: Path | None = None) -> None:
        self.client_factory = client_factory
        self.temp_dir = Path(temp_dir) if temp_dir is not None else Path(tempfile.gettempdir())
        self.ffmpeg = AudioExporter().ffmpeg

    def transcribe(self, source: str | None) -> str:
        return "\n".join(segment["text"] for segment in self.transcribe_segments(source))

    def transcribe_segments(self, source: str | None, trace=None) -> list[dict]:
        if source is None or not source.strip():
            raise ValueError("视频路径为空")
        if not source.startswith("http") and not Path(source).is_file():
            raise ValueError("视频文件不存在")
        with tempfile.TemporaryDirectory(prefix="transcription-", dir=self.temp_dir, ignore_cleanup_errors=True) as directory:
            work_dir = Path(directory).resolve()
            # Validate the exact task directory before its recursive cleanup.
            if work_dir.parent != self.temp_dir.resolve() or not work_dir.name.startswith("transcription-"):
                raise RuntimeError("转写临时目录不合法")
            output_pattern = work_dir / "audio_%03d.mp3"
            try:
                result = subprocess.run([
                    self.ffmpeg, "-nostdin", "-y", "-i", source, "-vn", "-acodec", "libmp3lame",
                    "-f", "segment", "-segment_time", "60", "-reset_timestamps", "1", str(output_pattern),
                ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                    timeout=900, check=False, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            except subprocess.TimeoutExpired:
                raise RuntimeError("FFmpeg 执行超时") from None
            if result.returncode != 0:
                raise RuntimeError("FFmpeg 执行失败")
            files = sorted(path for path in work_dir.glob("audio_*.mp3") if path.is_file())
            client = self.client_factory()
            segments, failures, last_error = [], 0, None
            for index, path in enumerate(files):
                try:
                    if trace is not None:
                        trace.increment("asrCalls")
                    text = client.audio_to_text(path)
                    if text is not None and text.strip():
                        segments.append({"startMs": index * 60000, "endMs": (index + 1) * 60000,
                                         "text": text.strip()})
                except Exception as exc:
                    failures += 1
                    last_error = exc
                    if trace is not None:
                        trace.increment("asrSegmentFailures")
                    logger.warning("asr_segment_failed file=%s error_type=%s", path.name, type(exc).__name__)
            if not segments and failures:
                raise RuntimeError("所有 ASR 分片均处理失败") from last_error
            return segments


def get_transcriber():
    return SegmentedTranscriber
