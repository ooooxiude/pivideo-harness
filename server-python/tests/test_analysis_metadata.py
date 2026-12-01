import json

import pytest
from fastapi.testclient import TestClient

from app.analysis_submit import goal_digest
from app.database import get_media_repository
from app.main import app
from app.session import RedisSessionStore, get_session_store


GOAL = "核查视频观点"
ENDPOINTS = ["agent-evaluation", "agent-trace"]
EMPTY_METRICS = {
    "structuredValid": False, "timestampCoverageRate": 0, "evidenceSupportRate": 0,
    "claimEvidenceSupportRate": 0, "criticPassed": False, "userAcceptanceRate": 0, "feedbackSamples": 0,
}


@pytest.fixture
def metadata_client():
    class Redis:
        def __init__(self):
            self.values, self.hashes, self.lists, self.ttls = {}, {}, {}, {}
            self.reads = []
            self.fail_cache = self.fail_write = self.fail_trace = False
            self.closed = False

        def get(self, key):
            if key.startswith("agent:trace:"):
                self.reads.append(key)
                if self.fail_trace:
                    raise RuntimeError("trace unavailable")
            return self.values.get(key)

        def set(self, key, value, ex=None):
            self.values[key] = value

        def hget(self, key, field):
            self.reads.append((key, field))
            if self.fail_cache:
                raise RuntimeError("checkpoint cache unavailable")
            return self.hashes.get(key, {}).get(field)

        def hset(self, key, mapping):
            if self.fail_write:
                raise RuntimeError("cache write unavailable")
            self.hashes.setdefault(key, {}).update(mapping)

        def hdel(self, key, field):
            self.hashes.get(key, {}).pop(field, None)

        def expire(self, key, seconds):
            self.ttls[key] = seconds

        def lrange(self, key, start, end):
            self.reads.append((key, start, end))
            return self.lists.get(key, [])

        def close(self):
            self.closed = True

    class Repository:
        def __init__(self):
            self.row = {"id": 8, "user_id": 7, "file_path": "video.mp4"}
            self.payloads, self.reads = {}, []
            self.closed = False

        def get_by_id(self, media_id):
            return self.row

        def get_checkpoint_payload(self, media_id, key):
            self.reads.append((media_id, key))
            return self.payloads.get(key)

        def close(self):
            self.closed = True

    redis, repository = Redis(), Repository()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_media_repository] = lambda: lambda: repository
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, repository, token
    finally:
        app.dependency_overrides.clear()


def query(context, endpoint="agent-evaluation", **params):
    client, _, _, token = context
    return client.get(f"/analysis/{endpoint}", params={"id": 8, "goal": GOAL, **params},
                      headers={"Authorization": f"Bearer {token}"})


def sample_context():
    return {"source": "video.mp4", "userGoal": GOAL, "segments": [
        {"startMs": 0, "endMs": 10000, "transcript": "太阳是恒星，地球绕太阳公转。",
         "ocrTexts": ["速度=30km/h", "注意事项"], "evidenceFrames": []},
        {"startMs": 10000, "endMs": 20000, "transcript": "AI produces text.",
         "ocrTexts": ["速度=60km/h"], "evidenceFrames": []},
    ]}


def sample_state():
    return {"goal": GOAL, "round": 1, "critique": {"passed": True}, "result": {
        "title": "视频报告", "conclusions": ["太阳属于恒星", "速度为30", "不支持"],
        "evidence": [
            {"timestampMs": 0, "source": "ASR", "content": "太阳 是 恒星！", "claim": "太阳属于恒星。"},
            {"timestampMs": 9999, "source": "OCR", "content": "速度 30KM/H", "claim": "速度为30"},
            {"timestampMs": 10000, "source": "ASR", "content": "太阳是恒星", "claim": "不支持"},
            {"timestampMs": 20000, "source": "ASR", "content": "AI produces text", "claim": "不支持"},
        ], "suggestions": [],
    }}


def seed(context, state=None, video_context=None, mode="GENERAL", field="result", database=False):
    _, redis, repository, _ = context
    digest = goal_digest(GOAL, mode)
    state, video_context = state or sample_state(), video_context or sample_context()
    if database:
        repository.payloads["media:context"] = json.dumps(video_context)
        repository.payloads[f"goal:{digest}:{field}"] = json.dumps(state)
    else:
        redis.hashes["agent:checkpoint:8"] = {"context": json.dumps(video_context)}
        redis.hashes[f"agent:checkpoint:8:goal:{digest}"] = {field: json.dumps(state)}


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_metadata_requires_login(endpoint):
    response = TestClient(app).get(f"/analysis/{endpoint}?id=8&goal=summary")
    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize(("row", "status"), [(None, 404), ({"user_id": 9, "file_path": "private"}, 403)])
def test_metadata_checks_ownership_before_storage_or_goal_validation(metadata_client, endpoint, row, status):
    _, redis, repository, _ = metadata_client
    repository.row = row
    response = query(metadata_client, endpoint, goal=" ", mode="bad")
    assert response.status_code == status
    assert redis.reads == repository.reads == [] and repository.closed


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("params", [{"goal": " "}, {"goal": "😀" * 251}, {"mode": "bad"},
                                    {"id": "abc"}, {"id": 2**63}])
