import base64
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
from uuid import UUID
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator
from pydantic_core import PydanticCustomError

from .analysis_submit import AnalysisSubmitError
from .agent_budget import BudgetExceeded, check_budget, remaining_timeout


class PiBudgetError(BudgetExceeded):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


class PiOutputError(AnalysisSubmitError):
    retryable = False


def _load_config():
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)


def _long_value(value):
    if value is None:
        return None
    try:
        if isinstance(value, bool) or (isinstance(value, str) and not re.fullmatch(r"[+-]?[0-9]+", value.strip())):
            raise ValueError()
        parsed = int(value)
        if not -(2**63) <= parsed < 2**63:
            raise ValueError()
        return parsed
    except (TypeError, ValueError, OverflowError):
        raise PydanticCustomError("pi_json_invalid", "请求参数不合法")


def _required_text(value: str | None, limit: int | None = None) -> str:
    if value is None or not value.strip():
        raise ValueError("不能为空")
    if limit is not None and len(value.encode("utf-16-le")) // 2 > limit:
        raise ValueError(f"长度不能超过 {limit}")
    # Java validates the raw text; the public Pi prompt is not trimmed.
    return value


class PiChatRequest(BaseModel):
    prompt: str | None = Field(default=None, validate_default=True)

    @field_validator("prompt")
    @classmethod
    def validate_prompt(cls, value):
        return _required_text(value, 500)


class PiVideoSearchRequest(PiChatRequest):
    requestId: UUID | None = None
    mediaId: int | None = Field(default=None, validate_default=True)

    @field_validator("mediaId", mode="before")
    @classmethod
    def parse_id(cls, value):
        return _long_value(value)

    @field_validator("mediaId")
    @classmethod
    def require_id(cls, value):
        if value is None:
            raise ValueError("不能为空")
        return value


class PiInternalSearchRequest(BaseModel):
    mediaId: int | None = Field(default=None, validate_default=True)
    userId: int | None = Field(default=None, validate_default=True)
    capability: str | None = Field(default=None, validate_default=True)
    query: str | None = Field(default=None, validate_default=True)

    @field_validator("mediaId", "userId", mode="before")
    @classmethod
    def parse_ids(cls, value):
        return _long_value(value)

    @field_validator("mediaId", "userId")
    @classmethod
    def validate_ids(cls, value):
        if value is None:
            raise ValueError("不能为空")
        if value <= 0:
            raise ValueError("必须大于 0")
        return value

    @field_validator("capability")
    @classmethod
    def validate_capability(cls, value):
        return _required_text(value)

    @field_validator("query")
    @classmethod
    def validate_query(cls, value):
        return _required_text(value, 300)

class PiInternalContextRequest(BaseModel):
    mediaId: int
    userId: int
    capability: str
    timestampMs: int
    beforeMs: int = 30000
    afterMs: int = 30000

class PiInternalTaskRequest(BaseModel):
    mediaId: int
    userId: int
    capability: str


class PiInternalAnalysisStatusRequest(PiInternalTaskRequest):
    goal: str
    mode: str = "GENERAL"

class PiInternalHistoryRequest(PiInternalTaskRequest):
    limit: int = Field(default=5, ge=1, le=10)
    offset: int = Field(default=0, ge=0, le=1000000)


class PiInternalReportRequest(PiInternalTaskRequest):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class PiProgressRequest(BaseModel):
    mediaId: int = Field(gt=0)
    userId: int = Field(gt=0)
    capability: str = Field(min_length=1, max_length=512)
    goal: str = Field(min_length=1, max_length=16000)
    mode: str
    stage: str
    plan: dict | None = None
    researchTaskId: UUID


class PiReviewRequest(BaseModel):
    mediaId: int = Field(gt=0)
    userId: int = Field(gt=0)
    capability: str = Field(min_length=1, max_length=512)
    mode: str
    result: dict
    critique: dict


def _encode_url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _decode_url(value: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]*={0,2}", value):
        raise ValueError("invalid base64url")
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


class PiCapabilityService:
    def __init__(self):
        _load_config()
        self.secret = os.getenv("PI_SERVICE_TOKEN", "").encode("utf-8")

    def _sign(self, encoded: str) -> bytes:
        return hmac.new(self.secret, encoded.encode("utf-8"), hashlib.sha256).digest()

    @staticmethod
    def _lifetime() -> int:
        duration_ms = int(os.getenv("AGENT_MAX_DURATION_MS", "120000"))
        if not 0 < duration_ms <= 3600000:
            raise ValueError("AGENT_MAX_DURATION_MS must be 1-3600000")
        return max(180, math.ceil(duration_ms / 1000) + 60)

    def issue(self, user_id: int, media_id: int) -> str:
        if len(self.secret) < 16:
            raise RuntimeError("PI_SERVICE_TOKEN must have >=16 UTF-8 bytes")
        payload = f"{user_id}:{media_id}:{int(time.time()) + self._lifetime()}"
        encoded = _encode_url(payload.encode("utf-8"))
        return encoded + "." + _encode_url(self._sign(encoded))

    def verify(self, ticket: str, user_id: int, media_id: int) -> bool:
        try:
            if not self.secret or not isinstance(ticket, str):
                return False
            parts = ticket.split(".")
            if len(parts) != 2 or len(parts[0]) > 200 or len(parts[1]) > 100:
                return False
            if not hmac.compare_digest(self._sign(parts[0]), _decode_url(parts[1])):
                return False
            fields = _decode_url(parts[0]).decode("utf-8").split(":")
            if len(fields) != 3 or any(not re.fullmatch(r"[+-]?[0-9]+", field) for field in fields):
                return False
            user, media, expiry = (int(field) for field in fields)
            if any(not -(2**63) <= value < 2**63 for value in (user, media, expiry)):
                return False
            now = int(time.time())
            return user == user_id and media == media_id and now <= expiry <= now + self._lifetime()
        except (ValueError, TypeError, UnicodeError):
            return False

    def require_service(self, peer: str | None, supplied: str | None, *, forwarded: bool = False) -> None:
        # Internal calls are direct. Do not accept rewritten proxy identities.
        if forwarded or peer not in ("127.0.0.1", "::1", "0:0:0:0:0:0:0:1"):
            raise AnalysisSubmitError(403, "loopback only")
        if not self.secret.strip() or supplied is None or not hmac.compare_digest(self.secret, supplied.encode("utf-8")):
            raise AnalysisSubmitError(401, "invalid service token")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_pi_request(request, timeout):
    return build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=timeout)


