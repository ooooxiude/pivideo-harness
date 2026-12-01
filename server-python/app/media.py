from datetime import datetime
from typing import Protocol
import uuid


class MediaRepository(Protocol):
    def create_media(self, filename: str, file_path: str, user_id: int, content_hash: str) -> dict: ...

    def list_by_user(self, user_id: int) -> list[dict]: ...

    def list_analysis_history(self, user_id: int, limit: int, offset: int) -> list[dict]: ...

    def list_media_analysis_history(
        self,
        user_id: int,
        media_id: int,
        limit: int,
        offset: int,
    ) -> list[dict]: ...

    def get_by_id(self, media_id: int) -> dict | None: ...

    def get_transcription_by_id(self, media_id: int) -> dict | None: ...

    def update_transcript(self, media_id: int, transcript: str) -> bool: ...



    def delete_owned(self, media_id: int, user_id: int) -> None: ...

    def get_context_payload(self, media_id: int) -> str | None: ...

    def get_checkpoint_payload(self, media_id: int, checkpoint_key: str) -> str | None: ...

    def get_checkpoint_stage(self, media_id: int, checkpoint_key: str) -> str | None: ...

    def upsert_checkpoint(self, media_id: int, checkpoint_key: str, stage: str, payload: str,
                          stage_checkpoint_key: str | None = None) -> None: ...

    def delete_checkpoint(self, media_id: int, checkpoint_key: str) -> None: ...

    def delete_checkpoints(self, media_id: int) -> None: ...

    def close(self) -> None: ...


class MediaAccessError(Exception):
    def __init__(self, status_code: int, code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def owned_media_source(row: dict | None, user_id: int) -> str | None:
    if row is None:
        raise MediaAccessError(404, 40400, "文件不存在")
    if row["user_id"] != user_id:
        raise MediaAccessError(403, 40300, "无权访问该文件")
    return row["file_path"]


def media_summary(row: dict) -> dict:
    upload_time: datetime = row["upload_time"]
    return {
        "id": row["id"],
        "filename": row["filename"],
        "status": row["status"],
        "coverUrl": row["cover_url"],
        "uploadTime": upload_time.isoformat(
            timespec="milliseconds" if upload_time.microsecond else "seconds"
        ),
    }


def normalize_video_filename(filename: str | None) -> str:
    if not filename or not filename.strip():
        raise ValueError("视频文件名不能为空")
    normalized = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not normalized or len(normalized) > 255:
        raise ValueError("视频文件名无效或过长")
    if not normalized.lower().endswith((".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")):
        raise ValueError("仅支持 MP4、MOV、MKV、AVI、WEBM 和 M4V 视频")
    return normalized


def invalidate_media_list(redis_client, user_id: int) -> None:
    prefix = f"media:list:v3:user:{user_id}"
    generation_key = f"{prefix}:generation"
    previous = redis_client.get(generation_key)
    redis_client.set(generation_key, str(uuid.uuid4()))
    if previous is not None:
        redis_client.delete(f"{prefix}:{previous}")
