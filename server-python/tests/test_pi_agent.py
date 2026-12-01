import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from test_evidence_search import QUERY, search_client


SECRET = "test-pi-service-token-1234567890"


@pytest.fixture
def pi_client(search_client, monkeypatch):
    from app.pi_agent import get_pi_agent_client

    monkeypatch.setenv("PI_SERVICE_TOKEN", SECRET)
    _, redis, repository, _, _, _ = search_client
    redis.events = []
    redis.publish = lambda channel, payload: redis.events.append((channel, json.loads(payload)))
    repository.read_ids = []
    original_get = repository.get_by_id

    def get_by_id(media_id):
        repository.read_ids.append(media_id)
        return original_get(media_id)

    repository.get_by_id = get_by_id

    class PiClient:
        def __init__(self):
            self.calls = []
            self.callback = None

        def chat(self, prompt):
            self.calls.append(("chat", prompt))
            return {"success": True, "answer": "Pi 回答", "provider": "pi", "toolCalls": 0}

        def video_search(self, prompt, media_id, capability, user_id):
            self.calls.append(("video", prompt, media_id, capability, user_id))
            assert len(redis.quotas) == 2
            if self.callback:
                self.callback(media_id, capability, user_id)
            return {"success": True, "answer": "带证据的 Pi 回答", "toolCalls": 1}

    gateway = PiClient()
    app.dependency_overrides[get_pi_agent_client] = lambda: lambda: gateway
    return *search_client, gateway


def public(context, action="chat", **body):
    client, *_, token, gateway = context
    payload = {"prompt": "  核查视频观点  ", **({"mediaId": 8} if action == "video-search" else {}), **body}
    return client.post(f"/analysis/pi-agent/{action}", json=payload, headers={"Authorization": f"Bearer {token}"})


def internal(context, *, peer="127.0.0.1", headers=None, **fields):
    from app.pi_agent import PiCapabilityService

    body = {"mediaId": 8, "userId": 7, "capability": PiCapabilityService().issue(7, 8), "query": QUERY, **fields}
    client = TestClient(app, raise_server_exceptions=False, client=(peer, 50000))
    return client.post("/internal/pi/tools/search-video-segments", json=body,
                       headers={"x-agent-service-token": SECRET, **(headers or {})})


def test_pi_progress_persists_plan_and_publishes_compatible_event(pi_client):
    from app.analysis_submit import goal_digest
    from app.pi_agent import PiCapabilityService

    _, redis, repository, _, _, _, _ = pi_client
    goal = "总结视频"
    plan = {"understoodGoal": goal, "tasks": ["核对证据"]}
    body = {"mediaId": 8, "userId": 7, "capability": PiCapabilityService().issue(7, 8),
            "goal": goal, "mode": "GENERAL", "stage": "PLAN_COMPLETED", "plan": plan}
    client = TestClient(app, raise_server_exceptions=False, client=("127.0.0.1", 50000))
    response = client.post("/internal/pi/runs/progress", json=body, headers={"x-agent-service-token": SECRET})
    assert response.status_code == 200
    assert json.loads(repository.payloads[f"goal:{goal_digest(goal, 'GENERAL')}:plan"]) == plan
    assert redis.events[-1][1]["event"]["stage"] == "PLAN_COMPLETED"


def test_pi_progress_rejects_wrong_scope_and_invalid_plan(pi_client):
    from app.pi_agent import PiCapabilityService

    _, redis, repository, _, _, _, _ = pi_client
    body = {"mediaId": 8, "userId": 7, "capability": PiCapabilityService().issue(7, 9),
            "goal": "总结视频", "mode": "GENERAL", "stage": "PLAN_COMPLETED",
            "plan": {"tasks": []}}
    client = TestClient(app, raise_server_exceptions=False, client=("127.0.0.1", 50000))
    response = client.post("/internal/pi/runs/progress", json=body, headers={"x-agent-service-token": SECRET})
    assert response.status_code == 403 and repository.read_ids == []
    assert redis.events == []


