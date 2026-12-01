import json
import os

from .agent_modes import PROFILES
from .analysis_checkpoints import parse_agent_plan
from .analysis_route import SYSTEM_POLICY
from .evidence_models import RetrievalModel


SEARCH_TOOL = {"type": "function", "function": {
    "name": "searchEvidence", "description": "在视频的时间轴证据中检索与问题相关的片段，返回时间戳、语音文字和 OCR 文本。",
    "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "检索关键词或问题描述"}},
                   "required": ["query"]},
}}


def _text(value, default="") -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError("模型文本格式不正确")
    return value.strip()


def _texts(value) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError("模型文本列表格式不正确")
    return value


def normalize_result(value: dict) -> dict:
    if not isinstance(value, dict):
        raise ValueError("模型产物格式不正确")
    evidence, sections = value.get("evidence"), value.get("sections")
    evidence = [] if evidence is None else evidence
    sections = [] if sections is None else sections
    if not isinstance(evidence, list) or not isinstance(sections, list):
        raise ValueError("模型产物列表格式不正确")
    normalized = []
    for item in evidence:
        if not isinstance(item, dict) or type(item.get("timestampMs", 0)) is not int or not 0 <= item.get("timestampMs", 0) < 2**63:
            raise ValueError("模型证据时间戳不正确")
        normalized.append({"timestampMs": item.get("timestampMs", 0), "source": _text(item.get("source"), "UNKNOWN"),
                           "content": _text(item.get("content")), "claim": _text(item.get("claim"))})
    normalized_sections = []
    for section in sections:
        if not isinstance(section, dict):
            raise ValueError("模型段落格式不正确")
        normalized_sections.append({"key": _text(section.get("key")), "title": _text(section.get("title")),
                                    "items": _texts(section.get("items"))})
    return {"title": _text(value.get("title"), "未命名分析"), "conclusions": _texts(value.get("conclusions")),
            "evidence": normalized, "suggestions": _texts(value.get("suggestions")), "sections": normalized_sections}


