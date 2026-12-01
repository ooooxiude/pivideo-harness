<template>
  <section class="metrics-panel" aria-label="工程评估与故障验证">
    <div class="metrics-toolbar">
      <div class="metrics-heading">
        <h2>{{ isEvaluation ? '运行评估' : '可靠性验证' }}</h2>
        <p>{{ isEvaluation ? '基于真实运行记录，了解任务表现。' : '查看异常保护与真实故障恢复实验。' }}</p>
      </div>
      <div class="metrics-controls">
        <label>视频<select v-model="mediaId"><option value="">全部视频</option><option v-for="video in videos" :key="video.id" :value="String(video.id)">{{ video.filename || `视频 ${video.id}` }}</option></select></label>
        <label v-if="isEvaluation">时间范围<select v-model.number="days"><option :value="7">最近 7 天</option><option :value="30">最近 30 天</option><option :value="90">最近 90 天</option><option :value="0">全部历史</option></select></label>
        <button type="button" class="metrics-refresh" :disabled="loading || demo" @click="refresh">{{ loading ? '读取中…' : '刷新数据' }}</button>
      </div>
    </div>
    <div v-if="demo" class="metrics-notice">演示模式：不读取真实账本或实验文件。</div>
    <div v-else-if="loading" class="metrics-notice" role="status">正在读取{{ isEvaluation ? '数据库只读快照' : '本地实验记录' }}…</div>
    <div v-else-if="error" class="metrics-notice metrics-error" role="alert">{{ error }}</div>
    <template v-else-if="isEvaluation && data">
      <div class="metrics-meta">
        <span>MySQL 只读快照 · {{ formattedTime(data.cohort?.generated_at_utc) }} · 混合历史版本与测试任务</span>
        <button class="metrics-text-button" type="button" @click="download('json')">导出 JSON</button>
        <button class="metrics-text-button" type="button" @click="download('csv')">导出 CSV 汇总</button>
        <button class="metrics-text-button" type="button" @click="download('md')">导出 Markdown</button>
      </div>
      <div class="metrics-cards">
        <article v-for="card in primaryCards" :key="card.label" class="metrics-card">
          <div class="metric-label"><span class="metric-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path :d="card.icon"/></svg></span>{{ card.label }}</div>
          <strong class="metric-value" :class="{ 'metric-na': card.value === 'N/A' }">{{ card.value }}</strong>
          <small>{{ card.note }}</small>
        </article>
      </div>
      <div class="metrics-pair metrics-single">
        <article class="metrics-card metrics-detail">
          <h3>任务状态分布</h3>
          <div v-if="all.runs" class="status-track" aria-label="各状态比例">
            <span v-for="item in statusRows" :key="item.key" :class="item.className" :style="{width: `${100 * item.count / all.runs}%`}" :title="`${item.key}: ${item.count}`"></span>
          </div>
          <div v-else class="metrics-empty">当前范围没有运行记录</div>
          <div v-for="item in statusRows" :key="item.key" class="status-line">
            <span class="status-dot" :class="item.className"></span><span>{{ item.label }}</span><strong>{{ item.count }}</strong><small>{{ all.runs ? `${(100 * item.count / all.runs).toFixed(1)}%` : '—' }}</small>
          </div>
        </article>
      </div>
      <article class="metrics-card metrics-detail">
        <h3>任务类型性能对比</h3>
        <div class="metrics-table-wrap">
          <table class="metrics-table"><thead><tr><th>指标</th><th>智能问答</th><th>深度研究</th></tr></thead>
            <tbody><tr v-for="row in primaryComparison" :key="row[0]"><td>{{ row[0] }}</td><td>{{ row[1] }}</td><td>{{ row[2] }}</td></tr></tbody>
          </table>
        </div>
        <p class="metrics-footnote">耗时、Token 与工具预算取成功运行样本。复用率和缓存命中率按有指标的终态运行累计计算。样本缺失显示 N/A。</p>
      </article>
      <details class="metrics-more">
        <summary>更多评估指标与异常明细</summary>
        <div class="metrics-more-body">
          <div class="metrics-cards secondary-cards"><article v-for="card in secondaryCards" :key="card.label" class="metrics-card"><div class="metric-label">{{ card.label }}</div><strong class="metric-value">{{ card.value }}</strong><small>{{ card.note }}</small></article></div>
        <article class="metrics-card metrics-detail">
          <h3>工程可靠性</h3>
          <div class="detail-row"><span>深度研究完成率</span><strong>{{ percent(business.completion_rate) }}</strong><small>{{ fraction(business.completion_rate) }}</small></div>
          <div class="detail-row"><span>证据审核通过率</span><strong>{{ percent(all.research_review_pass) }}</strong><small>{{ fraction(all.research_review_pass) }}</small></div>
          <div class="detail-row"><span>平均取消响应</span><strong>{{ duration(business.cancel_latency_ms?.mean) }}</strong><small>n={{ business.cancel_latency_ms?.n ?? 0 }}</small></div>
          <div class="detail-row"><span>P95 取消响应</span><strong>{{ duration(business.cancel_latency_ms?.p95) }}</strong><small>n={{ business.cancel_latency_ms?.n ?? 0 }}</small></div>
          <div class="detail-row"><span>已关联且 Agent 已取消</span><strong>{{ business.cancelled_with_cancelled_agent ?? 0 }}/{{ business.cancelled_with_linked_agent ?? 0 }}</strong><small>仅关联任务</small></div>
          <p class="metrics-footnote">取消响应从停止请求持久化至业务终态；执行成功不等于证据审核通过。</p>
        </article>
          <article class="metrics-card metrics-detail"><h3>详细性能指标</h3><div class="metrics-table-wrap"><table class="metrics-table"><thead><tr><th>指标</th><th>智能问答</th><th>深度研究</th></tr></thead><tbody><tr v-for="row in secondaryComparison" :key="row[0]"><td>{{ row[0] }}</td><td>{{ row[1] }}</td><td>{{ row[2] }}</td></tr></tbody></table></div></article>
      <article class="metrics-card metrics-detail">
        <h3>异常原因分布</h3>
        <div v-if="!failureRows.length" class="metrics-empty">当前范围没有 FAILED / INTERRUPTED 记录</div>
        <div v-for="[reason, count] in failureRows" :key="reason" class="failure-row"><code>{{ reason }}</code><div class="failure-track"><i :style="{width: `${100*count/failureTotal}%`}"></i></div><strong>{{ count }}</strong></div>
        <p class="metrics-footnote">主动取消单独计入状态分布，不归入系统故障；历史观测数据不能直接作为性能优化的因果证据。</p>
      </article>
        </div>
      </details>
    </template>
    <template v-else-if="!isEvaluation && data">
      <div class="metrics-meta">只读实验记录 · 不会在网页触发故障、执行命令或终止进程</div>
      <div class="metrics-cards fault-cards">
        <article class="metrics-card"><div class="metric-label">模拟故障组</div><strong class="metric-value">{{ simulatedPass }}/{{ simulatedCases.length }}</strong><small>{{ simulatedState }} · 模拟依赖，不代表真实故障全部通过</small></article>
        <article v-for="item in liveCases" :key="item.scenario" class="metrics-card"><div class="metric-label">{{ scenarioLabel(item.scenario) }}</div><strong class="metric-value" :class="item.verification?.status === 'PASS' ? 'metric-good' : item.verification?.status === 'FAIL' ? 'metric-bad' : 'metric-na'">{{ item.state === 'AVAILABLE' ? item.verification.status : '待验收' }}</strong><small>{{ item.state === 'AVAILABLE' ? `${checksPassed(item)}/${Object.keys(item.verification.checks).length} 条断言通过` : sourceState(item.state) }}</small></article>
      </div>
      <details class="metrics-more">
        <summary>自动化故障测试明细 · {{ simulatedPass }}/{{ simulatedCases.length }}</summary>
        <div class="metrics-more-body"><article class="metrics-card metrics-detail">
        <div class="metrics-section-title"><h3>自动化故障测试</h3><span>{{ simulatedState }} · {{ simulatedPass }} 组通过</span></div>
        <p v-if="data.simulated?.state !== 'AVAILABLE'" class="metrics-footnote">未读取到有效的 step192-simulated/summary.json，不能将缺失记录视为通过。</p>
        <div class="fault-list">
          <div v-for="item in simulatedCases" :key="item.id" class="fault-row"><code>{{ item.id }}</code><span>{{ item.title }}</span><span class="fault-status" :class="statusClass(item.status)">{{ statusText(item.status) }}</span></div>
        </div>
      </article></div></details>
      <article v-for="item in liveCases" :key="item.scenario" class="metrics-card metrics-detail live-card">
        <div class="metrics-section-title"><h3>{{ scenarioLabel(item.scenario) }}</h3><span class="fault-status" :class="statusClass(item.verification?.status)">{{ item.state === 'AVAILABLE' ? item.verification.status : '待验收' }}</span></div>
        <template v-if="item.state === 'AVAILABLE'">
          <div class="live-id">Run ID: <code>{{ item.run_id }}</code> · 视频 {{ item.media_id }}</div>
          <div class="live-stats">
            <div><small>故障前工具凭证</small><strong>{{ item.verification.before_receipts }}</strong></div>
            <div><small>故障后工具凭证</small><strong>{{ item.verification.after_receipts }}</strong></div>
            <div><small>Agent 执行账本</small><strong>{{ item.agent_status }}</strong><small>{{ item.agent_reason || '—' }}</small></div>
            <div><small>研究业务账本</small><strong>{{ item.research_status || 'N/A' }}</strong><small>{{ item.research_reason || '—' }}</small></div>
          </div>
          <details class="live-checks"><summary>验收断言 · {{ checksPassed(item) }}/{{ Object.keys(item.verification.checks).length }}</summary>
            <div v-for="(passed, key) in item.verification.checks" :key="key" class="fault-row"><span>{{ checkLabels[key] || key }}</span><span class="fault-status" :class="statusClass(passed ? 'PASS' : 'FAIL')">{{ passed ? 'PASS' : 'FAIL' }}</span></div>
          </details>
          <p class="metrics-footnote">从已保存的 before.json / after.json 重新核对；属于历史实验快照，并非实时服务健康状态。</p>
        </template>
        <template v-else><p class="metrics-empty">{{ sourceState(item.state) }}。完成对应实验并保存 before.json 与 after.json 后，点击刷新数据。</p><p class="metrics-footnote">预期记录：{{ item.source }}（仅显示当前账号有权查看的实验）。</p></template>
      </article>
    </template>
  </section>
