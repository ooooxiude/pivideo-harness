import json

import pytest
from fastapi.testclient import TestClient

from app.analysis_submit import goal_digest
from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


QUERY = "查找遍历顺序"


def segment(start=120000, transcript="二叉树前序遍历", ocr=None):
    return {"startMs": start, "endMs": start + 60000, "transcript": transcript,
            "ocrTexts": ["前序遍历：根 左 右"] if ocr is None else ocr, "evidenceFrames": []}


def chunk(start=0, segments=None, embedding=None):
    return {"startTime": start, "endTime": start + 300000, "segmentSummary": "二叉树",
            "keywords": ["前序遍历"], "rawSegments": segments if segments is not None else [segment()],
            "embedding": [1.0, 0.0] if embedding is None else embedding}


@pytest.fixture
def search_client():
    from app.evidence_models import get_retrieval_model
    from app.qdrant import get_vector_store

    class Redis:
        def __init__(self):
            self.values, self.hashes, self.ttls, self.sets = {}, {}, {}, {}
            self.reads, self.quotas = [], []
            self.allowed, self.fail_quota, self.fail_cache = True, False, False
            self.fail_trace = False
            self.closed = False

        def set(self, key, value, ex=None):
            if self.fail_trace and key.startswith("agent:trace:"):
                raise RuntimeError("trace unavailable")
            self.values[key], self.ttls[key] = value, ex

        def get(self, key):
            return self.values.get(key)

        def hget(self, key, field):
            self.reads.append((key, field))
            return self.hashes.get(key, {}).get(field)

        def hset(self, key, mapping):
            self.hashes.setdefault(key, {}).update(mapping)
            if self.fail_cache:
                raise RuntimeError("cache unavailable")

        def hdel(self, key, field):
            self.hashes.get(key, {}).pop(field, None)

        def expire(self, key, seconds):
            self.ttls[key] = seconds

        def sadd(self, key, member):
            self.sets.setdefault(key, set()).add(member)

        def eval(self, script, count, *args):
            self.quotas.append(args)
            if self.fail_quota:
                raise RuntimeError("limiter unavailable")
            return int(self.allowed)

        def close(self):
            self.closed = True

    class Repository:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "file_path": "video.mp4"}
            self.payloads = {"media:context": json.dumps({"source": "video.mp4", "segments": [segment()]})}
            self.writes = []
            self.closed = False

        def get_by_id(self, media_id):
            return self.row

        def get_checkpoint_payload(self, media_id, key):
            return self.payloads.get(key)

        def upsert_checkpoint(self, media_id, key, stage, payload, stage_checkpoint_key=None):
            self.writes.append((media_id, key, stage, payload, stage_checkpoint_key))
            self.payloads[key] = payload
            if stage_checkpoint_key:
                self.payloads[stage_checkpoint_key] = None

        def close(self):
            self.closed = True

    class Model:
        def __init__(self):
            self.calls = []
            self.fail = False

        def plan(self, query):
            self.calls.append(("plan", query))
            if self.fail:
                raise RuntimeError("planner unavailable")
            return {"semanticQuery": "前序遍历顺序", "keywords": ["二叉树遍历"], "visualKeywords": ["根 左 右"]}

        def summarize(self, segments):
            self.calls.append(("summarize", segments))
            if self.fail:
                raise RuntimeError("summary unavailable")
            return {"segmentSummary": "二叉树遍历", "keywords": [" 二叉树 ", "二叉树", " "]}

        def embed(self, text):
            self.calls.append(("embed", text))
            if self.fail:
                raise RuntimeError("embedding unavailable")
            return [1.0, 0.0]

    class Vectors:
        def __init__(self):
            self.writes, self.searches = [], []
            self.hits, self.fail = [], False

        def upsert(self, media_id, chunks):
            self.writes.append((media_id, chunks))
            if self.fail:
                raise RuntimeError("qdrant unavailable")

        def search(self, media_id, embedding, limit):
            self.searches.append((media_id, embedding, limit))
            if self.fail:
                raise RuntimeError("qdrant unavailable")
            return self.hits

    redis, repository, model, vectors = Redis(), Repository(), Model(), Vectors()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    app.dependency_overrides[get_retrieval_model] = lambda: lambda trace: model
    app.dependency_overrides[get_vector_store] = lambda: lambda: vectors
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, repository, model, vectors, token
    finally:
        app.dependency_overrides.clear()


