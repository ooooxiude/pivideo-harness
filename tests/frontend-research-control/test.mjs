import {test} from 'node:test'
import assert from 'node:assert/strict'
import {useAnalysisWorkspace} from './useAnalysisWorkspace.js'
const ID='b4f9c751-4d89-4b20-9728-d7c1becbebe3'
const other='0d2c5d31-0c7e-461e-82ae-4392ebb52928'
const response=(data,status=200)=>({ok:status>=200&&status<300,status,text:async()=>JSON.stringify(data),json:async()=>data})
const setup=()=>{const streams=[];const notices=[];const w=useAnalysisWorkspace({demoMode:false,taskStreams:{has:()=>false,start:(...args)=>streams.push(args)},showMessage:(...a)=>notices.push(a),refreshMediaList:async()=>{},findMediaItem:()=>null});Object.assign(w.sidebar.value,{visible:true,mediaId:9,goal:'test',analysisMode:'GENERAL',workspaceTab:'research'});return {w,streams,notices}}
test('submit binds the exact ID to SSE and stop waits for confirmation',async()=>{
 const {w,streams,notices}=setup();let stops=0;
 globalThis.mockApi=async(p)=>{if(p.startsWith('/analysis/ai?'))return response({taskId:ID},202);if(p.includes('/stop?')){stops++;assert.equal(p,`/analysis/research-tasks/${ID}/stop?mediaId=9`);return response({taskId:ID,researchStatus:'STOP_REQUESTED'})}return response(null)};
 await w.submitAgent();assert.equal(w.sidebar.value.researchTaskId,ID);assert.match(streams[0][3],new RegExp(ID));
 await w.stopResearch();assert.equal(stops,1);assert.equal(w.sidebar.value.loading,true);assert.equal(w.sidebar.value.researchStatus,'STOP_REQUESTED');
 await w.stopResearch();assert.equal(stops,1);
 await streams[0][4]({taskId:other,state:'CANCELLED',researchStatus:'CANCELLED'});assert.equal(w.sidebar.value.loading,true);
 await streams[0][4]({taskId:ID,state:'CANCELLED',researchStatus:'CANCELLED'});assert.equal(w.sidebar.value.loading,false);assert.equal(w.sidebar.value.mode,'compose');assert.equal(w.sidebar.value.researchStatus,'CANCELLED');assert.ok(notices.some(a=>a[0].includes('已取消')));
});
test('lost stop acknowledgement never fabricates CANCELLED',async()=>{
 const {w}=setup();let calls=0;Object.assign(w.sidebar.value,{loading:true,researchTaskId:ID,researchStatus:'RUNNING'});globalThis.mockApi=async()=>{calls++;throw Error('network')};
 await w.stopResearch();assert.equal(w.sidebar.value.loading,true);assert.equal(w.sidebar.value.researchStatus,'RUNNING');assert.ok(w.sidebar.value.researchStopError);assert.equal(w.sidebar.value.researchStopping,false);
 await w.stopResearch();assert.equal(calls,2);
});
test('legacy or not-yet-registered task cannot stop another task',async()=>{
 const {w}=setup();w.sidebar.value.loading=true;globalThis.mockApi=async()=>assert.fail('unexpected request');await w.stopResearch();assert.equal(w.sidebar.value.researchStatus,'');
});
test('stop acknowledgement arriving after workspace switch does not mutate new panel',async()=>{
 const {w}=setup();let resolve;Object.assign(w.sidebar.value,{loading:true,researchTaskId:ID,researchStatus:'RUNNING'});globalThis.mockApi=()=>new Promise(r=>{resolve=r});const pending=w.stopResearch();w.resetWorkspace();resolve(response({taskId:ID,researchStatus:'STOP_REQUESTED'}));await pending;assert.equal(w.sidebar.value.researchTaskId,null);assert.equal(w.sidebar.value.researchStatus,'');
});
