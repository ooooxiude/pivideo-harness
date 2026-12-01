import hashlib
import logging
import re

from .analysis_route import MODE_REASONS, acquire_rate_permit
from .media import owned_media_source

logger = logging.getLogger(__name__)
DEFAULT_GOAL = "理解视频核心内容并生成结构化分析报告"


class AnalysisSubmitError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = status_code * 100


def normalize_goal(value: str) -> str:
    if not value.strip() or len(value.encode("utf-16-le")) // 2 > 500:
        raise ValueError("分析目标不能为空且不能超过 500 字")
    return value.strip()


def normalize_mode(value: str | None) -> str:
    if value is None or not value.strip():
        return "GENERAL"
    mode = value.strip().upper()
    if mode not in MODE_REASONS:
        raise ValueError("不支持的分析模式: " + value)
    return mode


def goal_digest(goal: str, mode: str) -> str:
    value = goal if mode == "GENERAL" else mode + "␟" + goal
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AnalysisSubmissionService:
    def __init__(self, repository, redis_client, publisher_factory) -> None:
        self.repository = repository
        self.redis = redis_client
        self.publisher_factory = publisher_factory

    def _content_hash(self, media_id: int, row: dict) -> str:
        key = f"media:md5:{media_id}"
        cached = None
        try:
            cached = self.redis.get(key)
        except Exception:
            logger.warning("media_hash_cache_read_failed media_id=%s", media_id)
        value = cached if cached and cached.strip() else row.get("content_hash")
        if value and value.strip() and not cached:
            try:
                self.redis.set(key, value)
            except Exception:
                logger.warning("media_hash_cache_write_failed media_id=%s", media_id)
        return value.lower() if value and re.fullmatch(r"[a-fA-F0-9]{32}", value) else f"media-{media_id}"
    
    #这个请求有没有权限，以及需不需要提交新任务
    def submit(self, media_id: int, raw_goal: str, raw_mode: str | None, user_id: int) -> int:
        #整理目标和模式
        goal = normalize_goal(raw_goal)
        mode = normalize_mode(raw_mode)
        #查视频，并检查是不是你的
        row = self.repository.get_by_id(media_id)
        owned_media_source(row, user_id)
        digest = goal_digest(goal, mode)
        from .analysis_checkpoints import parse_agent_state
        from .research_execution import submit_managed
        payload = self.repository.get_checkpoint_payload(media_id, f"goal:{digest}:result")
        saved = parse_agent_state(payload) if payload is not None else None
        if saved is not None and saved.get("result") is not None:
            return 200
        return submit_managed(self, media_id, goal, mode, user_id, self._content_hash(media_id, row))

    def revise(self, feedback: dict, user_id: int) -> int:
        raise AnalysisSubmitError(409, "暂不支持按新计划重跑，请提交新的研究目标")
