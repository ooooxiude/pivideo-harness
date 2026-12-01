import test from "node:test";
import assert from "node:assert/strict";
import { ToolCallBudget, ToolBudgetExceeded } from "./harness/budget.js";
import { ToolBudgetGate } from "./harness/tool-gate.js";

test("gate rejects before backend execution and blocks subsequent tools", () => {
  const gate = new ToolBudgetGate(new ToolCallBudget(2));
  let backendCalls = 0;
  const invoke = () => {
    gate.enter("search_video_segments");
    backendCalls++;
  };
  invoke();
  invoke();
  assert.equal(gate.signal.aborted, false);
  assert.throws(invoke, ToolBudgetExceeded);
  assert.throws(invoke, ToolBudgetExceeded);
  assert.equal(backendCalls, 2);
  assert.equal(gate.signal.aborted, true);
  assert.equal(gate.snapshot().used, 2);
});

test("gate rejects host prompt even if SDK swallows tool exception", async () => {
  const gate = new ToolBudgetGate(new ToolCallBudget(1));
  let aborts = 0;
  await assert.rejects(gate.runPrompt(async () => {
    gate.enter("get_analysis_history");
    try { gate.enter("get_analysis_report"); } catch { /* SDK simulates tool error */ }
    return "unexpected successful answer";
  }, () => { aborts++; }), ToolBudgetExceeded);
  assert.equal(aborts, 1);
});

test("gate terminates host wait even when SDK prompt never settles", async () => {
  const gate = new ToolBudgetGate(new ToolCallBudget(1));
  let aborts = 0;
  await assert.rejects(gate.runPrompt(async () => {
    gate.enter("get_analysis_history");
    try { gate.enter("get_analysis_report"); } catch {}
    return new Promise<string>(() => {});
  }, () => { aborts++; return new Promise<void>(() => {}); }), ToolBudgetExceeded);
  assert.equal(aborts, 1);
});

test("one gate shares budget across stage prompts and allows exact limit", async () => {
  const gate = new ToolBudgetGate(new ToolCallBudget(2));
  const abort = () => { throw new Error("must not abort at exact limit"); };
  assert.equal(await gate.runPrompt(async () => { gate.enter("search_video_segments"); return "plan"; }, abort), "plan");
  assert.equal(await gate.runPrompt(async () => { gate.enter("get_segment_context"); return "draft"; }, abort), "draft");
  assert.equal(gate.signal.aborted, false);
  await assert.rejects(gate.runPrompt(async () => { gate.enter("search_video_segments"); return "critique"; }, () => {}), ToolBudgetExceeded);
});

test("ordinary prompt errors remain ordinary errors", async () => {
  const gate = new ToolBudgetGate(new ToolCallBudget(1));
  await assert.rejects(gate.runPrompt(async () => { throw new Error("provider failed"); }, () => {}), /provider failed/);
  assert.equal(gate.signal.aborted, false);
});

test("parallel requests cannot exceed admitted tool limit", async () => {
  const gate = new ToolBudgetGate(new ToolCallBudget(2));
  let admitted = 0;
  const results = await Promise.allSettled(Array.from({ length: 5 }, async () => {
    gate.enter("get_video_metadata");
    admitted++;
  }));
  assert.equal(admitted, 2);
  assert.equal(results.filter(result => result.status === "rejected").length, 3);
});
