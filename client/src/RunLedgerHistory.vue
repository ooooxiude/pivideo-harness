<template>
  <details class="ledger-history" @toggle="onToggle">
    <summary><span><strong>历史运行记录</strong><small>运行账本 · 查看当前视频的历史任务与状态</small></span></summary>
    <div class="ledger-history-body">
      <div class="ledger-toolbar"><p>选择一条任务查看详情。这里包含当前视频的多次问答和研究，不仅是当前回答。</p><button type="button" :disabled="loading || detailLoading" @click="refresh">刷新</button></div>
      <p v-if="loading" role="status">正在查询运行账本…</p>
      <p v-if="error" role="alert" class="ledger-error">{{ error }}</p>
      <p v-if="!loading && !error && !runs.length">暂无运行记录。</p>
      <div class="ledger-list" v-if="runs.length">
        <button v-for="r in runs" :key="r.runId" :class="{selected:selectedId === r.runId}" type="button" @click="selectRun(r.runId)">
          <span><strong>{{ taskNames[r.taskType] || skillNames[r.skill] || r.skill || '未分类任务' }}</strong><small>{{ r.executionMode === 'research' ? '深度研究' : '智能问答' }} · {{ formatTime(r.startedAt) }}</small></span>
          <span class="ledger-state" :data-state="r.status">{{ labels[r.status] || r.status }}</span>
        </button>
      </div>
      <p v-if="detailLoading" role="status">正在读取所选任务详情…</p>
      <p v-if="detailError" role="alert" class="ledger-error">{{ detailError }}</p>
      <div v-if="detail?.executionMode === 'lightweight' && ['PENDING','DISPATCHING','RUNNING'].includes(detail.status)" class="ledger-stop-row">
        <span>仅停止选中的这次智能问答。</span><button type="button" :disabled="stopping || loading || detailLoading" @click="stopRun">{{ stopping ? '正在提交…' : '停止任务' }}</button>
      </div>
      <p v-if="detail?.status === 'STOP_REQUESTED'" role="status">已申请停止，等待 Agent 确认。可刷新查看终态。</p>
      <p v-if="stopError" class="ledger-error" role="alert">{{ stopError }}</p>
      <AgentExecution v-if="detail" :key="detail.runId" :run="detail" />
    </div>
  </details>
