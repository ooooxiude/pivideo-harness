"""Shared Pi research validation; legacy Python execution engine removed."""
import copy
import logging

from .agent_evaluation import _normalize_text, _supported
from .agent_modes import PROFILES
from .follow_up_models import normalize_critique

logger = logging.getLogger(__name__)


def valid_plan(plan: dict | None) -> bool:
    return bool(plan and isinstance(plan.get("understoodGoal"), str) and plan["understoodGoal"].strip()
                and isinstance(plan.get("tasks"), list) and 1 <= len(plan["tasks"]) <= 5
                and all(isinstance(task, str) and task.strip() and len(task.encode("utf-16-le")) // 2 <= 500
                        for task in plan["tasks"]))


def missing_sections(result: dict | None, mode: str) -> list[str]:
    present = {section.get("key", "").strip() for section in (result or {}).get("sections") or []
               if section and section.get("items")}
    return [key for key in PROFILES[mode][3] if key not in present]


def valid_result(result: dict | None, mode: str) -> bool:
    return bool(result and result.get("title", "").strip() and result.get("conclusions")
                and result.get("evidence") and not missing_sections(result, mode))


def enforce_critique(context: dict, result: dict, critique: dict | None, mode: str) -> dict:
    critique = copy.deepcopy(normalize_critique(critique))
    for condition, message in (
        (not result.get("title", "").strip(), "补充明确的产物标题"),
        (not result["conclusions"], "补充覆盖 Planner 任务的核心结论"),
        (not result["evidence"], "为核心结论补充带时间戳的 ASR 或 OCR 证据"),
    ):
        if condition:
            critique["feedback"].append(message)
            critique["passed"] = False
    missing = missing_sections(result, mode)
    if missing:
        critique["feedback"].append("补充当前分析模式要求的结构化段落: " + ", ".join(missing))
        critique["passed"] = False
    if any(critique[field] for field in ("feedback", "missingRequirements", "unsupportedClaims", "requiredTimestamps")):
        critique["passed"] = False
    if not critique["passed"] and not any(critique[field] for field in
                                          ("feedback", "missingRequirements", "unsupportedClaims", "requiredTimestamps")):
        critique["feedback"] = ["重新检查目标覆盖、结构完整性和证据绑定"]
    if not result["evidence"]:
        return critique
    supported = [_supported(context["segments"], evidence) for evidence in result["evidence"]]
    unsupported = [claim for claim in result["conclusions"] if not _normalize_text(claim) or not any(
        support and _normalize_text(claim) == _normalize_text(evidence.get("claim"))
        for evidence, support in zip(result["evidence"], supported))]
    invalid = [evidence for evidence, support in zip(result["evidence"], supported) if not support]
    logger.info(
        "harness_evidence_review conclusions=%s evidence=%s valid_evidence=%s invalid_evidence=%s unsupported_claims=%s invalid_timestamps=%s",
        len(result["conclusions"]),
        len(result["evidence"]),
        sum(bool(item) for item in supported),
        len(invalid),
        len(unsupported),
        [item["timestampMs"] for item in invalid],
    )
    if invalid or unsupported:
        critique["passed"] = False
        for claim in unsupported:
            if claim not in critique["unsupportedClaims"]:
                critique["unsupportedClaims"].append(claim)
        for evidence in invalid:
            critique["unsupportedClaims"].append("证据无法在原始 ASR/OCR 中核验: " + str(evidence["timestampMs"]))
            if evidence["timestampMs"] not in critique["requiredTimestamps"]:
                critique["requiredTimestamps"].append(evidence["timestampMs"])
        critique["feedback"].append("为每条结论重新检索并绑定可核验的时间戳证据")
    return critique
