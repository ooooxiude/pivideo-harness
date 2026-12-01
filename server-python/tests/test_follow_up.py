import copy
import json

import pytest
from fastapi.testclient import TestClient

from app.analysis_submit import goal_digest
from app.main import app
from test_evidence_search import search_client  # Shared fake MySQL, Redis, retrieval and Qdrant.


QUESTION = "前序遍历是什么顺序？"
ORIGINAL = "总结二叉树"
SECTION_KEYS = {
    "GENERAL": [], "LEARNING": ["outline", "keypoints", "quiz", "pitfalls"],
    "REVIEW": ["fallacies", "exaggerations", "omissions", "doubtful"],
    "CREATION": ["highlights", "titles", "intro", "script"],
}


def result(mode="GENERAL"):
    return {"title": "追问回答", "conclusions": ["前序遍历顺序"], "evidence": [
        {"timestampMs": 120000, "source": "ASR", "content": "二叉树前序遍历", "claim": "前序遍历顺序"},
    ], "suggestions": [], "sections": [
        {"key": key, "title": key, "items": ["视频内的要点"]} for key in SECTION_KEYS[mode]
    ]}


@pytest.fixture
def follow_client(search_client, monkeypatch):
    from app.follow_up_models import get_follow_up_model

    monkeypatch.setenv("AGENT_RUNTIME", "python")
    monkeypatch.setenv("AGENT_MAX_ROUNDS", "2")
    monkeypatch.setenv("AGENT_MAX_DURATION_MS", "120000")
    monkeypatch.setenv("AGENT_MAX_ESTIMATED_TOKENS", "50000")
    monkeypatch.setenv("AGENT_MAX_ESTIMATED_COST", "0")
    _, redis, _, model, _, _ = search_client
    redis.lists, redis.events = {}, []
    redis.history_fail = False

    def lrange(key, start, end):
        if redis.history_fail:
            raise RuntimeError("history unavailable")
        assert (start, end) == (0, 9)
        return redis.lists.get(key, [])[:10]

    def rpush(key, value):
        if redis.history_fail:
            raise RuntimeError("history unavailable")
        redis.lists.setdefault(key, []).append(value)

    def ltrim(key, start, end):
        assert (start, end) == (-10, -1)
        redis.lists[key] = redis.lists[key][-10:]

    redis.lrange, redis.rpush, redis.ltrim = lrange, rpush, ltrim
    redis.publish = lambda channel, payload: redis.events.append((channel, json.loads(payload)))
    model.agent_calls, model.tool_messages = [], []
    model.results, model.critiques, model.tool_responses = [], [], []

    def tools(messages):
        model.tool_messages.append(copy.deepcopy(messages))
        return model.tool_responses.pop(0) if model.tool_responses else {"role": "assistant", "content": "视频证据摘要"}

    def plan(context, mode):
        model.agent_calls.append(("plan", copy.deepcopy(context), mode))
        return {"understoodGoal": "回答当前追问", "tasks": ["核对遍历证据"]}

    def execute(context, plan, critique, mode):
        model.agent_calls.append(("execute", copy.deepcopy(context), mode, critique))
        return model.results.pop(0) if model.results else result(mode)

    def critique(context, plan, draft, mode):
        model.agent_calls.append(("critique", copy.deepcopy(context), mode))
        return model.critiques.pop(0) if model.critiques else {"passed": True}

    def repair(context, plan, mode):
        model.agent_calls.append(("repair", copy.deepcopy(context), mode))
        return {"understoodGoal": "修复目标", "tasks": ["核对证据"]}

    def replan(context, plan, critique, mode):
        model.agent_calls.append(("replan", copy.deepcopy(context), mode))
        return {"understoodGoal": "补充遗漏目标", "tasks": ["核对证据", "补充遗漏"]}

    model.tools, model.agent_plan, model.execute = tools, plan, execute
    model.critique, model.repair_plan, model.replan = critique, repair, replan

    def make_model(trace):
        model.trace = trace
        return model

    app.dependency_overrides[get_follow_up_model] = lambda: make_model
    return search_client


def follow(context, **params):
    client, *_, token = context
    return client.post("/analysis/follow-up", params={"id": 8, "question": QUESTION, "goal": ORIGINAL, **params},
                       headers={"Authorization": f"Bearer {token}"})


def history_key(goal=ORIGINAL, mode="GENERAL"):
    return "followup:history:8:" + goal_digest(goal or "__FOLLOW_UP_WITHOUT_ORIGINAL_GOAL__", mode)


