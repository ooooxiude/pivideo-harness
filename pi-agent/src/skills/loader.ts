
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";

export interface LoadedSkill {
  name: string;
  content: string;
  hash: string;
}

const SKILL_REGISTRY = {
  "video-research": new URL("../../skills/video-research/SKILL.md", import.meta.url),
  "task-monitor": new URL("../../skills/task-monitor/SKILL.md", import.meta.url),
  "research-memory": new URL("../../skills/research-memory/SKILL.md", import.meta.url),
} as const;

export type SkillName = keyof typeof SKILL_REGISTRY;

export async function loadSkill(
  name: SkillName
): Promise<LoadedSkill> {

  if (!Object.hasOwn(SKILL_REGISTRY, name)) {
    throw new Error("Unknown skill");
  }

  const file = SKILL_REGISTRY[name];

  const content = await readFile(file, "utf-8");

  if (!content.trim()) {
    throw new Error(`Skill ${name} is empty`);
  }

  if (Buffer.byteLength(content, "utf-8") > 16384) {
    throw new Error(`Skill ${name} exceeds size limit`);
  }

  const hash = createHash("sha256")
    .update(content, "utf-8")
    .digest("hex");

  console.log(
    `[Pi Skill] loaded=${name} hash=${hash.slice(0, 12)}`
  );

  return {
    name,
    content,
    hash
  };
}