def test_metadata_rejects_invalid_parameters(metadata_client, endpoint, params):
    _, redis, repository, _ = metadata_client
    response = query(metadata_client, endpoint, **params)
    assert response.status_code == 400 and response.json()["code"] == 40000
    assert redis.reads == repository.reads == []


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_metadata_rejects_missing_goal(metadata_client, endpoint):
    client, _, _, token = metadata_client
    response = client.get(f"/analysis/{endpoint}?id=8", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}


def test_trace_reads_java_latest_pointer_and_preserves_snapshot(metadata_client):
    _, redis, repository, _ = metadata_client
    digest = goal_digest(GOAL, "REVIEW")
    pointer = f"agent:trace:task:8:{digest}"
    snapshot = {"traceId": "trace-1", "taskId": 8, "goalDigest": digest,
                "startedAt": "2026-10-29T01:02:03.123456789Z", "stageDurationMs": {"PLANNER": 12},
                "counters": {"modelCalls": 3, "inputTokensEstimated": 1500},
                "values": {"supportRate": 0.5}, "estimatedCost": 0.012, "futureMetric": {"ok": True}}
    redis.values[pointer] = "trace-1"
    redis.values["agent:trace:trace-1"] = json.dumps(snapshot)
    response = query(metadata_client, "agent-trace", goal="  " + GOAL + "  ", mode=" review ")
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": snapshot}
    assert redis.reads == [pointer, "agent:trace:trace-1"] and repository.reads == []
    assert repository.closed and redis.closed
    assert query(metadata_client, "agent-trace").json()["data"] == {}


@pytest.mark.parametrize("case", ["missing", "expired", "redis_error", "bad_json", "array", "scalar"])
def test_trace_absent_or_unreadable_returns_empty_success(metadata_client, case):
    _, redis, _, _ = metadata_client
    if case != "missing":
        redis.values[f"agent:trace:task:8:{goal_digest(GOAL, 'GENERAL')}"] = "trace-1"
    redis.fail_trace = case == "redis_error"
    if case in ("bad_json", "array", "scalar"):
        redis.values["agent:trace:trace-1"] = {"bad_json": "{", "array": "[]", "scalar": '"text"'}[case]
    response = query(metadata_client, "agent-trace")
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {}}


def test_trace_preserves_java_literal_null_snapshot(metadata_client):
    _, redis, _, _ = metadata_client
    redis.values[f"agent:trace:task:8:{goal_digest(GOAL, 'GENERAL')}"] = "trace-1"
    redis.values["agent:trace:trace-1"] = "null"
    assert query(metadata_client, "agent-trace").json()["data"] is None


@pytest.mark.parametrize("invalid_number", ["NaN", "Infinity", "-Infinity"])
def test_trace_invalid_json_numbers_follow_java_read_failure_behavior(metadata_client, invalid_number):
    _, redis, _, _ = metadata_client
    redis.values[f"agent:trace:task:8:{goal_digest(GOAL, 'GENERAL')}"] = "trace-1"
    redis.values["agent:trace:trace-1"] = '{"estimatedCost":' + invalid_number + '}'
    response = query(metadata_client, "agent-trace")
    assert response.status_code == 200 and response.json()["data"] == {}


def test_evaluation_without_checkpoints_returns_zero_metrics(metadata_client):
    response = query(metadata_client)
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": EMPTY_METRICS}


@pytest.mark.parametrize("database", [False, True])
def test_evaluation_matches_java_rates_and_timestamp_boundaries(metadata_client, database):
    seed(metadata_client, database=database)
    response = query(metadata_client, goal="  " + GOAL + "  ")
    assert response.status_code == 200
    assert response.json()["data"] == {**EMPTY_METRICS, "structuredValid": True,
        "timestampCoverageRate": 0.75, "evidenceSupportRate": 0.5,
        "claimEvidenceSupportRate": 2 / 3, "criticPassed": True}
    _, redis, repository, _ = metadata_client
    assert repository.closed and redis.closed


def test_evaluation_uses_critic_checkpoint_only_when_result_state_is_absent(metadata_client):
    seed(metadata_client, field="criticState")
    response = query(metadata_client)
    assert response.status_code == 200 and response.json()["data"]["structuredValid"] is True
    _, redis, _, _ = metadata_client
    key = f"agent:checkpoint:8:goal:{goal_digest(GOAL, 'GENERAL')}"
    redis.hashes[key]["result"] = json.dumps({"goal": GOAL, "round": 0, "result": None})
    assert query(metadata_client).json()["data"] == EMPTY_METRICS


