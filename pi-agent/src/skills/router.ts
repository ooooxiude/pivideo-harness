import type { SkillName } from "./loader.js";

export type TaskType =
  | "VIDEO_RESEARCH"
  | "TASK_MONITOR"
  | "RESEARCH_MEMORY";

export interface TaskRoute {
  taskType: TaskType;
  skill: SkillName;
  structured: boolean;
}

export function routeTask(prompt: string): TaskRoute {
  const text = prompt.trim().toLowerCase();
  const intentText = text.replace(/“[^”]*”|"[^"]*"/g, "");

  const statusPatterns = [
    /任务状态/,
    /转录状态/,
    /分析状态/,
    /处理状态/,
    /文字提取.*(状态|完成|进度)/,
    /转录.*(完成|进度|失败)/,
    /分析任务.*(完成|进度|失败)/,
    /get_transcription_status/,
    /get_analysis_status/,
  ];

  const memoryPatterns = [
    /历史分析/,
    /历史研究/,
    /历史报告/,
    /之前.*(分析|报告|研究|学习笔记)/,
    /上次.*(分析|报告|研究|学习笔记)/,
    /已有.*(分析|报告|研究成果)/,
    /已保存.*(分析|报告)/,
    /分析记录/,
    /研究记录/,
    /get_analysis_history/,
    /get_analysis_report/,
  ];

  const researchPatterns = [
    /总结视频/,
    /知识点/,
    /视频内容/,
    /原始证据/,
    /学习笔记/,
    /视频观点/,
  ];

  const newResearchPatterns = [
    /重新(分析|研究|总结|核验)/,
    /再次(分析|研究|总结|核验)/,
    /进一步(分析|研究|核验)/,
    /生成新的/,
    /结合原始视频/,
    /并总结视频内容/,
  ];

  const asksStatus = statusPatterns.some(
    pattern => pattern.test(intentText)
  );

  const asksMemory = memoryPatterns.some(
    pattern => pattern.test(intentText)
  );

  const asksResearch = researchPatterns.some(
    pattern => pattern.test(intentText)
  );

  const asksNewResearch = newResearchPatterns.some(
    pattern => pattern.test(intentText)
  );

  if (asksStatus && !asksResearch && !asksMemory && !asksNewResearch) {
    return {
      taskType: "TASK_MONITOR",
      skill: "task-monitor",
      structured: false,
    };
  }

  if (asksMemory && !asksStatus && !asksNewResearch) {
    return {
      taskType: "RESEARCH_MEMORY",
      skill: "research-memory",
      structured: false,
    };
  }

  return {
    taskType: "VIDEO_RESEARCH",
    skill: "video-research",
    structured: true,
  };
}