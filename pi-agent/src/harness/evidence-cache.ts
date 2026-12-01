import { performance } from "node:perf_hooks";

type Scope = { mediaId: number; userId: number; capability: string };
type Entry = { promise: Promise<unknown>; expiresAt: number | null };

export function searchEvidenceKey(query: string): string {
  return JSON.stringify(["search_video_segments", query.trim()]);
}

export function contextEvidenceKey(timestamp: number, before = 30000, after = 30000): string {
  return JSON.stringify(["get_segment_context", timestamp, before, after]);
}

// Only used to bound reuse of an already backend-authorized result.
// FastAPI remains responsible for signature and ownership validation on misses.
function capabilityExpiry(scope: Scope): number | undefined {
  const parts = scope.capability.split(".");
  if (parts.length !== 2 || !/^[A-Za-z0-9_-]+$/.test(parts[0])) return;
  const fields = Buffer.from(parts[0], "base64url").toString("utf8").split(":");
  if (fields.length !== 3 || fields[0] !== String(scope.userId) || fields[1] !== String(scope.mediaId) || !/^\d+$/.test(fields[2])) return;
  const expiry = Number(fields[2]) * 1000;
  return Number.isSafeInteger(expiry) ? expiry : undefined;
}

export class EvidenceCache {
  private readonly entries = new Map<string, Entry>();
  private readonly scope: Scope | undefined;
  private readonly expiry: number | undefined;
  private readonly enabled: boolean;
  private readonly ttlMs: number;
  private readonly maxEntries: number;
  private readonly now: () => number;
  private readonly wallNow: () => number;
  private closed = false;
  private counters = { requests: 0, hits: 0, joins: 0, misses: 0, bypassed: 0, backendCalls: 0, failures: 0, evictions: 0 };

  constructor(scope?: Scope, options: {
    enabled?: boolean; ttlMs?: number; maxEntries?: number;
    now?: () => number; wallNow?: () => number;
  } = {}) {
    this.scope = scope ? { ...scope } : undefined;
    this.expiry = scope ? capabilityExpiry(scope) : undefined;
    this.enabled = options.enabled ?? process.env.AGENT_EVIDENCE_CACHE_ENABLED !== "0";
    this.ttlMs = options.ttlMs ?? 60000;
    this.maxEntries = options.maxEntries ?? 32;
    this.now = options.now ?? (() => performance.now());
    this.wallNow = options.wallNow ?? Date.now;
    if (!Number.isSafeInteger(this.ttlMs) || this.ttlMs < 1 || this.ttlMs > 300000 ||
        !Number.isSafeInteger(this.maxEntries) || this.maxEntries < 1 || this.maxEntries > 200) {
      throw new Error("Invalid evidence cache configuration");
    }
  }

  private check(scope: Scope, signal: AbortSignal): void {
    signal.throwIfAborted();
    if (this.closed) throw new Error("Evidence cache closed");
    if (!this.scope || scope.userId !== this.scope.userId || scope.mediaId !== this.scope.mediaId || scope.capability !== this.scope.capability) {
      throw new Error("Evidence cache scope mismatch");
    }
  }

  private async fetch<T>(load: () => Promise<T>): Promise<T> {
    this.counters.backendCalls++;
    try { return await load(); }
    catch (error) { this.counters.failures++; throw error; }
  }

  async get<T>(scope: Scope, key: string, signal: AbortSignal, load: () => Promise<T>, onReuse?: (source: "CACHE_HIT" | "CACHE_JOIN") => void): Promise<T> {
    this.check(scope, signal);
    this.counters.requests++;
    // Never reuse results when the capability expiry cannot be determined.
    if (!this.enabled || this.expiry === undefined || this.wallNow() >= this.expiry) {
      this.counters.bypassed++;
      const value = await this.fetch(load);
      this.check(scope, signal);
      return value;
    }
    const existing = this.entries.get(key);
    if (existing && (existing.expiresAt === null || this.now() < existing.expiresAt)) {
      if (existing.expiresAt === null) {
        this.counters.joins++;
        onReuse?.("CACHE_JOIN");
        console.log("[Pi Evidence Cache] JOIN");
      } else {
        this.counters.hits++;
        onReuse?.("CACHE_HIT");
        console.log("[Pi Evidence Cache] HIT");
      }
      const value = await existing.promise;
      this.check(scope, signal);
      if (this.wallNow() >= this.expiry) throw new Error("Evidence cache capability expired");
      return structuredClone(value) as T;
    }
    if (existing) this.entries.delete(key);
    this.counters.misses++;
    console.log("[Pi Evidence Cache] MISS");
    if (this.entries.size >= this.maxEntries) {
      // Do not evict active SingleFlight requests.
      const ready = [...this.entries].find(([, entry]) => entry.expiresAt !== null);
      if (ready) { this.entries.delete(ready[0]); this.counters.evictions++; }
      else {
        this.counters.bypassed++;
        const value = await this.fetch(load);
        this.check(scope, signal);
        return value;
      }
    }
    const entry: Entry = { expiresAt: null, promise: Promise.resolve().then(async () => {
      this.check(scope, signal);
      const value = await this.fetch(load);
      this.check(scope, signal);
      if (this.wallNow() >= this.expiry!) throw new Error("Evidence cache capability expired");
      return structuredClone(value);
    }) };
    this.entries.set(key, entry);
    try {
      const value = await entry.promise;
      this.check(scope, signal);
      if (this.wallNow() >= this.expiry) throw new Error("Evidence cache capability expired");
      if (this.entries.get(key) === entry) entry.expiresAt = this.now() + this.ttlMs;
      return structuredClone(value) as T;
    } catch (error) {
      if (this.entries.get(key) === entry) this.entries.delete(key);
      throw error;
    }
  }

  snapshot() { return { enabled: this.enabled, ...this.counters, entries: this.entries.size }; }
  close(): void { this.closed = true; this.entries.clear(); }
}
