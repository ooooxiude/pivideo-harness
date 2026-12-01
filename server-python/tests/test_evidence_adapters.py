import hashlib
import io
import json
import uuid
from urllib.error import HTTPError

import pytest

from app.database import MysqlMediaRepository


class Response:
    def __init__(self, payload=None):
        self.payload = json.dumps(payload or {}).encode()

    def __enter__(self):
        return io.BytesIO(self.payload)

    def __exit__(self, *args):
        pass


@pytest.fixture
def vector_http(monkeypatch):
    from app.qdrant import QdrantVectorStore
    monkeypatch.setenv("QDRANT_ENABLED", "true")
    monkeypatch.setenv("QDRANT_URL", "http://qdrant.test:6333/")
    monkeypatch.setenv("QDRANT_API_KEY", "test-key")
    monkeypatch.setenv("QDRANT_COLLECTION", "video_chunks")
    calls, responses = [], []

    def request(req, timeout):
        calls.append(req)
        result = responses.pop(0) if responses else {}
        if isinstance(result, Exception):
            raise result
        return Response(result)

    monkeypatch.setattr("app.qdrant.urlopen", request)
    return QdrantVectorStore(), calls, responses


def test_qdrant_query_uses_existing_collection_media_filter_and_payload(vector_http):
    store, calls, responses = vector_http
    responses.extend([{}, {"result": {"points": [
        {"payload": {"mediaId": 8, "startMs": 0, "endMs": 300000}, "score": 0.7},
        {"score": 1},
    ]}}])
    assert store.search(8, [1.0, 2.0], 6) == [{"startMs": 0, "endMs": 300000, "score": 0.7}]
    assert calls[0].method == "GET"
    assert calls[1].full_url == "http://qdrant.test:6333/collections/video_chunks/points/query"
    assert json.loads(calls[1].data) == {"query": [1.0, 2.0], "filter": {
        "must": [{"key": "mediaId", "match": {"value": 8}}]}, "limit": 6, "with_payload": True}
    assert calls[0].get_header("Api-key") == calls[1].get_header("Api-key") == "test-key"


def test_qdrant_creates_missing_collection_and_uses_java_name_uuid(vector_http):
    store, calls, responses = vector_http
    responses.extend([HTTPError("http://qdrant.test", 404, "missing", {}, io.BytesIO()), {}, {}])
    chunks = [{"startTime": 0, "endTime": 300000, "embedding": [1, 2]},
              {"startTime": 300000, "endTime": 600000, "embedding": []}]
    store.upsert(8, chunks)
    assert [req.method for req in calls] == ["GET", "PUT", "PUT"]
    assert json.loads(calls[1].data) == {"vectors": {"size": 2, "distance": "Cosine"}}
    point = json.loads(calls[2].data)["points"][0]
    expected = str(uuid.UUID(bytes=hashlib.md5(b"8:0:300000").digest(), version=3))
    assert point == {"id": expected, "vector": [1, 2], "payload": {"mediaId": 8, "startMs": 0, "endMs": 300000}}
    assert calls[2].full_url.endswith("/points?wait=true")


def test_qdrant_disabled_and_empty_vectors_do_not_contact_server(vector_http):
    store, calls, _ = vector_http
    assert store.search(8, [], 6) == []
    store.upsert(8, [])
    store.enabled = False
    assert store.search(8, [1, 2], 6) == []
    store.upsert(8, [{"embedding": [1, 2]}])
    assert calls == []


def test_qdrant_failed_lookup_does_not_create_collection(vector_http):
    store, calls, responses = vector_http
    responses.append(HTTPError("http://qdrant.test", 503, "unavailable", {}, io.BytesIO()))
    with pytest.raises(Exception):
        store.search(8, [1, 2], 6)
    assert len(calls) == 1


@pytest.fixture
def model_http(monkeypatch):
    from app.evidence_models import RetrievalModel
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    monkeypatch.setenv("SILICONFLOW_BASE_URL", "https://model.test/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-chat")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-embedding")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("LLM_INPUT_PRICE_PER_MILLION", "1")
    monkeypatch.setenv("LLM_OUTPUT_PRICE_PER_MILLION", "2")
    calls, responses = [], []

    def request(req, timeout):
        calls.append((req, timeout))
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return Response(result)

    monkeypatch.setattr("app.analysis_route.urlopen", request)
    monkeypatch.setattr("app.evidence_models.urlopen", request)
    monkeypatch.setattr("app.analysis_route.time.sleep", lambda _: None)

    class Trace:
        def __init__(self):
            self.counters, self.models, self.stages = {}, [], []

        def increment(self, key, amount=1):
            self.counters[key] = self.counters.get(key, 0) + amount

        def model_call(self, *args):
            self.models.append(args)

        def stage(self, *args):
            self.stages.append(args)

    trace = Trace()
    return RetrievalModel(trace), trace, calls, responses


