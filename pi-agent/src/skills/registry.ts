import type { SkillName } from "./loader.js";
import type { VideoMcpToolName } from "../mcp/client.js";

export const SKILL_TOOLS: Record<SkillName, VideoMcpToolName[]> = {
  "video-research": [
    "search_video_segments",
    "get_video_metadata",
    "get_segment_context",
  ],
  "task-monitor": [
    "get_video_metadata",
    "get_transcription_status",
    "get_analysis_status",
  ],
  "research-memory": [
    "get_analysis_history",
    "get_analysis_report",
  ],
};

export function getSkillTools(skill: SkillName): VideoMcpToolName[] {
  return [...SKILL_TOOLS[skill]];
}