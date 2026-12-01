import { createHash, randomUUID } from "node:crypto";
import { performance } from "node:perf_hooks";

export type ReceiptSource = "NONE" | "MCP" | "CACHE_HIT" | "CACHE_JOIN";
export type ReceiptStatus = "SUCCESS" | "FAILED" | "REJECTED" | "CANCELLED" | "INCOMPLETE";
type Gate = { enter(name: string): void; snapshot(): { used: number } };
type Scope = { mediaId: number; userId: number };
type Receipt = {
  receiptId: string; runId: string; sequence: number; stage: string; toolName: string;
  mediaId: number | null; userId: number | null; status: ReceiptStatus;
  source: ReceiptSource; inputHash: string | null; outputHash: string | null;
  startedAt: string; durationMs: number; budgetUsed: number; charged: boolean;
  evidenceCount: number | null; reason: string | null;
};
type Pending = Omit<Receipt, "status" | "durationMs" | "outputHash" | "evidenceCount" | "reason"> & { start: number };

// Hash the actual JSON serialization; this is a fingerprint, not anonymization or a signature.
function hash(value: unknown): string {
  return createHash("sha256").update(JSON.stringify(value) ?? "null").digest("hex");
}
function reason(error: unknown): string {
  const code = (error as { code?: unknown } | null)?.code;
  if (code === "TOOL_CALL_BUDGET_EXCEEDED" || code === "TOKEN_BUDGET_EXCEEDED" || code === "COST_BUDGET_EXCEEDED" || code === "INVALID_MODEL_USAGE") return code;
  if (error instanceof Error && error.name === "AnalysisTimeoutError") return "DEADLINE";
  return "TOOL_EXECUTION_ERROR";
}
function evidenceCount(tool: string, value: unknown): number | null {
  const details = (value as { details?: Record<string, unknown> } | null)?.details;
  const count = tool === "search_video_segments" ? details?.hitCount : tool === "get_segment_context" ? details?.segmentCount : undefined;
  return typeof count === "number" && Number.isSafeInteger(count) && count >= 0 ? count : null;
}

export class ToolReceiptLog {
  readonly runId: string;
  private readonly scope: Scope | undefined;
  private sequence = 0;
  private closed = false;
  private capacityRejected = 0;
  private readonly pending = new Map<number, Pending>();
  private readonly records: Receipt[] = [];
  onReceipt?: (receipt: Receipt) => void;
  constructor(scope?: Scope, private readonly emit: (receipt: Receipt) => void = r => console.log(`[Pi Tool Receipt] ${JSON.stringify(r)}`), private readonly observe?: (tool: string, value: unknown) => void, runId?: string) {
    this.runId = runId ?? randomUUID();
    this.scope = scope ? { mediaId: scope.mediaId, userId: scope.userId } : undefined;
  }

  private finish(p: Pending, status: ReceiptStatus, why: string | null, outputHash: string | null = null, count: number | null = null): void {
    if (!this.pending.delete(p.sequence)) return;
    const { start, ...fields } = p;
    const receipt: Receipt = { ...fields, status, durationMs: Math.round(performance.now() - start), reason: why, outputHash, evidenceCount: count };
    this.records.push(receipt);
    // Observability failure must not turn a successful tool into a failed business call.
    try { this.emit({ ...receipt }); } catch { console.warn("[Pi Tool Receipt] emit failed"); }
    try { this.onReceipt?.({ ...receipt }); } catch { console.warn("[Pi Tool Receipt] persistence scheduling failed"); }
  }

  async run<T>(stage: string, toolName: string, args: unknown, signal: AbortSignal, gate: Gate,
    operation: (setSource: (source: ReceiptSource) => void) => Promise<T>): Promise<T> {
    if (this.closed) throw new Error("Tool receipt log closed");
    if (this.sequence >= 512) {
      this.capacityRejected++;
      throw new Error("Tool receipt capacity exceeded");
    }
    const p: Pending = { receiptId: randomUUID(), runId: this.runId, sequence: ++this.sequence,
      stage, toolName, mediaId: this.scope?.mediaId ?? null, userId: this.scope?.userId ?? null,
      source: "NONE", inputHash: null, startedAt: new Date().toISOString(), start: performance.now(),
      budgetUsed: gate.snapshot().used, charged: false };
    this.pending.set(p.sequence, p);
    let entering = false;
    try {
      p.inputHash = hash(args);
      signal.throwIfAborted();
      entering = true;
      gate.enter(toolName);
      entering = false;
      p.charged = true;
      p.budgetUsed = gate.snapshot().used;
      const value = await operation(source => { if (this.pending.has(p.sequence)) p.source = source; });
      signal.throwIfAborted();
      if (this.closed) throw new Error("Tool receipt log closed");
      this.finish(p, "SUCCESS", null, hash(value), evidenceCount(toolName, value));
      try { this.observe?.(toolName, value); } catch { console.warn("[Pi Tool Receipt] observer failed"); }
      return value;
    } catch (error) {
      if (!p.charged) p.budgetUsed = gate.snapshot().used;
      const why = reason(error);
      const status = entering && why === "TOOL_CALL_BUDGET_EXCEEDED" ? "REJECTED" : signal.aborted || this.closed ? "CANCELLED" : "FAILED";
      this.finish(p, status, status === "CANCELLED" && why === "TOOL_EXECUTION_ERROR" ? "ABORTED" : why);
      throw error;
    }
  }

  close(): void {
    if (this.closed) return;
    this.closed = true;
    for (const p of this.pending.values()) this.finish(p, "INCOMPLETE", "RUN_CLOSED_BEFORE_RESULT");
  }

  snapshot() {
    const counts = { SUCCESS: 0, FAILED: 0, REJECTED: 0, CANCELLED: 0, INCOMPLETE: 0 };
    for (const r of this.records) counts[r.status]++;
    return { runId: this.runId, total: this.records.length, pending: this.pending.size, capacityRejected: this.capacityRejected, ...counts };
  }
  list(): Receipt[] { return this.records.map(r => ({ ...r })).sort((a, b) => a.sequence - b.sequence); }
}
