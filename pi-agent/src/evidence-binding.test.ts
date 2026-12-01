import test from "node:test";
import assert from "node:assert/strict";
import { runAnalysis } from "./analysis.js";

test("Executor repairs missing claim evidence bindings", async () => {
  const plan = {
    understoodGoal: "分析视频内容",
    tasks: ["提取主要知识点"],
  };

  const invalidResult = {
    title: "视频分析",
    conclusions: ["TypeScript 支持静态类型检查。"],
    evidence: [{
      timestampMs: 1000,
      source: "ASR",
      content: "TypeScript 支持静态类型检查",
      claim: "TS 支持类型检查",
    }],
    suggestions: [],
    sections: [],
  };

  const validResult = {
    ...invalidResult,
    evidence: [{
      ...invalidResult.evidence[0],
      claim: invalidResult.conclusions[0],
    }],
  };

  const critique = {
    passed: true,
    feedback: [],
    missingRequirements: [],
    unsupportedClaims: [],
    requiredTimestamps: [],
  };

  let executorCalls = 0;

  const output = await runAnalysis(
    {
      goal: "分析视频内容",
      mode: "GENERAL",
      mediaId: 4,
      userId: 1,
      capability: "test-capability",
      maxRounds: 1,
    },
    async (stage, prompt) => {
      if (stage === "PLANNER") {
        return JSON.stringify(plan);
      }

      if (stage === "EXECUTOR") {
        executorCalls++;

        if (executorCalls === 1) {
          return JSON.stringify(invalidResult);
        }

        assert.ok(prompt.includes("conclusions[0]"));
        assert.ok(prompt.includes("Never invent"));

        return JSON.stringify(validResult);
      }

      return JSON.stringify(critique);
    }
  );

  assert.equal(executorCalls, 2);
  assert.equal(output.critique.passed, true);
  assert.equal(output.result.evidence[0].claim, output.result.conclusions[0]);
});