def test_pi_review_checks_model_claims_against_original_video(pi_client):
    from app.pi_agent import PiCapabilityService

    ticket = PiCapabilityService().issue(7, 8)
    body = {"mediaId": 8, "userId": 7, "capability": ticket, "mode": "GENERAL",
            "result": {"title": "总结", "conclusions": ["视频讲解二叉树"], "evidence": [
                {"timestampMs": 120000, "source": "ASR", "content": "二叉树前序遍历", "claim": "视频讲解二叉树"}],
                "suggestions": [], "sections": []},
            "critique": {"passed": True, "feedback": [], "missingRequirements": [],
                         "unsupportedClaims": [], "requiredTimestamps": []}}
    client = TestClient(app, raise_server_exceptions=False, client=("127.0.0.1", 50000))
    headers = {"x-agent-service-token": SECRET}
    passed = client.post("/internal/pi/runs/validate", json=body, headers=headers)
    assert passed.status_code == 200 and passed.json()["data"]["passed"] is True
    body["result"]["evidence"][0]["content"] = "并不存在的视频原文"
    rejected = client.post("/internal/pi/runs/validate", json=body, headers=headers)
    assert rejected.status_code == 200 and rejected.json()["data"]["passed"] is False
    assert rejected.json()["data"]["requiredTimestamps"] == [120000]


@pytest.mark.parametrize("action", ["chat", "video-search"])
def test_pi_public_endpoints_require_login(action):
    response = TestClient(app).post(f"/analysis/pi-agent/{action}", json={"prompt": "test", "mediaId": 8})
    assert response.status_code == 401


def test_pi_chat_preserves_prompt_and_response_and_does_not_consume_video_quota(pi_client):
    _, redis, repository, _, _, _, gateway = pi_client
    response = public(pi_client)
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {
        "success": True, "answer": "Pi 回答", "provider": "pi", "toolCalls": 0,
    }}
    assert gateway.calls == [("chat", "  核查视频观点  ")]
    assert repository.read_ids == redis.quotas == []


def test_video_search_checks_scope_and_issues_ticket_for_authenticated_user(pi_client):
    from app.pi_agent import PiCapabilityService

    _, redis, repository, _, _, _, gateway = pi_client
    response = public(pi_client, "video-search", userId=999, capability="caller-controlled")
    assert response.status_code == 200 and response.json()["data"]["toolCalls"] == 1
    action, prompt, media_id, ticket, user_id = gateway.calls[0]
    assert (action, prompt, media_id, user_id) == ("video", "  核查视频观点  ", 8, 7)
    assert ticket != "caller-controlled" and PiCapabilityService().verify(ticket, 7, 8)
    assert not PiCapabilityService().verify(ticket, 999, 8)
    assert repository.read_ids == [8] and [args[3] for args in redis.quotas] == [5, 30]
    assert repository.closed and redis.closed


@pytest.mark.parametrize("action", ["chat", "video-search"])
@pytest.mark.parametrize("prompt", [None, " ", "x" * 501, "😀" * 251])
def test_public_prompt_validation_precedes_service_calls(pi_client, action, prompt):
    _, redis, _, _, _, _, gateway = pi_client
    response = public(pi_client, action, prompt=prompt)
    assert response.status_code == 400 and response.json()["code"] == 40001
    assert gateway.calls == redis.quotas == []


@pytest.mark.parametrize("media_id", [0, -1])
def test_public_video_search_rejects_nonpositive_id_before_lookup(pi_client, media_id):
    _, redis, repository, _, _, _, gateway = pi_client
    response = public(pi_client, "video-search", mediaId=media_id)
    assert response.status_code == 400 and response.json()["message"] == "mediaId must be positive"
    assert repository.read_ids == redis.quotas == gateway.calls == []


def test_public_video_search_rejects_overflow_as_invalid_json(pi_client):
    response = public(pi_client, "video-search", mediaId=2**63)
    assert response.status_code == 400 and response.json()["code"] == 40000


@pytest.mark.parametrize("owner,status", [(None, 404), (9, 403)])
def test_public_video_search_requires_owner_before_quota(pi_client, owner, status):
    _, redis, repository, _, _, _, gateway = pi_client
    repository.row = None if owner is None else {**repository.row, "user_id": owner}
    assert public(pi_client, "video-search").status_code == status
    assert redis.quotas == gateway.calls == []


@pytest.mark.parametrize("failure,status", [("limited", 429), ("redis", 503)])
def test_public_video_search_quota_failure_does_not_call_pi(pi_client, failure, status):
    _, redis, _, _, _, _, gateway = pi_client
    redis.allowed, redis.fail_quota = failure != "limited", failure == "redis"
    assert public(pi_client, "video-search").status_code == status and gateway.calls == []


@pytest.mark.parametrize("peer", ["127.0.0.1", "::1", "0:0:0:0:0:0:0:1"])
def test_internal_search_uses_service_credentials_without_user_session_or_double_quota(pi_client, peer):
    _, redis, repository, _, _, _, gateway = pi_client
    response = internal(pi_client, peer=peer)
    assert response.status_code == 200 and len(response.json()["data"]) == 1
    assert response.json()["data"][0]["startMs"] == 120000
    assert repository.read_ids == [8] and redis.quotas == gateway.calls == []


