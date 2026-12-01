import json
import logging
import math

logger = logging.getLogger(__name__)
CACHE_TTL = 7 * 24 * 60 * 60
STAGES = frozenset("""
QUEUED CONSUMING VIDEO_CONTEXT CONTEXT_COMPLETED CHUNKS_COMPLETED RETRIEVAL AGENT_LOOP
PLAN_COMPLETED EXECUTOR_STARTED EXECUTOR_COMPLETED CRITIC_STARTED CRITIC_PASSED
CRITIC_RETRY_REQUIRED EVIDENCE_REFRESHED ANALYSIS_COMPLETED ANALYSIS_COMPLETED_WITH_WARNINGS
BUDGET_EXHAUSTED RETRYING COMPLETED COMPLETED_REUSED FAILED DEAD_LETTERED MANUAL_REPLAY
REVISION_PENDING REVISION_APPLIED TRANSCRIPTION ASR DISPATCH_FAILED
""".split())


def parse_agent_state(payload: str) -> dict | None:
    value = json.loads(payload)
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("goal"), str) or not value["goal"].strip():
        raise ValueError("Agent Checkpoint 格式不正确")
    if not isinstance(value.get("round", 0), int) or value.get("round", 0) < 0:
        raise ValueError("Agent Checkpoint 轮次不正确")
    if value.get("result") is not None and not isinstance(value["result"], dict):
        raise ValueError("Agent 结果格式不正确")
    if value.get("critique") is not None and not isinstance(value["critique"], dict):
        raise ValueError("Agent Critic 结果格式不正确")
    if value.get("plan") is not None and not isinstance(value["plan"], dict):
        raise ValueError("Agent 计划格式不正确")
    result = value.get("result")
    if result is not None:
        if result.get("title") is not None and not isinstance(result["title"], str):
            raise ValueError("Agent 标题格式不正确")
        for field in ("conclusions", "suggestions", "evidence", "sections"):
            items = result.get(field)
            if items is not None and (not isinstance(items, list) or any(item is None for item in items)):
                raise ValueError("Agent 结果列表格式不正确")
        for evidence in result.get("evidence") or []:
            if not isinstance(evidence, dict):
                raise ValueError("Agent 证据格式不正确")
            timestamp = evidence.get("timestampMs", 0)
            if type(timestamp) is not int or not 0 <= timestamp < 2**63:
                raise ValueError("Agent 证据时间戳不正确")
            for field in ("source", "content", "claim"):
                if evidence.get(field) is not None and not isinstance(evidence[field], str):
                    raise ValueError("Agent 证据文本格式不正确")
        for section in result.get("sections") or []:
            if not isinstance(section, dict) or (section.get("title") is not None and not isinstance(section["title"], str)):
                raise ValueError("Agent 结果段落格式不正确")
            if section.get("items") is not None and not isinstance(section["items"], list):
                raise ValueError("Agent 段落列表格式不正确")
    return value


def parse_video_context(payload: str) -> dict | None:
    value = json.loads(payload)
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("source"), str) or not value["source"].strip():
        raise ValueError("视频上下文来源不正确")
    user_goal = value.get("userGoal")
    if user_goal is not None and not isinstance(user_goal, str):
        raise ValueError("视频上下文目标不正确")
    return {"source": value["source"], "userGoal": (user_goal or "").strip(),
            "segments": _parse_video_segments(value.get("segments"))}


def _parse_video_segments(segments) -> list[dict]:
    if segments is None:
        segments = []
    if not isinstance(segments, list):
        raise ValueError("视频片段列表不正确")
    normalized = []
    for segment in segments:
        if not isinstance(segment, dict):
            raise ValueError("视频片段格式不正确")
        start, end = segment.get("startMs", 0), segment.get("endMs", 0)
        if type(start) is not int or type(end) is not int or not 0 <= start < end < 2**63:
            raise ValueError("视频片段时间范围不正确")
        transcript = segment.get("transcript")
        if transcript is not None and not isinstance(transcript, str):
            raise ValueError("视频转写文本不正确")
        item = {"startMs": start, "endMs": end, "transcript": (transcript or "").strip()}
        for field in ("ocrTexts", "evidenceFrames"):
            texts = segment.get(field)
            if texts is None:
                texts = []
            if not isinstance(texts, list) or any(not isinstance(text, str) for text in texts):
                raise ValueError("视频片段文本列表不正确")
            item[field] = texts
        normalized.append(item)
    return normalized


