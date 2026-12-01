"""FastAPI-owned video analysis pipeline and renewable Redis consumer leases."""
import copy
import json
import logging
import os
import re
import threading
import time
import uuid
from contextlib import ExitStack, closing

from .analysis_checkpoints import AnalysisCheckpoints, CACHE_TTL

logger = logging.getLogger(__name__)
ACTIVE_TTL = 6 * 60 * 60
ACQUIRE = """
if redis.call('exists', KEYS[1]) == 0 then
 redis.call('hset', KEYS[1], ARGV[1], 1)
 redis.call('pexpire', KEYS[1], 30000)
 return 1
end
return 0
"""
RENEW = """
if redis.call('hexists', KEYS[1], ARGV[1]) == 1 then
 redis.call('pexpire', KEYS[1], 30000)
 return 1
end
return 0
"""
RELEASE = """
if redis.call('hexists', KEYS[1], ARGV[1]) == 1 then
 return redis.call('del', KEYS[1])
end
return 0
"""


class RedisLease:
    def __init__(self, redis_client, key, wait_seconds=0, stop_event=None):
        self.redis, self.key, self.wait_seconds = redis_client, key, wait_seconds
        self.owner, self.stop_event = str(uuid.uuid4()), stop_event or threading.Event()
        self.finished, self.lost = threading.Event(), threading.Event()
        self.thread = None

    def __enter__(self):
        deadline = time.monotonic() + self.wait_seconds
        while not self.stop_event.is_set():
            if self.redis.eval(ACQUIRE, 1, self.key, self.owner):
                self.thread = threading.Thread(target=self._renew, daemon=True, name="analysis-lease")
                self.thread.start()
                return self
            if time.monotonic() >= deadline:
                break
            self.stop_event.wait(min(.2, max(0, deadline - time.monotonic())))
        raise RuntimeError("分析任务锁暂不可用")

    def _renew(self):
        while not self.finished.wait(10):
            try:
                if self.redis.eval(RENEW, 1, self.key, self.owner):
                    continue
            except Exception:
                pass
            self.lost.set()
            return

    def check(self):
        if self.lost.is_set() or self.stop_event.is_set():
            raise RuntimeError("分析任务锁已失效")

    def __exit__(self, *args):
        self.finished.set()
        if self.thread:
            self.thread.join(timeout=4)
        try:
            self.redis.eval(RELEASE, 1, self.key, self.owner)
        except Exception:
            logger.warning("analysis_lease_release_failed")


class RepositoryProxy:
    """Keep SQL connections/transactions short across slow media/model operations."""
    def __init__(self, factory):
        self.factory = factory

    def __getattr__(self, name):
        def invoke(*args, **kwargs):
            with closing(self.factory()) as repository:
                return getattr(repository, name)(*args, **kwargs)
        return invoke


def _content_hash(message):
    value = message.get("contentHash")
    return value.lower() if isinstance(value, str) and re.fullmatch(r"[a-fA-F0-9]{32}", value) else f"media-{message['mediaId']}"


def _localize(context, source):
    localized = copy.deepcopy(context)
    localized["source"], localized["userGoal"] = source, ""
    for segment in localized.get("segments", []):
        if segment.get("evidenceFrames"):
            segment["evidenceFrames"] = [source + "#timestampMs=" + str(segment["startMs"])]
    return localized


