import math
import re
import time

from .agent_trace import SearchTrace
from .agent_budget import BudgetExceeded
from .analysis_checkpoints import AnalysisCheckpoints
from .analysis_route import acquire_rate_permit
from .analysis_submit import AnalysisSubmitError
from .evidence_models import normalized_terms


def require_ai_quota(redis_client, user_id: int) -> None:
    try:
        allowed = acquire_rate_permit(redis_client, f"limit:ai:user:{user_id}", 5) and acquire_rate_permit(
            redis_client, "limit:ai:global", 30)
    except Exception as exc:
        raise AnalysisSubmitError(503, "AI 服务限流器暂不可用，请稍后再试") from exc
    if not allowed:
        raise AnalysisSubmitError(429, "AI 请求过于频繁，请稍后再试")


def normalize_query(value: str) -> str:
    if not value.strip() or len(value.encode("utf-16-le")) // 2 > 500:
        raise ValueError("检索问题不能为空且不能超过 500 字")
    return value.strip()


def _normalize(value: str) -> str:
    return re.sub(r"\s+", "", value.lower(), flags=re.ASCII)


def _term_score(terms: list[str], content: str) -> float:
    terms = list(dict.fromkeys(_normalize(term) for term in terms if _normalize(term)))
    content = _normalize(content)
    return sum(term in content for term in terms) / len(terms) if terms else 0


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0
    norm = math.sqrt(sum(value * value for value in left)) * math.sqrt(sum(value * value for value in right))
    return sum(a * b for a, b in zip(left, right)) / norm if norm else 0


def _truncate(value: str, length: int) -> str:
    # Preserve whole Unicode characters at Java UTF-16 length boundaries.
    return value.encode("utf-16-le")[:length * 2].decode("utf-16-le", errors="ignore")


