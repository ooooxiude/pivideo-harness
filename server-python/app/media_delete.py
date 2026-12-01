import json
import logging
import os
import re
from collections.abc import Callable
from pathlib import Path
from urllib.request import Request, urlopen

from dotenv import load_dotenv

from .media import MediaRepository, invalidate_media_list, owned_media_source
from .storage import MinioSourceResolver

logger = logging.getLogger(__name__)


class QdrantMediaCleaner:
    def __init__(self) -> None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        self.enabled = os.getenv("QDRANT_ENABLED", "true").lower() == "true"
        self.base_url = os.getenv("QDRANT_URL", "http://localhost:6333").rstrip("/")
        self.api_key = os.getenv("QDRANT_API_KEY", "")
        self.collection = os.getenv("QDRANT_COLLECTION", "video_chunks")
        if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", self.collection) is None:
            raise ValueError("Qdrant collection name is invalid")

    def delete_media(self, media_id: int) -> None:
        if not self.enabled:
            return
        body = json.dumps({
            "filter": {"must": [{"key": "mediaId", "match": {"value": media_id}}]}
        }).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["api-key"] = self.api_key
        request = Request(
            f"{self.base_url}/collections/{self.collection}/points/delete?wait=true",
            data=body,
            headers=headers,
            method="POST",
        )
        with urlopen(request, timeout=10) as response:
            response.read()


def get_vector_cleaner() -> Callable[[], QdrantMediaCleaner]:
    return QdrantMediaCleaner


class MediaDeletionService:
    def __init__(self, repository: MediaRepository, redis_client, storage: MinioSourceResolver,
                 vectors: QdrantMediaCleaner) -> None:
        self.repository = repository
        self.redis = redis_client
        self.storage = storage
        self.vectors = vectors

    def delete(self, media_id: int, user_id: int) -> None:
        source = owned_media_source(self.repository.get_by_id(media_id), user_id)
        self.repository.delete_owned(media_id, user_id)

        self._try_cleanup("media_object", lambda: self.storage.remove_file(source))
        self.purge_runtime(media_id)
        self._try_cleanup("list_cache", lambda: self._invalidate_list(user_id))

    def purge_runtime(self, media_id: int) -> None:
        """Also used when an in-flight worker notices the media was deleted."""
        context = self._load_context(media_id)
        self._try_cleanup("evidence_frames", lambda: self._delete_frames(context))
        self._try_cleanup("redis", lambda: self.redis.delete(
            f"media:md5:{media_id}",
            f"transcription:active:{media_id}",
            f"transcription:state:{media_id}",
        ))
        self._try_cleanup("checkpoints", lambda: self._delete_checkpoints(media_id))
        self._try_cleanup("telemetry", lambda: self._delete_telemetry(media_id))
        self._try_cleanup("vectors", lambda: self.vectors.delete_media(media_id))

    def _load_context(self, media_id: int) -> dict | None:
        try:
            cached = self.redis.hget(f"agent:checkpoint:{media_id}", "context")
            if cached:
                return json.loads(cached)
        except Exception:
            logger.warning("media_context_cache_read_failed media_id=%s", media_id, exc_info=True)
        try:
            payload = self.repository.get_context_payload(media_id)
            return json.loads(payload) if payload else None
        except Exception:
            logger.warning("media_context_read_failed media_id=%s", media_id, exc_info=True)
            return None

    def _delete_frames(self, context: dict | None) -> None:
        if context is None:
            return
        frames = {
            frame
            for segment in context.get("segments", [])
            for frame in segment.get("evidenceFrames", [])
            if isinstance(frame, str) and self.storage.is_managed_file(frame, "evidence-frames")
        }
        for frame in frames:
            self._try_cleanup("evidence_frame", lambda frame=frame: self.storage.remove_file(frame))

    def _delete_checkpoints(self, media_id: int) -> None:
        self.repository.delete_checkpoints(media_id)
        index_key = f"agent:checkpoint:{media_id}:goals"
        keys = [f"agent:checkpoint:{media_id}", f"agent:feedback:{media_id}", index_key]
        keys.extend(self.redis.smembers(index_key))
        self.redis.delete(*keys)

    def _delete_telemetry(self, media_id: int) -> None:
        index_key = f"agent:trace:task:{media_id}:goals"
        latest_keys = self.redis.smembers(index_key)
        trace_ids = [self.redis.get(key) for key in latest_keys]
        keys = [index_key, *latest_keys, *(f"agent:trace:{trace_id}" for trace_id in trace_ids if trace_id)]
        self.redis.delete(*keys)

    def _invalidate_list(self, user_id: int) -> None:
        invalidate_media_list(self.redis, user_id)

    def _try_cleanup(self, artifact: str, action: Callable[[], object]) -> None:
        try:
            action()
        except Exception:
            logger.warning("media_cleanup_failed artifact=%s", artifact, exc_info=True)