def parse_video_chunks(payload: str) -> list[dict] | None:
    value = json.loads(payload)
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError("视频分段列表不正确")
    chunks = []
    for chunk in value:
        if not isinstance(chunk, dict):
            raise ValueError("视频分段格式不正确")
        start, end = chunk.get("startTime", 0), chunk.get("endTime", 0)
        if type(start) is not int or type(end) is not int or not 0 <= start < end < 2**63:
            raise ValueError("视频分段时间范围不正确")
        summary = chunk.get("segmentSummary")
        keywords, embedding = chunk.get("keywords") or [], chunk.get("embedding") or []
        if summary is not None and not isinstance(summary, str):
            raise ValueError("视频分段摘要不正确")
        if not isinstance(keywords, list) or any(not isinstance(item, str) for item in keywords):
            raise ValueError("视频分段关键词不正确")
        if not isinstance(embedding, list) or any(type(item) not in (float, int) or not math.isfinite(item) for item in embedding):
            raise ValueError("视频分段向量不正确")
        chunks.append({"startTime": start, "endTime": end, "segmentSummary": (summary or "").strip(),
                       "keywords": keywords, "embedding": embedding,
                       "rawSegments": _parse_video_segments(chunk.get("rawSegments"))})
    return chunks


def parse_revision(payload: str) -> dict | None:
    value = json.loads(payload)
    if value is not None and not isinstance(value, dict):
        raise ValueError("Agent 修订 Checkpoint 格式不正确")
    return value


def parse_agent_plan(payload: str) -> dict | None:
    value = json.loads(payload)
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Agent 计划格式不正确")
    understood_goal = value.get("understoodGoal")
    if understood_goal is not None and not isinstance(understood_goal, str):
        raise ValueError("Agent 计划目标格式不正确")
    tasks = value.get("tasks")
    if tasks is None:
        tasks = []
    if not isinstance(tasks, list) or any(not isinstance(task, str) for task in tasks):
        raise ValueError("Agent 计划任务格式不正确")
    return {"understoodGoal": (understood_goal or "").strip(), "tasks": tasks}