def saved_result(repository):
    key = next(key for key in repository.payloads if key.startswith("goal:") and key.endswith(":result"))
    return json.loads(repository.payloads[key])


def test_follow_up_requires_login():
    response = TestClient(app).post("/analysis/follow-up?id=8&question=test")
    assert response.status_code == 401


def test_follow_up_runs_agent_saves_shared_checkpoints_history_and_trace(follow_client):
    _, redis, repository, model, _, _ = follow_client
    previous = {"goal": ORIGINAL, "round": 1, "result": result(), "critique": {"passed": True}}
    repository.payloads[f"goal:{goal_digest(ORIGINAL, 'GENERAL')}:result"] = json.dumps(previous)
    redis.lists[history_key()] = ["问：之前的问题\n答：之前的回答"]
    response = follow(follow_client, question="  " + QUESTION + "  ")
    assert response.status_code == 200 and response.json()["code"] == 0
    answer = response.json()["data"]
    assert "## 追问回答" in answer and "[02:00] 语音内容：二叉树前序遍历" in answer
    assert [call[0] for call in model.agent_calls] == ["plan", "execute", "critique"]
    goal = model.agent_calls[0][1]["userGoal"]
    assert "原始目标：" + ORIGINAL in goal and "已有分析：## 追问回答" in goal
    assert "历史对话：\n问：之前的问题" in goal and "Function Calling 检索到的证据：\n视频证据摘要" in goal
    assert goal.endswith("当前追问：" + QUESTION)
    digest = goal_digest(goal, "GENERAL")
    state = json.loads(repository.payloads[f"goal:{digest}:result"])
    assert state["round"] == 1 and state["critique"]["passed"] is True
    assert f"goal:{digest}:plan" in repository.payloads and f"goal:{digest}:criticState" in repository.payloads
    assert redis.lists[history_key()][-1] == "问：" + QUESTION + "\n答：" + answer
    assert redis.ttls[history_key()] == 7 * 86400
    assert f"agent:trace:task:8:{goal_digest(QUESTION, 'GENERAL')}" in redis.values
    assert all(event[1]["key"] == f"analysis:8:{digest}" for event in redis.events)
    assert repository.closed and redis.closed


def test_follow_up_uses_pi_agent_when_runtime_is_pi(follow_client, monkeypatch):
    from app import pi_agent

    monkeypatch.setenv("AGENT_RUNTIME", "pi")
    _, redis, repository, model, _, _ = follow_client
    calls = []

    class FakePi:
        def analyze(self, goal, media_id, user_id, capability, mode, revised_plan):
            calls.append((goal, media_id, user_id, capability, mode, revised_plan))
            return {"plan": {"understoodGoal": "追问", "tasks": ["核对证据"]},
                    "result": result(mode), "critique": {"passed": True}, "round": 1, "toolCalls": 1}

    class FakeCapability:
        def issue(self, user_id, media_id):
            return "scoped-ticket"

    monkeypatch.setattr(pi_agent, "PiAgentClient", FakePi)
    monkeypatch.setattr(pi_agent, "PiCapabilityService", FakeCapability)
    response = follow(follow_client)
    assert response.status_code == 200 and "## 追问回答" in response.json()["data"]
    assert len(calls) == 1
    goal, media_id, user_id, capability, mode, revised_plan = calls[0]
    assert goal.endswith("当前追问：" + QUESTION)
    assert (media_id, user_id, capability, mode, revised_plan) == (8, 7, "scoped-ticket", "GENERAL", None)
    assert f"goal:{goal_digest(goal, mode)}:result" in repository.payloads
    assert history_key() in redis.lists
    assert model.agent_calls == []


@pytest.mark.parametrize("mode", ["GENERAL", "LEARNING", "REVIEW", "CREATION"])
def test_follow_up_keeps_mode_for_model_checkpoints_history_and_trace(follow_client, mode):
    _, redis, repository, model, _, _ = follow_client
    response = follow(follow_client, mode=mode.lower())
    assert response.status_code == 200
    assert all(call[2] == mode for call in model.agent_calls)
    goal = model.agent_calls[0][1]["userGoal"]
    assert f"goal:{goal_digest(goal, mode)}:result" in repository.payloads
    assert history_key(mode=mode) in redis.lists
    assert f"agent:trace:task:8:{goal_digest(QUESTION, mode)}" in redis.values


