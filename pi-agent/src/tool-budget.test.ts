import test from "node:test";
import assert from "node:assert/strict";

import {
  ToolCallBudget,
  ToolBudgetExceeded,
} from "./harness/budget.js";

test("tool budget permits calls within limit", () => {
  const budget = new ToolCallBudget(3);

  budget.consume("search_video_segments");
  budget.consume("get_segment_context");

  const state = budget.snapshot();

  assert.equal(state.used, 2);
  assert.equal(state.remaining, 1);
  assert.equal(state.exhausted, false);
});

test("tool budget rejects calls beyond limit", () => {
  const budget = new ToolCallBudget(2);

  budget.consume("get_analysis_history");
  budget.consume("get_analysis_report");

  assert.throws(
    () => budget.consume("get_analysis_report"),
    ToolBudgetExceeded,
  );

  assert.equal(budget.snapshot().used, 2);
  assert.equal(budget.snapshot().remaining, 0);
  assert.equal(budget.snapshot().exhausted, true);
});

test("tool budget tracks calls by tool name", () => {
  const budget = new ToolCallBudget(5);

  budget.consume("search_video_segments");
  budget.consume("search_video_segments");
  budget.consume("get_video_metadata");

  assert.deepEqual(
    budget.snapshot().byTool,
    {
      search_video_segments: 2,
      get_video_metadata: 1,
    },
  );
});

test("tool budgets are isolated between runs", () => {
  const first = new ToolCallBudget(2);
  const second = new ToolCallBudget(2);

  first.consume("get_analysis_history");

  assert.equal(first.snapshot().used, 1);
  assert.equal(second.snapshot().used, 0);
});

test("tool budget rejects invalid limits", () => {
  for (const limit of [0, -1, 1.5, NaN, Infinity]) {
    assert.throws(
      () => new ToolCallBudget(limit),
      /Invalid tool call budget/,
    );
  }
});

test("snapshot cannot modify internal budget", () => {
  const budget = new ToolCallBudget(3);

  budget.consume("get_analysis_history");

  const snapshot = budget.snapshot();

  snapshot.used = 0;
  snapshot.byTool.get_analysis_history = 100;

  assert.equal(budget.snapshot().used, 1);
  assert.equal(
    budget.snapshot().byTool.get_analysis_history,
    1,
  );
});

test("failed tool execution still consumes budget", async () => {
  const budget = new ToolCallBudget(1);

  const failingTool = async () => {
    budget.consume("search_video_segments");
    throw new Error("MCP connection failed");
  };

  await assert.rejects(
    failingTool(),
    /MCP connection failed/,
  );

  assert.equal(budget.snapshot().used, 1);

  assert.throws(
    () => budget.consume("search_video_segments"),
    ToolBudgetExceeded,
  );
});