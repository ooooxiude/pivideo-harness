import unicodedata

from .agent_feedback import AgentFeedbackService
from .analysis_checkpoints import AnalysisCheckpoints
from .analysis_submit import goal_digest, normalize_mode


def _normalize_text(value: str | None) -> str:
    # Java's [\p{P}\p{S}\s]+ removes Unicode punctuation/symbols and ASCII whitespace.
    return "".join(char for char in (value or "").lower()
                   if unicodedata.category(char)[0] not in ("P", "S") and char not in " \t\n\r\f\v")


def _timestamp_covered(segments: list[dict], evidence: dict) -> bool:
    timestamp = evidence.get("timestampMs", 0)
    return any(segment["startMs"] <= timestamp < segment["endMs"] for segment in segments)


def _supported(segments: list[dict], evidence: dict) -> bool:
    content = _normalize_text(evidence.get("content"))
    source = (evidence.get("source") or "UNKNOWN").upper()
    if not content or ("ASR" not in source and "OCR" not in source):
        return False
    timestamp = evidence.get("timestampMs", 0)
    for segment in segments:
        if not segment["startMs"] <= timestamp < segment["endMs"]:
            continue
        texts = []
        if "ASR" in source:
            texts.append(segment["transcript"])
        if "OCR" in source:
            texts.extend(segment["ocrTexts"])
        if content in _normalize_text(" ".join(texts)):
            return True
    return False


def _feedback_mode(value: str | None) -> str:
    try:
        return normalize_mode(value)
    except ValueError:
        # Historical feedback follows AnalysisMode.fromNullable rather than HTTP validation.
        return "GENERAL"


class AgentEvaluationService:
    def __init__(self, repository, redis_client) -> None:
        self.checkpoints = AnalysisCheckpoints(repository, redis_client)
        self.feedback = AgentFeedbackService(redis_client)

    def evaluate(self, media_id: int, goal: str, mode: str) -> dict:
        digest = goal_digest(goal, mode)
        context = self.checkpoints.load_context(media_id)
        state = self.checkpoints.load_result(media_id, digest)
        if state is None:
            state = self.checkpoints.load_critic_state(media_id, digest)
        feedback = [item for item in self.feedback.load(media_id)
                    if goal in (item["goal"], item["correctedGoal"]) and _feedback_mode(item["mode"]) == mode]
        result = (state or {}).get("result") or {}
        evidence = result.get("evidence") or []
        conclusions = result.get("conclusions") or []
        segments = (context or {}).get("segments", [])
        supported = [_supported(segments, item) for item in evidence]
        supported_claims = sum(
            bool(_normalize_text(claim)) and any(
                support and _normalize_text(claim) == _normalize_text(item.get("claim"))
                for item, support in zip(evidence, supported)
            ) for claim in conclusions
        )
        rated = [item for item in feedback if item["rating"] is not None]
        title = "未命名分析" if result.get("title") is None else result["title"]
        return {
            "structuredValid": bool(result and title.strip() and conclusions and evidence),
            "timestampCoverageRate": sum(_timestamp_covered(segments, item) for item in evidence) / len(evidence) if evidence else 0,
            "evidenceSupportRate": sum(supported) / len(evidence) if evidence else 0,
            "claimEvidenceSupportRate": supported_claims / len(conclusions) if conclusions else 0,
            "criticPassed": ((state or {}).get("critique") or {}).get("passed") is True,
            "userAcceptanceRate": sum(item["rating"] > 0 for item in rated) / len(rated) if rated else 0,
            "feedbackSamples": len(feedback),
        }
