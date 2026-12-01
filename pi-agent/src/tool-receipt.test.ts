import test from "node:test";
import assert from "node:assert/strict";
import { ToolReceiptLog } from "./harness/tool-receipt.js";
import { EvidenceCache, searchEvidenceKey } from "./harness/evidence-cache.js";

const scope = { mediaId: 9, userId: 1, capability: `${Buffer.from("1:9:2000").toString("base64url")}.private-token` };
const fixture = () => new ToolReceiptLog(scope, () => {});
function gate(limit = 6) {
  let used = 0;
  return {
    enter() {
      if (used >= limit) throw Object.assign(new Error("limit"), { code: "TOOL_CALL_BUDGET_EXCEEDED" });
      used++;
    },
    snapshot: () => ({ used }),
  };
}
const sig = () => new AbortController().signal;
const result = { content: [{ type: "text", text: "private-video-evidence" }], details: { hitCount: 4 } };
const search = "search_video_segments";

test("success records host result fingerprints and no raw input, output or capability", async () => {
  const log = fixture();
  assert.deepEqual(await log.run("PLANNER", search, { query: "private-query" }, sig(), gate(), async source => { source("MCP"); return result; }), result);
  const r = log.list()[0];
  assert.equal(r.status, "SUCCESS"); assert.equal(r.source, "MCP");
  assert.equal(r.budgetUsed, 1); assert.equal(r.charged, true); assert.equal(r.evidenceCount, 4);
  assert.match(r.inputHash!, /^[0-9a-f]{64}$/); assert.match(r.outputHash!, /^[0-9a-f]{64}$/);
  assert.equal(r.mediaId, 9); assert.equal(r.userId, 1); assert.equal(r.stage, "PLANNER");
  for (const secret of ["private-query", "private-video-evidence", "private-token"]) assert.ok(!JSON.stringify(r).includes(secret));
});

test("budget rejection is recorded before the operation runs", async () => {
  const log = fixture(), g = gate(1);
  await log.run("LIGHTWEIGHT", search, {}, sig(), g, async () => result);
  let called = false;
  await assert.rejects(log.run("LIGHTWEIGHT", search, {}, sig(), g, async () => { called = true; return result; }), /limit/);
  assert.equal(called, false);
  const r = log.list()[1]; assert.equal(r.status, "REJECTED"); assert.equal(r.charged, false);
  assert.equal(r.source, "NONE"); assert.equal(r.outputHash, null); assert.equal(r.budgetUsed, 1);
});

test("failed MCP operation consumes budget and records safe error category", async () => {
  const log = fixture();
  await assert.rejects(log.run("LIGHTWEIGHT", search, {}, sig(), gate(), async source => { source("MCP"); throw new Error("secret error payload"); }), /secret error/);
  const r = log.list()[0]; assert.equal(r.status, "FAILED"); assert.equal(r.charged, true);
  assert.equal(r.source, "MCP"); assert.equal(r.outputHash, null); assert.equal(r.reason, "TOOL_EXECUTION_ERROR");
  assert.ok(!JSON.stringify(r).includes("secret error"));
});

test("sequential cache reuse records HIT and equal output fingerprints", async () => {
  const log = fixture(), g = gate(), cache = new EvidenceCache(scope, { enabled: true, wallNow: () => 1000000 });
  let loads = 0;
  const call = (stage: string) => { const signal = sig(); return log.run(stage, search, { query: "x" }, signal, g, source => cache.get(scope, searchEvidenceKey("x"), signal, async () => { source("MCP"); loads++; return result; }, source)); };
  await call("PLANNER"); await call("CRITIC");
  const [a,b] = log.list(); assert.equal(loads, 1); assert.equal(b.source, "CACHE_HIT");
  assert.equal(a.outputHash, b.outputHash); assert.equal(a.runId,b.runId); assert.equal(b.stage,"CRITIC"); assert.equal(b.budgetUsed,2);
});

test("parallel identical requests record MCP and JOIN without mixing per-call source", async () => {
  const log = fixture(), g = gate(), cache = new EvidenceCache(scope, { enabled: true, wallNow: () => 1000000 });
  let release!: (value: typeof result) => void;
  const pending = new Promise<typeof result>(resolve => { release = resolve; });
  const call = () => { const signal = sig(); return log.run("LIGHTWEIGHT", search, {}, signal, g, source => cache.get(scope, "same", signal, async () => { source("MCP"); return pending; }, source)); };
  const a = call(), b = call(); release(result); await Promise.all([a,b]);
  const records = log.list(); assert.deepEqual(records.map(r=>r.source), ["MCP","CACHE_JOIN"]);
  assert.deepEqual(records.map(r=>r.budgetUsed), [1,2]); assert.equal(cache.snapshot().backendCalls,1);
  assert.equal(records[0].outputHash,records[1].outputHash);
});

test("cancelled tool cannot deliver a late success", async () => {
  const log = fixture(), c = new AbortController();
  await assert.rejects(log.run("LIGHTWEIGHT", search, {}, c.signal, gate(), async source => { source("MCP"); c.abort(); return result; }));
  assert.equal(log.list()[0].status,"CANCELLED"); assert.equal(log.list()[0].outputHash,null);
});

test("already aborted request never spends budget", async () => {
  const log = fixture(), c = new AbortController(), g = gate(); c.abort();
  await assert.rejects(log.run("LIGHTWEIGHT", search, {}, c.signal,g, async () => { throw new Error("must not execute"); }));
  assert.equal(log.list()[0].status,"CANCELLED"); assert.equal(g.snapshot().used,0);
});

test("close seals pending receipts and late resolution cannot change terminal record", async () => {
  const log = fixture(); let release!: (value: typeof result) => void;
  const pending = new Promise<typeof result>(resolve => { release = resolve; });
  const call = log.run("EXECUTOR",search,{},sig(),gate(),async source=>{source("MCP");return pending;});
  log.close(); log.close(); assert.equal(log.snapshot().INCOMPLETE,1); assert.equal(log.snapshot().pending,0);
  release(result); await assert.rejects(call,/closed/);
  assert.equal(log.list().length,1); assert.equal(log.list()[0].status,"INCOMPLETE");
  await assert.rejects(log.run("EXECUTOR",search,{},sig(),gate(),async()=>result),/closed/);
});

test("runs and returned snapshots are isolated; zero hits is a successful empty result", async () => {
  const a=fixture(),b=fixture();
  await a.run("LIGHTWEIGHT",search,{},sig(),gate(),async source=>{source("MCP");return {...result,details:{hitCount:0}};});
  const copy=a.list(); copy[0].status="FAILED";
  assert.equal(a.list()[0].status,"SUCCESS"); assert.equal(a.list()[0].evidenceCount,0);
  assert.notEqual(a.runId,b.runId); assert.equal(b.snapshot().total,0);
});

test("non-evidence tools do not claim evidence count", async () => {
  const log=fixture(); await log.run("LIGHTWEIGHT","get_analysis_history",{},sig(),gate(),async source=>{source("MCP");return {details:{recordCount:1}};});
  assert.equal(log.list()[0].evidenceCount,null);
});
