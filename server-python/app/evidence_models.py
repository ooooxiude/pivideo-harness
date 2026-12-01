import json
import math
import os
from urllib.request import Request, urlopen

from .analysis_route import ModeClassifier
from .agent_budget import check_budget, remaining_timeout

RETRIEVAL_PROMPT = """你是 Video Agent 的检索规划器。把用户目标改写成适合检索长视频证据的查询。
semanticQuery 用于检索语音、摘要和上下文语义。
keywords 保留人物、概念、事件和专有名词。
visualKeywords 只保留可能出现在字幕、PPT、代码或画面文字中的词；没有则返回空数组。
不回答用户问题，只返回 JSON：
{"semanticQuery":"完整、明确的检索语句","keywords":["关键词"],"visualKeywords":["画面文字关键词"]}
用户目标：
"""
SUMMARY_PROMPT = """压缩以下五分钟视频片段，保留人物、事件、观点、结论以及重要 OCR 信息。
只返回 JSON：
{"segmentSummary":"不超过 200 字的片段摘要","keywords":["关键词1","关键词2","关键词3"]}
原始片段：
"""


def normalized_terms(value, limit=None) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(item is not None and not isinstance(item, str) for item in value):
        raise ValueError("关键词列表格式不正确")
    terms = list(dict.fromkeys(item.strip() for item in value if item is not None and item.strip()))
    return terms[:limit] if limit is not None else terms


class RetrievalModel(ModeClassifier):
    def __init__(self, trace) -> None:
        super().__init__()
        self.trace = trace
        self.embedding_model = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3")
        self.trace.input_price = float(os.getenv("LLM_INPUT_PRICE_PER_MILLION", "0"))
        self.trace.output_price = float(os.getenv("LLM_OUTPUT_PRICE_PER_MILLION", "0"))
        if any(not math.isfinite(price) or price < 0 for price in (trace.input_price, trace.output_price)):
            raise ValueError("模型 Token 单价不能为负数")

    @staticmethod
    def _intent(content: str) -> dict:
        result = ModeClassifier._parse(content)
        semantic = result.get("semanticQuery")
        if semantic is not None and not isinstance(semantic, str):
            raise ValueError("检索查询格式不正确")
        return {"semanticQuery": (semantic or "").strip(),
                "keywords": normalized_terms(result.get("keywords"), 16),
                "visualKeywords": normalized_terms(result.get("visualKeywords"), 16)}

    def plan(self, query: str) -> dict:
        prompt = RETRIEVAL_PROMPT + query
        content = self._chat(prompt, trace=self.trace, stage="RETRIEVAL_PLANNER")
        try:
            return self._intent(content)
        except (ValueError, TypeError):
            self.trace.increment("structuredOutputRetries")
            return self._intent(self._chat(prompt + "\n请严格返回合法 JSON，不要添加解释或代码块。",
                                           trace=self.trace, stage="RETRIEVAL_PLANNER"))

    def summarize(self, segments: list[dict]) -> dict:
        content = self._chat(SUMMARY_PROMPT + json.dumps(segments, ensure_ascii=False),
                             trace=self.trace, stage="CHUNK_SUMMARY")
        result = self._parse(content)
        summary = result.get("segmentSummary")
        if summary is not None and not isinstance(summary, str):
            raise ValueError("分段摘要格式不正确")
        return {"segmentSummary": (summary or "").strip(), "keywords": normalized_terms(result.get("keywords"))}

    def embed(self, text: str) -> list[float]:
        if not text.strip():
            return []
        request = Request(self.base_url + "/embeddings", data=json.dumps({
            "model": self.embedding_model, "input": text,
        }, ensure_ascii=False).encode(), headers={"Authorization": f"Bearer {self.api_key}",
                                                 "Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=remaining_timeout(120)) as response:
            payload = json.load(response)
        check_budget("Embedding")
        data = payload.get("data") or []
        values = data[0].get("embedding") if data else None
        if not isinstance(values, list) or not values or any(
                type(value) not in (float, int) or not math.isfinite(value) for value in values):
            raise ValueError("Embedding vector is empty or invalid")
        return values


def get_retrieval_model():
    return RetrievalModel
