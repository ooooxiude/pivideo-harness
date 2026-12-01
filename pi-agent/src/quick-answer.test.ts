import test from 'node:test';
import assert from 'node:assert/strict';
import { QuickAnswerEvidence, quickAnswerMarkdown } from './harness/quick-answer.js';
const result = (data: object) => ({content:[{type:'text',text:JSON.stringify(data)}]});
const row = (startMs: number,endMs: number,transcript='evidence') => ({startMs,endMs,transcript,ocrTexts:[]});
const answer = (citations: unknown[], text='真实证据支持的结论') => JSON.stringify({overview:[{text:'概览',citations:[]}],conclusions:[{text,citations}],notes:[]});
test('fixed headings and an exact interval from successful search',()=>{
  const e=new QuickAnswerEvidence(); e.observe('search_video_segments',result({hits:[row(180000,240000)]}));
  const v=e.format(answer([{startMs:180000,endMs:240000}]),'VIDEO_RESEARCH');
  assert.equal(v.format,'structured');assert.deepEqual(v.sections.map(s=>s.title),['问题结论','关键证据（ASR/OCR）','补充说明']);
  assert.deepEqual(v.sections[1].items[0].citations,[{startMs:180000,endMs:240000,source:'SEARCH'}]);
  assert.match(quickAnswerMarkdown(v),/关键证据/);
});
test('rejects fabricated narrower intervals and wrong endpoints',()=>{
  const e=new QuickAnswerEvidence();e.observe('search_video_segments',result({hits:[row(0,60000)]}));
  const v=e.format(answer([{startMs:13000,endMs:19000},{startMs:0,endMs:65000},{startMs:0,endMs:null}]),'VIDEO_RESEARCH');
  assert.equal(v.droppedCitations,2);assert.deepEqual(v.sections[1].items[0].citations,[{startMs:0,endMs:null,source:'SEARCH'}]);
});
test('actual context interval is retained at source precision',()=>{
  const e=new QuickAnswerEvidence();e.observe('get_segment_context',result({segments:[row(13340,18910)]}));
  const v=e.format(answer([{startMs:13340,endMs:18910}]),'VIDEO_RESEARCH');assert.equal(v.sections[1].items[0].citations[0].source,'CONTEXT');assert.equal(v.sections[1].items[0].citations[0].startMs,13340);
});
test('historical timestamps remain historical; preserve server warning and truncation',()=>{
  const e=new QuickAnswerEvidence(); e.observe('get_analysis_report',result({source:'SAVED_ANALYSIS_REPORT',content:'语音 02:00：类型标注。',warning:true,truncated:true}));
  const v=e.format(JSON.stringify({overview:[{text:'保存时间 2026-11-24 22:25',citations:[]}],conclusions:[{text:'类型标注',citations:[{startMs:120000,endMs:null},{startMs:120000,endMs:125000}]}],notes:[]}),'RESEARCH_MEMORY');
  assert.match(v.sections[0].items[0].text,/22:25/);assert.equal(v.sections[1].items[0].citations[0].source,'HISTORY');assert.equal(v.droppedCitations,1);assert.equal(v.historyWarning,true);assert.equal(v.historyTruncated,true);
});
test('no evidence citations from empty text, unrelated tools or a different run',()=>{
  const e=new QuickAnswerEvidence();e.observe('search_video_segments',result({hits:[row(0,60000,'')]}));e.observe('get_analysis_history',result({hits:[row(0,60000)]}));
  const v=e.format(answer([{startMs:0,endMs:60000}]),'VIDEO_RESEARCH');assert.equal(v.droppedCitations,1);
  const other=new QuickAnswerEvidence();assert.equal(other.format(answer([{startMs:0,endMs:null}]),'VIDEO_RESEARCH').droppedCitations,1);
});
test('malformed model result has safe fallback and no clickable timestamps',()=>{
  const e=new QuickAnswerEvidence();const v=e.format('## 旧回答 04:00','VIDEO_RESEARCH');assert.equal(v.format,'fallback');assert.deepEqual(v.sections[0].items[0].citations,[]);
});
test('invalid timestamp types and unverified inline time strings are not approved',()=>{
  const e=new QuickAnswerEvidence();e.observe('search_video_segments',result({hits:[row(0,60000)]}));const v=e.format(answer([{startMs:'0',endMs:60000},{startMs:-1,endMs:null}], '证据内容 04:00'),'VIDEO_RESEARCH');assert.equal(v.droppedCitations,2);assert.ok(!v.sections[1].items[0].text.includes('04:00'));
});
test('incidental English preamble does not invalidate a complete answer',()=>{
  const e=new QuickAnswerEvidence();e.observe('search_video_segments',result({hits:[row(180000,240000)]}));
  const v=e.format('I have enough evidence from these segments to answer.  '+answer([{startMs:180000,endMs:240000},{startMs:181000,endMs:190000}]),'VIDEO_RESEARCH');
  assert.equal(v.format,'structured');assert.equal(v.droppedCitations,1);assert.equal(v.sections[1].items[0].citations[0].endMs,240000);
});
test('prose and fences preserve escaped quotes and braces in text',()=>{
  const e=new QuickAnswerEvidence();const text='类型 {x} 与 "引号" 和反斜杠 \\';
  const v=e.format('Here is the answer:\n```json\n'+answer([],text)+'\n```\nDone.','VIDEO_RESEARCH');
  assert.equal(v.format,'structured');assert.equal(v.sections[1].items[0].text,text);
});
test('ambiguous multiple objects, incomplete JSON and invalid schema remain fallback',()=>{
  const e=new QuickAnswerEvidence();const a=answer([]);
  for(const raw of ['Answer: '+a+' '+a,'Answer: '+a.slice(0,-1),'Answer: {"overview":[]}']) assert.equal(e.format(raw,'VIDEO_RESEARCH').format,'fallback');
});