class AnalysisProcessor:
    def __init__(self, repository, redis_client, builder, *, publisher_factory,
                 failed_repository, lease_factory=RedisLease):
        self.repository, self.redis, self.builder = repository, redis_client, builder
        self.publisher_factory, self.failed_repository = publisher_factory, failed_repository
        self.lease_factory = lease_factory
        self.checkpoints = AnalysisCheckpoints(repository, redis_client)

    def _event(self, media_id, digest, state, stage, message, result=None):
        try:
            self.redis.publish("dovideo:task-events", json.dumps({
                "key": f"analysis:{media_id}:{digest}", "event": {
                    "state": state, "stage": stage, "message": message, "result": result,
                }}, ensure_ascii=False))
        except Exception:
            logger.warning("analysis_worker_event_failed media_id=%s", media_id)

    def _dead_letter(self, message, attempt, error, poison=False):
        recorded = False
        try:
            self.failed_repository.record_failure(message, attempt, error)
            recorded = True
        except Exception:
            logger.warning("analysis_failure_record_failed")
        try:
            self.publisher_factory().publish(message if isinstance(message, dict) else {"invalidMessage": message})
        except Exception:
            if not (poison and recorded):
                raise
            logger.warning("analysis_poison_dead_letter_publish_failed")

    #先找已经保存的材料
    def _context(self, media_id, source, content_hash, trace):
        cached = self.checkpoints.load_context(media_id)
        if cached is not None:
            return cached
        with self.lease_factory(self.redis, f"lock:analysis-context:{content_hash}", wait_seconds=300) as lease:
            cached = self.checkpoints.load_context(media_id)
            if cached is not None:
                return cached
            owner = self.redis.get(f"analysis:context-owner:{content_hash}")
            shared = self.checkpoints.load_context(int(owner)) if owner and str(owner).isdigit() else None
            if shared is not None:
                context = _localize(shared, source)
            else:
                context = self.builder.build(source, "", trace)
            try:
                if lease is not None:
                    lease.check()
                self.checkpoints.save_context(media_id, context)
            except Exception:
                if shared is None:
                    self.builder.delete_evidence_frames(context)
                raise
            self.redis.set(f"analysis:context-owner:{content_hash}", str(media_id), ex=CACHE_TTL)
            return context

    def process(self, message):
        from .research_execution import managed_process
        # Never acknowledge a pre-upgrade message as successfully executed.
        if not isinstance(message, dict) or "taskId" not in message:
            raise RuntimeError("legacy analysis message pending; drain legacy queue before upgrade")
        return managed_process(self, message)


class _LeaseStop:
    def __init__(self, stop, lease):
        self.stop, self.lease = stop, lease

    def is_set(self):
        return self.stop.is_set() or self.lease.lost.is_set()

    def wait(self, timeout):
        deadline = time.monotonic() + timeout
        while not self.is_set() and time.monotonic() < deadline:
            self.stop.wait(min(.2, max(0, deadline - time.monotonic())))
        return self.is_set()


class AnalysisWorker:
    def __init__(self):
        self.stop_event, self.thread = threading.Event(), None
        self.recovery_thread = None

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._run, name="video-analysis-consumer", daemon=True)
        self.thread.start()
        self.recovery_thread = threading.Thread(target=self._recover_research, daemon=True, name="research-recovery")
        self.recovery_thread.start()

    def _recover_research(self):
        from .research_tasks import ResearchTasks
        while not self.stop_event.is_set():
            try:
                count = ResearchTasks().recover_expired()
                if count:
                    logger.info("research_expired_recovered count=%s", count)
            except Exception:
                logger.exception("research_recovery_failed")
            self.stop_event.wait(30)

    def _run(self):
        from .database import MysqlFailedTaskRepository, MysqlMediaRepository
        from .rocketmq import RocketMQPublisher
        from .rocketmq_consumer import RocketMQConsumer
        from .session import RedisSessionStore
        from .storage import MinioSourceResolver
        from .video_context import VideoContextBuilder
        while not self.stop_event.is_set():
            try:
                with closing(RedisSessionStore()) as store:
                    consumer = RocketMQConsumer()
                    with RedisLease(store.client, f"lock:python-analysis-consumer:{consumer.group}", stop_event=self.stop_event) as lease:
                        def publisher():
                            instance = RocketMQPublisher()
                            instance.topic = os.getenv("ROCKETMQ_ANALYSIS_DEAD_TOPIC", "video-analysis-dead-topic")
                            return instance
                        processor = AnalysisProcessor(RepositoryProxy(MysqlMediaRepository), store.client,
                            VideoContextBuilder(MinioSourceResolver()), publisher_factory=publisher,
                            failed_repository=RepositoryProxy(MysqlFailedTaskRepository))
                        #准备一个“收到消息后怎么办”的函数
                        def handle(message):
                            lease.check()
                            #把工作单交给真正的任务处理代码
                            processor.process(message)
                            lease.check()
                        logger.info("python_analysis_consumer_started")
                        #把处理函数交给消息接收器
                        consumer.run(handle, _LeaseStop(self.stop_event, lease))
            except Exception as error:
                logger.warning("python_analysis_consumer_waiting error_type=%s", type(error).__name__)
                self.stop_event.wait(3)

    def shutdown(self):
        self.stop_event.set()
        if self.recovery_thread:
            self.recovery_thread.join(timeout=5)
        if self.thread:
            # Do not close resources under a running model/FFmpeg operation.
            self.thread.join(timeout=10)


def create_analysis_worker():
    from dotenv import load_dotenv
    from pathlib import Path
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    if os.getenv("ANALYSIS_WORKER_ENABLED", "true").strip().lower() not in ("1", "true", "yes", "on"):
        return None
    return AnalysisWorker()
