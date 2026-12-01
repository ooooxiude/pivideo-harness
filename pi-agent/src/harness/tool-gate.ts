import { ToolCallBudget, ToolBudgetExceeded } from "./budget.js";

export class ToolBudgetGate {
  private readonly controller = new AbortController();
  private failure?: Error;

  constructor(private readonly budget: ToolCallBudget) {}

  get signal(): AbortSignal {
    return this.controller.signal;
  }

  get error(): Error | undefined {
    return this.failure;
  }

  enter(toolName: string): void {
    this.throwIfStopped();
    try {
      this.budget.consume(toolName);
    } catch (error) {
      if (error instanceof ToolBudgetExceeded) {
        console.warn(`[Pi Harness Budget] rejected tool=${toolName} used=${error.used}/${error.limit}`);
        this.stop(error);
      }
      throw error;
    }
  }

  stop(error: Error): void {
    if (this.failure) return;
    this.failure = error;
    this.controller.abort(error);
  }

  throwIfStopped(): void {
    if (this.failure) throw this.failure;
  }

  snapshot() {
    return this.budget.snapshot();
  }

  async runPrompt<T>(operation: () => Promise<T>, abort: () => unknown): Promise<T> {
    this.throwIfStopped();
    let listener: (() => void) | undefined;
    const stopped = new Promise<never>((_, reject) => {
      listener = () => {
        reject(this.failure ?? this.signal.reason);
        // SDK cancellation is best effort; the host does not wait indefinitely.
        void Promise.resolve().then(abort).catch(() => {});
      };
      this.signal.addEventListener("abort", listener, { once: true });
    });
    try {
      const result = await Promise.race([stopped, Promise.resolve().then(() => {
        this.throwIfStopped();
        return operation();
      })]);
      this.throwIfStopped();
      return result;
    } catch (error) {
      this.throwIfStopped();
      throw error;
    } finally {
      if (listener) this.signal.removeEventListener("abort", listener);
    }
  }
}
