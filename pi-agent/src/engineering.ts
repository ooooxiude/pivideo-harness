import { createHash } from 'node:crypto';
import { loadSkill, type SkillName } from './skills/loader.js';
import { getSkillTools } from './skills/registry.js';
import { createToolBudget } from './harness/budget.js';
import { runLimits } from './harness/usage-budget.js';

export async function engineeringSnapshot() {
  const names: SkillName[] = ['video-research', 'task-monitor', 'research-memory'];
  const skills = await Promise.all(names.map(async name => {
    const skill = await loadSkill(name);
    return { name, content: skill.content, hash: createHash('sha256').update(skill.content).digest('hex'), tools: getSkillTools(name) };
  }));
  const tools = [...new Set(skills.flatMap(skill => skill.tools))].map(name => ({name, skills: skills.filter(skill => skill.tools.includes(name)).map(skill => skill.name)}));
  const budgets = (['lightweight','research'] as const).map(mode => ({mode, ...runLimits(mode), toolLimit: createToolBudget(mode).snapshot().limit}));
  return {skills, tools, budgets, cacheEnabled: process.env.AGENT_EVIDENCE_CACHE_ENABLED !== '0', transport: 'stdio', connectionScope: 'run'};
}

import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { fileURLToPath } from 'node:url';
import type { VideoMcpScope } from './mcp/client.js';

// Discovery only; no tool call, model call, or arbitrary executable supplied by the UI.
export async function discoverVideoTools(toolUrl: string, serviceToken: string, scope: VideoMcpScope) {
  const transport = new StdioClientTransport({
    command: fileURLToPath(new URL('../../mcp-server/.venv/Scripts/python.exe', import.meta.url)),
    args: [fileURLToPath(new URL('../../mcp-server/server.py', import.meta.url))],
    env: { PYTHONUTF8: '1', PIVIDEO_TOOL_URL: toolUrl, PIVIDEO_SERVICE_TOKEN: serviceToken,
      PIVIDEO_MEDIA_ID: String(scope.mediaId), PIVIDEO_USER_ID: String(scope.userId), PIVIDEO_CAPABILITY: scope.capability },
  });
  const client = new Client({name: 'pivideo-engineering', version: '1.0.0'});
  const started = Date.now();
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const result = await Promise.race([
      (async () => { await client.connect(transport); return client.listTools({}, {timeout: 6000}); })(),
      new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Error('Discovery timeout')), 10000); }),
    ]);
    return {tools: result.tools.map(t => ({name: t.name, inputSchema: t.inputSchema})), elapsedMs: Date.now() - started, hasMore: Boolean(result.nextCursor)};
  } finally {
    clearTimeout(timer);
    // Attempt both cleanup operations even if one fails; never leave a rejected cleanup unobserved.
    try { await client.close(); } finally { await transport.close(); }
  }
}