def search(context, **params):
    client, *_, token = context
    return client.get("/analysis/evidence-search", params={"id": 8, "query": QUERY, **params},
                      headers={"Authorization": f"Bearer {token}"})


def trace_snapshot(redis):
    trace_id = redis.values[f"agent:trace:task:8:{goal_digest(QUERY, 'GENERAL')}"]
    return json.loads(redis.values[f"agent:trace:{trace_id}"])


def test_evidence_search_requires_login():
    response = TestClient(app).get("/analysis/evidence-search?id=8&query=test")
    assert response.status_code == 401


def test_search_builds_shared_chunks_indexes_qdrant_and_returns_java_hits(search_client):
    _, redis, repository, model, vectors, _ = search_client
    response = search(search_client, query="  " + QUERY + "  ")
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": [{
        "startMs": 120000, "endMs": 180000, "source": "ASR+OCR", "snippet": "前序遍历：根 左 右",
        "transcript": "二叉树前序遍历", "ocrTexts": ["前序遍历：根 左 右"],
    }]}
    chunks = json.loads(repository.payloads["media:chunks"])
    assert chunks == [{**chunk(), "segmentSummary": "二叉树遍历", "keywords": ["二叉树"]}]
    assert repository.writes[0][0:3] == (8, "media:chunks", "CHUNKS_COMPLETED")
    assert repository.writes[0][-1] == "media:stage"
    assert vectors.writes == [(8, chunks)] and vectors.searches == [(8, [1.0, 0.0], 6)]
    assert redis.hashes["agent:checkpoint:8"]["stage"] == "CHUNKS_COMPLETED"
    assert redis.ttls["agent:checkpoint:8"] == 7 * 86400
    assert [args[0] for args in redis.quotas] == ["limit:ai:user:7", "limit:ai:global"]
    assert [args[3] for args in redis.quotas] == [5, 30]
    snapshot = trace_snapshot(redis)
    assert snapshot["taskId"] == 8 and snapshot["counters"]["RETRIEVALCalls"] == 1
    assert snapshot["counters"]["retrievalChunks"] == 1 and snapshot["values"]["retrievalTopScore"] == 1
    assert snapshot["traceId"] and snapshot["startedAt"] and snapshot["estimatedCost"] == 0
    assert repository.closed and redis.closed


def test_search_reuses_java_chunk_checkpoint_without_resummarizing_or_reindexing(search_client):
    _, redis, repository, model, vectors, _ = search_client
    repository.payloads["media:chunks"] = json.dumps([chunk()])
    assert search(search_client).status_code == 200
    assert not any(call[0] == "summarize" for call in model.calls)
    assert repository.writes == [] and vectors.writes == []
    assert trace_snapshot(redis)["counters"]["chunkCheckpointHits"] == 1


@pytest.mark.parametrize("row,status", [(None, 404), ({"user_id": 9, "file_path": "private"}, 403)])
def test_search_checks_owner_before_context_quota_or_query(search_client, row, status):
    _, redis, repository, model, _, _ = search_client
    repository.row = row
    assert search(search_client, query=" ").status_code == status
    assert redis.reads == redis.quotas == model.calls == []


def test_search_missing_context_returns_conflict_without_spending_quota(search_client):
    _, redis, repository, model, _, _ = search_client
    repository.payloads.clear()
    response = search(search_client)
    assert response.status_code == 409
    assert response.json() == {"code": 40900, "message": "视频内容尚未解析完成，请先完成一次 Video Agent 分析", "data": None}
    assert redis.quotas == model.calls == []