@pytest.mark.parametrize("params,message", [
    ({"question": " "}, "追问内容不能为空且不能超过 500 字"),
    ({"question": "😀" * 251}, "追问内容不能为空且不能超过 500 字"),
    ({"goal": "x" * 501}, "原始分析目标不能为空且不能超过 500 字"),
])
def test_follow_up_validates_text_before_ownership_and_quota(follow_client, params, message):
    _, redis, repository, model, _, _ = follow_client
    repository.row = None
    response = follow(follow_client, **params)
    assert response.status_code == 400 and response.json()["message"] == message
    assert redis.quotas == model.agent_calls == []


@pytest.mark.parametrize("owner,status", [(None, 404), (9, 403)])
def test_follow_up_checks_owner_before_context_and_quota(follow_client, owner, status):
    _, redis, repository, model, _, _ = follow_client
    repository.row = None if owner is None else {**repository.row, "user_id": owner}
    assert follow(follow_client).status_code == status
    assert redis.quotas == model.agent_calls == []


def test_follow_up_context_not_ready_returns_conflict(follow_client):
    _, redis, repository, _, _, _ = follow_client
    repository.payloads.clear()
    assert follow(follow_client).status_code == 409 and redis.quotas == []


@pytest.mark.parametrize("failure,status", [("quota", 429), ("redis", 503), ("mode", 400)])
def test_follow_up_quota_precedes_mode_validation(follow_client, failure, status):
    _, redis, _, model, _, _ = follow_client
    redis.allowed, redis.fail_quota = failure != "quota", failure == "redis"
    assert follow(follow_client, mode="INVALID").status_code == status
    assert redis.quotas and model.agent_calls == []


