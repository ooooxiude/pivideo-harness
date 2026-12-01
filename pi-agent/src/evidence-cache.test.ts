import test from "node:test";
import assert from "node:assert/strict";
import { EvidenceCache, searchEvidenceKey, contextEvidenceKey } from "./harness/evidence-cache.js";

const scope = { userId: 1, mediaId: 9, capability: `${Buffer.from("1:9:2000").toString("base64url")}.test-signature` };
const signal = () => new AbortController().signal;
const key = searchEvidenceKey("TypeScript");
function fixture(options: ConstructorParameters<typeof EvidenceCache>[1] = {}) {
  return new EvidenceCache(scope, { enabled: true, now: () => 0, wallNow: () => 1000000, ...options });
}

test("exact search keys trim only outer whitespace and preserve case and internal whitespace", () => {
  assert.equal(key, searchEvidenceKey(" TypeScript "));
  assert.notEqual(key, searchEvidenceKey("typescript"));
  assert.notEqual(searchEvidenceKey("a b"), searchEvidenceKey("a  b"));
  assert.equal(contextEvidenceKey(100), contextEvidenceKey(100, 30000, 30000));
  assert.notEqual(contextEvidenceKey(100), contextEvidenceKey(101));
  assert.notEqual(contextEvidenceKey(100), contextEvidenceKey(100, 0, 30000));
  assert.notEqual(key, contextEvidenceKey(100));
});

test("successful sequential queries reuse one backend load and isolate returned mutations", async () => {
  const cache = fixture();
  const first = await cache.get(scope, key, signal(), async () => ({ hits: [1] }));
  first.hits.push(2);
  const next = await cache.get(scope, key, signal(), async () => ({ hits: [99] }));
  assert.deepEqual(next.hits, [1]);
  assert.equal(cache.snapshot().backendCalls, 1);
  assert.equal(cache.snapshot().hits, 1);
});

test("concurrent identical queries share a pending load", async () => {
  const cache = fixture();
  let release!: (value: number) => void;
  const pending = new Promise<number>(resolve => { release = resolve; });
  const first = cache.get(scope, key, signal(), () => pending);
  const next = cache.get(scope, key, signal(), async () => 99);
  release(42);
  assert.deepEqual(await Promise.all([first, next]), [42, 42]);
  assert.equal(cache.snapshot().backendCalls, 1);
  assert.equal(cache.snapshot().joins, 1);
});

test("failure is not cached and a subsequent attempt can succeed", async () => {
  const cache = fixture();
  await assert.rejects(cache.get(scope, key, signal(), async () => { throw new Error("MCP failed"); }), /MCP failed/);
  assert.equal(await cache.get(scope, key, signal(), async () => 5), 5);
  assert.equal(cache.snapshot().backendCalls, 2);
  assert.equal(cache.snapshot().failures, 1);
});

test("TTL expiry forces a new load", async () => {
  let now = 0;
  const cache = fixture({ ttlMs: 10, now: () => now });
  await cache.get(scope, key, signal(), async () => 1);
  now = 10;
  assert.equal(await cache.get(scope, key, signal(), async () => 2), 2);
  assert.equal(cache.snapshot().backendCalls, 2);
});

test("separate runs never share entries and scope mismatch is rejected", async () => {
  const first = fixture(), next = fixture();
  await first.get(scope, key, signal(), async () => 1);
  assert.equal(await next.get(scope, key, signal(), async () => 2), 2);
  for (const wrong of [{ ...scope, userId: 2 }, { ...scope, mediaId: 10 }, { ...scope, capability: "different" }]) {
    await assert.rejects(first.get(wrong, key, signal(), async () => 3), /scope mismatch/);
  }
  assert.equal(first.snapshot().backendCalls, 1);
});

test("expired capability cannot reuse an earlier result", async () => {
  let wall = 1000000;
  const cache = fixture({ wallNow: () => wall });
  await cache.get(scope, key, signal(), async () => 1);
  wall = 2000000;
  await assert.rejects(cache.get(scope, key, signal(), async () => { throw new Error("backend rejected expired capability"); }), /backend rejected/);
  assert.equal(cache.snapshot().hits, 0);
  assert.equal(cache.snapshot().backendCalls, 2);
});

test("disabled cache always calls backend", async () => {
  const cache = fixture({ enabled: false });
  await cache.get(scope, key, signal(), async () => 1);
  assert.equal(await cache.get(scope, key, signal(), async () => 2), 2);
  assert.equal(cache.snapshot().bypassed, 2);
});

test("close and cancellation prevent late delivery", async () => {
  const cache = fixture();
  let release!: (value: number) => void;
  const pending = cache.get(scope, key, signal(), () => new Promise<number>(resolve => { release = resolve; }));
  await Promise.resolve();
  cache.close();
  release(1);
  await assert.rejects(pending, /closed/);
  assert.equal(cache.snapshot().entries, 0);
  const another = fixture();
  const controller = new AbortController();
  await another.get(scope, key, controller.signal, async () => 1);
  controller.abort();
  await assert.rejects(another.get(scope, key, controller.signal, async () => 2));
});

test("capacity evicts completed entries and never evicts pending entries", async () => {
  const cache = fixture({ maxEntries: 1 });
  await cache.get(scope, key, signal(), async () => 1);
  await cache.get(scope, searchEvidenceKey("another"), signal(), async () => 2);
  assert.equal(cache.snapshot().entries, 1);
  assert.equal(cache.snapshot().evictions, 1);
  let release!: (v: number) => void;
  const pendingCache = fixture({ maxEntries: 1 });
  const pending = pendingCache.get(scope, key, signal(), () => new Promise<number>(resolve => { release = resolve; }));
  assert.equal(await pendingCache.get(scope, searchEvidenceKey("other"), signal(), async () => 3), 3);
  release(4);
  assert.equal(await pending, 4);
  assert.equal(await pendingCache.get(scope, key, signal(), async () => 9), 4);
  assert.equal(pendingCache.snapshot().entries, 1);
});
