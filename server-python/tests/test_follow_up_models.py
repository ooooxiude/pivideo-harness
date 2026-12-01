import json

import pytest

from test_evidence_adapters import chat, model_http


def agent(model_http):
    from app.follow_up_models import FollowUpModel
    _, trace, calls, responses = model_http
    return FollowUpModel(trace), trace, calls, responses


def test_agent_planner_repairs_json_and_preserves_mode_instruction(model_http):
    model, trace, calls, responses = agent(model_http)
    responses.extend([chat("invalid"), chat('{"understoodGoal":" 目标 ","tasks":["任务"]}')])
    plan = model.agent_plan({"source": "video", "userGoal": "学习", "segments": []}, "LEARNING")
    assert plan == {"understoodGoal": "目标", "tasks": ["任务"]}
    assert trace.counters["structuredOutputRetries"] == 1
    prompt = json.loads(calls[0][0].data)["messages"][1]["content"]
    assert "1 到 5" in prompt and "知识主题" in prompt and "VideoContext" in prompt


def test_executor_receives_draft_plan_critique_and_mode_sections(model_http):
    model, _, calls, responses = agent(model_http)
    responses.append(chat('{"title":" 报告 ","conclusions":["结论"],"evidence":[{"timestampMs":10}],"sections":null}'))
    result = model.execute({"source": "video"}, {"tasks": ["测试任务"]}, {"feedback": ["测试反馈"]}, "REVIEW")
    assert result["title"] == "报告"
    assert result["evidence"] == [{"timestampMs": 10, "source": "UNKNOWN", "content": "", "claim": ""}]
    assert result["sections"] == []
    prompt = json.loads(calls[0][0].data)["messages"][1]["content"]
    assert "测试任务" in prompt and "测试反馈" in prompt
    assert "fallacies" in prompt and "sections" in prompt and "evidence.claim" in prompt


def test_tool_round_advertises_only_search_evidence_and_accepts_tool_calls(model_http):
    model, trace, calls, responses = agent(model_http)
    message = {"role": "assistant", "content": None, "tool_calls": [{
        "id": "call-1", "type": "function", "function": {"name": "searchEvidence", "arguments": '{"query":"遍历"}'},
    }]}
    responses.append({"choices": [{"message": message}]})
    assert model.tools([{"role": "user", "content": "追问"}]) == message
    body = json.loads(calls[0][0].data)
    assert [tool["function"]["name"] for tool in body["tools"]] == ["searchEvidence"]
    assert body["tools"][0]["function"]["parameters"]["required"] == ["query"]
    assert trace.models[0][0] == "FOLLOW_UP_RETRIEVAL"


def test_model_timeout_uses_remaining_agent_deadline(model_http, monkeypatch):
    from app.agent_budget import AgentBudget
    model, trace, calls, responses = agent(model_http)
    monkeypatch.setenv("AGENT_MAX_DURATION_MS", "500")
    responses.append(chat('{"understoodGoal":"goal","tasks":["task"]}'))
    with AgentBudget(trace):
        model.agent_plan({"userGoal": "q"}, "GENERAL")
    assert 0 < calls[0][1] <= 0.5


def test_expired_budget_stops_before_http_and_is_not_retried(model_http, monkeypatch):
    from app.agent_budget import AgentBudget, BudgetExceeded
    model, trace, calls, _ = agent(model_http)
    now = [100.0]
    monkeypatch.setattr("app.agent_budget.time.monotonic", lambda: now[0])
    monkeypatch.setenv("AGENT_MAX_DURATION_MS", "100")
    with AgentBudget(trace):
        now[0] += 1
        with pytest.raises(BudgetExceeded):
            model.agent_plan({"userGoal": "q"}, "GENERAL")
    assert calls == []


@pytest.mark.parametrize("mode", ["GENERAL", "LEARNING", "REVIEW", "CREATION"])
def test_critic_output_normalization_and_mode_instructions(model_http, mode):
    model, _, calls, responses = agent(model_http)
    responses.append(chat('{"passed":true,"feedback":null}'))
    critique = model.critique({"source": "v"}, {"tasks": ["t"]}, {"title": "r"}, mode)
    assert critique == {"passed": True, "feedback": [], "missingRequirements": [],
                        "unsupportedClaims": [], "requiredTimestamps": []}
    assert "Critic" in json.loads(calls[0][0].data)["messages"][1]["content"]
