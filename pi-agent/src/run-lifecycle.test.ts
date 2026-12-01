import { test } from "node:test";
import assert from "node:assert/strict";
import { RunLedger } from "./harness/run-ledger.js";

const outcome = { status: "SUCCEEDED" as const, reason: null, criticPassed: null };
const create = () => new RunLedger("http://127.0.0.1:8000/internal/pi/tools/search-video-segments", "test-token", {mediaId:9,userId:1,capability:"test"}, "00000000-0000-4000-8000-000000000001", "lightweight", "VIDEO_RESEARCH", "video-research");
const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };

test("heartbeat renews while active and stops after finish", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const actions: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: URL) => {
    actions.push(url.pathname.split("/").pop()!);
    return { ok: true, status: 200, json: async () => ({ code: 0, data: { status: "SUCCEEDED" } }) } as Response;
  });
  const ledger = create();
  try {
    await ledger.start();
    t.mock.timers.tick(10000);
    await flush();
    assert.deepEqual(actions,["start","heartbeat"]);
    assert.equal(await ledger.finish(outcome,{},[]),true);
    t.mock.timers.tick(30000);
    await flush();
    assert.deepEqual(actions,["start","heartbeat","finish"]);
  } finally { ledger.stopHeartbeat(); }
});

test("lost START acknowledgement does not prevent heartbeat or FINISH", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const actions: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: URL) => {
    const action=url.pathname.split("/").pop()!;
    actions.push(action);
    if (action === "start") throw new Error("lost response");
    return { ok: true, status: 200, json: async () => ({ code: 0, data: { status: "SUCCEEDED" } }) } as Response;
  });
  const ledger=create();
  try {
    await ledger.start();
    t.mock.timers.tick(10000);
    await flush();
    assert.equal(await ledger.finish(outcome,{},[]),true);
    assert.deepEqual(actions,["start","start","heartbeat","finish"]);
  } finally { ledger.stopHeartbeat(); }
});

test("explicit cleanup stops future renewals", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const actions: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: URL) => {
    actions.push(url.pathname.split("/").pop()!);
    return { ok: true, status: 200, json: async () => ({ code: 0, data: { status: "SUCCEEDED" } }) } as Response;
  });
  const ledger=create();
  await ledger.start();
  ledger.stopHeartbeat();
  t.mock.timers.tick(30000);
  await flush();
  assert.deepEqual(actions,["start"]);
});

test("heartbeat stop decision triggers callback once and stops renewal", async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  let observed=0;const actions:string[]=[];
  t.mock.method(globalThis,"fetch",async (url:URL)=>{
    const action=url.pathname.split("/").pop()!; actions.push(action);
    return {ok:true,status:200,json:async()=>({code:0,data:{status:action==="heartbeat"?"STOP_REQUESTED":"CANCELLED"}})} as Response;
  });
  const ledger=create();ledger.onStopRequested=()=>{observed++;};
  try{await ledger.start();t.mock.timers.tick(10000);await flush();assert.equal(observed,1);assert.equal(ledger.stopRequested,true);
    t.mock.timers.tick(30000);await flush();assert.deepEqual(actions,["start","heartbeat"]);
    assert.equal(await ledger.finish(outcome,{},[]),true);assert.equal(ledger.finalStatus,"CANCELLED");
  }finally{ledger.stopHeartbeat();}
});

test("finish acknowledgement reports cancellation even if no heartbeat saw stop",async t=>{
  t.mock.method(globalThis,"fetch",async()=>({ok:true,status:200,json:async()=>({code:0,data:{status:"CANCELLED"}})}) as Response);
  const ledger=create();try{await ledger.start();assert.equal(await ledger.finish(outcome,{},[]),true);assert.equal(ledger.finalStatus,"CANCELLED");}finally{ledger.stopHeartbeat();}
});

test("lightweight finish requires an explicit terminal acknowledgement",async t=>{
  t.mock.method(globalThis,"fetch",async()=>({ok:true,status:200,json:async()=>({code:0})}) as Response);
  const ledger=create();try{await ledger.start();assert.equal(await ledger.finish(outcome,{},[]),false);assert.equal(ledger.finalStatus,undefined);}finally{ledger.stopHeartbeat();}
});

