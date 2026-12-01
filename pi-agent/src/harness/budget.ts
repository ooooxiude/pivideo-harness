export type BudgetMode = "lightweight" | "research";

export interface ToolBudgetSnapshot {
  limit: number;
  used: number;
  remaining: number;
  exhausted: boolean;
  byTool: Record<string, number>;
}

export class ToolBudgetExceeded extends Error {
  readonly code = "TOOL_CALL_BUDGET_EXCEEDED";

  constructor(
    public readonly toolName: string,
    public readonly limit: number,
    public readonly used: number,
  ) {
    super(`Tool call budget exceeded: ${used}/${limit}`);
    this.name = "ToolBudgetExceeded";
  }
}

export class ToolCallBudget {
  private used = 0;
  private readonly byTool = new Map<string, number>();

  constructor(public readonly limit: number) {
    if (!Number.isSafeInteger(limit) || limit <= 0) {
      throw new Error("Invalid tool call budget");
    }
  }

  consume(toolName: string): void {
    if (this.used >= this.limit) {
      throw new ToolBudgetExceeded(
        toolName,
        this.limit,
        this.used,
      );
    }

    this.used += 1;

    this.byTool.set(
      toolName,
      (this.byTool.get(toolName) ?? 0) + 1,
    );

    console.log(
      `[Pi Harness Budget] tool=${toolName} used=${this.used}/${this.limit} remaining=${this.limit - this.used}`
    );
  }

  snapshot(): ToolBudgetSnapshot {
    return {
      limit: this.limit,
      used: this.used,
      remaining: this.limit - this.used,
      exhausted: this.used >= this.limit,
      byTool: Object.fromEntries(this.byTool),
    };
  }
}

export function createToolBudget(
  mode: BudgetMode,
): ToolCallBudget {
  const envName = mode === "lightweight"
    ? "AGENT_QUICK_MAX_TOOL_CALLS"
    : "AGENT_RESEARCH_MAX_TOOL_CALLS";

  const defaultLimit = mode === "lightweight" ? 6 : 24;

  const configured = process.env[envName];

  const limit = configured === undefined
    ? defaultLimit
    : Number(configured);

  if (
    !Number.isSafeInteger(limit) ||
    limit < 1 ||
    limit > 200
  ) {
    throw new Error(`Invalid configuration: ${envName}`);
  }

  return new ToolCallBudget(limit);
}