import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import quote_plus

import anyio
from dotenv import load_dotenv
from fastapi.responses import StreamingResponse

from .media import MediaAccessError

logger = logging.getLogger(__name__)
CONVERSION_TIMEOUT_SECONDS = 15 * 60


def _remove_temp(path: Path | None) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("audio_temp_cleanup_failed path=%s", path)


class AudioExporter:
    def __init__(self, temp_dir: Path | None = None) -> None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        ffmpeg_dir = os.getenv("FFMPEG_DIR", "")
        self.ffmpeg = str(Path(ffmpeg_dir) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")) if ffmpeg_dir else "ffmpeg"
        self.temp_dir = temp_dir

    def export_mp3(self, source: str | None) -> Path:
        if source is None or not source.strip() or (not source.startswith("http") and not Path(source).is_file()):
            raise MediaAccessError(404, 40400, "视频源文件不存在")
        output = None
        try:
            # Close the temporary handle before ffmpeg reopens it on Windows.
            with tempfile.NamedTemporaryFile(prefix="dovideo-audio-", suffix=".mp3", dir=self.temp_dir, delete=False) as file:
                output = Path(file.name)
            result = subprocess.run([
                self.ffmpeg, "-nostdin", "-y", "-i", source, "-vn", "-acodec", "libmp3lame", "-q:a", "2", str(output),
            ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                timeout=CONVERSION_TIMEOUT_SECONDS, check=False,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if result.returncode != 0:
                raise RuntimeError("音频转换失败")
            return output
        except subprocess.TimeoutExpired:
            _remove_temp(output)
            # TimeoutExpired includes the full command and possibly a signed source URL.
            raise RuntimeError("音频转换超时") from None
        except Exception:
            _remove_temp(output)
            raise RuntimeError("音频转换失败") from None
        except BaseException:
            _remove_temp(output)
            raise


def get_audio_exporter():
    return AudioExporter


def audio_filename(filename: str | None) -> str:
    return "audio.mp3" if filename is None else re.sub(r"\.[^.]+$", "", filename) + ".mp3"


class TemporaryAudioResponse(StreamingResponse):
    def __init__(self, path: Path, filename: str) -> None:
        self.path = path
        # Match Java URLEncoder, including spaces as '+' and its '*'/ '~' rules.
        encoded = quote_plus(filename, safe="*").replace("~", "%7E")
        super().__init__(iter(()), media_type="audio/mpeg", headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + encoded,
        })

    async def __call__(self, scope, receive, send):
        stream = None
        try:
            with anyio.CancelScope(shield=True):
                stream = await anyio.open_file(self.path, "rb")

            async def chunks():
                while chunk := await stream.read(64 * 1024):
                    yield chunk

            self.body_iterator = chunks()
            await super().__call__(scope, receive, send)
        finally:
            # Close the reader before unlinking on Windows, even if headers/body
            # fail to send or the client disconnects before the first chunk.
            with anyio.CancelScope(shield=True):
                try:
                    if stream is not None:
                        await stream.aclose()
                finally:
                    await anyio.to_thread.run_sync(_remove_temp, self.path)