def _fallback_terms(query: str) -> list[str]:
    terms = [term for term in re.split(r"[\s，。！？、,.;:：；!?]+", query.strip(), flags=re.ASCII)
             if len(term.encode("utf-16-le")) // 2 >= 2]
    return list(dict.fromkeys(terms))[:8] or [query.strip()]

def get_segment_context(
    context: dict,
    timestamp_ms: int,
    before_ms: int = 30000,
    after_ms: int = 30000,
) -> dict:
    if timestamp_ms < 0:
        raise ValueError("Invalid timestamp")

    if not 0 <= before_ms <= 60000 or not 0 <= after_ms <= 60000:
        raise ValueError("Invalid context window")

    if before_ms + after_ms == 0:
        raise ValueError("Empty context window")

    start_ms = max(0, timestamp_ms - before_ms)
    end_ms = timestamp_ms + after_ms

    candidates = [
        segment for segment in context["segments"]
        if segment["endMs"] > start_ms
        and segment["startMs"] < end_ms
    ]

    candidates.sort(key=lambda item: item["startMs"])

    segments = []

    for segment in candidates[:8]:
        segments.append({
            "startMs": segment["startMs"],
            "endMs": segment["endMs"],
            "transcript": segment["transcript"][:1500],
            "ocrTexts": [
                text[:300] for text in segment["ocrTexts"][:5]
            ],
        })

    return {
        "timestampMs": timestamp_ms,
        "windowStartMs": start_ms,
        "windowEndMs": end_ms,
        "segments": segments,
        "truncated": len(candidates) > 8 or any(
            len(segment["transcript"]) > 1500
            or len(segment["ocrTexts"]) > 5
            or any(len(text) > 300 for text in segment["ocrTexts"])
            for segment in candidates[:8]
        ),
    }

class EvidenceSearchService:
    def __init__(self, repository, redis_client, model_factory, vector_factory) -> None:
        self.checkpoints = AnalysisCheckpoints(repository, redis_client)
        self.redis = redis_client
        self.model_factory, self.vector_factory = model_factory, vector_factory
        self.model = self.vectors = None

    def _model_call(self, method: str, argument, metric: str, fallback):
        try:
            if self.model is None:
                self.model = self.model_factory(self.trace)
            return getattr(self.model, method)(argument)
        except BudgetExceeded:
            raise
        except Exception:
            self.trace.increment(metric)
            return fallback()

    def _vector_store(self):
        if self.vectors is None:
            self.vectors = self.vector_factory()
        return self.vectors

    def _embed(self, text: str) -> list[float]:
        return self._model_call("embed", text, "embeddingFallbacks", lambda: [])

    def _build_chunks(self, segments: list[dict]) -> list[dict]:
        groups = {}
        for segment in sorted(segments, key=lambda item: item["startMs"]):
            start = segment["startMs"] // 300000 * 300000
            groups.setdefault(start, []).append(segment)
        chunks = []
        for start, raw in groups.items():
            def fallback():
                text = " ".join(text for segment in raw
                                if (text := segment["transcript"] + " " + " ".join(normalized_terms(segment["ocrTexts"]))).strip())
                return {"segmentSummary": _truncate(text, 500), "keywords": []}

            summary = self._model_call("summarize", raw, "summaryFallbacks", fallback)
            keywords = normalized_terms(summary["keywords"])
            text = summary["segmentSummary"] + "\n" + " ".join(keywords)
            chunks.append({"startTime": start, "endTime": start + 300000,
                           "segmentSummary": summary["segmentSummary"].strip(), "keywords": keywords,
                           "rawSegments": raw, "embedding": self._embed(text)})
        return chunks

    def _resolve_chunks(self, media_id: int, segments: list[dict]) -> list[dict]:
        chunks = self.checkpoints.load_chunks(media_id)
        if chunks:
            self.trace.increment("chunkCheckpointHits")
            return chunks
        chunks = self._build_chunks(segments)
        self.checkpoints.save_chunks(media_id, chunks)
        try:
            self._vector_store().upsert(media_id, chunks)
            self.trace.increment("vectorStoreWrites", len(chunks))
        except BudgetExceeded:
            raise
        except Exception:
            self.trace.increment("vectorStoreFallbacks")
        return chunks

    def _rank(self, media_id: int, query: str, chunks: list[dict], *, segments_only=False, rewrite_query=True) -> list[dict]:
        def fallback():
            terms = _fallback_terms(query)
            return {"semanticQuery": query, "keywords": terms, "visualKeywords": terms}

        # Pi already formulates a search query. Keep semantic retrieval, but avoid
        # another generative model request inside every agent tool call.
        intent = self._model_call("plan", query, "retrievalIntentFallbacks", fallback) if rewrite_query else fallback()
        if not intent["semanticQuery"].strip():
            intent = fallback()
        embedding = self._embed(intent["semanticQuery"])
        scores = {}
        if embedding:
            try:
                for hit in self._vector_store().search(media_id, embedding, 6):
                    scores[(hit["startMs"], hit["endMs"])] = hit["score"]
            except BudgetExceeded:
                raise
            except Exception:
                self.trace.increment("vectorStoreFallbacks")

        ranked = []
        for chunk in chunks:
            semantic = scores.get((chunk["startTime"], chunk["endTime"]))
            if semantic is None:
                semantic = _cosine(embedding, chunk["embedding"])
            text = " ".join([chunk["segmentSummary"], " ".join(chunk["keywords"]),
                             " ".join(segment["transcript"] for segment in chunk["rawSegments"])])
            visual = " ".join(text for segment in chunk["rawSegments"] for text in normalized_terms(segment["ocrTexts"]))
            score = semantic * 0.6 + _term_score(intent["keywords"], text) * 0.25 + _term_score(intent["visualKeywords"], visual) * 0.15
            ranked.append((score, chunk))
        ranked.sort(key=lambda item: -item[0])
        ranked = ranked[:3]
        if ranked:
            self.trace.value("retrievalTopScore", ranked[0][0])
            self.trace.increment("retrievalChunks", len(ranked))
        segments = []
        for score, chunk in ranked:
            for segment in chunk["rawSegments"]:
                transcript_score = _term_score(intent["keywords"], segment["transcript"])
                visual_score = _term_score(intent["visualKeywords"], " ".join(normalized_terms(segment["ocrTexts"])))
                total = score * 0.55 + transcript_score * 0.25 + visual_score * 0.20
                segments.append((total, segment, transcript_score, visual_score))
        segments.sort(key=lambda item: (-item[0], item[1]["startMs"]))
        if segments_only:
            return [item[1] for item in segments]
        return [self._hit(segment, transcript_score, visual_score)
                for _, segment, transcript_score, visual_score in segments[:8]]

    def _within_budget(self, context: dict, candidates: list[dict]) -> dict:
        selected, used = [], 0
        for segment in candidates:
            chars = sum(len(text.encode("utf-16-le")) // 2 for text in [segment["transcript"], *segment["ocrTexts"]])
            if selected and used + chars > 24000:
                continue
            selected.append(segment)
            used += chars
        self.trace.increment("contextSegmentsDropped", len(candidates) - len(selected))
        self.trace.value("contextChars", used)
        return {**context, "segments": sorted(selected, key=lambda item: item["startMs"])}

    def select_relevant(self, media_id: int, context: dict) -> dict:
        segments = context["segments"]
        if not segments or segments[-1]["endMs"] <= 300000:
            return self._within_budget(context, segments)
        chunks = self._resolve_chunks(media_id, segments)
        return self._within_budget(context, self._rank(media_id, context["userGoal"], chunks, segments_only=True))

    def refine(self, media_id: int, full: dict, selected: dict, critique: dict) -> dict:
        candidates = {}
        for segment in full["segments"]:
            margin = max(60000, segment["endMs"] - segment["startMs"])
            if any(max(0, segment["startMs"] - margin) <= timestamp < segment["endMs"] + margin
                   for timestamp in critique["requiredTimestamps"]):
                candidates[(segment["startMs"], segment["endMs"])] = segment
        query = "\n".join([full["userGoal"], *(" ".join(critique[field]) for field in
                                                ("feedback", "missingRequirements", "unsupportedClaims"))])
        retry = self.select_relevant(media_id, {**full, "userGoal": query})
        for segment in retry["segments"] + selected["segments"]:
            candidates.setdefault((segment["startMs"], segment["endMs"]), segment)
        return self._within_budget(full, list(candidates.values()))

    @staticmethod
    def _hit(segment: dict, transcript_score: float, visual_score: float) -> dict:
        ocr = normalized_terms(segment["ocrTexts"])
        transcript = segment["transcript"]
        source = "ASR+OCR" if transcript and ocr else "OCR" if ocr else "ASR" if transcript else "时间片段"
        preferred = " ".join(ocr) if visual_score > transcript_score else transcript
        preferred = preferred or (" ".join(ocr) if ocr else transcript) or "该时间段暂无可展示文本"
        snippet = re.sub(r"\s+", " ", preferred, flags=re.ASCII).strip()
        if len(snippet.encode("utf-16-le")) // 2 > 180:
            snippet = _truncate(snippet, 180) + "..."
        return {"startMs": segment["startMs"], "endMs": segment["endMs"], "source": source,
                "snippet": snippet, "transcript": transcript, "ocrTexts": ocr}

    def search(self, media_id: int, query: str, context: dict, *, rewrite_query=True) -> list[dict]:
        self.trace = SearchTrace(self.redis, media_id, query)
        started, success = time.monotonic(), False
        try:
            result = []
            if context["segments"]:
                chunks = self._resolve_chunks(media_id, context["segments"])
                result = self._rank(media_id, query, chunks, rewrite_query=rewrite_query)
            success = True
            return result
        finally:
            self.trace.stage("RETRIEVAL", started, success)
