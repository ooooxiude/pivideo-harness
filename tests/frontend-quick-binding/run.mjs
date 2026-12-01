import {mkdtempSync,mkdirSync,writeFileSync,copyFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';import {join} from 'node:path';import {fileURLToPath} from 'node:url';import {spawnSync} from 'node:child_process';
const dir=mkdtempSync(join(tmpdir(),'pivideo-quick-'));
try{
 mkdirSync(join(dir,'node_modules/vue'),{recursive:true});
 const files={'package.json':'{"type":"module"}','node_modules/vue/package.json':'{"type":"module","exports":"./index.js"}','node_modules/vue/index.js':'export const ref=value=>({value}); export const computed=fn=>({get value(){return fn()}})','api.js':'export const apiRequest=(...a)=>globalThis.mockApi(...a);export const captureAuthSession=()=>()=>true','demoData.js':"export const DEMO_EVALUATION={}, DEMO_ITEM={}, DEMO_PLAN={}, DEMO_RESULT='', DEMO_TRACE={}",'markdown.js':'export const renderMarkdown=x=>x'};
 for(const [name,content] of Object.entries(files))writeFileSync(join(dir,name),content);
 copyFileSync(fileURLToPath(new URL('../../client/src/useAnalysisWorkspace.js',import.meta.url)),join(dir,'useAnalysisWorkspace.js'));
 copyFileSync(fileURLToPath(new URL('./test.mjs',import.meta.url)),join(dir,'test.mjs'));
 const r=spawnSync(process.execPath,['--test',join(dir,'test.mjs')],{stdio:'inherit'});process.exitCode=r.status??1;
}finally{rmSync(dir,{recursive:true,force:true})}
