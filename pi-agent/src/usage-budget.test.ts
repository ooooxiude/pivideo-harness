import test from "node:test";
import assert from "node:assert/strict";
import { UsageBudget, UsageBudgetExceeded, readLimit } from "./harness/usage-budget.js";
import { ToolCallBudget } from "./harness/budget.js";
import { ToolBudgetGate } from "./harness/tool-gate.js";

const usage = (input: number, output: number, cacheRead = 0, cacheWrite = 0, cost = 0) => ({ input, output, cacheRead, cacheWrite, cost: { total: cost } });

test("usage accumulates across assistant messages including cache tokens", () => {
  const budget = new UsageBudget(100, 0);
  budget.record(usage(10, 5, 20, 5));
  budget.record(usage(30, 30));
  assert.equal(budget.snapshot().totalTokens, 100);
  assert.equal(budget.snapshot().assistantMessages, 2);
});

test("token limit permits exact usage but rejects overshoot", () => {
  const budget = new UsageBudget(10, 0);
  budget.record(usage(9, 1));
  assert.throws(() => budget.record(usage(1, 0)), { code: "TOKEN_BUDGET_EXCEEDED" });
  assert.equal(budget.snapshot().totalTokens, 11);
});

test("cost limit independently terminates usage", () => {
  const budget = new UsageBudget(100, 0.01);
  assert.throws(() => budget.record(usage(1, 1, 0, 0, 0.02)), { code: "COST_BUDGET_EXCEEDED" });
});

test("zero cost limit disables cost enforcement", () => {
  const budget = new UsageBudget(100, 0);
  budget.record(usage(1, 1, 0, 0, 1));
  assert.equal(budget.snapshot().costUsd, 1);
});

test("invalid reported usage is rejected rather than counted as zero", () => {
  const budget = new UsageBudget(100, 0);
  assert.throws(() => budget.record(usage(NaN, 1)), { code: "INVALID_MODEL_USAGE" });
});

test("usage is isolated across tasks", () => {
  const a = new UsageBudget(100, 0);
  const b = new UsageBudget(100, 0);
  a.record(usage(10, 1));
  assert.equal(b.snapshot().totalTokens, 0);
});

test("usage failure stops host wait and blocks tool execution", async () => {
  const gate = new ToolBudgetGate(new ToolCallBudget(2));
  const budget = new UsageBudget(1, 0);
  let aborts = 0;
  await assert.rejects(gate.runPrompt(async () => {
    try { budget.record(usage(2, 0)); } catch (error) { gate.stop(error as Error); }
    return new Promise<void>(() => {});
  }, () => { aborts++; }), UsageBudgetExceeded);
  assert.equal(aborts, 1);
  assert.throws(() => gate.enter("get_analysis_history"), UsageBudgetExceeded);
  assert.equal(gate.snapshot().used, 0);
});

test("gate preserves first termination reason", () => {
  const gate = new ToolBudgetGate(new ToolCallBudget(1));
  const first = new UsageBudgetExceeded("TOKEN_BUDGET_EXCEEDED");
  gate.stop(first);
  gate.stop(new Error("deadline"));
  assert.equal(gate.error, first);
});

test("configuration rejects invalid limits", () => {
  const key = "PIVIDEO_TEST_USAGE_LIMIT";
  const previous = process.env[key];
  try {
    for (const raw of ["", "NaN", "-1", "1.5", "Infinity", "0"]) {
      process.env[key] = raw;
      assert.throws(() => readLimit(key, 10), /Invalid configuration/);
    }
  } finally {
    if (previous === undefined) delete process.env[key];
    else process.env[key] = previous;
  }
});
