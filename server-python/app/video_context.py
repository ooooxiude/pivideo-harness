"""Build the timed speech, screen text and evidence consumed by AgentLoop."""

from concurrent.futures import ThreadPoolExecutor
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from PIL import Image

from .asr import SegmentedTranscriber
from .audio_export import AudioExporter

logger = logging.getLogger(__name__)
SEGMENT_MS = 60000
FRAME_INTERVAL_MS = 30000


class OcrUnavailable(RuntimeError):
    """A local OCR configuration error with a safe, actionable message."""


class TesseractOcr:
    def __init__(self, command: str | None = None) -> None:
        self.command = command or os.getenv("OCR_COMMAND", "tesseract")

    def check_available(self) -> None:
        try:
            result = subprocess.run([self.command, "--list-langs"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", timeout=10, check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except OSError:
            raise OcrUnavailable("Tesseract 未安装或无法启动，请安装后设置 OCR_COMMAND") from None
        except subprocess.TimeoutExpired:
            raise OcrUnavailable("Tesseract 启动检查超时，请检查 OCR_COMMAND") from None
        if result.returncode:
            raise OcrUnavailable("Tesseract 语言检查失败，请检查 OCR_COMMAND 和语言数据目录")
        if not {"chi_sim", "eng"} <= set(result.stdout.splitlines()):
            raise OcrUnavailable("Tesseract 缺少 chi_sim 或 eng 语言包，请安装这两个语言包")

    def recognize(self, image: Path) -> str:
        image = Path(image)
        if not image.is_file():
            raise ValueError("OCR image does not exist")
        try:
            result = subprocess.run(
                [self.command, str(image), "stdout", "-l", "chi_sim+eng"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError("OCR 执行超时") from None
        except OSError:
            raise RuntimeError("OCR 执行失败") from None
        if result.returncode != 0:
            raise RuntimeError("OCR 执行失败")
        return result.stdout.strip()


class VideoContextBuilder:
    def __init__(self, storage, transcriber_factory=SegmentedTranscriber,
                 ocr_factory=TesseractOcr, temp_dir: Path | None = None,
                 ffmpeg: str | None = None) -> None:
        self.storage = storage
        self.transcriber_factory = transcriber_factory
        self.ocr_factory = ocr_factory
        self.temp_dir = Path(temp_dir) if temp_dir is not None else Path(tempfile.gettempdir())
        self.ffmpeg = ffmpeg or AudioExporter().ffmpeg

    def build(self, source: str, goal: str, trace=None) -> dict:
        readable = self.storage.readable_source(source)
        uploaded = []
        try:
            with tempfile.TemporaryDirectory(prefix="video-context-", dir=self.temp_dir,
                                             ignore_cleanup_errors=True) as directory:
                work_dir = Path(directory).resolve()
                # Verify the generated absolute target before recursive temporary cleanup.
                if work_dir.parent != self.temp_dir.resolve() or not work_dir.name.startswith("video-context-"):
                    raise RuntimeError("视频上下文临时目录不合法")
                with ThreadPoolExecutor(max_workers=2, thread_name_prefix="video-context") as executor:
                    speech = executor.submit(self._transcribe, readable, trace)
                    images = executor.submit(self._extract_key_frames, readable, source, work_dir, trace, uploaded)
                    transcripts, asr_error = self._branch_result(speech, "ASR")
                    frames, ocr_error = self._branch_result(images, "OCR")
                if asr_error is not None:
                    self._increment(trace, "asrBranchFailures")
                if ocr_error is not None:
                    self._increment(trace, "ocrBranchFailures")
                    self._delete_frames(uploaded)
                    uploaded.clear()
                if asr_error is not None and ocr_error is not None:
                    raise RuntimeError("ASR 和 OCR 分支均失败") from asr_error
                segments = self._merge(transcripts, frames)
                if not segments:
                    raise RuntimeError("视频未解析出有效语音或画面文字")
                return {"source": source, "userGoal": goal, "segments": segments}
        except BaseException:
            self._delete_frames(uploaded)
            raise

    def delete_evidence_frames(self, context: dict | None) -> None:
        if context is not None:
            self._delete_frames(frame for segment in context.get("segments", [])
                                for frame in segment.get("evidenceFrames", []))

    def _delete_frames(self, frames) -> None:
        for frame in dict.fromkeys(frames):
            if self.storage.is_managed_file(frame, "evidence-frames"):
                try:
                    self.storage.remove_file(frame)
                except Exception:
                    logger.warning("evidence_frame_cleanup_failed")

    def _transcribe(self, readable, trace):
        return self.transcriber_factory().transcribe_segments(readable, trace=trace)

    @staticmethod
    def _branch_result(future, branch):
        try:
            return future.result(), None
        except Exception as exc:
            logger.warning("video_context_branch_failed branch=%s error_type=%s reason=%s", branch,
                           type(exc).__name__, str(exc) if isinstance(exc, OcrUnavailable) else "分支处理失败")
            return [], exc

    @staticmethod
    def _increment(trace, metric):
        if trace is not None:
            trace.increment(metric)

    def _extract_key_frames(self, readable, original_source, work_dir, trace, uploaded):
        ocr = self.ocr_factory()
        if callable(getattr(ocr, "check_available", None)):
            ocr.check_available()
        frame_dir = work_dir / "frames"
        frame_dir.mkdir()
        try:
            process = subprocess.run([
                self.ffmpeg, "-nostdin", "-y", "-i", readable,
                "-vf", "select=eq(n\\,0)+gt(scene\\,0.35)+gte(t-prev_selected_t\\,30),showinfo",
                "-fps_mode", "vfr", str(frame_dir / "frame_%06d.jpg"),
            ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", timeout=900, check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except subprocess.TimeoutExpired:
            raise RuntimeError("FFmpeg 执行超时") from None
        except OSError:
            raise RuntimeError("FFmpeg 执行失败") from None
        if process.returncode != 0:
            raise RuntimeError("FFmpeg 执行失败")
        timestamps = [int(float(match.group(1)) * 1000)
                      for line in process.stderr.splitlines() if "showinfo" in line
                      if (match := re.search(r"pts_time:([0-9.]+)", line))]
        frames, failed_frames, previous_hash = [], 0, None
        object_group = uuid.uuid4().hex
        for index, frame in enumerate(sorted(frame_dir.glob("frame_*.jpg"))):
            image_hash = self._difference_hash(frame)
            if previous_hash is not None and (previous_hash ^ image_hash).bit_count() <= 5:
                continue
            previous_hash = image_hash
            timestamp = timestamps[index] if index < len(timestamps) else index * FRAME_INTERVAL_MS
            try:
                self._increment(trace, "ocrCalls")
                text = ocr.recognize(frame)
            except Exception as exc:
                failed_frames += 1
                self._increment(trace, "ocrFrameFailures")
                logger.warning("ocr_frame_failed frame=%s error_type=%s", frame.name, type(exc).__name__)
                continue
            try:
                with frame.open("rb") as stream:
                    url = self.storage.upload_object(f"evidence-frames/{object_group}/{frame.name}",
                                                     stream, frame.stat().st_size, "image/jpeg")
                uploaded.append(url)
            except Exception:
                self._increment(trace, "frameUploadFailures")
                logger.warning("evidence_frame_upload_failed frame=%s", frame.name)
                url = f"{original_source}#timestampMs={timestamp}"
            frames.append({"timestampMs": timestamp, "ocrText": text.strip() if text else "", "frameName": url})
        if not frames and failed_frames:
            raise RuntimeError("所有 OCR 关键帧均处理失败")
        return frames

    @staticmethod
    def _difference_hash(path: Path) -> int:
        with Image.open(path) as original:
            image = original.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
            pixels = image.load()
            result = 0
            for y in range(8):
                for x in range(8):
                    result = (result << 1) | (pixels[x, y] > pixels[x + 1, y])
        return result

    @staticmethod
    def _merge(transcripts, frames) -> list[dict]:
        windows = {}

        def window(timestamp):
            start = int(timestamp) // SEGMENT_MS * SEGMENT_MS
            return windows.setdefault(start, {"startMs": start, "endMs": start + SEGMENT_MS,
                                               "transcript": [], "ocrTexts": [], "evidenceFrames": []})

        for transcript in transcripts:
            window(transcript["startMs"])["transcript"].append(transcript["text"])
        for frame in frames:
            segment = window(frame["timestampMs"])
            if frame["ocrText"]:
                segment["ocrTexts"].append(frame["ocrText"])
            segment["evidenceFrames"].append(frame["frameName"])
        result = []
        for key in sorted(windows):
            segment = windows[key]
            segment["transcript"] = "\n".join(segment["transcript"])
            result.append(segment)
        return result
