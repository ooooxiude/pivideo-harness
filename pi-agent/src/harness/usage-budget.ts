export type RunMode = "lightweight" | "research";
export type RunBudgetReason = "TOKEN_BUDGET_EXCEEDED" | "COST_BUDGET_EXCEEDED" | "INVALID_MODEL_USAGE";

export class UsageBudgetExceeded extends Error {
  constructor(public readonly code: RunBudgetReason) {
    super(code);
    this.name = "UsageBudgetExceeded";
  }
}

export function readLimit(name: string, fallback: number, integer = true, minimum = 1): number {
  const raw = process.env[name];
  const value = raw === undefined ? fallback : Number(raw);
  if (raw?.trim() === "" || !Number.isFinite(value) || value < minimum || (integer && !Number.isSafeInteger(value))) {
    throw new Error(`Invalid configuration: ${name}`);
  }
  return value;
}

export function runLimits(mode: RunMode) {
  const quick = mode === "lightweight";
  return {
    tokens: readLimit(quick ? "AGENT_QUICK_MAX_TOKENS" : "AGENT_MAX_ESTIMATED_TOKENS", quick ? 30000 : 120000),
    cost: readLimit(quick ? "AGENT_QUICK_MAX_COST" : "AGENT_MAX_ESTIMATED_COST", 0, false, 0),
    durationMs: readLimit(quick ? "AGENT_QUICK_MAX_DURATION_MS" : "AGENT_MAX_DURATION_MS", quick ? 60000 : 120000),
  };
}

export interface ModelUsage {
  input: number;
  output: number;
  cacheRead: number;
  cacheWrite: number;
  cost: { total: number };
}

export class UsageBudget {
  private input = 0;
  private output = 0;
  private cost = 0;
  private messages = 0;
  private failure?: UsageBudgetExceeded;

  constructor(readonly tokenLimit: number, readonly costLimit: number) {
    if (!Number.isSafeInteger(tokenLimit) || tokenLimit < 1 || !Number.isFinite(costLimit) || costLimit < 0) throw new Error("Invalid usage limits");
  }

  record(usage: ModelUsage): void {
    if (this.failure) throw this.failure;
    const counts = [usage?.input, usage?.output, usage?.cacheRead, usage?.cacheWrite];
    const cost = usage?.cost?.total;
    if (counts.some(value => !Number.isSafeInteger(value) || value < 0) || !Number.isFinite(cost) || cost < 0) {
      this.failure = new UsageBudgetExceeded("INVALID_MODEL_USAGE");
      throw this.failure;
    }
    this.input += usage.input + usage.cacheRead + usage.cacheWrite;
    this.output += usage.output;
    this.cost += cost;
    this.messages++;
    if (this.input + this.output > this.tokenLimit) this.failure = new UsageBudgetExceeded("TOKEN_BUDGET_EXCEEDED");
    else if (this.costLimit > 0 && this.cost > this.costLimit) this.failure = new UsageBudgetExceeded("COST_BUDGET_EXCEEDED");
    if (this.failure) throw this.failure;
  }

  snapshot() {
    return { inputTokens: this.input, outputTokens: this.output, totalTokens: this.input + this.output,
      tokenLimit: this.tokenLimit, costUsd: this.cost, costLimit: this.costLimit, assistantMessages: this.messages,
      reason: this.failure?.code ?? null };
  }
}