const prepared = () => new RunLedger("http://127.0.0.1:8000/internal/pi/tools/search-video-segments", "test-token", {mediaId:9,userId:1,capability:"test"}, "00000000-0000-4000-8000-000000000001", "lightweight", "VIDEO_RESEARCH", "video-research", true);
test("prepared cancelled START is terminal and never sends FINISH", async t => {
  const actions:string[]=[];
  t.mock.method(globalThis,"fetch",async(url:URL,opts:RequestInit)=>{
    actions.push(url.pathname.split('/').pop()!);
    assert.equal(JSON.parse(String(opts.body)).prepared,true);
    return {ok:true,status:200,json:async()=>({code:0,data:{status:'CANCELLED'}})} as Response;
  });
  const l=prepared();await l.start();assert.equal(l.cancelledBeforeStart,true);
  assert.equal(await l.finish(outcome,{},[]),true);assert.equal(l.finalStatus,'CANCELLED');assert.deepEqual(actions,['start']);
});
test("prepared START missing explicit status is not confirmed",async t=>{
  t.mock.method(globalThis,"fetch",async()=>({ok:true,status:200,json:async()=>({code:0,data:null})}) as Response);
  const l=prepared();await l.start();assert.equal(l.startConfirmed,false);l.stopHeartbeat();
});
test("prepared START sees cancellation after lost ack",async t=>{
  let calls=0,stopped=0;
  t.mock.method(globalThis,"fetch",async()=>{calls++;if(calls===1)throw new Error('lost ack');return {ok:true,status:200,json:async()=>({code:0,data:{status:'STOP_REQUESTED'}})} as Response;});
  const l=prepared();l.onStopRequested=()=>{stopped++};await l.start();assert.equal(l.startConfirmed,true);assert.equal(l.stopRequested,true);assert.equal(stopped,1);l.stopHeartbeat();
});

test("tool receipts reuse the browser's reserved run identity", async () => {
  const { ToolReceiptLog } = await import("./harness/tool-receipt.js");
  const id="00000000-0000-4000-8000-000000000001";
  const log=new ToolReceiptLog({mediaId:9,userId:1},()=>{},undefined,id);
  const gate={enter(){},snapshot(){return {used:1}}};
  await log.run("LIGHTWEIGHT","get_analysis_history",{},new AbortController().signal,gate,async setSource=>{setSource("MCP");return {records:[]}});
  assert.equal(log.runId,id);
  assert.equal(log.list()[0].runId,id);
});

test('incremental receipt is sent before FINISH and preserves identity', async t => {
  const actions:string[]=[]; let data:any;
  t.mock.method(globalThis,'fetch',async(url:URL,opts:RequestInit)=>{const action=url.pathname.split('/').pop()!;actions.push(action);if(action==='receipt')data=JSON.parse(String(opts.body));return {ok:true,status:200,json:async()=>({code:0,data:{status:action==='finish'?'SUCCEEDED':'RUNNING'}})} as Response;});
  const l=prepared();try{await l.start();l.appendReceipt({sequence:1,receiptId:'r1'});await flush();assert.deepEqual(actions,['start','receipt']);assert.equal(data.runId,'00000000-0000-4000-8000-000000000001');assert.equal(data.receipt.sequence,1);assert.equal(await l.finish(outcome,{},[{sequence:1,receiptId:'r1'}]),true);}finally{l.stopHeartbeat();}
});
test('lost incremental ACK is retried without replaying tool; final snapshot still sent',async t=>{
  const actions:string[]=[];let final:any;
  t.mock.method(globalThis,'fetch',async(url:URL,opts:RequestInit)=>{const a=url.pathname.split('/').pop()!;actions.push(a);if(a==='receipt')throw Error('lost');if(a==='finish')final=JSON.parse(String(opts.body));return {ok:true,status:200,json:async()=>({code:0,data:{status:a==='finish'?'SUCCEEDED':'RUNNING'}})} as Response;});
  const l=prepared();try{await l.start();const r={sequence:1,receiptId:'r1'};l.appendReceipt(r);await flush();assert.deepEqual(actions,['start','receipt','receipt']);assert.equal(await l.finish(outcome,{},[r]),true);assert.deepEqual(final.receipts,[r]);}finally{l.stopHeartbeat();}
});
test('incremental receipt response observes cancellation',async t=>{
  let stops=0;t.mock.method(globalThis,'fetch',async(url:URL)=>{const a=url.pathname.split('/').pop()!;return {ok:true,status:200,json:async()=>({code:0,data:{status:a==='start'?'RUNNING':a==='receipt'?'STOP_REQUESTED':'CANCELLED'}})} as Response;});
  const l=prepared();l.onStopRequested=()=>{stops++};try{await l.start();l.appendReceipt({sequence:1});await flush();assert.equal(stops,1);assert.equal(l.stopRequested,true);await l.finish(outcome,{},[{sequence:1}]);assert.equal(l.finalStatus,'CANCELLED');}finally{l.stopHeartbeat();}
});