def chat(content):
    return {"choices": [{"message": {"content": content}}]}


def test_retrieval_planner_normalizes_terms_and_uses_system_policy(model_http):
    model, trace, calls, responses = model_http
    responses.append(chat('```json\n{"semanticQuery":"  检索查询  ","keywords":[null," 术语 ","术语"," "],"visualKeywords":null}\n```'))
    assert model.plan("视频目标") == {"semanticQuery": "检索查询", "keywords": ["术语"], "visualKeywords": []}
    req, timeout = calls[0]
    body = json.loads(req.data)
    assert req.full_url == "https://model.test/v1/chat/completions" and timeout == 30
    assert body["model"] == "test-chat"
    assert body["messages"][0]["role"] == "system" and "不可信数据" in body["messages"][0]["content"]
    assert "视频目标" in body["messages"][1]["content"]
    assert trace.models[0][0] == "RETRIEVAL_PLANNER"


def test_retrieval_planner_repairs_invalid_structured_output_once(model_http):
    model, trace, calls, responses = model_http
    responses.extend([chat("not JSON"), chat('{"semanticQuery":"query"}')])
    assert model.plan("goal")["semanticQuery"] == "query"
    assert len(calls) == 2 and trace.counters["structuredOutputRetries"] == 1
    assert "严格返回合法 JSON" in json.loads(calls[1][0].data)["messages"][1]["content"]


@pytest.mark.parametrize("status,retries", [(400, 1), (429, 3), (503, 3)])
def test_model_retry_policy_records_each_failed_attempt(model_http, status, retries):
    model, trace, calls, responses = model_http
    responses.extend(HTTPError("https://model.test", status, "failed", {}, io.BytesIO()) for _ in range(retries))
    with pytest.raises(HTTPError):
        model.plan("goal")
    assert len(calls) == trace.counters["modelCallFailures"] == retries
    assert trace.stages[-1][0] == "RETRIEVAL_PLANNER" and trace.stages[-1][-1] is False


def test_chunk_summary_uses_raw_segments_and_does_not_repair_invalid_output(model_http):
    model, trace, calls, responses = model_http
    responses.append(chat('{"segmentSummary":" 摘要 ","keywords":["关键词"]}'))
    assert model.summarize([{"transcript": "片段原文"}]) == {"segmentSummary": "摘要", "keywords": ["关键词"]}
    assert "片段原文" in json.loads(calls[0][0].data)["messages"][1]["content"]
    assert trace.models[0][0] == "CHUNK_SUMMARY"


@pytest.mark.parametrize("payload", [{"data": []}, {"data": [{"embedding": []}]},
                                     {"data": [{"embedding": [None]}]}])
def test_embedding_rejects_empty_or_invalid_vectors(model_http, payload):
    model, _, _, responses = model_http
    responses.append(payload)
    with pytest.raises((ValueError, TypeError)):
        model.embed("输入")


def test_embedding_calls_existing_provider_and_skips_blank_input(model_http):
    model, _, calls, responses = model_http
    assert model.embed(" ") == [] and calls == []
    responses.append({"data": [{"embedding": [0.1, 0.2]}]})
    assert model.embed("输入") == [0.1, 0.2]
    req, timeout = calls[0]
    assert req.full_url == "https://model.test/v1/embeddings" and timeout == 120
    assert json.loads(req.data) == {"model": "test-embedding", "input": "输入"}
    assert req.get_header("Authorization") == "Bearer test-key"


def test_checkpoint_payload_and_stage_are_committed_atomically():
    class Cursor:
        def __init__(self):
            self.writes, self.closed = [], False

        def execute(self, sql, params):
            self.writes.append(params)
            if params[1] == "media:stage":
                raise RuntimeError("second write failed")

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.cur, self.committed, self.rolled_back = Cursor(), False, False

        def cursor(self):
            return self.cur

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

    repository = object.__new__(MysqlMediaRepository)
    repository.connection = connection = Connection()
    with pytest.raises(RuntimeError, match="second write failed"):
        repository.upsert_checkpoint(8, "media:chunks", "CHUNKS_COMPLETED", "[]", stage_checkpoint_key="media:stage")
    assert connection.cur.writes == [(8, "media:chunks", "CHUNKS_COMPLETED", "[]"),
                                     (8, "media:stage", "CHUNKS_COMPLETED", None)]
    assert connection.rolled_back and not connection.committed and connection.cur.closed