def _reject_json_constant(value):
    raise ValueError("invalid JSON number")


class PiAgentClient:
    def __init__(self):
        _load_config()
        base = os.getenv("PI_AGENT_URL", "http://127.0.0.1:3100")
        parsed = urlsplit(base)
        if (parsed.scheme.lower() != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
                or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment
                or (parsed.port is not None and not 1 <= parsed.port <= 65535)):
            raise ValueError("Pi Agent endpoint must be local HTTP in stage 3")
        self.base_url = base if base.endswith("/") else base + "/"
        self.token = os.getenv("PI_SERVICE_TOKEN", "")

    def chat(self, prompt: str) -> dict:
        return self._invoke("agent/chat", {"prompt": prompt})

    def video_search(self, prompt: str, media_id: int, capability: str, user_id: int, request_id: UUID | None = None) -> dict:
        body = {"prompt": prompt, "mediaId": media_id, "capability": capability, "userId": user_id}
        if request_id is not None:
            body["runId"] = str(request_id)
        return self._invoke("agent/video-search", body)

    def analyze(self, goal: str, media_id: int, user_id: int, capability: str,
                mode: str, *, research_task_id: str) -> dict:
        body = {"goal": goal, "mediaId": media_id, "userId": user_id,
                "capability": capability, "mode": mode,
                "maxRounds": int(os.getenv("AGENT_MAX_ROUNDS", "2"))}
        body["researchTaskId"] = str(UUID(research_task_id))
        return self._invoke("agent/analyze", body, structured=True)

    def _invoke(self, path: str, body: dict, *, structured: bool = False) -> dict:
        if not self.token.strip():
            raise AnalysisSubmitError(503, "Pi Agent token missing")
        request = Request(urljoin(self.base_url, path), method="POST", data=json.dumps(body, ensure_ascii=False).encode(),
                          headers={"Content-Type": "application/json; charset=utf-8", "x-agent-service-token": self.token})
        try:
            with open_pi_request(request, timeout=remaining_timeout(300) if structured else 120) as response:
                result = json.load(response, parse_constant=_reject_json_constant)
        except HTTPError as exc:
            status = exc.code
            try:
                failure = json.loads(exc.read(16384))
                if not isinstance(failure, dict):
                    failure = {}
            except (OSError, ValueError, TypeError):
                failure = {}
            finally:
                exc.close()
            if not structured and status == 409 and failure.get("errorCode") == "USER_CANCELLED":
                raise AnalysisSubmitError(409, "本次智能问答已取消") from None
            if not structured and status == 503 and failure.get("errorCode") == "RUN_TERMINAL_UNCONFIRMED":
                raise AnalysisSubmitError(503, "任务终态未确认，未发布回答，请查看运行账本") from None
            if structured and failure.get("errorCode") == "ANALYSIS_BUDGET_EXCEEDED":
                reason = failure.get("budgetReason")
                if reason not in ("TOOL_CALL_BUDGET_EXCEEDED", "TOKEN_BUDGET_EXCEEDED", "COST_BUDGET_EXCEEDED", "INVALID_MODEL_USAGE", "DEADLINE"):
                    reason = "ANALYSIS_BUDGET_EXCEEDED"
                raise PiBudgetError(reason) from None
            if structured and failure.get("errorCode") == "INVALID_STRUCTURED_OUTPUT":
                detail = failure.get("error")
                detail = detail[:2000] if isinstance(detail, str) else "Invalid structured output"
                raise PiOutputError(502, "Pi Agent: " + detail) from None
            raise AnalysisSubmitError(502, f"Pi Agent returned HTTP {status}") from None
        except (URLError, OSError, ValueError, TimeoutError):
            if structured:
                check_budget("Pi Agent")
            raise AnalysisSubmitError(502, "Pi Agent request failed") from None
        if not isinstance(result, dict) or result.get("success") is not True:
            raise AnalysisSubmitError(502, "Invalid Pi Agent response")
        if structured:
            if not isinstance(result.get("plan"), dict) or not isinstance(result.get("result"), dict) or not isinstance(result.get("critique"), dict):
                raise AnalysisSubmitError(502, "Invalid Pi Agent response")
            return result
        if not isinstance(result.get("answer"), str):
            raise AnalysisSubmitError(502, "Invalid Pi Agent response")
        return result


def get_pi_agent_client():
    return PiAgentClient


def get_pi_capability_service():
    return PiCapabilityService
