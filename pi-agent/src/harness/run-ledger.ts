import { AnalysisTimeoutError } from "../runtime.js";

type Scope = { mediaId: number; userId: number; capability: string };
export class RunCancelled extends Error {
  readonly code = "USER_CANCELLED";
  constructor() { super("本次 Agent 任务已取消"); this.name = "RunCancelled"; }
}
export type LedgerOutcome = { status: "SUCCEEDED" | "FAILED"; reason: string | null; criticPassed: boolean | null };
export function ledgerFailure(error: unknown): LedgerOutcome {
  const code = (error as { code?: unknown } | null)?.code;
  const allowed = ["TOOL_CALL_BUDGET_EXCEEDED", "TOKEN_BUDGET_EXCEEDED", "COST_BUDGET_EXCEEDED", "INVALID_MODEL_USAGE", "USER_CANCELLED", "INVALID_STRUCTURED_OUTPUT"];
  return { status: "FAILED", reason: error instanceof AnalysisTimeoutError ? "DEADLINE" : typeof code === "string" && allowed.includes(code) ? code : "AGENT_EXECUTION_ERROR", criticPassed: null };
}

export class RunLedger {
  private readonly url: URL;
  private startAttempted = false;
  private receiptTail: Promise<unknown> = Promise.resolve();
  private receiptClosed = false;
  private heartbeatTimer?: ReturnType<typeof setTimeout>;
  private heartbeatStopped = true;
  private heartbeatPending?: Promise<boolean>;
  finalStatus?: "SUCCEEDED" | "FAILED" | "CANCELLED";
  onStopRequested?: () => void;
  stopRequested = false;
  startConfirmed = false;
  cancelledBeforeStart = false;
  constructor(toolUrl: string, private readonly token: string, private readonly scope: Scope | undefined,
    private readonly runId: string, private readonly executionMode: "research" | "lightweight", private readonly taskType: string, private readonly skill: string, private readonly prepared = false) {
    this.url = new URL("/internal/pi/ledger/", toolUrl);
    if (this.url.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(this.url.hostname)) throw new Error("Invalid ledger origin");
  }
  private async send(action: "start" | "finish" | "heartbeat" | "receipt", payload: object): Promise<boolean> {
    if (!this.scope) return false;
    const body = JSON.stringify({ ...this.scope, runId: this.runId, ...payload });
    for (let attempt = 1; attempt <= 2; attempt++) {
      let reason = "NETWORK_ERROR";
      let retryable = true;
      let status: number | undefined;
      try {
        const response = await fetch(new URL(action, this.url), {
          method: "POST", redirect: "error", signal: AbortSignal.timeout(5000),
          headers: { "content-type": "application/json", "x-agent-service-token": this.token },
          body,
        });
        status = response.status;
        if (!response.ok) {
          reason = `HTTP_${status}`;
          retryable = status >= 500 || status === 408 || status === 429;
          throw new Error(reason);
        }
        reason = "INVALID_ACK";
        const data = await response.json() as { code?: number; data?: { status?: string } } | null;
        if (data?.code !== 0) throw new Error(reason);
        const state = data.data?.status;
        if (action === "start" && this.prepared) {
          if (state === "CANCELLED") this.cancelledBeforeStart = true;
          else if (state !== "RUNNING" && state !== "STOP_REQUESTED") throw new Error(reason);
        }
        if ((action === "heartbeat" || action === "receipt" || (action === "start" && this.prepared)) && state === "STOP_REQUESTED" && !this.stopRequested) {
          this.stopRequested = true;
          this.stopHeartbeat();
          this.onStopRequested?.();
        }
        if (action === "receipt" && !["RUNNING", "STOP_REQUESTED", "SUCCEEDED", "FAILED", "CANCELLED", "INTERRUPTED"].includes(state ?? "")) throw new Error(reason);
        if (action === "finish") {
          if (state === "SUCCEEDED" || state === "FAILED" || state === "CANCELLED") this.finalStatus = state;
          // Lightweight publication needs an explicit server-side terminal decision.
          if (this.executionMode === "lightweight" && !this.finalStatus) throw new Error(reason);
        }
        console.log(`[Pi Run Ledger] ${action.toUpperCase()} runId=${this.runId} attempt=${attempt} HTTP=${status}${state ? ` status=${state}` : ""}`);
        return true;
      } catch (error) {
        if (error instanceof Error && error.name === "TimeoutError") reason = "TIMEOUT";
        console.warn(`[Pi Run Ledger] ${action.toUpperCase()}_UNCONFIRMED runId=${this.runId} attempt=${attempt} reason=${reason}${status === undefined ? "" : ` HTTP=${status}`}`);
        if (!retryable) break;
      }
    }
    return false;
  }
  async start(): Promise<void> {
    if (!this.scope) return;
    this.startAttempted = true;
    this.startConfirmed = await this.send("start", { executionMode: this.executionMode, taskType: this.taskType, skill: this.skill, ...(this.prepared ? { prepared: true } : {}) });
    if (this.prepared && (!this.startConfirmed || this.cancelledBeforeStart || this.stopRequested)) return;
    // A START acknowledgement may have been lost; renew only if the server has a live row.
    this.heartbeatStopped = false;
    this.scheduleHeartbeat();
  }
  private scheduleHeartbeat(): void {
    if (this.heartbeatStopped) return;
    this.heartbeatTimer = setTimeout(() => {
      if (this.heartbeatStopped) return;
      const pending = this.send("heartbeat", {});
      this.heartbeatPending = pending;
      void pending.finally(() => {
        this.heartbeatPending = undefined;
        this.scheduleHeartbeat();
      }).catch(() => {});
    }, 10000);
    this.heartbeatTimer.unref?.();
  }
  stopHeartbeat(): void {
    this.heartbeatStopped = true;
    if (this.heartbeatTimer !== undefined) clearTimeout(this.heartbeatTimer);
    this.heartbeatTimer = undefined;
  }
  appendReceipt(receipt: object): void {
    if (!this.scope || !this.startConfirmed || this.receiptClosed) return;
    // Serialize writes per run. No detached unbounded retries; FINISH fills any gaps.
    this.receiptTail = this.receiptTail.then(async () => {
      if (!this.receiptClosed) await this.send("receipt", { receipt });
    }).catch(() => { console.warn(`[Pi Run Ledger] RECEIPT_UNCONFIRMED runId=${this.runId}`); });
  }
  async finish(outcome: LedgerOutcome, summary: object, receipts: unknown[]): Promise<boolean> {
    // A missing HTTP acknowledgement is not proof that START failed to commit.
    // The server still checks the run identity, capability and state transactionally.
    this.stopHeartbeat();
    // Skip queued increments at finish: the full snapshot below is authoritative.
    // At most one already-started HTTP append needs to settle.
    this.receiptClosed = true;
    await this.receiptTail;
    this.finalStatus = undefined;
    if (!this.scope || !this.startAttempted) return false;
    if (this.cancelledBeforeStart) { this.finalStatus = "CANCELLED"; return true; }
    // Do not leave a renewal in flight after the final submission.
    await this.heartbeatPending?.catch(() => false);
    return this.send("finish", { ...outcome, summary, receipts });
  }
}
