import assert from "node:assert/strict";
import test from "node:test";
import { runWithDeadline, AnalysisTimeoutError, completedAssistantText } from "./runtime.js";

test("provider errors are not mistaken for invalid model JSON", () => {
  assert.throws(() => completedAssistantText({ messages: [{ role: "assistant", stopReason: "error", errorMessage: "400: invalid messages" }],
    getLastAssistantText: () => undefined }, "EXECUTOR"), /EXECUTOR provider request failed: 400: invalid messages/);
});

test("a completed response returns the assistant text", () => {
  assert.equal(completedAssistantText({ messages: [{ role: "assistant", stopReason: "stop" }],
    getLastAssistantText: () => '{"ok":true}' }, "EXECUTOR"), '{"ok":true}');
});

test("deadline rejects even if the SDK never finishes aborting", async () => {
  let aborted = false;
  await assert.rejects(runWithDeadline(async () => new Promise(() => {}), 15, () => {
    aborted = true;
    return new Promise<void>(() => {});
  }), AnalysisTimeoutError);
  assert.equal(aborted, true);
});

test("successful operation clears its deadline and does not abort later", async () => {
  let aborted = false;
  assert.equal(await runWithDeadline(async () => 42, 15, () => { aborted = true; }), 42);
  await new Promise(resolve => setTimeout(resolve, 25));
  assert.equal(aborted, false);
});