class AnalysisCheckpoints:
    def __init__(self, repository, redis_client) -> None:
        self.repository = repository
        self.redis = redis_client

    def _evict(self, key: str, field: str) -> None:
        try:
            self.redis.hdel(key, field)
        except Exception:
            logger.warning("analysis_checkpoint_cache_evict_failed field=%s", field)

    def _cache(self, key: str, field: str, payload: str) -> None:
        try:
            self.redis.hset(key, mapping={field: payload})
            self.redis.expire(key, CACHE_TTL)
        except Exception:
            logger.warning("analysis_checkpoint_cache_write_failed field=%s", field)
            self._evict(key, field)

    def _read(self, media_id: int, checkpoint: str, redis_key: str, field: str, parser):
        try:
            payload = self.redis.hget(redis_key, field)
            if payload is not None:
                return parser(payload)
        except Exception:
            logger.warning("analysis_checkpoint_cache_read_failed media_id=%s field=%s", media_id, field)
            self._evict(redis_key, field)
        payload = self.repository.get_checkpoint_payload(media_id, checkpoint)
        if payload is None:
            return None
        try:
            value = parser(payload)
        except (ValueError, TypeError) as exc:
            raise RuntimeError("读取 Agent Checkpoint 失败") from exc
        # Rehydrating a field must not reset the current task stage.
        self._cache(redis_key, field, payload)
        return value

    def load_result(self, media_id: int, digest: str) -> dict | None:
        return self._read(media_id, f"goal:{digest}:result",
                          f"agent:checkpoint:{media_id}:goal:{digest}", "result", parse_agent_state)

    def load_context(self, media_id: int) -> dict | None:
        return self._read(media_id, "media:context", f"agent:checkpoint:{media_id}", "context", parse_video_context)

    def save_context(self, media_id: int, context: dict) -> None:
        context = {**context, "userGoal": ""}
        payload = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        self.repository.upsert_checkpoint(media_id, "media:context", "CONTEXT_COMPLETED", payload,
                                          stage_checkpoint_key="media:stage")
        self._cache(f"agent:checkpoint:{media_id}", "context", payload)

    def save_stage(self, media_id: int, digest: str, stage: str) -> None:
        if stage not in STAGES:
            raise ValueError("未知分析阶段")
        self.repository.upsert_checkpoint(media_id, f"goal:{digest}:stage", stage, None)
        self._cache(f"agent:checkpoint:{media_id}:goal:{digest}", "stage", stage)


    def load_chunks(self, media_id: int) -> list[dict] | None:
        return self._read(media_id, "media:chunks", f"agent:checkpoint:{media_id}", "chunks", parse_video_chunks)

    def save_chunks(self, media_id: int, chunks: list[dict]) -> None:
        payload = json.dumps(chunks, ensure_ascii=False, separators=(",", ":"))
        self.repository.upsert_checkpoint(media_id, "media:chunks", "CHUNKS_COMPLETED", payload,
                                          stage_checkpoint_key="media:stage")
        key = f"agent:checkpoint:{media_id}"
        try:
            self.redis.hset(key, mapping={"chunks": payload, "stage": "CHUNKS_COMPLETED"})
            self.redis.expire(key, CACHE_TTL)
        except Exception:
            logger.warning("analysis_chunks_cache_write_failed media_id=%s", media_id)
            self._evict(key, "chunks")
            self._evict(key, "stage")

    def load_critic_state(self, media_id: int, digest: str) -> dict | None:
        return self._read(media_id, f"goal:{digest}:criticState",
                          f"agent:checkpoint:{media_id}:goal:{digest}", "criticState", parse_agent_state)

    def save_goal_field(self, media_id: int, digest: str, field: str, stage: str, value: dict) -> None:
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        self.repository.upsert_checkpoint(media_id, f"goal:{digest}:{field}", stage, payload,
                                          stage_checkpoint_key=f"goal:{digest}:stage")
        key = f"agent:checkpoint:{media_id}:goal:{digest}"
        try:
            self.redis.hset(key, mapping={field: payload, "stage": stage})
            self.redis.expire(key, CACHE_TTL)
        except Exception:
            logger.warning("analysis_goal_cache_write_failed media_id=%s field=%s", media_id, field)
            self._evict(key, field)
            self._evict(key, "stage")
        try:
            index = f"agent:checkpoint:{media_id}:goals"
            self.redis.sadd(index, key)
            self.redis.expire(index, CACHE_TTL)
        except Exception:
            logger.warning("analysis_checkpoint_index_write_failed media_id=%s", media_id)

    def load_plan(self, media_id: int, digest: str) -> dict | None:
        return self._read(media_id, f"goal:{digest}:plan",
                          f"agent:checkpoint:{media_id}:goal:{digest}", "plan", parse_agent_plan)

    def load_revision(self, media_id: int, digest: str) -> dict | None:
        return self._read(media_id, f"revision:{digest}",
                          f"agent:checkpoint:{media_id}:goal:{digest}:revision", "revision", parse_revision)



    def load_stage(self, media_id: int, digest: str) -> str | None:
        key = f"agent:checkpoint:{media_id}:goal:{digest}"
        try:
            cached = self.redis.hget(key, "stage")
            if cached in STAGES:
                return cached
            if cached is not None:
                self._evict(key, "stage")
        except Exception:
            logger.warning("analysis_stage_cache_read_failed media_id=%s", media_id)
        persisted = self.repository.get_checkpoint_stage(media_id, f"goal:{digest}:stage")
        if persisted is not None:
            self._cache(key, "stage", persisted)
        return persisted if persisted in STAGES else None
