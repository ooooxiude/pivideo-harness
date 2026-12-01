export interface RunConnection<T> {
  connect(): Promise<void>;
  call(name: string, args: Record<string, unknown>, signal: AbortSignal): Promise<T>;
  close(): Promise<void>;
}

// A failed connection is retired, never transparently replay a tool request.
export class RunConnectionManager<T> {
  private current?: { connection: RunConnection<T>; ready: Promise<void>; closing?: Promise<void> };
  private closed = false;
  private readonly controller = new AbortController();
  private readonly retiring = new Set<Promise<void>>();
  private stats = { calls: 0, connections: 0, reused: 0, failures: 0, closeFailures: 0 };

  constructor(private readonly factory: () => RunConnection<T>, private readonly timeoutMs = 45000) {}

  private retire(entry: NonNullable<RunConnectionManager<T>["current"]>): Promise<void> {
    if (this.current === entry) this.current = undefined;
    if (!entry.closing) {
      entry.closing = Promise.resolve().then(() => entry.connection.close()).catch(() => {
        this.stats.closeFailures++;
        console.warn("[Pi MCP Connection] close failed");
      });
      this.retiring.add(entry.closing);
      void entry.closing.then(() => this.retiring.delete(entry.closing!));
    }
    return entry.closing;
  }

  async call(name: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<T> {
    if (this.closed) throw new Error("MCP run connection closed");
    const requestSignal = AbortSignal.any([this.controller.signal, AbortSignal.timeout(this.timeoutMs), ...(signal ? [signal] : [])]);
    requestSignal.throwIfAborted();
    this.stats.calls++;
    let entry = this.current;
    if (!entry) {
      const connection = this.factory();
      entry = { connection, ready: Promise.resolve().then(() => {
        requestSignal.throwIfAborted();
        return connection.connect();
      }) };
      this.current = entry;
      this.stats.connections++;
      console.log("[Pi MCP Connection] OPEN");
    } else {
      this.stats.reused++;
      console.log("[Pi MCP Connection] REUSE");
    }
    const selected = entry;
    let listener: (() => void) | undefined;
    const cancelled = new Promise<never>((_, reject) => {
      listener = () => {
        void this.retire(selected);
        reject(requestSignal.reason);
      };
      requestSignal.addEventListener("abort", listener, { once: true });
      if (requestSignal.aborted) listener();
    });
    try {
      const result = await Promise.race([cancelled, (async () => {
        await selected.ready;
        requestSignal.throwIfAborted();
        if (selected.closing) throw new Error("MCP connection retired");
        return selected.connection.call(name, args, requestSignal);
      })()]);
      requestSignal.throwIfAborted();
      if (selected.closing) throw new Error("MCP connection retired");
      return result;
    } catch (error) {
      this.stats.failures++;
      void this.retire(selected);
      throw error;
    } finally {
      if (listener) requestSignal.removeEventListener("abort", listener);
    }
  }

  async close(): Promise<void> {
    if (!this.closed) {
      this.closed = true;
      this.controller.abort(new Error("MCP run connection closed"));
      if (this.current) void this.retire(this.current);
    }
    // Do not let transport cleanup indefinitely delay a terminal HTTP response.
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      await Promise.race([Promise.all([...this.retiring]), new Promise<void>(resolve => {
        timer = setTimeout(() => { console.warn("[Pi MCP Connection] cleanup still pending"); resolve(); }, 2000);
      })]);
    } finally { if (timer) clearTimeout(timer); }
  }

  snapshot() { return { ...this.stats, closed: this.closed, cleanupPending: this.retiring.size }; }
}
