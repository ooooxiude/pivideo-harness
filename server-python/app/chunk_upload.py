import hashlib
import logging
import os
import re
import tempfile
import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi import UploadFile

from .media import MediaAccessError, MediaRepository, media_summary, normalize_video_filename, owned_media_source
from .media_ingest import save_uploaded_media
from .storage import MinioSourceResolver

logger = logging.getLogger(__name__)

UPLOAD_ID_PATTERN = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

ACQUIRE_MERGE_LOCK = """-- acquire merge lock
if redis.call('exists', KEYS[1]) == 0 then
    redis.call('hset', KEYS[1], ARGV[1], 1)
    redis.call('pexpire', KEYS[1], ARGV[2])
    return 1
end
return 0
"""
RENEW_MERGE_LOCK = """-- renew merge lock
if redis.call('hexists', KEYS[1], ARGV[1]) == 1 then
    redis.call('pexpire', KEYS[1], ARGV[2])
    return 1
end
return 0
"""
RELEASE_MERGE_LOCK = """-- release merge lock
if redis.call('hexists', KEYS[1], ARGV[1]) == 1 then
    return redis.call('del', KEYS[1])
end
return 0
"""


class UploadConflictError(Exception):
    pass


class RedissonMergeLock:
    LEASE_MS = 30_000
    RENEW_SECONDS = 10

    def __init__(self, redis_client, upload_id: str) -> None:
        self.redis = redis_client
        self.key = f"lock:upload:merge:{upload_id}"
        self.owner = f"python:{uuid.uuid4()}"
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None

    def __enter__(self):
        if self.redis.eval(ACQUIRE_MERGE_LOCK, 1, self.key, self.owner, self.LEASE_MS) != 1:
            raise UploadConflictError("该上传任务正在合并中，请稍后重试")
        self.thread = threading.Thread(target=self._renew, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.stop.set()
        if self.thread is not None:
            self.thread.join()
        self.redis.eval(RELEASE_MERGE_LOCK, 1, self.key, self.owner)

    def _renew(self) -> None:
        while not self.stop.wait(self.RENEW_SECONDS):
            try:
                if self.redis.eval(RENEW_MERGE_LOCK, 1, self.key, self.owner, self.LEASE_MS) != 1:
                    logger.warning("upload_merge_lock_lost key=%s", self.key)
                    return
            except Exception:
                logger.warning("upload_merge_lock_renew_failed key=%s", self.key, exc_info=True)


class HashingWriter:
    def __init__(self, output, digest) -> None:
        self.output = output
        self.digest = digest

    def write(self, data: bytes) -> int:
        written = self.output.write(data)
        self.digest.update(data[:written])
        return written


class ChunkUploadService:
    UPLOAD_KEY_PREFIX = "upload:chunked:"
    CHUNK_OBJECT_PREFIX = "chunk-uploads/"
    MAX_CHUNK_BYTES = 5 * 1024 * 1024
    MAX_TOTAL_CHUNKS = 410
    UPLOAD_TTL_SECONDS = 24 * 60 * 60

    def __init__(self, redis_client, storage: MinioSourceResolver | None = None,
                 repository_factory: Callable[[], MediaRepository] | None = None) -> None:
        self.redis = redis_client
        self.storage = storage
        self.repository_factory = repository_factory

    def initialize(self, filename: str, total_chunks: int, user_id: int) -> str:
        normalized_filename = normalize_video_filename(filename)
        if total_chunks <= 0 or total_chunks > self.MAX_TOTAL_CHUNKS:
            raise ValueError("totalChunks must be between 1 and 410")
        upload_id = str(uuid.uuid4())
        key = self.UPLOAD_KEY_PREFIX + upload_id
        self.redis.hset(key, mapping={
            "filename": normalized_filename,
            "totalChunks": str(total_chunks),
            "userId": str(user_id),
        })
        self.redis.expire(key, self.UPLOAD_TTL_SECONDS)
        return upload_id

    def uploaded_chunks(self, upload_id: str, user_id: int) -> list[int]:
        self.require_upload(upload_id, user_id)
        members = self.redis.smembers(self.UPLOAD_KEY_PREFIX + upload_id + ":parts")
        return sorted({int(member) for member in members})

    def require_upload(self, upload_id: str, user_id: int) -> dict:
        if not UPLOAD_ID_PATTERN.fullmatch(upload_id):
            raise ValueError("invalid uploadId")
        metadata = self.redis.hgetall(self.UPLOAD_KEY_PREFIX + upload_id)
        if not metadata:
            raise ValueError("uploadId does not exist or has expired")
        if metadata.get("userId") != str(user_id):
            raise MediaAccessError(403, 40300, "无权访问该上传任务")
        return metadata

    def upload_chunk(self, upload_id: str, chunk_index: int, total_chunks: int,
                     chunk: UploadFile, user_id: int) -> None:
        size = chunk.size
        if size is None:
            chunk.file.seek(0, 2)
            size = chunk.file.tell()
        if size == 0:
            raise ValueError("chunk is empty")
        if size > self.MAX_CHUNK_BYTES:
            raise ValueError("chunk size cannot exceed 5MB")

        metadata = self.require_upload(upload_id, user_id)
        expected_chunks = int(metadata.get("totalChunks", ""))
        if total_chunks != expected_chunks or chunk_index < 0 or chunk_index >= expected_chunks:
            raise ValueError("invalid chunk index or totalChunks")
        if self._completed_upload(upload_id, user_id):
            return

        if self.storage is None:
            raise RuntimeError("storage is unavailable")
        chunk.file.seek(0)
        object_name = f"{self.CHUNK_OBJECT_PREFIX}{upload_id}/part-{chunk_index}"
        self.storage.upload_object(object_name, chunk.file, size, "application/octet-stream")
        upload_key = self.UPLOAD_KEY_PREFIX + upload_id
        parts_key = upload_key + ":parts"
        self.redis.sadd(parts_key, str(chunk_index))
        self.redis.expire(upload_key, self.UPLOAD_TTL_SECONDS)
        self.redis.expire(parts_key, self.UPLOAD_TTL_SECONDS)

    def complete(self, upload_id: str, user_id: int) -> dict:
        if not UPLOAD_ID_PATTERN.fullmatch(upload_id):
            raise ValueError("invalid uploadId")
        with RedissonMergeLock(self.redis, upload_id):
            completed = self._completed_upload(upload_id, user_id)
            if completed is not None:
                return media_summary(completed)

            metadata = self.require_upload(upload_id, user_id)
            filename = normalize_video_filename(metadata.get("filename"))
            total_chunks = int(metadata.get("totalChunks", ""))
            uploaded = self.uploaded_chunks(upload_id, user_id)
            if len(uploaded) != total_chunks:
                raise UploadConflictError(
                    f"分片尚未全部上传完成（已传 {len(uploaded)}/{total_chunks}）"
                )
            if self.storage is None or self.repository_factory is None:
                raise RuntimeError("upload dependencies are unavailable")

            descriptor, temp_name = tempfile.mkstemp(
                prefix="dovideo-merged-", suffix=Path(filename).suffix
            )
            merged_file = Path(temp_name)
            digest = hashlib.md5()
            try:
                with os.fdopen(descriptor, "wb") as output:
                    writer = HashingWriter(output, digest)
                    for index in range(total_chunks):
                        self.storage.copy_object_to(
                            f"{self.CHUNK_OBJECT_PREFIX}{upload_id}/part-{index}", writer
                        )

                file_url = self.storage.upload_local_file(merged_file)
                repository = self.repository_factory()
                try:
                    summary = save_uploaded_media(
                        repository, self.redis, self.storage, filename, file_url,
                        user_id, digest.hexdigest(),
                    )
                finally:
                    repository.close()

                upload_key = self.UPLOAD_KEY_PREFIX + upload_id
                self.redis.set(upload_key + ":completed", str(summary["id"]), ex=25 * 60 * 60)
                self.redis.expire(upload_key, self.UPLOAD_TTL_SECONDS)
                self.redis.expire(upload_key + ":parts", self.UPLOAD_TTL_SECONDS)
                for index in range(total_chunks):
                    object_name = f"{self.CHUNK_OBJECT_PREFIX}{upload_id}/part-{index}"
                    try:
                        self.storage.remove_object(object_name)
                    except Exception:
                        logger.warning(
                            "chunk_object_cleanup_failed upload_id=%s chunk_index=%s media_id=%s",
                            upload_id, index, summary["id"], exc_info=True,
                        )
                return summary
            finally:
                merged_file.unlink(missing_ok=True)

    def _completed_upload(self, upload_id: str, user_id: int) -> dict | None:
        key = self.UPLOAD_KEY_PREFIX + upload_id + ":completed"
        raw_media_id = self.redis.get(key)
        if raw_media_id is None:
            return None
        if re.fullmatch(r"[+-]?\d+", raw_media_id) is None:
            self.redis.delete(key)
            return None
        media_id = int(raw_media_id)
        if media_id < -(2**63) or media_id >= 2**63:
            self.redis.delete(key)
            return None
        if self.repository_factory is None:
            raise RuntimeError("media repository is unavailable")
        repository = self.repository_factory()
        try:
            row = repository.get_by_id(media_id)
            owned_media_source(row, user_id)
            return row
        finally:
            repository.close()
