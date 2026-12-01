import test from "node:test";
import assert from "node:assert/strict";
import { formatPlanTimestamps, readableEvidenceMarkdown } from "./evidencePresentation.js";
test("old planner millisecond ranges convert only for display",()=>{
  const raw="定位 0-60000ms、60000-120000ms、125000ms";
  assert.equal(formatPlanTimestamps(raw),"定位 00:00–01:00、01:00–02:00、02:05");
  assert.equal(raw,"定位 0-60000ms、60000-120000ms、125000ms");
});
test("hours, existing formatted time and invalid ranges",()=>{
  assert.equal(formatPlanTimestamps("3723000ms，01:20，60000-0ms"),"01:02:03，01:20，60000-0ms");
  assert.equal(readableEvidenceMarkdown("OCR @3600000-3660000ms"),"画面文字 [01:00:00]–[01:01:00]");
});