def test_pi_tool_search_does_not_ask_another_llm_to_rewrite_its_query(pi_client):
    model = pi_client[3]
    response = internal(pi_client)
    assert response.status_code == 200
    assert not any(call[0] == "plan" for call in model.calls)
    assert any(call[0] == "embed" for call in model.calls)


@pytest.mark.parametrize("peer,headers,status,message", [
    ("198.51.100.8", {}, 403, "loopback only"),
    ("198.51.100.8", {"x-forwarded-for": "127.0.0.1"}, 403, "loopback only"),
    ("127.0.0.1", {"x-forwarded-for": "127.0.0.1"}, 403, "loopback only"),
    ("127.0.0.1", {"forwarded": "for=127.0.0.1"}, 403, "loopback only"),
    ("127.0.0.1", {"x-agent-service-token": "invalid"}, 401, "invalid service token"),
])
def test_internal_search_rejects_bad_transport_identity_before_data_access(pi_client, peer, headers, status, message):
    _, _, repository, _, _, _, _ = pi_client
    response = internal(pi_client, peer=peer, headers=headers)
    assert response.status_code == status
    assert response.json() == {"code": status * 100, "message": message, "data": None}
    assert repository.read_ids == []


@pytest.mark.parametrize("ticket_scope", [(7, 9), (9, 8)])
def test_internal_search_rejects_cross_user_or_cross_media_capabilities(pi_client, ticket_scope):
    from app.pi_agent import PiCapabilityService

    _, _, repository, _, _, _, _ = pi_client
    response = internal(pi_client, capability=PiCapabilityService().issue(*ticket_scope))
    assert response.status_code == 403 and response.json()["message"] == "invalid capability"
    assert repository.read_ids == []


@pytest.mark.parametrize("fields", [{"query": " "}, {"query": "x" * 301}, {"userId": 0}, {"mediaId": -1}, {"capability": " "}])
def test_internal_search_validates_request_body(pi_client, fields):
    response = internal(pi_client, **fields)
    assert response.status_code == 400 and response.json()["code"] == 40001


def test_internal_search_still_checks_media_owner_and_context(pi_client):
    _, _, repository, _, _, _, _ = pi_client
    repository.row["user_id"] = 9
    assert internal(pi_client).status_code == 403
    repository.row["user_id"] = 7
    repository.payloads.clear()
    assert internal(pi_client).status_code == 409


def test_full_pi_gateway_callback_chain_with_fake_pi_and_retrieval_models(pi_client):
    _, _, _, _, _, _, gateway = pi_client

    def callback(media_id, ticket, user_id):
        response = internal(pi_client, mediaId=media_id, capability=ticket, userId=user_id)
        assert response.status_code == 200 and response.json()["data"][0]["source"] == "ASR+OCR"

    gateway.callback = callback
    response = public(pi_client, "video-search")
    assert response.status_code == 200 and response.json()["data"]["answer"] == "带证据的 Pi 回答"


def test_internal_search_missing_service_header_is_unauthorized(pi_client):
    from app.pi_agent import PiCapabilityService

    client = TestClient(app, client=("127.0.0.1", 50000))
    response = client.post("/internal/pi/tools/search-video-segments", json={
        "mediaId": 8, "userId": 7, "query": QUERY, "capability": PiCapabilityService().issue(7, 8),
    })
    assert response.status_code == 401 and response.json()["code"] == 40100
    assert pi_client[2].read_ids == []


@pytest.mark.parametrize("fields,code", [({"mediaId": None}, 40001), ({"mediaId": True}, 40000),
                                        ({"mediaId": "invalid"}, 40000)])
def test_public_video_search_rejects_invalid_media_json_before_lookup(pi_client, fields, code):
    response = public(pi_client, "video-search", **fields)
    assert response.status_code == 400 and response.json()["code"] == code
    assert pi_client[2].read_ids == []


def test_internal_search_enforces_utf16_query_limit(pi_client):
    response = internal(pi_client, query="😀" * 151)
    assert response.status_code == 400 and response.json()["code"] == 40001


def test_public_pi_upstream_error_has_controlled_error_envelope(pi_client):
    from app.analysis_submit import AnalysisSubmitError

    def fail(prompt):
        raise AnalysisSubmitError(502, "Pi Agent request failed")

    pi_client[-1].chat = fail
    response = public(pi_client)
    assert response.status_code == 502
    assert response.json() == {"code": 50200, "message": "Pi Agent request failed", "data": None}
