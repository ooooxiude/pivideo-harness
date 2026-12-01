import json
from io import BytesIO
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session import RedisSessionStore, get_session_store


def test_route_requires_login():
    response = TestClient(app).post("/analysis/route", json={"goal": "总结视频"})

    assert response.status_code == 401
    assert response.json() == {"code": 40100, "message": "请先登录", "data": None}


@pytest.fixture
def route_client():
    from app.analysis_route import get_mode_classifier

    class Redis:
        def __init__(self):
            self.values = {}
            self.quota_calls = []
            self.allowed = True
            self.fail_quota = False
            self.closed = False

        def get(self, key):
            return self.values.get(key)

        def set(self, key, value, ex=None):
            self.values[key] = value

        def eval(self, script, count, *args):
            self.quota_calls.append(args[0])
            if self.fail_quota:
                raise RuntimeError("Redis unavailable")
            return int(self.allowed)

        def close(self):
            self.closed = True

    class Classifier:
        def __init__(self):
            self.goals = []
            self.result = {"mode": "LEARNING", "reason": "目标偏向学习"}
            self.fail = False

        def classify(self, goal):
            self.goals.append(goal)
            if self.fail:
                raise RuntimeError("model unavailable")
            return self.result

    redis = Redis()
    classifier = Classifier()

    def make_store():
        store = object.__new__(RedisSessionStore)
        store.client = redis
        return store

    app.dependency_overrides[get_session_store] = lambda: make_store
    app.dependency_overrides[get_mode_classifier] = lambda: lambda: classifier
    try:
        token = make_store().create_session(7)
        yield TestClient(app, raise_server_exceptions=False), redis, classifier, token
    finally:
        app.dependency_overrides.clear()


def post_goal(client, token, body):
    return client.post("/analysis/route", json=body, headers={"Authorization": f"Bearer {token}"})


def test_route_normalizes_goal_and_checks_shared_quota(route_client):
    client, redis, classifier, token = route_client

    response = post_goal(client, token, {"goal": "  梳理知识点  "})

    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {
        "mode": "LEARNING", "reason": "目标偏向学习",
    }}
    assert classifier.goals == ["梳理知识点"]
    assert redis.quota_calls == ["limit:ai:route:user:7", "limit:ai:route:global"]
    assert redis.closed


@pytest.mark.parametrize(("body", "message"), [
    ({}, "goal: 分析目标不能为空"),
    ({"goal": None}, "goal: 分析目标不能为空"),
    ({"goal": "  "}, "goal: 分析目标不能为空"),
    ({"goal": "x" * 501}, "goal: 分析目标不能超过 500 字"),
    ({"goal": "😀" * 251}, "goal: 分析目标不能超过 500 字"),
])
def test_route_rejects_invalid_goal_before_model(route_client, body, message):
    client, redis, classifier, token = route_client

    response = post_goal(client, token, body)

    assert response.status_code == 400
    assert response.json() == {"code": 40001, "message": message, "data": None}
    assert classifier.goals == []
    assert redis.quota_calls == []


@pytest.mark.parametrize(("raw_mode", "mode", "reason"), [
    (" learning ", "LEARNING", "目标偏向知识梳理与复习,已选学习模式"),
    ("REVIEW", "REVIEW", "目标偏向查错与观点核验,已选审查模式"),
    ("creation", "CREATION", "目标偏向内容再创作,已选创作模式"),
    ("AUTO", "GENERAL", "目标较为通用,已选通用模式"),
    (None, "GENERAL", "目标较为通用,已选通用模式"),
])
def test_route_normalizes_model_mode_and_supplies_reason(route_client, raw_mode, mode, reason):
    client, _, classifier, token = route_client
    classifier.result = {"mode": raw_mode, "reason": " "}

    response = post_goal(client, token, {"goal": "分析视频"})

    assert response.json()["data"] == {"mode": mode, "reason": reason}


def test_route_model_failure_returns_general_success(route_client):
    client, _, classifier, token = route_client
    classifier.fail = True

    response = post_goal(client, token, {"goal": "分析视频"})

    assert response.status_code == 200
    assert response.json()["data"] == {"mode": "GENERAL", "reason": "意图识别暂不可用,已按通用模式分析"}


@pytest.mark.parametrize("body", ["", "{broken"])
def test_route_rejects_unreadable_json_with_java_error_envelope(route_client, body):
    client, redis, classifier, token = route_client

    response = client.post("/analysis/route", content=body, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json",
    })

    assert response.status_code == 400
    assert response.json() == {"code": 40000, "message": "请求参数不合法", "data": None}
    assert classifier.goals == []


@pytest.mark.parametrize("redis_failure", [False, True])
def test_route_quota_failure_skips_model_and_returns_general(route_client, redis_failure):
    client, redis, classifier, token = route_client
    redis.allowed = False
    redis.fail_quota = redis_failure

    response = post_goal(client, token, {"goal": "分析视频"})

    assert response.status_code == 200
    assert response.json()["data"] == {"mode": "GENERAL", "reason": "自动路由当前繁忙,已按通用模式分析"}
    assert classifier.goals == []
    assert len(redis.quota_calls) == 1


def test_classifier_sends_configured_model_and_parses_fenced_json(monkeypatch):
    from app.analysis_route import ModeClassifier

    seen = []

    def open_request(request, timeout):
        seen.append((request, timeout))
        return BytesIO(json.dumps({"choices": [{"message": {
            "content": '说明：```json\n{"mode":"REVIEW","reason":"核查观点"}\n```',
        }}]}).encode())

    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    monkeypatch.setenv("SILICONFLOW_BASE_URL", "http://model.test/v1/")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "12")
    monkeypatch.setattr("app.analysis_route.urlopen", open_request)

    result = ModeClassifier().classify("检查逻辑")

    assert result == {"mode": "REVIEW", "reason": "核查观点"}
    request, timeout = seen[0]
    assert request.full_url == "http://model.test/v1/chat/completions"
    assert request.get_header("Authorization") == "Bearer test-key"
    body = json.loads(request.data)
    assert body["model"] == "test-model"
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][1]["content"].endswith("检查逻辑")
    assert timeout == 12


def test_classifier_repairs_invalid_json_once(monkeypatch):
    from app.analysis_route import ModeClassifier

    calls = []

    def open_request(request, timeout):
        calls.append(json.loads(request.data))
        content = "invalid" if len(calls) == 1 else '{"mode":"GENERAL"}'
        return BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    monkeypatch.setattr("app.analysis_route.urlopen", open_request)

    assert ModeClassifier().classify("总结视频") == {"mode": "GENERAL"}
    assert len(calls) == 2
    assert calls[1]["messages"][1]["content"].endswith("请严格返回合法 JSON，不要添加解释或代码块。")


@pytest.mark.parametrize(("status", "expected_attempts"), [(429, 3), (503, 3), (401, 1)])
def test_classifier_retries_only_recoverable_http_errors(monkeypatch, status, expected_attempts):
    from app.analysis_route import ModeClassifier

    calls = []

    def fail(request, timeout):
        calls.append(request)
        raise HTTPError(request.full_url, status, "failure", {}, None)

    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    monkeypatch.setattr("app.analysis_route.urlopen", fail)
    monkeypatch.setattr("app.analysis_route.time.sleep", lambda _: None)

    with pytest.raises(Exception):
        ModeClassifier().classify("总结视频")
    assert len(calls) == expected_attempts
