import json
import logging
import re
from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

logger = logging.getLogger(__name__)
INSTANT = re.compile(
    r"(?P<base>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(?P<fraction>\d{1,9}))?"
    r"(?P<zone>Z|[+-]\d{2}:\d{2})"
)


def canonical_instant(value: str) -> str:
    match = INSTANT.fullmatch(value)
    if match is None:
        raise ValueError("invalid Instant")
    instant = datetime.fromisoformat(match["base"] + match["zone"].replace("Z", "+00:00"))
    instant = instant.astimezone(timezone.utc)
    base = instant.strftime("%Y-%m-%dT%H:%M:%S")
    fraction = (match["fraction"] or "").rstrip("0")
    if fraction:
        # Instant renders fractional precision in groups of 3, 6 or 9 digits.
        fraction = "." + fraction.ljust(((len(fraction) + 2) // 3) * 3, "0")
    return base + fraction + "Z"


def check_task_length(value: str | None) -> str | None:
    if value is not None and len(value.encode("utf-16-le")) // 2 > 500:
        raise ValueError("每条修正任务不能超过 500 字")
    return value


class AgentFeedbackRecord(BaseModel):
    mediaId: int | None = None
    goal: str | None = None
    mode: str | None = None
    rating: int | None = None
    errorType: str | None = None
    comment: str | None = None
    correctedGoal: str | None = None
    correctedTasks: list[str | None] | None = None
    evidenceTimestamp: int | None = None
    evidenceAccepted: bool | None = None
    createdAt: str | None = None

    @field_validator("createdAt")
    @classmethod
    def validate_instant(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return canonical_instant(value)
        except ValueError as exc:
            raise PydanticCustomError("feedback_json_invalid", "请求参数不合法") from exc

    @field_validator("mediaId", "evidenceTimestamp", "rating")
    @classmethod
    def validate_integer_range(cls, value: int | None, info: ValidationInfo) -> int | None:
        bits = 32 if info.field_name == "rating" else 64
        if value is not None and not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1):
            raise PydanticCustomError("feedback_json_invalid", "请求参数不合法")
        return value


class AgentFeedbackRequest(AgentFeedbackRecord):
    mediaId: int | None = Field(default=None, validate_default=True)
    goal: str | None = Field(default=None, validate_default=True)
    correctedTasks: list[Annotated[str | None, AfterValidator(check_task_length)]] | None = None

    @field_validator("mediaId")
    @classmethod
    def require_media_id(cls, value: int | None) -> int:
        if value is None:
            raise ValueError("mediaId 不能为空")
        return value

    @field_validator("goal")
    @classmethod
    def validate_goal(cls, value: str | None) -> str:
        if value is None or not value.strip():
            raise ValueError("分析目标不能为空")
        if len(value.encode("utf-16-le")) // 2 > 500:
            raise ValueError("分析目标不能超过 500 字")
        return value

    @field_validator("errorType", "comment", "correctedGoal")
    @classmethod
    def validate_text_lengths(cls, value: str | None, info: ValidationInfo) -> str | None:
        limits = {
            "errorType": (64, "错误类型不能超过 64 字"),
            "comment": (2000, "反馈说明不能超过 2000 字"),
            "correctedGoal": (500, "修正后的分析目标不能超过 500 字"),
        }
        maximum, message = limits[info.field_name]
        if value is not None and len(value.encode("utf-16-le")) // 2 > maximum:
            raise ValueError(message)
        return value

    @field_validator("correctedTasks")
    @classmethod
    def validate_task_count(cls, value):
        if value is not None and len(value) > 5:
            raise ValueError("修正任务最多 5 条")
        return value

    @field_validator("evidenceTimestamp")
    @classmethod
    def validate_timestamp(cls, value: int | None) -> int | None:
        if value is not None and value < 0:
            raise ValueError("证据时间戳不能为负数")
        return value

    def normalized(self, mode: str) -> dict:
        value = self.model_dump()
        value["mode"] = mode
        for field in ("goal", "errorType", "comment", "correctedGoal"):
            if value[field] is not None:
                value[field] = value[field].strip()
        value["correctedTasks"] = [task.strip() for task in self.correctedTasks or []
                                   if task is not None and task.strip()]
        value["createdAt"] = self.createdAt or canonical_instant(datetime.now(timezone.utc).isoformat())
        return value


class AgentFeedbackService:
    def __init__(self, redis_client) -> None:
        self.redis = redis_client

    def save(self, feedback: dict) -> None:
        key = f"agent:feedback:{feedback['mediaId']}"
        self.redis.rpush(key, json.dumps(feedback, ensure_ascii=False, separators=(",", ":")))
        self.redis.ltrim(key, -200, -1)
        self.redis.expire(key, 30 * 24 * 60 * 60)

    def load(self, media_id: int) -> list[dict]:
        values = self.redis.lrange(f"agent:feedback:{media_id}", 0, -1)
        result = []
        for value in values or []:
            try:
                result.append(AgentFeedbackRecord.model_validate_json(value).model_dump())
            except (ValueError, TypeError):
                logger.warning("agent_feedback_deserialize_failed media_id=%s", media_id)
        return result
