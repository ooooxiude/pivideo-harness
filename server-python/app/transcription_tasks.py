from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
import json
import logging
import threading

from .media import invalidate_media_list

logger = logging.getLogger(__name__)
ACTIVE_TTL = 2 * 60 * 60


class TranscriptionRuntimeState:
    def __init__(self, redis_client):
        self.redis = redis_client

    def set_state(self, media_id: int, state: str, ttl: int) -> None:
        try:
            self.redis.set(f"transcription:state:{media_id}", state, ex=ttl)
        except Exception:
            logger.warning("transcription_state_write_failed media_id=%s state=%s", media_id, state)

    def publish(self, media_id: int, state: str, message: str, stage: str, result=None) -> None:
        try:
            self.redis.publish("dovideo:task-events", json.dumps({
                "key": f"transcription:{media_id}:default", "event": {
                    "state": state, "result": result, "message": message, "stage": stage,
                },
            }, ensure_ascii=False))
        except Exception:
            logger.warning("transcription_event_publish_failed media_id=%s", media_id)

    def clear_active(self, media_id: int) -> None:
        try:
            self.redis.delete(f"transcription:active:{media_id}")
        except Exception:
            logger.warning("transcription_active_cleanup_failed media_id=%s", media_id)

    def queue(self, media_id: int) -> bool:
        if not self.redis.set(f"transcription:active:{media_id}", "1", nx=True, ex=ACTIVE_TTL):
            return False
        self.set_state(media_id, "QUEUED", ACTIVE_TTL)
        self.publish(media_id, "QUEUED", "文字提取任务已排队", "QUEUED")
        return True

    def reject(self, media_id: int) -> None:
        self.clear_active(media_id)
        self.set_state(media_id, "FAILED", 600)
        self.publish(media_id, "FAILED", "任务队列已满，请稍后重试", "DISPATCH_FAILED")


class TranscriptionWorker:
    def __init__(self, repository_factory, session_store_factory, resolver_factory, transcriber_factory):
        self.repository_factory = repository_factory
        self.session_store_factory = session_store_factory
        self.resolver_factory = resolver_factory
        self.transcriber_factory = transcriber_factory

    def run(self, media_id: int) -> None:
        runtime = None
        with ExitStack() as resources:
            try:
                store = self.session_store_factory()
                resources.callback(store.close)
                runtime = TranscriptionRuntimeState(store.client)
                with closing(self.repository_factory()) as repository:
                    media = repository.get_by_id(media_id)
                if media is None:
                    return
                runtime.set_state(media_id, "PROCESSING", ACTIVE_TTL)
                runtime.publish(media_id, "PROCESSING", "正在识别视频语音", "ASR")
                source = self.resolver_factory().readable_source(media["file_path"])
                transcript = self.transcriber_factory().transcribe(source)
                # Reopen only for the narrow write; ASR never holds a database connection.
                with closing(self.repository_factory()) as repository:
                    if not repository.update_transcript(media_id, transcript):
                        return
                try:
                    invalidate_media_list(store.client, media["user_id"])
                except Exception:
                    logger.warning("media_list_cache_invalidation_failed user_id=%s", media["user_id"])
                runtime.set_state(media_id, "COMPLETED", 7 * 86400)
                runtime.publish(media_id, "COMPLETED", "任务完成", "COMPLETED", transcript)
                logger.info("transcription_completed media_id=%s", media_id)
            except Exception as exc:
                if runtime is not None:
                    runtime.set_state(media_id, "FAILED", 3600)
                    runtime.publish(media_id, "FAILED", "文字提取失败，请稍后重试", "FAILED")
                logger.warning("transcription_failed media_id=%s error_type=%s", media_id, type(exc).__name__)
            finally:
                if runtime is not None:
                    runtime.clear_active(media_id)


class TranscriptionDispatcher:
    def __init__(self, workers: int = 8, queue_capacity: int = 100):
        if workers < 1 or queue_capacity < 0:
            raise ValueError("转写线程池配置无效")
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="transcription")
        self.slots = threading.BoundedSemaphore(workers + queue_capacity)
        self.lock = threading.Lock()
        self.closed = False

    def submit(self, job):
        with self.lock:
            if self.closed or not self.slots.acquire(blocking=False):
                raise RuntimeError("转写任务队列已满或已关闭")
            try:
                future = self.executor.submit(job)
            except BaseException:
                self.slots.release()
                raise
        future.add_done_callback(lambda _: self.slots.release())
        return future

    def shutdown(self):
        with self.lock:
            self.closed = True
        self.executor.shutdown(wait=True)


_dispatcher = None
_dispatcher_lock = threading.Lock()


def _get_dispatcher():
    global _dispatcher
    with _dispatcher_lock:
        if _dispatcher is None:
            _dispatcher = TranscriptionDispatcher()
        return _dispatcher


def get_transcription_dispatcher():
    return _get_dispatcher


def shutdown_transcription_dispatcher():
    global _dispatcher
    with _dispatcher_lock:
        dispatcher, _dispatcher = _dispatcher, None
    if dispatcher is not None:
        dispatcher.shutdown()