</template>
<script setup>
import { ref,watch,onUnmounted } from 'vue'
import { apiRequest,captureAuthSession } from './api.js'
import AgentExecution from './AgentExecution.vue'
const props = defineProps({ mediaId:Number, recentRunId:String, active:Boolean })
const runs = ref([]), selectedId = ref(null), detail = ref(null), loading = ref(false), detailLoading = ref(false), error = ref(''), detailError = ref('')
const open = ref(false)
let listController, detailController, generation=0
const taskNames={PENDING:'待启动问答',VIDEO_RESEARCH:'视频内容查询',RESEARCH_MEMORY:'历史报告查询',TASK_MONITOR:'任务状态查询'}
const skillNames={'video-research':'视频内容查询','research-memory':'历史报告查询','task-monitor':'任务状态查询'}
const labels={PENDING:'待启动',DISPATCHING:'正在启动',SUCCEEDED:'已完成',FAILED:'失败',RUNNING:'运行中 / 待确认',INTERRUPTED:'已中断',STOP_REQUESTED:'停止中',CANCELLED:'已取消'}
const stopping=ref(false), stopError=ref('')
let stopController
const formatTime = t => t && Number.isFinite(Date.parse(t)) ? new Date(t).toLocaleString('zh-CN',{hour12:false}) : '—'
function reset(){generation++;stopController?.abort();stopping.value=false;stopError.value='';listController?.abort();detailController?.abort();runs.value=[];selectedId.value=null;detail.value=null;error.value='';detailError.value='';loading.value=false;detailLoading.value=false}
async function refresh(){
  if(!props.active || !Number.isSafeInteger(props.mediaId) || props.mediaId<=0)return
  const mediaId=props.mediaId, epoch=generation, session=captureAuthSession()
  listController?.abort(); detailController?.abort(); detailLoading.value=false; const controller=new AbortController();listController=controller
  const current=()=>epoch===generation && listController===controller && props.mediaId===mediaId && props.active && session()
  loading.value=true;error.value='';detailError.value='';detail.value=null
  try{
    const res=await apiRequest(`/analysis/run-ledger?mediaId=${mediaId}&limit=10`,{signal:controller.signal})
    if(!res.ok)throw new Error((await res.text()) || '账本查询失败')
    const data=await res.json();if(!Array.isArray(data))throw new Error('无效账本响应')
    if(!current())return
    runs.value=data
    if(runs.value.length) await selectRun(runs.value.some(r=>r.runId===selectedId.value)?selectedId.value:runs.value[0].runId)
    else selectedId.value=null
  }catch(e){if(current()&&e.name!=='AbortError'){error.value=e.message||'账本查询失败';runs.value=[];selectedId.value=null}}
  finally{if(current())loading.value=false}
}
async function selectRun(id){
  if(!props.active || !runs.value.some(r=>r.runId===id))return
  detailController?.abort();const controller=new AbortController();detailController=controller
  const mediaId=props.mediaId,epoch=generation,session=captureAuthSession()
  const current=()=>epoch===generation&&detailController===controller&&props.mediaId===mediaId&&props.active&&session()&&selectedId.value===id
  selectedId.value=id;detail.value=null;detailError.value='';detailLoading.value=true
  try{const res=await apiRequest(`/analysis/run-ledger/${encodeURIComponent(id)}?mediaId=${mediaId}`,{signal:controller.signal});if(!res.ok)throw new Error((await res.text())||'凭证查询失败');const data=await res.json();if(data?.runId!==id||data.mediaId!==mediaId)throw new Error('账本范围不匹配');if(current())detail.value=data}
  catch(e){if(current()&&e.name!=='AbortError')detailError.value=e.message||'凭证查询失败'}
  finally{if(current())detailLoading.value=false}
}
async function stopRun(){
  const run=detail.value
  if(!props.active || stopping.value || !run || !['PENDING','DISPATCHING','RUNNING'].includes(run.status) || run.executionMode!=='lightweight' || run.mediaId!==props.mediaId)return
  if(!window.confirm('停止选中的智能问答？已产生的模型费用不会退回。'))return
  const mediaId=props.mediaId,id=run.runId,epoch=generation,session=captureAuthSession()
  const controller=new AbortController();stopController=controller
  const current=()=>epoch===generation && stopController===controller && props.mediaId===mediaId && props.active && session()
  stopping.value=true;stopError.value=''
  try{
    const res=await apiRequest(`/analysis/run-ledger/${encodeURIComponent(id)}/stop?mediaId=${mediaId}`,{method:'POST',signal:controller.signal})
    if(!res.ok)throw new Error((await res.text())||'取消请求未确认')
    const result=await res.json()
    if(result?.runId!==id || result.mediaId!==mediaId || !['STOP_REQUESTED','CANCELLED'].includes(result.status))throw new Error('取消确认无效')
    if(current())await refresh()
  }catch(e){if(current()&&e.name!=='AbortError')stopError.value=(e.message||'取消未确认')+'；请刷新账本核对状态。'}
  finally{if(current())stopping.value=false}
}
function onToggle(event){open.value=event.currentTarget.open;if(open.value&&props.active)refresh();else reset()}
watch(()=>[props.mediaId,props.active],()=>{reset();if(open.value&&props.active)refresh()},{flush:'sync'})
watch(()=>props.recentRunId,(id,old)=>{if(id&&id!==old&&open.value&&props.active)refresh()})
onUnmounted(reset)
</script>
<style scoped>
.ledger-history{border:1px solid #e6e2ee;background:#fff;border-radius:12px;padding:14px 18px;margin-top:16px;min-width:0;}
.ledger-history>summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between;align-items:center;color:#29273b;}
.ledger-history>summary::-webkit-details-marker{display:none}.ledger-history>summary:after{content:'⌄';color:#7968a9}.ledger-history[open]>summary:after{content:'⌃'}
.ledger-history>summary strong{display:block;font-size:15px;font-weight:650}.ledger-history>summary small{display:block;font-size:12px;color:#767285;margin-top:4px}
.ledger-history-body{margin-top:14px}.ledger-toolbar{display:flex;align-items:center;gap:12px;justify-content:space-between;}.ledger-toolbar p,.ledger-history-body>p{font-size:12px;color:#777487;line-height:1.6;margin:4px 0 10px;}.ledger-toolbar button{border:0;background:#f0ecf7;color:#6b58a3;border-radius:6px;padding:6px 12px;cursor:pointer;flex:none}.ledger-toolbar button:disabled{opacity:.5;cursor:default}
.ledger-list button{width:100%;display:flex;align-items:center;justify-content:space-between;text-align:left;gap:10px;background:none;border:0;border-bottom:1px solid #eeebf4;padding:10px 6px;color:#343047;cursor:pointer;}.ledger-list button.selected{background:#f5f1fa}.ledger-list strong{display:block;font-size:13px;font-weight:600}.ledger-list small{display:block;color:#7c778a;font-size:11px;margin-top:3px;}.ledger-state{font-size:11px;white-space:nowrap}.ledger-state[data-state="SUCCEEDED"]{color:#277259}.ledger-state[data-state="FAILED"]{color:#a34747}.ledger-state[data-state="RUNNING"]{color:#8a6a32}.ledger-history-body .ledger-error{color:#a34747;overflow-wrap:anywhere}
.ledger-stop-row{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:12px 0;color:#777487;font-size:13px}.ledger-stop-row button{border:1px solid #ead3da;background:#fff4f5;color:#a34747;border-radius:8px;padding:8px 14px;cursor:pointer;flex:none}.ledger-stop-row button:disabled{opacity:.5;cursor:default}.ledger-state[data-state="STOP_REQUESTED"]{color:#8a6a32}.ledger-state[data-state="CANCELLED"]{color:#a34747}

.ledger-history{padding:14px 16px;border-radius:14px;box-shadow:none;background:#fff}
.ledger-toolbar p{max-width:65ch}.ledger-list{border:1px solid #eeebf4;border-radius:10px;overflow:hidden;margin:12px 0}
.ledger-list button{padding:12px;border-left:3px solid transparent}.ledger-list button:last-child{border-bottom:0}.ledger-list button.selected{border-left-color:#8974bf;background:#f5f1fa}.ledger-list button:hover{background:#faf8fd}.ledger-list strong{font-size:14px}.ledger-list small,.ledger-state{font-size:12px}
.ledger-history>summary:after{font-size:20px;line-height:1}.ledger-stop-row{background:#fcf7f8;padding:10px;border-radius:9px;flex-wrap:wrap}
</style>
