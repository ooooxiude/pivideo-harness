import assert from "node:assert/strict";
import test from "node:test";

import { Type } from "typebox";
import { parseStructured, runAnalysis, type AnalysisRequest } from "./analysis.js";

const request: AnalysisRequest = {
  goal: "总结视频", mode: "GENERAL", mediaId: 8, userId: 3,
  capability: "ticket", maxRounds: 2,
};
const plan = { understoodGoal: "总结视频", tasks: ["核对讲解"] };
const result = { title: "总结", conclusions: ["结论"], evidence: [
  { timestampMs: 0, source: "ASR", content: "原文", claim: "结论" },
], suggestions: [], sections: [] };

test("Executor receives the full schema and specific validation feedback to repair missing fields", async () => {
  const { suggestions: _suggestions, sections: _sections, ...incomplete } = result;
  const executorPrompts: string[] = [];
  const answer = await runAnalysis({ ...request, revisedPlan: plan }, async (stage, prompt) => {
    if (stage === "EXECUTOR") {
      executorPrompts.push(prompt);
      // A generic 'invalid structure' does not tell the model what to fix.
      return JSON.stringify(prompt.includes("must have required properties") ? result : incomplete);
    }
    return JSON.stringify({ passed: true, feedback: [], missingRequirements: [],
      unsupportedClaims: [], requiredTimestamps: [] });
  });
  assert.deepEqual(answer.result, result);
  assert.equal(executorPrompts.length, 2);
  assert.match(executorPrompts[0], /JSON Schema/);
  assert.match(executorPrompts[0], /"required":\[/);
  assert.match(executorPrompts[1], /suggestions/);
  assert.match(executorPrompts[1], /sections/);
  assert.match(executorPrompts[1], /JSON Schema/);
});

test("structure errors identify nested fields without dumping video content", () => {
  const schema = Type.Object({ evidence: Type.Array(Type.Object({ timestampMs: Type.Integer() })) });
  assert.throws(() => parseStructured(JSON.stringify({ evidence: [{ timestampMs: "private transcript" }] }), schema, "Executor"), error => {
    assert.ok(error instanceof Error);
    assert.match(error.message, /Executor returned an invalid structure/);
    assert.match(error.message, /\/evidence\/0\/timestampMs/);
    assert.match(error.message, /integer/);
    assert.doesNotMatch(error.message, /private transcript/);
    return true;
  });
});

test("persistently invalid Executor output fails with details after one repair", async () => {
  let calls = 0;
  await assert.rejects(runAnalysis({ ...request, revisedPlan: plan }, async () => {
    calls++;
    return JSON.stringify({ ...result, evidence: [{ ...result.evidence[0], timestampMs: "00:12" }] });
  }), /Executor returned an invalid structure.*\/evidence\/0\/timestampMs/);
  assert.equal(calls, 2);
});

test("Executor shares one repair budget across schema and content requirements", async () => {
  const learning = { ...request, revisedPlan: plan, mode: "LEARNING" as const };
  let calls = 0;
  await assert.rejects(runAnalysis(learning, async () => {
    calls++;
    // First response has a schema error; second still lacks mode sections.
    return JSON.stringify(calls === 1 ? { title: "incomplete" } : result);
  }), /Executor omitted required mode sections/);
  assert.equal(calls, 2);
});

test("Pi controls planner, executor, critic, and one bounded revision", async () => {
  const responses = [plan, result, { passed: false, feedback: ["补充证据"],
    missingRequirements: [], unsupportedClaims: [], requiredTimestamps: [0] },
  result, { passed: true, feedback: [], missingRequirements: [], unsupportedClaims: [], requiredTimestamps: [] }];
  const stages: string[] = [];
  const progress: string[] = [];
  const answer = await runAnalysis(request, async (stage, prompt) => {
    stages.push(stage);
    if (stage === "EXECUTOR" && stages.length > 3) assert.match(prompt, /补充证据/);
    return JSON.stringify(responses.shift());
  }, async (stage, savedPlan) => {
    progress.push(stage);
    if (stage === "PLAN_COMPLETED") assert.deepEqual(savedPlan, plan);
  });
  assert.deepEqual(stages, ["PLANNER", "EXECUTOR", "CRITIC", "EXECUTOR", "CRITIC"]);
  assert.deepEqual(progress, ["PLAN_COMPLETED", "EXECUTOR_STARTED", "EXECUTOR_COMPLETED", "CRITIC_STARTED",
    "CRITIC_RETRY_REQUIRED", "EXECUTOR_STARTED", "EXECUTOR_COMPLETED", "CRITIC_STARTED", "CRITIC_PASSED"]);
  assert.equal(answer.round, 2);
  assert.equal(answer.critique.passed, true);
  assert.deepEqual(answer.plan, plan);
});

test("revised plan bypasses Pi planning and remains bounded", async () => {
  const stages: string[] = [];
  const answer = await runAnalysis({ ...request, revisedPlan: plan, maxRounds: 1 }, async stage => {
    stages.push(stage);
    return JSON.stringify(stage === "EXECUTOR" ? result : { passed: false, feedback: ["警告"],
      missingRequirements: [], unsupportedClaims: [], requiredTimestamps: [] });
  });
  assert.deepEqual(stages, ["EXECUTOR", "CRITIC"]);
  assert.equal(answer.round, 1);
  assert.equal(answer.critique.passed, false);
});

test("invalid structured output fails the run", async () => {
  await assert.rejects(runAnalysis(request, async () => "not-json"), /JSON/);
});

test("one invalid model response is repaired inside the Pi session", async () => {
  const responses = ["not-json", JSON.stringify(plan), JSON.stringify(result),
    JSON.stringify({ passed: true, feedback: [], missingRequirements: [], unsupportedClaims: [], requiredTimestamps: [] })];
  const stages: string[] = [];
  const answer = await runAnalysis(request, async (stage, prompt) => {
    stages.push(stage);
    if (stages.length === 2) assert.match(prompt, /invalid/);
    return responses.shift() ?? "";
  });
  assert.deepEqual(stages, ["PLANNER", "PLANNER", "EXECUTOR", "CRITIC"]);
  assert.equal(answer.critique.passed, true);
});

test("Executor repairs a result missing its required mode sections", async () => {
  const learning = { ...request, mode: "LEARNING" as const, maxRounds: 1 };
  const corrected = { ...result, sections: ["outline", "keypoints", "quiz", "pitfalls"].map(key =>
    ({ key, title: key, items: ["内容"] })) };
  const responses = [plan, result, corrected, { passed: true, feedback: [], missingRequirements: [],
    unsupportedClaims: [], requiredTimestamps: [] }];
  const answer = await runAnalysis(learning, async (_stage, text) => {
    if (responses.length === 2) assert.match(text, /failed requirements/);
    return JSON.stringify(responses.shift());
  });
  assert.equal(answer.result.sections.length, 4);
});

test("Harness evidence review forces Pi to revise before passing", async () => {
  const responses = [plan, result, { passed: true, feedback: [], missingRequirements: [],
    unsupportedClaims: [], requiredTimestamps: [] }, result, { passed: true, feedback: [],
    missingRequirements: [], unsupportedClaims: [], requiredTimestamps: [] }];
  const reviewFeedback = { passed: false, feedback: ["请使用原始 ASR 文本"],
    missingRequirements: [], unsupportedClaims: ["证据未核验"], requiredTimestamps: [0] };
  let reviews = 0;
  const answer = await runAnalysis(request, async (_stage, prompt) => {
    if (reviews === 1 && _stage === "EXECUTOR") assert.match(prompt, /原始 ASR 文本/);
    return JSON.stringify(responses.shift());
  }, async () => {}, async (_result, critique) => ++reviews === 1 ? reviewFeedback : critique);
  assert.equal(answer.round, 2);
  assert.equal(answer.critique.passed, true);
  assert.equal(reviews, 2);
});
