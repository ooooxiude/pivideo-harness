export class AnalysisTimeoutError extends Error {}

export function completedAssistantText(session: {
  messages: { role: string; stopReason?: string; errorMessage?: string }[];
  getLastAssistantText(): string | undefined;
}, stage: string): string {
  const last = session.messages.slice().reverse().find(message => message.role === "assistant");
  if (last?.stopReason === "error") {
    throw new Error(`${stage} provider request failed: ${last.errorMessage || "unknown provider error"}`);
  }
  return session.getLastAssistantText() ?? "";
}

export async function runWithDeadline<T>(operation: (signal: AbortSignal) => Promise<T>,
  durationMs: number, abort: () => void | Promise<void>): Promise<T> {
  if (!Number.isFinite(durationMs) || durationMs <= 0) throw new Error("invalid analysis duration budget");
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => {
      const error = new AnalysisTimeoutError("Pi Agent analysis time budget exceeded");
      reject(error);
      controller.abort(error);
      // SDK abort waits for idle; a stalled tool/provider must not delay the response.
      try { void Promise.resolve(abort()).catch(() => {}); } catch { /* deadline still wins */ }
    }, durationMs);
  });
  try {
    return await Promise.race([operation(controller.signal), timeout]);
  } finally {
    clearTimeout(timer);
  }
}
