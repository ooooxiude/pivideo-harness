import math
import os
import time
from contextvars import ContextVar


class BudgetExceeded(Exception):
    pass


_current_budget = ContextVar("agent_budget", default=None)


class AgentBudget:
    def __init__(self, trace) -> None:
        self.trace = trace
        self.max_rounds = int(os.getenv("AGENT_MAX_ROUNDS", "2"))
        self.duration = int(os.getenv("AGENT_MAX_DURATION_MS", "120000"))
        self.tokens = int(os.getenv("AGENT_MAX_ESTIMATED_TOKENS", "120000"))
        self.cost = float(os.getenv("AGENT_MAX_ESTIMATED_COST", "0"))
        if min(self.max_rounds, self.duration, self.tokens) < 1 or not math.isfinite(self.cost) or self.cost < 0:
            raise ValueError("Agent 终止预算配置无效")
        self.terminated = False

    def __enter__(self):
        previous = _current_budget.get()
        self.deadline = time.monotonic() + self.duration / 1000
        if previous is not None:
            self.deadline = min(previous.deadline, self.deadline)
        self.token = _current_budget.set(self)
        return self

    def __exit__(self, *args):
        _current_budget.reset(self.token)

    def check(self, stage: str = "Agent") -> None:
        snapshot = getattr(self.trace, "snapshot", {})
        counters = snapshot.get("counters", {})
        reason = None
        if time.monotonic() >= self.deadline:
            reason = "Agent 已耗尽执行时长预算"
        elif counters.get("inputTokensEstimated", 0) + counters.get("outputTokensEstimated", 0) > self.tokens:
            reason = f"Agent 超过最大 Token 预算 {self.tokens}"
        elif self.cost > 0 and snapshot.get("estimatedCost", 0) > self.cost:
            reason = f"Agent 超过最大成本预算 {self.cost}"
        if reason:
            if not self.terminated:
                self.trace.increment("budgetTerminations")
                self.terminated = True
            raise BudgetExceeded(stage + " 后终止：" + reason)


def check_budget(stage: str = "Agent") -> None:
    budget = _current_budget.get()
    if budget is not None:
        budget.check(stage)


def remaining_timeout(configured: float) -> float:
    budget = _current_budget.get()
    if budget is None:
        return configured
    budget.check()
    return min(configured, max(0.001, budget.deadline - time.monotonic()))