def test_follow_up_accepts_form_fields_query_override_and_no_original_goal(follow_client):
    client, redis, _, _, _, token = follow_client
    response = client.post("/analysis/follow-up", params={"id": 8, "question": QUESTION},
                           data={"id": 999, "question": "表单问题", "goal": " "},
                           headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200 and history_key(None) in redis.lists


@pytest.mark.parametrize("params", [{"id": "bad", "question": "test"}, {"id": 8}, {"id": 2**63, "question": "q"}])
def test_follow_up_rejects_bad_or_missing_parameters(follow_client, params):
    client, redis, _, _, _, token = follow_client
    response = client.post("/analysis/follow-up", params=params, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400 and redis.quotas == []


def test_follow_up_keeps_latest_ten_history_entries_and_tolerates_history_failure(follow_client):
    _, redis, _, _, _, _ = follow_client
    redis.lists[history_key()] = [f"旧对话{i}" for i in range(10)]
    assert follow(follow_client).status_code == 200
    assert len(redis.lists[history_key()]) == 10 and redis.lists[history_key()][0] == "旧对话1"
    redis.history_fail = True
    assert follow(follow_client).status_code == 200


def test_tool_call_receives_only_authorized_evidence_and_cannot_supply_media_id(follow_client):
    _, _, _, model, vectors, _ = follow_client
    model.tool_responses = [{"role": "assistant", "content": None, "tool_calls": [{
        "id": "call-1", "type": "function", "function": {"name": "searchEvidence",
        "arguments": json.dumps({"query": "遍历", "mediaId": 999})},
    }]}, {"role": "assistant", "content": "工具结果总结"}]
    assert follow(follow_client).status_code == 200
    tool_result = model.tool_messages[1][-1]
    assert tool_result["role"] == "tool" and tool_result["tool_call_id"] == "call-1"
    assert "120000ms-180000ms" in tool_result["content"] and "OCR：" in tool_result["content"]
    assert vectors.searches[0][0] == 8


def test_unapproved_tool_skips_enhancement_and_still_answers(follow_client):
    _, _, _, model, _, _ = follow_client
    model.tool_responses = [{"tool_calls": [{"id": "bad", "function": {"name": "deleteMedia", "arguments": "{}"}}]}]
    assert follow(follow_client).status_code == 200
    assert "Function Calling 检索到的证据" not in model.agent_calls[0][1]["userGoal"]


def test_failed_critic_retries_and_preserves_unpassed_result_without_prefix(follow_client):
    _, _, repository, model, _, _ = follow_client
    model.critiques = [{"passed": False, "feedback": ["补充说明"]}] * 2
    response = follow(follow_client)
    assert response.status_code == 200 and not response.json()["data"].startswith("> **结果提示")
    assert [call[0] for call in model.agent_calls].count("execute") == 2
    assert saved_result(repository)["critique"]["passed"] is False


def test_local_evidence_verification_overrides_false_positive_critic(follow_client):
    _, _, repository, model, _, _ = follow_client
    bad = result()
    bad["evidence"][0]["content"] = "视频里没有这句话"
    model.results = [copy.deepcopy(bad), copy.deepcopy(bad)]
    assert follow(follow_client).status_code == 200
    state = saved_result(repository)
    assert state["round"] == 2 and not state["critique"]["passed"]
    assert state["critique"]["requiredTimestamps"] == [120000]


def test_invalid_plan_is_repaired_and_missing_mode_sections_fail(follow_client):
    _, _, _, model, _, _ = follow_client
    model.agent_plan = lambda context, mode: {"understoodGoal": "", "tasks": []}
    model.results = [result(), result()]
    response = follow(follow_client, mode="LEARNING")
    assert response.status_code == 500
    assert model.agent_calls[0][0] == "repair"


def test_missing_requirements_trigger_replan(follow_client):
    _, _, _, model, _, _ = follow_client
    model.critiques = [{"passed": False, "missingRequirements": ["补充遍历说明"]}, {"passed": True}]
    assert follow(follow_client).status_code == 200
    assert "replan" in [call[0] for call in model.agent_calls]


def test_token_budget_stops_before_executor_and_does_not_save_history(follow_client, monkeypatch):
    _, redis, _, model, _, _ = follow_client
    monkeypatch.setenv("AGENT_MAX_ESTIMATED_TOKENS", "1")
    plan = model.agent_plan

    def expensive_plan(context, mode):
        model.trace.increment("inputTokensEstimated", 2)
        return plan(context, mode)

    model.agent_plan = expensive_plan
    response = follow(follow_client)
    assert response.status_code == 422 and response.json()["code"] == 42200
    assert "Token" in response.json()["message"]
    assert "execute" not in [call[0] for call in model.agent_calls] and redis.lists == {}


def test_executor_checkpoint_resumes_at_critic_when_same_prompt_retried(follow_client):
    _, redis, _, model, _, _ = follow_client
    original_critique = model.critique

    def fail_critic(*args):
        raise RuntimeError("temporary critic failure")

    model.critique = fail_critic
    assert follow(follow_client).status_code == 500 and redis.lists == {}
    model.critique = original_critique
    assert follow(follow_client).status_code == 200
    assert [call[0] for call in model.agent_calls].count("execute") == 1


def test_invalid_terminal_checkpoint_runs_executor_again(follow_client):
    from app.follow_up import contextual_question

    _, _, repository, model, _, _ = follow_client
    goal = contextual_question(ORIGINAL, None, QUESTION, [], "视频证据摘要")
    bad_result = result()
    bad_result["title"] = " "
    state = {"goal": goal, "plan": {"understoodGoal": "目标", "tasks": ["任务"]},
             "result": bad_result, "critique": {"passed": True}, "round": 2}
    repository.payloads[f"goal:{goal_digest(goal, 'GENERAL')}:criticState"] = json.dumps(state)
    response = follow(follow_client)
    assert response.status_code == 200
    assert [call[0] for call in model.agent_calls] == ["execute", "critique"]
    assert saved_result(repository)["round"] == 1


def test_deadline_failure_in_enhancement_is_not_swallowed(follow_client):
    from app.agent_budget import BudgetExceeded

    _, redis, _, model, _, _ = follow_client

    def expired(messages):
        raise BudgetExceeded("Agent 已耗尽执行时长预算")

    model.tools = expired
    response = follow(follow_client)
    assert response.status_code == 422 and redis.lists == {} and model.agent_calls == []


def test_terminal_checkpoint_reuse_does_not_call_agent_models(follow_client):
    from app.follow_up import contextual_question

    _, _, repository, model, _, _ = follow_client
    goal = contextual_question(ORIGINAL, None, QUESTION, [], "视频证据摘要")
    state = {"goal": goal, "plan": {"understoodGoal": "目标", "tasks": ["任务"]},
             "result": result(), "critique": {"passed": True}, "round": 1}
    repository.payloads[f"goal:{goal_digest(goal, 'GENERAL')}:criticState"] = json.dumps(state)
    assert follow(follow_client).status_code == 200 and model.agent_calls == []


def test_empty_video_context_returns_bad_request_without_history(follow_client):
    _, redis, repository, _, _, _ = follow_client
    repository.payloads["media:context"] = '{"source":"v.mp4","segments":[]}'
    response = follow(follow_client)
    assert response.status_code == 400 and response.json()["message"] == "Agent 需要目标和至少一个视频片段"
    assert redis.lists == {}


def test_model_tool_rounds_are_bounded_and_enhancement_failure_is_optional(follow_client):
    _, _, _, model, _, _ = follow_client
    call = {"tool_calls": [{"id": "call-1", "function": {"name": "searchEvidence", "arguments": "{}"}}]}
    model.tool_responses = [copy.deepcopy(call) for _ in range(4)]
    assert follow(follow_client).status_code == 200
    assert len(model.tool_messages) == 3 and len(model.tool_responses) == 1
    assert "Function Calling 检索到的证据" not in model.agent_calls[0][1]["userGoal"]


def test_follow_up_full_model_adapter_pipeline_uses_fake_http_only(follow_client, monkeypatch):
    from app.follow_up_models import FollowUpModel, get_follow_up_model
    from test_evidence_adapters import Response, chat

    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-key")
    monkeypatch.setenv("SILICONFLOW_BASE_URL", "https://model.test/v1")
    monkeypatch.setenv("LLM_INPUT_PRICE_PER_MILLION", "1")
    monkeypatch.setenv("LLM_OUTPUT_PRICE_PER_MILLION", "2")
    responses = [chat("检索摘要"), chat('{"understoodGoal":"解释遍历顺序","tasks":["核查遍历原文"]}'),
                 chat(json.dumps(result())), chat('{"passed":true}')]
    requests = []

    def request(req, timeout):
        assert req.full_url == "https://model.test/v1/chat/completions"
        requests.append(json.loads(req.data))
        return Response(responses.pop(0))

    monkeypatch.setattr("app.analysis_route.urlopen", request)
    app.dependency_overrides[get_follow_up_model] = lambda: FollowUpModel
    _, redis, _, _, _, _ = follow_client
    response = follow(follow_client)
    assert response.status_code == 200 and "## 追问回答" in response.json()["data"]
    assert len(requests) == 4 and not responses and "tools" in requests[0]
    trace_id = redis.values[f"agent:trace:task:8:{goal_digest(QUESTION, 'GENERAL')}"]
    snapshot = json.loads(redis.values[f"agent:trace:{trace_id}"])
    assert snapshot["counters"]["modelCalls"] == 4 and snapshot["estimatedCost"] > 0


def test_long_video_selection_and_context_character_budget(follow_client):
    from test_evidence_search import segment

    _, _, repository, model, vectors, _ = follow_client
    first = segment()
    first["transcript"] += "a" * 20000
    second = segment(600000, "b" * 20000, [])
    repository.payloads["media:context"] = json.dumps({"source": "v.mp4", "segments": [first, second]})
    assert follow(follow_client).status_code == 200
    selected = model.agent_calls[0][1]["segments"]
    assert [item["startMs"] for item in selected] == [120000]
    assert "media:chunks" in repository.payloads and vectors.searches


def test_cost_budget_stops_at_planner_and_keeps_history_empty(follow_client, monkeypatch):
    _, redis, _, model, _, _ = follow_client
    monkeypatch.setenv("AGENT_MAX_ESTIMATED_COST", "0.01")
    plan = model.agent_plan

    def expensive(context, mode):
        model.trace.snapshot["estimatedCost"] = 0.02
        return plan(context, mode)

    model.agent_plan = expensive
    response = follow(follow_client)
    assert response.status_code == 422 and "成本预算" in response.json()["message"]
    assert redis.lists == {} and [call[0] for call in model.agent_calls] == ["plan"]


def test_corrupt_cached_checkpoint_plan_recovers_from_mysql(follow_client):
    from app.follow_up import contextual_question

    _, redis, repository, model, _, _ = follow_client
    goal = contextual_question(ORIGINAL, None, QUESTION, [], "视频证据摘要")
    digest = goal_digest(goal, "GENERAL")
    state = {"goal": goal, "plan": {"understoodGoal": "目标", "tasks": ["任务"]},
             "result": result(), "critique": {"passed": True}, "round": 1}
    repository.payloads[f"goal:{digest}:criticState"] = json.dumps(state)
    redis.hashes[f"agent:checkpoint:8:goal:{digest}"] = {"criticState": json.dumps({**state, "plan": ["invalid"]})}
    response = follow(follow_client)
    assert response.status_code == 200 and model.agent_calls == []