</template>

<script setup>
import { computed, ref, watch, onUnmounted } from 'vue'
import { apiRequest, captureAuthSession } from './api'

const props = defineProps({ view: { type: String, required: true }, videos: { type: Array, default: () => [] }, demo: Boolean })
const mediaId = ref('')
const days = ref(30)
const loading = ref(false)
const error = ref('')
const data = ref(null)
const isEvaluation = computed(() => props.view === 'evaluation')
let controller

const number = value => typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('en-US', { maximumFractionDigits: 2 }) : 'N/A'
const percent = rate => typeof rate?.percent === 'number' ? `${number(rate.percent)}%` : 'N/A'
const fraction = rate => typeof rate?.denominator === 'number' ? `${number(rate.numerator)}/${number(rate.denominator)}` : '无可评估记录'
const duration = value => typeof value === 'number' && Number.isFinite(value) ? `${(value / 1000).toFixed(2)}s` : 'N/A'
const metric = (row, key) => row?.successful_runs_metrics?.[key]
const withN = (value, stats) => stats ? `${value} (n=${stats.n})` : 'N/A'
const formattedTime = value => { const d = new Date(value || ''); return Number.isNaN(d.getTime()) ? '未知时间' : d.toLocaleString() }
const all = computed(() => data.value?.agent_all || {})
const business = computed(() => data.value?.research_business || {})
const modes = computed(() => data.value?.agent_by_mode || {})
const icons = { runs: 'M5 4h14v16H5zM8 9h8M8 13h8M8 17h5', success: 'M12 3l8 4v5q0 6-8 9-8-3-8-9V7zM8 12l3 3 5-6', tool: 'M4 7h16v13H4zM8 7V4h8v3M4 12h16', receipt: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6', mcp: 'M8 3v5M16 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4', cache: 'M4 6a8 3 0 0 0 16 0 8 3 0 0 0-16 0zM4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0' }
const metricCards = computed(() => {
  const a = all.value
  return [
    { label: '累计运行', value: number(a.runs), note: `智能问答 ${modes.value.lightweight?.runs ?? 0} · 深度研究 ${modes.value.research?.runs ?? 0}`, icon: icons.runs },
    { label: '任务执行成功率', value: percent(a.execution_success), note: `${fraction(a.execution_success)} 终态任务 · 含取消`, icon: icons.success },
    { label: '工具执行成功率', value: percent(a.persisted_tool_success_rate), note: `${fraction(a.persisted_tool_success_rate)} · 不含拒绝及取消`, icon: icons.tool },
    { label: '凭证快照一致率', value: percent(a.receipt_snapshot_match), note: `${fraction(a.receipt_snapshot_match)} 可评估 · 终态 ${a.receipt_snapshot_match?.eligible_terminal_runs ?? 0}`, icon: icons.receipt },
    { label: 'MCP 连接复用率', value: percent(a.mcp_reuse_rate), note: `${fraction(a.mcp_reuse_rate)} 次调用`, icon: icons.mcp },
    { label: '证据缓存命中率', value: percent(a.cache_hit_rate), note: `${fraction(a.cache_hit_rate)} 次缓存请求`, icon: icons.cache },
  ]
})
const primaryCards = computed(() => metricCards.value.filter((_,i)=>[0,1,2,4].includes(i)))
const secondaryCards = computed(() => metricCards.value.filter((_,i)=>[3,5].includes(i)))
const statusDefinitions = [['SUCCEEDED','执行成功','status-ok'],['CANCELLED','主动取消','status-cancel'],['INTERRUPTED','执行中断','status-warn'],['FAILED','执行失败','status-fail']]
const statusRows = computed(() => {
  const counts = all.value.statuses || {}
  const known = statusDefinitions.map(([key,label,className]) => ({key,label,className,count:counts[key] || 0}))
  const remaining = Object.entries(counts).filter(([key]) => !statusDefinitions.some(d => d[0] === key)).reduce((n,[,v])=>n+v,0)
  if (remaining) known.push({key:'OTHER', label:'其他 / 活跃状态',className:'status-other',count:remaining})
  return known
})
const comparisonRows = computed(() => {
  const a=modes.value.lightweight, b=modes.value.research
  const pair=(label, fn)=>[label, fn(a), fn(b)]
  return [
    pair('运行样本', x=>number(x?.runs)),
    pair('执行成功率', x=>`${percent(x?.execution_success)} · ${fraction(x?.execution_success)}`),
    pair('排除主动取消后', x=>`${percent(x?.success_excluding_user_cancellation)} · ${fraction(x?.success_excluding_user_cancellation)}`),
    pair('平均 Agent 耗时', x=>withN(duration(metric(x,'agent_elapsed_ms')?.mean),metric(x,'agent_elapsed_ms'))),
    pair('P95 Agent 耗时', x=>withN(duration(metric(x,'agent_elapsed_ms')?.p95),metric(x,'agent_elapsed_ms'))),
    pair('平均 Token 消耗', x=>withN(number(metric(x,'total_tokens')?.mean),metric(x,'total_tokens'))),
    pair('平均工具预算消耗', x=>withN(number(metric(x,'budget_used')?.mean),metric(x,'budget_used'))),
    pair('MCP 连接复用率', x=>`${percent(x?.mcp_reuse_rate)} · ${fraction(x?.mcp_reuse_rate)}`),
    pair('缓存命中率', x=>`${percent(x?.cache_hit_rate)} · ${fraction(x?.cache_hit_rate)}`),
    pair('证据审核通过率', x=>`${percent(x?.research_review_pass)} · ${fraction(x?.research_review_pass)}`),
  ]
})
const primaryComparison = computed(() => comparisonRows.value.filter((_,i)=>[0,3,5,6].includes(i)))
const secondaryComparison = computed(() => comparisonRows.value.filter((_,i)=>![0,3,5,6].includes(i)))
const failureRows = computed(() => Object.entries(all.value.failure_reasons || {}).sort((a,b)=>b[1]-a[1]))
const failureTotal = computed(() => failureRows.value.reduce((sum,[,n])=>sum+n,0) || 1)
const simulatedCases = computed(() => data.value?.simulated?.cases || [])
const simulatedPass = computed(() => simulatedCases.value.filter(x=>x.status==='PASS').length)
const simulatedState = computed(() => sourceState(data.value?.simulated?.state))
const liveCases = computed(() => data.value?.live || [])
const sourceState = state => ({AVAILABLE:'实验记录已读取',MISSING:'无可用记录',INVALID:'记录不完整或无效',UNAVAILABLE:'记录不可用'})[state] || '待读取'
const scenarioLabel = scenario => scenario==='crash' ? '真实进程崩溃' : '主动取消与报告保护'
const checksPassed = item => Object.values(item.verification?.checks || {}).filter(v=>v===true).length
const statusClass = s => s==='PASS' ? 'fault-pass' : s==='FAIL' ? 'fault-fail' : 'fault-pending'
const statusText = s => s==='PASS'||s==='FAIL' ? s : '未运行'
const checkLabels = {same_scope:'前后快照作用域一致', baseline_running:'故障前处于运行状态', baseline_has_committed_receipts:'故障前存在已提交工具凭证', prior_receipts_unchanged:'原有工具凭证完整且未改变', unique_contiguous_receipts:'工具凭证序号连续且无重复', agent_terminal:'Agent 进入预期异常终态', fresh_goal_no_report:'新目标在实验前没有正式报告', no_formal_report:'实验后未发布正式报告', same_research_task:'研究任务身份一致', research_terminal:'研究任务进入预期异常终态', research_link:'研究任务与 Agent 正确关联'}

async function refresh() {
  controller?.abort()
  controller = undefined
  data.value = null
  error.value = ''
  loading.value = false
  if (props.demo) return
  const request = new AbortController()
  controller = request
  const session = captureAuthSession()
  const stillCurrent = () => controller===request && !request.signal.aborted && session()
  const qs = new URLSearchParams()
  if (mediaId.value) qs.set('mediaId',mediaId.value)
  if (isEvaluation.value) qs.set('days',String(days.value))
  loading.value = true
  try {
    const path = isEvaluation.value ? 'evaluation' : 'faults'
    const response = await apiRequest(`/analysis/engineering/${path}?${qs}`, {signal:request.signal})
    if (!response.ok) {
      let message = ''
      try { const body = await response.json(); message = typeof body?.detail==='string' ? body.detail : '' } catch { /* envelope may be empty */ }
      if (!message) { try { message = await response.text() } catch { /* use fallback */ } }
      throw new Error(message || `读取失败（HTTP ${response.status}）`)
    }
    const result = await response.json()
    if (path==='evaluation' ? !result?.agent_all || !result?.research_business : !Array.isArray(result?.simulated?.cases)||!Array.isArray(result?.live)) throw new Error('服务返回的数据格式无效，请检查 Step 193 后端是否已部署。')
    if (stillCurrent()) data.value = result
  } catch (err) {
    if (stillCurrent()) error.value = err.message || '读取工程数据失败'
  } finally {
    if (stillCurrent()) loading.value = false
  }
}
watch(()=>[props.view,mediaId.value,days.value,props.demo],refresh,{immediate:true})
watch(()=>props.videos, list=>{if(mediaId.value && !list.some(v=>String(v.id)===mediaId.value)) mediaId.value=''}, {deep:false})
onUnmounted(()=>controller?.abort())

function download(format) {
  if (!isEvaluation.value || !data.value) return
  let content, mime
  const rows = [['指标','智能问答','深度研究'], ...comparisonRows.value]
  if (format==='json') {content=JSON.stringify(data.value,null,2);mime='application/json'}
  else if (format==='csv') {
    const csv=v=>`"${String(v).replace(/"/g,'""')}"`
    content='\uFEFF'+[...rows,[],['总体指标','数值','口径'],...metricCards.value.map(c=>[c.label,c.value,c.note])].map(r=>r.map(csv).join(',')).join('\r\n');mime='text/csv;charset=utf-8'
  } else {
    const line=r=>`| ${r.map(v=>String(v).replaceAll('|','\\|').replaceAll('\n',' ')).join(' | ')} |`
    content=['# PIVideo Agent Evaluation','',`Snapshot: ${data.value.cohort?.generated_at_utc || ''}`,'','| 总体指标 | 数值 | 口径 |','|---|---|---|',...metricCards.value.map(c=>line([c.label,c.value,c.note])),'',line(rows[0]),'|---|---|---|',...rows.slice(1).map(line),'','执行成功不等于证据审核通过；历史观测数据非受控性能实验。'].join('\n');mime='text/markdown;charset=utf-8'
  }
  const url=URL.createObjectURL(new Blob([content],{type:mime}))
  const a=document.createElement('a');a.href=url;a.download=`pivideo-evaluation-${Date.now()}.${format}`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>

<style scoped>
.metrics-panel{display:grid;gap:16px;color:#343047;min-width:0;font-size:13px}.metrics-panel *{box-sizing:border-box}.metrics-toolbar{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap}.metrics-heading h2{font-size:18px;margin:0;color:#302c42;font-weight:650;line-height:1.45}.metrics-heading p{margin:5px 0 0;color:#777486;font-size:12px}.metrics-controls{display:flex;align-items:flex-end;gap:9px;flex-wrap:wrap}.metrics-controls label{display:grid;gap:5px;color:#706b80;font-size:12px;max-width:240px}.metrics-controls select,.metrics-refresh{font:inherit;border:1px solid #e5dfed;border-radius:8px;background:#fff;color:#494357;padding:8px 10px;height:36px;min-width:100px;max-width:240px;text-overflow:ellipsis}.metrics-controls select:focus,.metrics-refresh:focus-visible,.metrics-text-button:focus-visible{outline:2px solid #a894d6;outline-offset:2px}.metrics-refresh{color:#7257b4;background:#f3effa;cursor:pointer;min-width:auto;border-color:#eee9f7}.metrics-refresh:disabled{opacity:.55;cursor:default}.metrics-notice{background:#f6f3fb;border-radius:11px;padding:15px;color:#6f638f}.metrics-error{background:#fff3f2;color:#a44242}.metrics-meta{display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:12px;color:#777486}.metrics-meta>span{flex:1;min-width:220px}.metrics-text-button{font:inherit;border:1px solid #e9e4f1;border-radius:7px;padding:6px 9px;color:#7257b4;background:#fff;cursor:pointer}.metrics-cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.metrics-card{min-width:0;background:#fff;border:1px solid #edeaf2;border-radius:13px;padding:17px 19px;box-shadow:0 2px 9px #35235c04}.metric-label{display:flex;align-items:center;gap:9px;color:#6d687c;font-size:12px;font-weight:500}.metric-icon{width:31px;height:31px;flex:0 0 31px;display:grid;place-items:center;border-radius:9px;background:#f1edf8;color:#8974bf}.metric-icon svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}.metric-value{display:block;font-size:27px;font-weight:650;line-height:1.3;margin:11px 0 5px;color:#302c42;font-variant-numeric:tabular-nums}.metric-na{color:#9892a3}.metric-good{color:#438568}.metric-bad{color:#b45a59}.metrics-card small{font-size:11px;color:#858193;overflow-wrap:anywhere}.metrics-pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}.metrics-detail h3{margin:0 0 14px;font-size:15px;font-weight:650;color:#302c42}.status-track{display:flex;height:15px;border-radius:7px;overflow:hidden;background:#f1eef5;margin:17px 0}.status-ok{background:#79ac96}.status-cancel{background:#a79ac9}.status-warn{background:#d5ad6d}.status-fail{background:#d28181}.status-other{background:#a3a7b5}.status-line{display:grid;grid-template-columns:10px minmax(0,1fr) auto 50px;gap:9px;align-items:center;padding:8px 0;border-bottom:1px solid #f1eef5}.status-line:last-child{border:0}.status-dot{width:8px;height:8px;border-radius:50%}.status-line strong,.detail-row strong{font-weight:600;font-variant-numeric:tabular-nums}.status-line small{text-align:right}.detail-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 9px;align-items:center;border-bottom:1px solid #f1eef5;padding:9px 0}.detail-row small{grid-column:1/-1;text-align:right}.metrics-footnote,.metrics-empty{color:#898395;font-size:12px;line-height:1.6;margin:10px 0 0}.metrics-empty{padding:12px 0}.metrics-table-wrap{overflow-x:auto}.metrics-table{width:100%;border-collapse:collapse;min-width:420px;font-size:12px;text-align:left}.metrics-table th{font-weight:600;color:#6f687f;background:#f8f6fb}.metrics-table td,.metrics-table th{padding:11px 12px;border-bottom:1px solid #f0edf4;vertical-align:top;white-space:normal}.metrics-table td:first-child{color:#6c667b}.failure-row{display:grid;grid-template-columns:minmax(0,1fr) minmax(45px,1fr) auto;align-items:center;gap:12px;padding:8px 0}.failure-row code,.fault-row code{font-size:11px;color:#777086;overflow-wrap:anywhere}.failure-track{height:8px;background:#f5eff1;border-radius:4px;overflow:hidden}.failure-track i{display:block;height:100%;background:#d28181;border-radius:4px}.metrics-section-title{display:flex;justify-content:space-between;align-items:baseline;gap:10px}.metrics-section-title>span{color:#858193;font-size:12px}.fault-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:25px}.fault-row{display:flex;align-items:center;gap:12px;min-width:0;padding:12px 0;border-bottom:1px solid #f1eef5;font-size:12px}.fault-row code{flex:0 0 44px}.fault-row>span:first-of-type{flex:1;min-width:0}.fault-status{font-weight:650;font-size:11px;white-space:nowrap;margin-left:auto}.fault-pass{color:#438568!important}.fault-fail{color:#b45a59!important}.fault-pending{color:#928a9c!important}.live-id{color:#777486;font-size:12px;overflow-wrap:anywhere;margin-bottom:12px}.live-stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}.live-stats>div{background:#f8f6fb;padding:13px;border-radius:9px;min-width:0}.live-stats strong{display:block;margin:7px 0;font-size:16px;color:#40394f;overflow-wrap:anywhere}.live-checks{margin-top:15px}.live-checks summary{cursor:pointer;font-size:13px;color:#7257b4;font-weight:600;padding:9px 0}.live-checks .fault-row{padding:9px 0}.live-checks .fault-row:last-child{border-bottom:none}.live-checks .fault-row span:first-child{flex:1}
@media(max-width:1000px){.metrics-cards{grid-template-columns:repeat(2,minmax(0,1fr))}.live-stats{grid-template-columns:repeat(2,minmax(0,1fr))}.fault-list{grid-template-columns:1fr}.metrics-controls label{max-width:200px}}
@media(max-width:680px){.metrics-pair{grid-template-columns:1fr}.metrics-card{padding:14px}.metric-value{font-size:23px}.metrics-toolbar{gap:12px}.metrics-controls select{max-width:170px}.metrics-meta>span{min-width:100%}}
@media(max-width:380px){.metrics-cards{grid-template-columns:1fr}}

.metrics-panel{gap:14px}.metrics-heading h2{font-size:17px}.metrics-cards{grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.fault-cards{grid-template-columns:repeat(3,minmax(0,1fr))}.secondary-cards{grid-template-columns:repeat(2,minmax(0,1fr))}.metrics-card{box-shadow:none;padding:16px}.metric-value{font-size:25px}.metric-icon{width:28px;height:28px;flex-basis:28px}.metrics-single{grid-template-columns:1fr}.metrics-single .status-line{padding:7px 0}.metrics-more{background:#fff;border:1px solid #edeaf2;border-radius:13px;padding:14px 17px}.metrics-more>summary{list-style:none;display:flex;justify-content:space-between;align-items:center;cursor:pointer;color:#7257b4;font-weight:550}.metrics-more>summary::-webkit-details-marker{display:none}.metrics-more>summary:after{content:'+';font-size:18px}.metrics-more[open]>summary:after{content:'−'}.metrics-more-body{display:grid;gap:12px;margin-top:12px}.metrics-more-body>.metrics-card{border:0;padding:8px 0}.metrics-meta{font-size:11px}.metrics-more summary:focus-visible{outline:2px solid #8974bf;outline-offset:4px}.live-stats{grid-template-columns:repeat(2,minmax(0,1fr))}.live-stats strong{font-size:14px}@media(max-width:1050px){.metrics-cards,.fault-cards{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:500px){.metrics-cards,.fault-cards{grid-template-columns:1fr}.metrics-card{padding:13px}}
</style>
