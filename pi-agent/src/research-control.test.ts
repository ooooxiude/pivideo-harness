import { test } from "node:test";
import assert from "node:assert/strict";
import { ResearchControl } from "./research-control.js";
import { RunCancelled } from "./harness/run-ledger.js";
import { ToolBudgetGate } from "./harness/tool-gate.js";
import { ToolCallBudget } from "./harness/budget.js";
const scope={mediaId:9,userId:1,capability:"test-ticket",runId:"b4f9c751-4d89-4b20-9728-d7c1becbebe3"};
const ack=(status:string)=>new Response(JSON.stringify({code:0,data:{status}}),{status:200});
const url="http://127.0.0.1:8000/internal/pi/tools/search-video-segments";
test("running check uses exact task identity",async t=>{
  let calls=0;
  t.mock.method(globalThis,"fetch",async (u:URL,options:RequestInit)=>{
    calls++;assert.equal(u.pathname,"/internal/pi/ledger/research-control");
    assert.deepEqual(JSON.parse(String(options.body)),scope);return ack("RUNNING");
  });
  const c=new ResearchControl(url,"token",scope,()=>assert.fail("unexpected stop"));
  await c.check();await c.close();assert.equal(calls,1);
});
test("confirmed stop denies model/tool continuation",async t=>{
  t.mock.method(globalThis,"fetch",async()=>ack("STOP_REQUESTED"));
  const gate=new ToolBudgetGate(new ToolCallBudget(6));
  const c=new ResearchControl(url,"token",scope,e=>gate.stop(e));
  await assert.rejects(c.check(),RunCancelled);
  assert.throws(()=>gate.throwIfStopped(),RunCancelled);
  await c.close();
});
test("ineligible or lost control fails closed without claiming user cancellation",async t=>{
  t.mock.method(globalThis,"fetch",async()=>ack("INELIGIBLE"));
  let error:Error|undefined;
  const c=new ResearchControl(url,"token",scope,e=>{error=e;});
  await assert.rejects(c.check(),/ineligible/);
  assert.ok(error instanceof Error);assert.ok(!(error instanceof RunCancelled));
  await c.close();
});
test("simultaneous checks share one request",async t=>{
  let release!:(r:Response)=>void;let calls=0;
  t.mock.method(globalThis,"fetch",()=>{calls++;return new Promise<Response>(r=>{release=r;});});
  const c=new ResearchControl(url,"token",scope,()=>assert.fail("unexpected stop"));
  const first=c.check(),second=c.check();assert.equal(first,second);assert.equal(calls,1);
  release(ack("RUNNING"));await Promise.all([first,second]);await c.close();
});
test("periodic stop aborts pending prompt",async t=>{
  let state="RUNNING";
  t.mock.method(globalThis,"fetch",async()=>ack(state));
  const gate=new ToolBudgetGate(new ToolCallBudget(6));
  const c=new ResearchControl(url,"token",scope,e=>gate.stop(e),5);
  let keepAlive:ReturnType<typeof setTimeout>|undefined;
  try {
    await c.check();c.start();state="STOP_REQUESTED";
    let aborted=false;
    keepAlive=setTimeout(()=>{},500);
    await assert.rejects(gate.runPrompt(()=>new Promise(()=>{}),()=>{aborted=true;}),RunCancelled);
    await Promise.resolve();assert.equal(aborted,true);
  } finally {clearTimeout(keepAlive);await c.close();}
});