@pytest.mark.parametrize(("source", "content", "claim", "supported", "claim_supported"), [
    ("ASR", "太阳是恒星", "太阳属于恒星", 1, 1),
    ("OCR", "太阳是恒星", "太阳属于恒星", 0, 0),
    ("asr+ocr", "公转速度30KM/H", "太阳属于恒星！", 1, 1),
    ("OCR", "速度=30km/h", "另一结论", 1, 0),
    ("UNKNOWN", "太阳是恒星", "太阳属于恒星", 0, 0),
    (None, "太阳是恒星", "太阳属于恒星", 0, 0),
    ("ASR", "太阳是行星", "太阳属于恒星", 0, 0),
    ("ASR", "☀️！", "太阳属于恒星", 0, 0),
    ("ASR", None, "太阳属于恒星", 0, 0),
])
def test_evaluation_checks_source_verbatim_text_and_claim_at_timestamp(
        metadata_client, source, content, claim, supported, claim_supported):
    state = sample_state()
    state["result"]["conclusions"] = ["太阳属于恒星"]
    state["result"]["evidence"] = [{"timestampMs": 100, "source": source, "content": content, "claim": claim}]
    seed(metadata_client, state=state)
    response = query(metadata_client)
    assert response.status_code == 200
    metrics = response.json()["data"]
    assert metrics["timestampCoverageRate"] == 1
    assert metrics["evidenceSupportRate"] == supported
    assert metrics["claimEvidenceSupportRate"] == claim_supported


@pytest.mark.parametrize(("changes", "valid"), [
    ({"title": " "}, False), ({"title": None}, True),
    ({"conclusions": None}, False), ({"evidence": None}, False),
])
def test_evaluation_applies_java_result_defaults(metadata_client, changes, valid):
    state = sample_state()
    state["result"].update(changes)
    seed(metadata_client, state=state)
    response = query(metadata_client)
    assert response.status_code == 200
    assert response.json()["data"]["structuredValid"] == valid


def test_evaluation_filters_feedback_by_exact_goal_corrected_goal_and_mode(metadata_client):
    _, redis, _, _ = metadata_client
    records = [
        {"goal": GOAL, "rating": 1},
        {"goal": "旧目标", "correctedGoal": GOAL, "mode": "general", "rating": -1},
        {"goal": GOAL, "mode": "legacy-unknown", "rating": 2},
        {"goal": GOAL, "rating": None},
        {"goal": GOAL, "mode": "REVIEW", "rating": 1},
        {"goal": "不同目标", "rating": 1},
        {"goal": " " + GOAL, "rating": 1},
    ]
    redis.lists["agent:feedback:8"] = ["broken-json", *(json.dumps(record) for record in records)]
    metrics = query(metadata_client).json()["data"]
    assert metrics == {**EMPTY_METRICS, "userAcceptanceRate": 2 / 3, "feedbackSamples": 4}
    metrics = query(metadata_client, mode="REVIEW").json()["data"]
    assert metrics == {**EMPTY_METRICS, "userAcceptanceRate": 1, "feedbackSamples": 1}


def test_evaluation_separates_mode_checkpoints(metadata_client):
    seed(metadata_client, mode="LEARNING")
    assert query(metadata_client).json()["data"] == EMPTY_METRICS
    assert query(metadata_client, mode=" learning ").json()["data"]["structuredValid"] is True


@pytest.mark.parametrize("failure", ["bad_cache", "read", "write"])
def test_evaluation_falls_back_to_mysql_without_rewinding_stage(metadata_client, failure):
    seed(metadata_client, database=True, field="criticState")
    _, redis, repository, _ = metadata_client
    key = f"agent:checkpoint:8:goal:{goal_digest(GOAL, 'GENERAL')}"
    redis.hashes[key] = {"stage": "CRITIC_STARTED"}
    if failure == "bad_cache":
        redis.hashes["agent:checkpoint:8"] = {"context": '{"source":"video.mp4","segments":[{"startMs":10,"endMs":9}]}'}
        redis.hashes[key]["criticState"] = "broken"
    redis.fail_cache, redis.fail_write = failure == "read", failure == "write"
    response = query(metadata_client)
    assert response.status_code == 200 and response.json()["data"]["evidenceSupportRate"] == 0.5
    assert redis.hashes[key]["stage"] == "CRITIC_STARTED"
    assert (8, "media:context") in repository.reads
    if failure != "write":
        assert redis.ttls[key] == redis.ttls["agent:checkpoint:8"] == 7 * 86400


@pytest.mark.parametrize("bad_context", ["broken", "[]", '{"source":" "}',
                                         '{"source":"v.mp4","segments":[{"startMs":-1,"endMs":3}]}'])
def test_evaluation_rejects_corrupt_persisted_context(metadata_client, bad_context):
    _, _, repository, _ = metadata_client
    repository.payloads["media:context"] = bad_context
    response = query(metadata_client)
    assert response.status_code == 500
    assert response.json() == {"code": 50000, "message": "服务暂时不可用", "data": None}
    assert repository.closed


def test_evaluation_recovers_corrupt_cached_critic_object_from_mysql(metadata_client):
    seed(metadata_client, database=True, field="criticState")
    _, redis, _, _ = metadata_client
    key = f"agent:checkpoint:8:goal:{goal_digest(GOAL, 'GENERAL')}"
    state = sample_state()
    state["critique"] = ["not a CriticResult object"]
    redis.hashes[key] = {"criticState": json.dumps(state)}
    response = query(metadata_client)
    assert response.status_code == 200 and response.json()["data"]["criticPassed"] is True
