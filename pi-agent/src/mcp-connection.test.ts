import test from "node:test";
import assert from "node:assert/strict";
import { RunConnectionManager } from "./mcp/run-connection.js";

function deferred() {
  let resolve!: () => void;
  const promise = new Promise<void>(r => { resolve = r; });
  return { promise, resolve };
}
function fixture(options: { connect?: () => Promise<void>; call?: () => Promise<string> } = {}) {
  const counts = { open: 0, connect: 0, call: 0, close: 0 };
  const manager = new RunConnectionManager(() => {
    counts.open++;
    return {
      async connect() { counts.connect++; await options.connect?.(); },
      async call(name) { counts.call++; return options.call ? options.call() : name; },
      async close() { counts.close++; },
    };
  });
  return { counts, manager };
}

test("connection is lazy and unused run starts nothing", async () => {
  const { manager, counts } = fixture();
  await manager.close();
  assert.equal(counts.open, 0);
  assert.equal(counts.close, 0);
});
test("different sequential tools reuse one connection", async () => {
  const { manager, counts } = fixture();
  assert.equal(await manager.call("history", {}), "history");
  assert.equal(await manager.call("report", {}), "report");
  await manager.close();
  assert.deepEqual(counts, { open: 1, connect: 1, call: 2, close: 1 });
  assert.equal(manager.snapshot().reused, 1);
});
test("parallel calls share initialization", async () => {
  const pending = deferred();
  const { manager, counts } = fixture({ connect: () => pending.promise });
  const a = manager.call("a", {}), b = manager.call("b", {});
  pending.resolve();
  assert.deepEqual(await Promise.all([a,b]), ["a","b"]);
  await manager.close();
  assert.equal(counts.open, 1);
  assert.equal(counts.connect, 1);
  assert.equal(counts.call, 2);
});
test("runs use independent connections", async () => {
  const a = fixture(), b = fixture();
  await Promise.all([a.manager.call("a", {}), b.manager.call("b", {})]);
  await a.manager.close();
  assert.equal(b.counts.close, 0);
  await b.manager.close();
  assert.equal(a.counts.open, 1);
  assert.equal(b.counts.open, 1);
});
test("failed initialization retires connection and next explicit call reconnects", async () => {
  let first = true;
  const { manager, counts } = fixture({ connect: async () => { if (first) { first = false; throw new Error("connect failed"); } } });
  await assert.rejects(manager.call("a", {}), /connect failed/);
  assert.equal(counts.call, 0);
  await manager.call("b", {});
  await manager.close();
  assert.equal(counts.open, 2);
  assert.equal(counts.close, 2);
});
test("failed tool is not automatically replayed", async () => {
  const { manager, counts } = fixture({ call: async () => { throw new Error("tool failed"); } });
  await assert.rejects(manager.call("a", {}), /tool failed/);
  await manager.close();
  assert.equal(counts.call, 1);
  assert.equal(counts.close, 1);
});
test("abort during initialization prevents late tool dispatch", async () => {
  const pending = deferred();
  const { manager, counts } = fixture({ connect: () => pending.promise });
  const controller = new AbortController();
  const operation = manager.call("a", {}, controller.signal);
  await Promise.resolve();
  controller.abort(new Error("cancelled"));
  await assert.rejects(operation, /cancelled/);
  pending.resolve();
  await manager.close();
  assert.equal(counts.call, 0);
  assert.equal(counts.close, 1);
});
test("close cancels in-flight call, blocks late result, and is idempotent", async () => {
  const pending = deferred(), entered = deferred();
  const { manager, counts } = fixture({ call: async () => { entered.resolve(); await pending.promise; return "late"; } });
  const operation = manager.call("a", {});
  await entered.promise;
  const rejection = assert.rejects(operation, /closed/);
  await manager.close();
  await rejection;
  pending.resolve();
  await manager.close();
  await assert.rejects(manager.call("b", {}), /closed/);
  assert.equal(counts.close, 1);
});
test("already aborted signal never opens a connection", async () => {
  const { manager, counts } = fixture();
  await assert.rejects(manager.call("a", {}, AbortSignal.abort(new Error("cancelled"))), /cancelled/);
  await manager.close();
  assert.equal(counts.open, 0);
});