@pytest.mark.parametrize("failure,status,message", [
    ("quota", 429, "AI 请求过于频繁，请稍后再试"),
    ("redis", 503, "AI 服务限流器暂不可用，请稍后再试"),
])
def test_search_quota_failures_do_not_call_models(search_client, failure, status, message):
    _, redis, _, model, _, _ = search_client
    redis.allowed, redis.fail_quota = failure != "quota", failure == "redis"
    response = search(search_client, query=" ")
    assert response.status_code == status
    assert response.json() == {"code": status * 100, "message": message, "data": None}
    assert model.calls == []


@pytest.mark.parametrize("query", [" ", "x" * 501, "😀" * 251])
def test_search_checks_query_length_after_quota(search_client, query):
    _, redis, _, model, _, _ = search_client
    response = search(search_client, query=query)
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "检索问题不能为空且不能超过 500 字", "data": None}
    assert len(redis.quotas) == 2 and model.calls == []


@pytest.mark.parametrize("params", [{"id": "bad"}, {"id": 2**63}, {"id": 8}])
def test_search_rejects_bad_or_missing_query(search_client, params):
    client, redis, _, model, _, token = search_client
    response = client.get("/analysis/evidence-search", params=params, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400 and redis.quotas == model.calls == []


def test_empty_context_returns_empty_hits_without_model_calls(search_client):
    _, redis, repository, model, vectors, _ = search_client
    repository.payloads["media:context"] = '{"source":"video.mp4","segments":[]}'
    response = search(search_client)
    assert response.status_code == 200 and response.json()["data"] == []
    assert model.calls == vectors.searches == []
    assert trace_snapshot(redis)["counters"]["RETRIEVALCalls"] == 1


@pytest.mark.parametrize("failure", ["models", "qdrant", "cache", "trace"])
def test_search_infrastructure_failures_preserve_fallback_results(search_client, failure):
    _, redis, repository, model, vectors, _ = search_client
    model.fail, vectors.fail = failure == "models", failure == "qdrant"
    redis.fail_cache, redis.fail_trace = failure == "cache", failure == "trace"
    response = search(search_client)
    assert response.status_code == 200 and len(response.json()["data"]) == 1
    assert "media:chunks" in repository.payloads
    if failure == "models":
        assert json.loads(repository.payloads["media:chunks"])[0]["embedding"] == []
        assert trace_snapshot(redis)["counters"]["summaryFallbacks"] == 1
        assert trace_snapshot(redis)["counters"]["retrievalIntentFallbacks"] == 1
    if failure == "cache":
        assert "chunks" not in redis.hashes["agent:checkpoint:8"]
        assert "stage" not in redis.hashes["agent:checkpoint:8"]


def test_remote_vector_scores_override_local_similarity_and_top_three_chunks_limit(search_client):
    _, _, repository, model, vectors, _ = search_client
    model.plan = lambda query: {"semanticQuery": query, "keywords": [], "visualKeywords": []}
    repository.payloads["media:chunks"] = json.dumps([
        chunk(start=i * 300000, segments=[segment(i * 300000, str(i), [])]) for i in range(4)
    ])
    vectors.hits = [{"startMs": i * 300000, "endMs": (i + 1) * 300000, "score": i / 3} for i in range(4)]
    hits = search(search_client).json()["data"]
    assert [hit["transcript"] for hit in hits] == ["3", "2", "1"]


def test_hits_are_limited_to_eight_and_equal_scores_sort_by_time(search_client):
    _, _, repository, model, _, _ = search_client
    model.plan = lambda query: {"semanticQuery": query, "keywords": [], "visualKeywords": []}
    repository.payloads["media:chunks"] = json.dumps([chunk(segments=[segment(i * 1000) for i in reversed(range(12))])])
    hits = search(search_client).json()["data"]
    assert len(hits) == 8 and [hit["startMs"] for hit in hits] == list(range(0, 8000, 1000))


def test_chunks_group_segments_by_start_time_at_five_minute_boundaries(search_client):
    _, _, repository, _, vectors, _ = search_client
    repository.payloads["media:context"] = json.dumps({"source": "v.mp4", "segments": [
        segment(300000), segment(299999), segment(0), segment(900000),
    ]})
    assert search(search_client).status_code == 200
    chunks = json.loads(repository.payloads["media:chunks"])
    assert [item["startTime"] for item in chunks] == [0, 300000, 900000]
    assert [item["startMs"] for item in chunks[0]["rawSegments"]] == [0, 299999]


@pytest.mark.parametrize("payload", ["broken", "{}", '[{"startTime":-1,"endTime":3}]'])
def test_bad_chunk_cache_recovers_from_mysql(search_client, payload):
    _, redis, repository, _, _, _ = search_client
    redis.hashes["agent:checkpoint:8"] = {"chunks": payload, "stage": "COMPLETED"}
    repository.payloads["media:chunks"] = json.dumps([chunk()])
    assert search(search_client).status_code == 200
    assert redis.hashes["agent:checkpoint:8"]["stage"] == "COMPLETED"
    assert repository.writes == []


def test_corrupt_persisted_chunks_fail_without_fabricating_new_checkpoint(search_client):
    _, redis, repository, model, vectors, _ = search_client
    repository.payloads["media:chunks"] = "broken"
    response = search(search_client)
    assert response.status_code == 500 and repository.writes == vectors.writes == model.calls == []
    assert trace_snapshot(redis)["counters"]["failedStages"] == 1


@pytest.mark.parametrize("transcript,ocr,source,snippet", [
    ("语音内容", [], "ASR", "语音内容"),
    ("", [" 画面内容 ", "画面内容", " "], "OCR", "画面内容"),
    ("", [], "时间片段", "该时间段暂无可展示文本"),
    ("长" * 200, [], "ASR", "长" * 180 + "..."),
])
def test_hit_source_defaults_deduplication_and_snippet_limit(search_client, transcript, ocr, source, snippet):
    _, _, repository, _, _, _ = search_client
    repository.payloads["media:chunks"] = json.dumps([chunk(segments=[segment(transcript=transcript, ocr=ocr)])])
    hit = search(search_client).json()["data"][0]
    assert hit["source"] == source and hit["snippet"] == snippet


def test_search_trace_can_be_read_by_migrated_trace_endpoint(search_client):
    client, redis, _, _, _, token = search_client
    assert search(search_client).status_code == 200
    response = client.get("/analysis/agent-trace", params={"id": 8, "goal": QUERY},
                          headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200 and response.json()["data"] == trace_snapshot(redis)


def test_search_trace_estimates_tokens_cost_and_uses_shared_ttl_and_index(search_client):
    import time
    from app.agent_trace import SearchTrace

    _, redis, _, _, _, _ = search_client
    trace = SearchTrace(redis, 8, QUERY)
    trace.input_price, trace.output_price = 1, 2
    trace.model_call("RETRIEVAL_PLANNER", "中abcd", "文", time.monotonic())
    snapshot = trace_snapshot(redis)
    assert snapshot["counters"]["inputTokensEstimated"] == 2
    assert snapshot["counters"]["outputTokensEstimated"] == snapshot["counters"]["modelCalls"] == 1
    assert snapshot["estimatedCost"] == 0.000004
    pointer = f"agent:trace:task:8:{goal_digest(QUERY, 'GENERAL')}"
    assert redis.sets["agent:trace:task:8:goals"] == {pointer}
    assert redis.ttls[pointer] == redis.ttls[f"agent:trace:{snapshot['traceId']}"] == 7 * 86400
