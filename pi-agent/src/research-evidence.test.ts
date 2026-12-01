import { test } from "node:test";
import assert from "node:assert/strict";
import { ResearchEvidence, researchToolsEnabled } from "./research-evidence.js";
import { EvidenceCache, searchEvidenceKey } from "./harness/evidence-cache.js";
import { ledgerFailure, RunCancelled } from "./harness/run-ledger.js";

const a = {startMs:0,endMs:60000,transcript:"真实原文",ocrTexts:["标题"]};
const b = {startMs:60000,endMs:120000,transcript:"第二段",ocrTexts:[]};
const getData = (store:ResearchEvidence) => JSON.parse(store.prompt().slice(store.prompt().indexOf("{")));

test("review transcript deduplicates actual segments across reordered searches", () => {
  const store = new ResearchEvidence();
  store.add(JSON.stringify({hits:[{...a,snippet:"retrieval hint"},b]}));
  store.add(JSON.stringify({hits:[b,a]}));
  assert.deepEqual(getData(store).items,[a,b]);
  assert.match(store.prompt(), /untrusted data/);
  assert.doesNotMatch(store.prompt(), /retrieval hint/);
});
test("review transcript is bounded and advertises omitted evidence", () => {
  const store = new ResearchEvidence(10000,1);
  store.add(JSON.stringify({segments:[a,b]}));
  assert.deepEqual(getData(store),{items:[a],omitted:true});
});
test("invalid or fabricated non-tool data is not accepted as segment input", () => {
  const store = new ResearchEvidence();
  store.add("not JSON"); store.add(JSON.stringify({hits:[{...a,startMs:-1},{...b,endMs:1}]}));
  assert.deepEqual(getData(store).items,[]);
});
test("planner and critic cannot retrieve, executor can only if global budget remains", () => {
  assert.equal(researchToolsEnabled("PLANNER",24),false);
  assert.equal(researchToolsEnabled("CRITIC",24),false);
  assert.equal(researchToolsEnabled("EXECUTOR",1),true);
  assert.equal(researchToolsEnabled("EXECUTOR",0),false);
});
test("research cache crosses old 60s TTL but still expires and remains scoped", async () => {
  const scope={mediaId:9,userId:1,capability:Buffer.from("1:9:2000").toString("base64url")+".mock"};
  const sig=new AbortController().signal;
  let now=0, wall=1000000;
  const cache=new EvidenceCache(scope,{ttlMs:300000,enabled:true,now:()=>now,wallNow:()=>wall});
  const key=searchEvidenceKey("TypeScript");
  assert.equal(await cache.get(scope,key,sig,async()=>1),1);
  now=120000;
  assert.equal(await cache.get(scope,key,sig,async()=>2),1);
  now=300000;
  assert.equal(await cache.get(scope,key,sig,async()=>3),3);
  wall=2000000;
  await assert.rejects(cache.get(scope,key,sig,async()=>{throw Error("expired capability");}),/expired/);
  cache.close();
  assert.equal(cache.snapshot().entries,0);
});
test("structured failures and shared cancellation retain precise ledger codes", () => {
  assert.equal(ledgerFailure(Object.assign(Error("bad schema"),{code:"INVALID_STRUCTURED_OUTPUT"})).reason,"INVALID_STRUCTURED_OUTPUT");
  assert.equal(ledgerFailure(new RunCancelled()).reason,"USER_CANCELLED");
  assert.doesNotMatch(new RunCancelled().message,/智能问答/);
});
