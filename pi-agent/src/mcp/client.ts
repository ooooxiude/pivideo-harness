import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import { fileURLToPath } from "node:url";

export interface VideoMcpScope {
  mediaId: number;
  userId: number;
  capability: string;
}

export type VideoMcpToolName =
  | "search_video_segments"
  | "get_video_metadata"
  | "get_segment_context"
  | "get_transcription_status"
  | "get_analysis_status"
  | "get_analysis_history"
  | "get_analysis_report";

export interface VideoMcpResponse {
  code?: number;
  data?: unknown;
}

const ALLOWED_TOOLS = new Set<VideoMcpToolName>([
  "search_video_segments",
  "get_video_metadata",
  "get_segment_context",
  "get_transcription_status",
  "get_analysis_status",
  "get_analysis_history",
  "get_analysis_report",
]);

import { RunConnectionManager } from "./run-connection.js";

// Scope is copied once; no caller can change the process authorization later.
export function createRunMcpConnection(toolUrl: string, serviceToken: string, scope: VideoMcpScope | undefined) {
  const fixedScope = scope ? { ...scope } : undefined;
  return new RunConnectionManager<VideoMcpResponse>(() => {
    if (!fixedScope) throw new Error("MCP requires video scope");
    const scope = fixedScope;
    const pythonPath = fileURLToPath(
      new URL("../../../mcp-server/.venv/Scripts/python.exe", import.meta.url)
    );
  
    const serverPath = fileURLToPath(
      new URL("../../../mcp-server/server.py", import.meta.url)
    );
  
    const transport = new StdioClientTransport({
      command: pythonPath,
      args: [serverPath],
      env: {
        PYTHONUTF8: "1",
        PIVIDEO_TOOL_URL: toolUrl,
        PIVIDEO_SERVICE_TOKEN: serviceToken,
        PIVIDEO_MEDIA_ID: String(scope.mediaId),
        PIVIDEO_USER_ID: String(scope.userId),
        PIVIDEO_CAPABILITY: scope.capability,
      },
    });
  
    const client = new Client({
      name: "pivideo-agent",
      version: "1.0.0",
    });
  
    return {
      connect: () => client.connect(transport),
      async call(name, args, signal) {
        if (!ALLOWED_TOOLS.has(name as VideoMcpToolName)) throw new Error("Unsupported MCP tool");
        const result = await client.callTool({ name, arguments: args }, undefined, { signal, timeout: 45000 });
        if (result.isError) {
          throw new Error(`MCP tool failed: ${name}`);
        }
    
        let payload: unknown;
    
        if (result.structuredContent) {
          payload = result.structuredContent;
        } else {
          const content = result.content;
    
          if (!Array.isArray(content)) {
            throw new Error("Invalid MCP content");
          }
    
          const textItem = content.find((item) => item.type === "text");
    
          if (!textItem || typeof textItem.text !== "string") {
            throw new Error("Missing MCP text result");
          }
    
          payload = JSON.parse(textItem.text);
        }
    
        if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
          throw new Error("Invalid MCP response");
        }
    
        return payload as VideoMcpResponse;
      },
      async close() {
        // Close both even if the first close fails. SDK close is best effort.
        try { await client.close(); } finally { await transport.close(); }
      },
    };
  });
}

export async function callVideoMcpTool(toolName: VideoMcpToolName, toolUrl: string, serviceToken: string, scope: VideoMcpScope, args: Record<string, unknown>, signal?: AbortSignal): Promise<VideoMcpResponse> {
  const connection = createRunMcpConnection(toolUrl, serviceToken, scope);
  try { return await connection.call(toolName, args, signal); }
  finally { await connection.close(); }
}

export async function searchVideoViaMcp(toolUrl: string, serviceToken: string, scope: VideoMcpScope, query: string, signal?: AbortSignal): Promise<VideoMcpResponse> {
  return callVideoMcpTool("search_video_segments", toolUrl, serviceToken, scope, { query }, signal);
}
