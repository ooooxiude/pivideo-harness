import test from "node:test";
import assert from "node:assert/strict";
import { getSkillTools } from "./skills/registry.js";

test("video-research receives evidence tools only", () => {
  const tools = getSkillTools("video-research");

  assert.deepEqual(tools, [
    "search_video_segments",
    "get_video_metadata",
    "get_segment_context",
  ]);
});

test("task-monitor cannot access semantic search", () => {
  const tools = getSkillTools("task-monitor");

  assert.deepEqual(tools, [
    "get_video_metadata",
    "get_transcription_status",
    "get_analysis_status",
  ]);

  assert.equal(tools.includes("search_video_segments"), false);
  assert.equal(tools.includes("get_segment_context"), false);
});

test("modifying returned tools does not change registry", () => {
  const tools = getSkillTools("task-monitor");
  tools.push("search_video_segments");

  assert.equal(
    getSkillTools("task-monitor").includes("search_video_segments"),
    false
  );
});

test("research-memory receives only history tools", () => {
  const tools = getSkillTools("research-memory");

  assert.deepEqual(tools, [
    "get_analysis_history",
    "get_analysis_report",
  ]);

  assert.equal(
    tools.includes("search_video_segments"),
    false
  );

  assert.equal(
    tools.includes("get_transcription_status"),
    false
  );
});