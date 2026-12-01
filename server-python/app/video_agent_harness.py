"""Business-side supervision for a Pi-run video analysis."""

import os
import math

from .agent_budget import check_budget
from .agent_loop import enforce_critique, valid_plan, valid_result
from .analysis_submit import AnalysisSubmitError
from .follow_up_models import normalize_critique, normalize_result


class VideoAgentHarness:
    def __init__(self, checkpoints, pi_client_factory, capability_factory):
        self.checkpoints = checkpoints
        self.pi_client_factory = pi_client_factory
        self.capability_factory = capability_factory
    
    def run(self, context: dict, media_id: int, user_id: int, mode: str, trace, *, research_task_id: str) -> dict:
        #Harness 先确认材料和目标齐全
        goal = context["userGoal"]
        if not goal.strip() or not context.get("segments"):
            raise AnalysisSubmitError(400, "Agent 需要目标和至少一个视频片段")
        #检查本次分析还有没有预算
        check_budget("Pi Agent")
        #给 Pi 一张有范围、有时效的访问许可
        capability = self.capability_factory().issue(user_id, media_id)
        #向 Pi 服务提交分析请求
        client = self.pi_client_factory()
        response = client.analyze(goal, media_id, user_id, capability, mode,
                                  research_task_id=research_task_id)
        check_budget("Pi Agent")

        plan = response.get("plan")
        if not valid_plan(plan):
            raise ValueError("Pi Planner 返回了无效任务列表")
        #检查结果是否完整
        result = normalize_result(response.get("result"))
        if not valid_result(result, mode):
            raise ValueError("Pi Executor 未生成完整结构化结果")
        round_number = response.get("round")
        if type(round_number) is not int or round_number < 1 or round_number > int(os.getenv("AGENT_MAX_ROUNDS", "2")):
            raise ValueError("Pi Agent 轮次不合法")
        #根据已保存的视频材料，再核验证据
        critique = enforce_critique(context, result, normalize_critique(response.get("critique")), mode)
        from .report_presentation import attach_evidence_ranges
        attach_evidence_ranges(result, context["segments"])
        state = {"goal": goal, "plan": plan, "result": result, "critique": critique, "round": round_number}
        trace.increment("piAgentRuns")
        trace.increment("piRounds", round_number)
        tool_calls = response.get("toolCalls", 0)
        if type(tool_calls) is int and tool_calls >= 0:
            trace.increment("piToolCalls", tool_calls)
        for response_field, counter in (("inputTokens", "inputTokensEstimated"),
                                        ("outputTokens", "outputTokensEstimated")):
            value = response.get(response_field, 0)
            if type(value) is int and value >= 0:
                trace.increment(counter, value)
        cost = response.get("costUsd", 0)
        if type(cost) in (int, float) and math.isfinite(cost) and cost >= 0 and isinstance(getattr(trace, "snapshot", None), dict):
            trace.snapshot["estimatedCost"] += cost
        check_budget("Pi Agent")
        return state