def normalize_critique(value: dict | None) -> dict:
    if value is None:
        value = {"passed": False, "feedback": ["Critic 未返回有效结果"]}
    if not isinstance(value, dict) or (value.get("passed") is not None and type(value["passed"]) is not bool):
        raise ValueError("Critic 结果格式不正确")
    timestamps = value.get("requiredTimestamps")
    timestamps = [] if timestamps is None else timestamps
    if not isinstance(timestamps, list) or any(type(item) is not int or not -(2**63) <= item < 2**63 for item in timestamps):
        raise ValueError("Critic 时间戳格式不正确")
    return {"passed": value.get("passed") is True, "feedback": _texts(value.get("feedback")),
            "missingRequirements": _texts(value.get("missingRequirements")),
            "unsupportedClaims": _texts(value.get("unsupportedClaims")), "requiredTimestamps": timestamps}


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class FollowUpModel(RetrievalModel):
    def __init__(self, trace) -> None:
        super().__init__(trace)
        if float(os.getenv("AGENT_MAX_ESTIMATED_COST", "0")) > 0 and (trace.input_price == 0 or trace.output_price == 0):
            raise ValueError("启用 Agent 成本预算时必须配置输入和输出 Token 单价")

    def _structured(self, stage: str, prompt: str, parser):
        response = self._chat(prompt, trace=self.trace, stage=stage)
        try:
            return parser(self._parse(response))
        except (ValueError, TypeError):
            self.trace.increment("structuredOutputRetries")
            return parser(self._parse(self._chat(prompt + "\n请严格返回合法 JSON，不要添加解释或代码块。",
                                                 trace=self.trace, stage=stage)))

    def _plan(self, stage: str, context: dict, mode: str, prefix: str, extra="") -> dict:
        prompt = (prefix + "\n任务必须能够仅依靠 VideoContext 中的 ASR、OCR 和时间戳证据完成。"
                  '\n只返回 JSON：{"understoodGoal":"对用户目标的明确理解","tasks":["任务1","任务2"]}\n'
                  + extra + "\nVideoContext:\n" + _json(context))
        if PROFILES[mode][0]:
            prompt += "\n\n本次分析模式的额外拆解要求：" + PROFILES[mode][0]
        return self._structured(stage, prompt, lambda value: parse_agent_plan(_json(value)))

    def agent_plan(self, context: dict, mode: str) -> dict:
        return self._plan("PLANNER", context, mode,
                          "你是 Video Agent 的 Planner。理解用户目标，并拆成 1 到 5 个有序、非空、可验证的任务。")

    def repair_plan(self, context: dict, plan: dict, mode: str) -> dict:
        return self._plan("PLANNER_REPAIR", context, mode,
                          "你是 Video Agent 的 Planner。上一份计划 JSON 可以解析，但业务结构不完整。请补全目标理解和 1 到 5 个非空任务。",
                          "InvalidPlan:\n" + _json(plan))

    def replan(self, context: dict, plan: dict, critique: dict, mode: str) -> dict:
        return self._plan("REPLANNER", context, mode,
                          "你是 Video Agent 的 Planner。Critic 发现当前计划遗漏了用户要求，请保留有效任务，只补充或调整遗漏部分，保持 1 到 5 个任务。",
                          "CurrentPlan:\n" + _json(plan) + "\nCritic:\n" + _json(critique))

    def execute(self, context: dict, plan: dict, critique: dict | None, mode: str) -> dict:
        prompt = """你是 Video Agent 的 Executor。按照计划分析 VideoContext 并生成结构化产物。
逐项执行 Plan 中的任务，最终产物必须覆盖全部任务。
conclusions 中的每条结论都必须至少绑定一条真实证据。
面向用户的标题、结论、建议和段落使用通俗中文，不要输出 OCR @0-60000ms 等内部引用标记；需要引用时写“画面文字 [00:00]”或“语音内容 [02:00]”，时间必须来自证据。证据 source 保留下面约定的枚举，content 保留原文。
evidence.claim 必须原样复制它所支持的 conclusion，timestampMs 必须落在原始片段内，source 只能是 ASR、OCR 或 ASR+OCR。
不得使用视频上下文之外的事实。如果存在 Critic 反馈，只修正被指出的问题，并保留已经核验通过的结论和证据。
只返回 JSON：{"title":"产物标题","conclusions":["结论"],"evidence":[{"timestampMs":120000,"source":"ASR","content":"原始证据内容","claim":"结论"}],"suggestions":["建议"]}
Plan:
""" + _json(plan) + "\nPreviousCritique:\n" + _json(critique) + "\nVideoContext:\n" + _json(context)
        if PROFILES[mode][1]:
            prompt += ("\n\n本次分析模式的额外产物要求：" + PROFILES[mode][1]
                       + '\n在返回的 JSON 中额外包含一个 "sections" 数组，每个元素形如 {"key":"英文标识","title":"面向用户的标题","items":["要点"]}；'
                       + "仍需保留 title、conclusions、evidence、suggestions，且额外段落也须基于视频内容。")
        return self._structured("EXECUTOR", prompt, normalize_result)

    def critique(self, context: dict, plan: dict, result: dict, mode: str) -> dict:
        prompt = """你是 Video Agent 的 Critic，只负责检查，不负责改写产物。
检查是否覆盖用户目标及 Planner 任务、结构完整、每条结论都有 evidence.claim 绑定、时间戳来源与原文在 VideoContext 中可核验，不能使用视频外的事实。
只有全部满足时 passed 才能为 true。feedback 只填基于当前上下文可直接重写的修改动作；missingRequirements 填遗漏要求；unsupportedClaims 填需要重新检索的无证据结论；requiredTimestamps 填需定向加载的时间戳，无需补充时返回空数组。
只返回 JSON：{"passed":false,"feedback":["具体修改建议"],"missingRequirements":[],"unsupportedClaims":[],"requiredTimestamps":[]}
Plan:
""" + _json(plan) + "\nDraft:\n" + _json(result) + "\nVideoContext:\n" + _json(context)
        if PROFILES[mode][2]:
            prompt += "\n\n本次审查模式的额外校验要求：" + PROFILES[mode][2]
        return self._structured("CRITIC", prompt, normalize_critique)

    def tools(self, messages: list[dict]) -> dict:
        if not messages or messages[0].get("role") != "system":
            messages = [{"role": "system", "content": SYSTEM_POLICY}] + messages
        return self._request_chat(messages, trace=self.trace, stage="FOLLOW_UP_RETRIEVAL", tools=[SEARCH_TOOL])


def get_follow_up_model():
    return FollowUpModel
