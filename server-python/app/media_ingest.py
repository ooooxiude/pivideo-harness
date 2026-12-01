import hashlib
import ipaddress
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import UploadFile

from .media import MediaRepository, invalidate_media_list, media_summary, normalize_video_filename
from .storage import MinioSourceResolver

logger = logging.getLogger(__name__)
MAX_UPLOAD_BYTES = 2048 * 1024 * 1024


class MediaUploadTooLarge(Exception):
    pass

VIDEO_FORMAT = (
    "bv*[vcodec^=avc1][ext=mp4][height<=1080][fps<=30]+ba[acodec^=mp4a][ext=m4a]"
    "/bv*[vcodec^=avc1][ext=mp4][height<=1080]+ba[acodec^=mp4a][ext=m4a]"
    "/b[vcodec^=avc1][ext=mp4][height<=1080]"
    "/bv*[vcodec^=avc1][ext=mp4]+ba[acodec^=mp4a][ext=m4a]"
    "/b[vcodec^=avc1][ext=mp4]"
)


class VideoUrlDownloader:
    def __init__(self, temp_dir: Path | None = None) -> None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        self.temp_dir = temp_dir or Path(tempfile.gettempdir())
        self.ytdlp_path = os.getenv("YTDLP_PATH", "yt-dlp")
        self.ffmpeg_dir = os.getenv("FFMPEG_DIR", "")
        self.cookies_file = os.getenv("YTDLP_COOKIES", "")
        self.cookies_from_browser = os.getenv("YTDLP_COOKIES_FROM_BROWSER", "")

    @staticmethod
    def validate_public_http_url(value: str) -> None:
        if any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError("仅支持合法的公网 HTTP/HTTPS 视频链接")
        try:
            parsed = urlsplit(value)
            host = parsed.hostname
            if parsed.scheme.lower() not in ("http", "https") or not host:
                raise ValueError("仅支持合法的公网 HTTP/HTTPS 视频链接")
        except ValueError as exc:
            raise ValueError("仅支持合法的公网 HTTP/HTTPS 视频链接") from exc

        addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        if not addresses:
            raise ValueError("无法解析视频链接的主机地址")
        for address in addresses:
            if not ipaddress.ip_address(address[4][0]).is_global:
                raise ValueError("不允许访问本机、内网或保留网段地址")

    def download(self, url: str) -> Path:
        self.validate_public_http_url(url)
        output = self.temp_dir / f"{uuid.uuid4()}.mp4"
        log_path = self.temp_dir / f"yt-dlp-{uuid.uuid4()}.log"
        executable = [self.ytdlp_path]
        if self.ytdlp_path == "yt-dlp" and shutil.which("yt-dlp") is None:
            executable = [sys.executable, "-m", "yt_dlp"]
        command = [
            *executable, "--no-playlist", "--socket-timeout", "30", "--retries", "10",
            "--fragment-retries", "10", "--max-filesize", "2048M", "-f", VIDEO_FORMAT,
            "--merge-output-format", "mp4", "--recode-video", "mp4",
        ]
        if self.ffmpeg_dir:
            command.extend(["--ffmpeg-location", self.ffmpeg_dir])
        if self.cookies_file:
            command.extend(["--cookies", self.cookies_file])
        elif self.cookies_from_browser:
            command.extend(["--cookies-from-browser", self.cookies_from_browser])
        command.extend(["-o", str(output), url])

        try:
            with log_path.open("w", encoding="utf-8") as log_file:
                result = subprocess.run(
                    command, stdout=log_file, stderr=subprocess.STDOUT,
                    timeout=30 * 60, check=False,
                )
            if result.returncode != 0 or not output.is_file():
                raise RuntimeError("yt-dlp 下载失败")
            logger.info("url_video_downloaded host=%s bytes=%s", urlsplit(url).hostname, output.stat().st_size)
            return output
        except subprocess.TimeoutExpired as exc:
            output.unlink(missing_ok=True)
            raise RuntimeError("视频链接下载超时") from exc
        except Exception:
            output.unlink(missing_ok=True)
            raise
        finally:
            log_path.unlink(missing_ok=True)


def get_video_downloader() -> Callable[[], VideoUrlDownloader]:
    return VideoUrlDownloader


def save_uploaded_media(repository: MediaRepository, redis_client, storage: MinioSourceResolver,
                        filename: str, file_url: str, user_id: int, content_hash: str) -> dict:
    try:
        row = repository.create_media(filename, file_url, user_id, content_hash)
    except Exception:
        try:
            storage.remove_file(file_url)
        except Exception:
            logger.warning("uploaded_object_rollback_failed path=%s", file_url, exc_info=True)
        raise
    try:
        redis_client.set(f"media:md5:{row['id']}", content_hash)
    except Exception:
        logger.warning("media_hash_cache_write_failed media_id=%s", row["id"], exc_info=True)
    try:
        invalidate_media_list(redis_client, user_id)
    except Exception:
        logger.warning("media_list_cache_invalidation_failed user_id=%s", user_id, exc_info=True)
    return media_summary(row)


class MediaFileIngestService:
    def __init__(self, repository: MediaRepository, redis_client,
                 storage: MinioSourceResolver) -> None:
        self.repository = repository
        self.redis = redis_client
        self.storage = storage

    def ingest(self, file: UploadFile, user_id: int) -> dict:
        if file.size == 0:
            raise ValueError("上传文件不能为空")
        if file.size is not None and file.size > MAX_UPLOAD_BYTES:
            raise MediaUploadTooLarge()
        filename = normalize_video_filename(file.filename)
        digest = hashlib.md5()
        total_size = 0
        file.file.seek(0)
        while chunk := file.file.read(1024 * 1024):
            total_size += len(chunk)
            if total_size > MAX_UPLOAD_BYTES:
                raise MediaUploadTooLarge()
            digest.update(chunk)
        if total_size == 0:
            raise ValueError("上传文件不能为空")
        file.file.seek(0)
        file_url = self.storage.upload_file(
            filename, file.file, total_size, file.content_type or "application/octet-stream"
        )
        return save_uploaded_media(
            self.repository, self.redis, self.storage, filename, file_url, user_id, digest.hexdigest()
        )


class MediaUrlIngestService:
    def __init__(self, repository: MediaRepository, redis_client,
                 storage: MinioSourceResolver, downloader: VideoUrlDownloader) -> None:
        self.repository = repository
        self.redis = redis_client
        self.storage = storage
        self.downloader = downloader

    def ingest(self, url: str, user_id: int) -> dict:
        if not url or not url.strip():
            raise ValueError("视频链接不能为空")
        temp_file = self.downloader.download(url)
        try:
            digest = hashlib.md5()
            with temp_file.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            content_hash = digest.hexdigest()
            filename = normalize_video_filename("WEB_" + temp_file.name)
            file_url = self.storage.upload_local_file(temp_file)
            return save_uploaded_media(
                self.repository, self.redis, self.storage, filename, file_url, user_id, content_hash
            )
        finally:
            try:
                temp_file.unlink(missing_ok=True)
            except OSError:
                logger.warning("temporary_video_cleanup_failed path=%s", temp_file, exc_info=True)
