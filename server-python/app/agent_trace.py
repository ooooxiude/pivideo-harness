import json
import logging
import time
import uuid
from datetime import datetime, timezone

from .analysis_submit import goal_digest

logger = logging.getLogger(__name__)


def _reject_json_constant(value: str):
    raise ValueError("Invalid JSON number: " + value)


class AgentTraceService:
    def __init__(self, redis_client) -> None:
        self.redis = redis_client

    def latest(self, media_id: int, goal: str, mode: str) -> dict | None:
        try:
            digest = goal_digest(goal, mode)
            trace_id = self.redis.get(f"agent:trace:task:{media_id}:{digest}")
            payload = self.redis.get(f"agent:trace:{trace_id}") if trace_id is not None else None
            if payload is None:
                return {}
            snapshot = json.loads(payload, parse_constant=_reject_json_constant)
            if snapshot is not None and not isinstance(snapshot, dict):
                raise ValueError("Agent Trace 格式不正确")
            return snapshot
        except Exception:
            logger.warning("agent_trace_read_failed media_id=%s", media_id)
            return {}


class SearchTrace:
    def __init__(self, redis_client, media_id: int, query: str, mode: str = "GENERAL") -> None:
        self.redis = redis_client
        self.input_price = self.output_price = 0.0
        self.snapshot = {
            "traceId": str(uuid.uuid4()), "taskId": media_id, "goalDigest": goal_digest(query, mode),
            "startedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "stageDurationMs": {}, "counters": {}, "values": {}, "estimatedCost": 0.0,
        }
        self.flush()

    def increment(self, metric: str, amount: int = 1) -> None:
        counters = self.snapshot["counters"]
        counters[metric] = counters.get(metric, 0) + amount

    def value(self, metric: str, value: float) -> None:
        self.snapshot["values"][metric] = value

    def stage(self, stage: str, started: float, success: bool) -> None:
        durations = self.snapshot["stageDurationMs"]
        durations[stage] = durations.get(stage, 0) + int((time.monotonic() - started) * 1000)
        self.increment(stage + "Calls")
        if not success:
            self.increment("failedStages")
        self.flush()

    def model_call(self, stage: str, prompt: str, response: str, started: float) -> None:
        def tokens(text):
            non_ascii = sum(ord(char) > 127 for char in text)
            return max(1, non_ascii + (len(text) - non_ascii + 3) // 4) if text else 0

        inputs, outputs = tokens(prompt), tokens(response)
        self.increment("modelCalls")
        self.increment("inputTokensEstimated", inputs)
        self.increment("outputTokensEstimated", outputs)
        self.snapshot["estimatedCost"] += (inputs * self.input_price + outputs * self.output_price) / 1000000
        self.stage(stage, started, True)

    def flush(self) -> None:
        try:
            trace_id, media_id, digest = (self.snapshot[key] for key in ("traceId", "taskId", "goalDigest"))
            latest = f"agent:trace:task:{media_id}:{digest}"
            self.redis.set(f"agent:trace:{trace_id}", json.dumps(self.snapshot, ensure_ascii=False), ex=7 * 86400)
            self.redis.set(latest, trace_id, ex=7 * 86400)
            index = f"agent:trace:task:{media_id}:goals"
            self.redis.sadd(index, latest)
            self.redis.expire(index, 7 * 86400)
        except Exception:
            logger.warning("agent_trace_persist_failed media_id=%s", self.snapshot["taskId"])
