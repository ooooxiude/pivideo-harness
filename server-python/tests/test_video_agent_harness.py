from types import SimpleNamespace

import pytest

from app.analysis_submit import goal_digest


CONTEXT = {"source": "video", "userGoal": "总结", "segments": [{
    "startMs": 0, "endMs": 60000, "transcript": "原始视频证据", "ocrTexts": [], "evidenceFrames": [],
}]}
PLAN = {"understoodGoal": "总结", "tasks": ["核对视频证据"]}
RESULT = {"title": "总结", "conclusions": ["有原始视频证据"], "evidence": [{
    "timestampMs": 0, "source": "ASR", "content": "原始视频证据", "claim": "有原始视频证据",
}], "suggestions": [], "sections": []}


class Checkpoints:
    def __init__(self, plan=None):
        self.plan = plan
        self.saved = []

    def load_plan(self, media_id, digest):
        return self.plan

    def save_goal_field(self, media_id, digest, field, stage, value):
        self.saved.append((media_id, digest, field, stage, value))


class Trace:
    def __init__(self):
        self.counters = {}

    def increment(self, name, amount=1):
        self.counters[name] = self.counters.get(name, 0) + amount


def harness(checkpoints, response):
    from app.video_agent_harness import VideoAgentHarness

    calls = []

    def analyze(*args):
        calls.append(args)
        return response

    runner = VideoAgentHarness(checkpoints, lambda: SimpleNamespace(analyze=analyze),
                               lambda: SimpleNamespace(issue=lambda user, media: "scoped-ticket"))
    return runner, calls


def test_pi_harness_persists_valid_plan_and_verified_result():
    checkpoints = Checkpoints()
    response = {"plan": PLAN, "result": RESULT, "critique": {"passed": True}, "round": 1, "toolCalls": 2}
    runner, calls = harness(checkpoints, response)
    trace = Trace()

    state = runner.run(CONTEXT, 8, 3, "GENERAL", trace)

    assert state["critique"]["passed"] is True
    assert calls == [("总结", 8, 3, "scoped-ticket", "GENERAL", None)]
    assert [(field, stage) for _, _, field, stage, _ in checkpoints.saved] == [
        ("plan", "PLAN_COMPLETED"), ("criticState", "CRITIC_PASSED"), ("result", "ANALYSIS_COMPLETED")]
    assert all(digest == goal_digest("总结", "GENERAL") for _, digest, *_ in checkpoints.saved)
    assert trace.counters["piAgentRuns"] == 1 and trace.counters["piToolCalls"] == 2


def test_pi_harness_passes_revised_plan_and_rejects_unverified_claim():
    checkpoints = Checkpoints(PLAN)
    response = {"plan": PLAN, "result": {**RESULT, "evidence": [{**RESULT["evidence"][0],
        "content": "模型编造的证据"}]}, "critique": {"passed": True}, "round": 1, "toolCalls": 1}
    runner, calls = harness(checkpoints, response)

    state = runner.run(CONTEXT, 8, 3, "GENERAL", Trace())

    assert calls[0][-1] == PLAN
    assert state["critique"]["passed"] is False
    assert state["critique"]["unsupportedClaims"]
    assert checkpoints.saved[-1][3] == "ANALYSIS_COMPLETED_WITH_WARNINGS"


@pytest.mark.parametrize("response", [
    {"plan": {"tasks": []}, "result": RESULT, "critique": {"passed": True}, "round": 1},
    {"plan": PLAN, "result": {**RESULT, "conclusions": []}, "critique": {"passed": True}, "round": 1},
    {"plan": PLAN, "result": RESULT, "critique": {"passed": True}, "round": 0},
])
def test_pi_harness_rejects_invalid_artifacts(response):
    runner, _ = harness(Checkpoints(), response)
    with pytest.raises((ValueError, RuntimeError)):
        runner.run(CONTEXT, 8, 3, "GENERAL", Trace())


def test_pi_harness_rejects_empty_video_context_before_calling_pi():
    runner, calls = harness(Checkpoints(), {"plan": PLAN, "result": RESULT})
    with pytest.raises(Exception, match="至少一个视频片段"):
        runner.run({**CONTEXT, "segments": []}, 8, 3, "GENERAL", Trace())
    assert calls == []
