import test from "node:test";
import assert from "node:assert/strict";
import { routeTask } from "./skills/router.js";

test("routes transcription status to task-monitor", () => {
  const route = routeTask("请查询当前视频的文字提取任务状态");

  assert.equal(route.taskType, "TASK_MONITOR");
  assert.equal(route.skill, "task-monitor");
  assert.equal(route.structured, false);
});

test("routes analysis status to task-monitor", () => {
  const route = routeTask("请调用 get_analysis_status");

  assert.equal(route.skill, "task-monitor");
  assert.equal(route.structured, false);
});

test("routes video research to video-research", () => {
  const route = routeTask("请总结视频中的三个主要知识点");

  assert.equal(route.taskType, "VIDEO_RESEARCH");
  assert.equal(route.skill, "video-research");
  assert.equal(route.structured, true);
});

test("routes mixed status and research to research", () => {
  const route = routeTask("查询任务状态并总结视频内容");

  assert.equal(route.skill, "video-research");
  assert.equal(route.structured, true);
});

test("quoted research goal does not override status intent", () => {
  const route = routeTask("查询分析目标为“总结视频中的三个主要知识点”的分析任务状态");

  assert.equal(route.taskType, "TASK_MONITOR");
  assert.equal(route.skill, "task-monitor");
  assert.equal(route.structured, false);
});

test("routes historical analysis lookup to research-memory", () => {
  const route = routeTask("这个视频之前做过哪些分析？");

  assert.equal(route.taskType, "RESEARCH_MEMORY");
  assert.equal(route.skill, "research-memory");
  assert.equal(route.structured, false);
});

test("routes saved learning notes to research-memory", () => {
  const route = routeTask("帮我找到上次生成的学习笔记");

  assert.equal(route.skill, "research-memory");
});

test("routes new video research to video-research", () => {
  const route = routeTask("请重新分析视频内容");

  assert.equal(route.skill, "video-research");
});