<template>
  <section v-if="run" class="run-inspector">
    <header class="run-head"><strong>本次执行</strong><span class="run-status" :data-status="run.status">{{ statusLabel }}</span></header>
    <div class="run-key-metrics"><div><span>任务类型</span><strong>{{ taskLabel }}</strong></div><div><span>执行耗时</span><strong>{{ seconds(run.elapsedMs) }}</strong></div><div><span>工具调用次数</span><strong>{{ run.budget?.used ?? '—' }}</strong></div></div>
    <details class="run-advanced"><summary>查看技术详情</summary>
    <div class="run-content">
      <div class="run-ident"><span>RUN ID</span><code>{{ run.runId }}</code></div>
      <div class="run-overview">
        <div><span>任务识别</span><strong>{{ taskLabel }}</strong><small>{{ run.executionMode === 'research' ? '深度研究' : '智能问答' }}</small></div>
        <div><span>Skill</span><strong>{{ run.skill || '—' }}</strong><small>{{ run.taskType || '—' }}</small></div>
        <div><span>执行耗时</span><strong>{{ seconds(run.elapsedMs) }}</strong><small>Agent 内部耗时</small></div>
        <div><span>记录保存</span><strong>{{ run.ledgerStatus === 'RECOVERED' ? '异常终态已记录' : run.ledgerStatus === 'CONFIRMED' ? '已持久化' : run.ledgerStatus === 'UNCONFIRMED' ? '写入未确认' : run.ledgerStatus === 'START_ONLY' ? '终态未提交' : '—' }}</strong><small>{{ run.reason || '任务级审计' }}</small></div>
      </div>
      <div v-if="run.lastHeartbeatAt || run.leaseExpiresAt || run.status === 'INTERRUPTED'" class="run-group">
        <h4>任务存活状态 · 心跳与租约</h4>
        <p class="run-note">最后心跳：{{ formatLifecycleTime(run.lastHeartbeatAt) }} · 租约截止：{{ formatLifecycleTime(run.leaseExpiresAt) }}</p>
        <p v-if="run.status === 'STOP_REQUESTED'" class="run-note">停止请求已持久化，等待 Agent 处理；不代表远程模型已经停止。</p>
        <p v-if="run.status === 'CANCELLED'" class="run-note">取消终态已确认；若已发生模型请求，费用仍可能计费。</p>
        <p v-if="run.status === 'INTERRUPTED'" class="run-note">运行账本已判定异常中断（{{ run.reason || '原因未知' }}）。不代表模型进程已停止；已提交的工具凭证保留；未提交的凭证及最终统计可能缺失。</p>
      </div>
      <div v-if="run.budget || run.usage" class="run-group">
        <h4>资源使用与限制</h4>
        <div v-for="metric in metrics" :key="metric.name" class="budget-metric">
          <div><span>{{ metric.name }}</span><strong>{{ metric.label }}</strong></div>
          <div class="metric-track"><i :style="{width: metric.percent+'%'}"></i></div>
        </div>
        <p v-if="run.usage" class="run-note">输入 {{ run.usage.inputTokens ?? '—' }} · 输出 {{ run.usage.outputTokens ?? '—' }} Token</p>
        <p v-if="run.usage" class="run-note">SDK 估算成本：{{ run.usage.costUsd ?? '—' }} USD；成本上限：{{ run.usage.costLimit === 0 ? '未启用' : (run.usage.costLimit ?? '—') + ' USD' }}。非实际账单。</p>
        <p v-if="run.budget?.exhausted || run.usage?.reason" class="run-note">预算状态：{{ run.usage?.reason || '工具预算已用尽' }}</p>
        <p v-if="run.criticPassed !== null && run.criticPassed !== undefined" class="run-note">Critic：{{ run.criticPassed ? '通过' : '未通过' }}</p>
      </div>
      <div v-if="run.connection || run.cache" class="run-group">
        <h4>工具连接与缓存</h4>
        <p v-if="run.allowedTools?.length" class="run-note">本次 Skill 工具白名单：{{ run.allowedTools.join(" · ") }}</p>
        <div class="run-grid">
          <div v-if="run.connection"><span>连接创建 / 复用</span><strong>{{ run.connection.connections }} / {{ run.connection.reused }}</strong><small>请求 {{ run.connection.calls }} 次 · 清理待完成 {{ run.connection.cleanupPending ?? '—' }}</small></div>
          <div v-if="run.cache"><span>证据缓存</span><strong>{{ run.cache.enabled ? '已启用' : '已关闭' }}</strong><small>命中 {{ run.cache.hits }} · 合并 {{ run.cache.joins }} · 未命中 {{ run.cache.misses }}</small></div>
        </div>
      </div>
      <div v-if="run.toolReceipts?.length || run.receipts" class="run-group">
        <h4>工具调用明细 <small>{{ run.toolReceipts?.length ?? 0 }} 条</small></h4>
        <p v-if="['RUNNING', 'STOP_REQUESTED', 'INTERRUPTED'].includes(run.status)" class="run-note">以下为已持久化凭证，执行中或异常中断时可能不完整。</p>
        <details v-for="r in run.toolReceipts" :key="r.receiptId" class="receipt-row">
          <summary><span><small>#{{ r.sequence }} · {{ r.stage }}</small><strong>{{ r.toolName }}</strong></span><span class="receipt-meta"><span>{{ r.source }}</span><span :data-status="r.status">{{ r.status }}</span><span>{{ seconds(r.durationMs) }}</span></span></summary>
          <div class="receipt-detail"><span>Receipt ID <code>{{ r.receiptId }}</code></span><span>预算 {{ r.budgetUsed }} · {{ r.charged ? '已扣减' : '未扣减' }}</span><span v-if="r.evidenceCount != null">证据数 {{ r.evidenceCount }}</span><span v-if="r.reason">原因 {{ r.reason }}</span><span v-if="r.inputHash">输入指纹 <code :title="r.inputHash">{{ r.inputHash.slice(0,12) }}…</code></span><span v-if="r.outputHash">输出指纹 <code :title="r.outputHash">{{ r.outputHash.slice(0,12) }}…</code></span></div>
        </details>
        <p class="run-note" v-if="!run.toolReceipts?.length">暂无已提交的工具凭证。</p>
      </div>
    </div>
    </details>
  </section>
</template>
<script setup>
import { computed } from 'vue'
const props = defineProps({ run: Object, expanded: Boolean })
const statusLabel = computed(() => ({PENDING:'待启动',DISPATCHING:'正在启动',SUCCEEDED:'执行完成',FAILED:'执行失败',RUNNING:'运行中 / 待确认',INTERRUPTED:'异常中断',STOP_REQUESTED:'正在停止',CANCELLED:'已取消'})[props.run?.status] || props.run?.status || '状态未知')
const taskLabel = computed(() => ({PENDING:'尚未识别',VIDEO_RESEARCH:'视频研究',RESEARCH_MEMORY:'历史研究',TASK_MONITOR:'任务监控'})[props.run?.taskType] || '—')
const formatLifecycleTime = t => t && Number.isFinite(Date.parse(t)) ? new Date(t).toLocaleString('zh-CN',{hour12:false}) : '—'
const seconds = n => Number.isFinite(n) ? `${(n/1000).toFixed(2)}s` : '—'
const metrics = computed(() => {
  const r = props.run || {}; const values = [['工具预算',r.budget?.used,r.budget?.limit],['模型 Token 用量',r.usage?.totalTokens,r.usage?.tokenLimit],['耗时 / 执行时限',r.elapsedMs,r.durationLimitMs]]
  return values.filter(([,used,limit])=>Number.isFinite(used)&&Number.isFinite(limit)&&limit>0).map(([name,used,limit],i)=>({name,label:name.startsWith('耗时')?`${seconds(used)} / ${seconds(limit)}`:`${used} / ${limit}`,percent:Math.max(0,Math.min(100,used/limit*100))}))
})
</script>
<style scoped>
.run-inspector {margin:18px 0 0;border-top:1px solid #e7e3ee;padding:16px 0 0;min-width:0;color:#25283a;}
.run-inspector>summary {display:flex;align-items:center;justify-content:space-between;gap:12px;cursor:pointer;list-style:none;}
.run-inspector>summary::-webkit-details-marker {display:none}.run-inspector>summary:after {content:'⌄';color:#7467a8}.run-inspector[open]>summary:after{content:'⌃'}
.run-inspector summary strong{font-size:14px;font-weight:650;display:block;overflow-wrap:anywhere;}.run-inspector summary small{font-size:11px;display:block;margin:4px 0;color:#777487;}
.run-status {margin-left:auto;color:#696478;font-size:12px;white-space:nowrap;}
[data-status="SUCCEEDED"],[data-status="SUCCESS"]{color:#28745c}[data-status="FAILED"],[data-status="REJECTED"],[data-status="CANCELLED"]{color:#aa4747}
.run-content{margin-top:18px}.run-ident{display:flex;gap:10px;flex-wrap:wrap;align-items:center;font-size:10px;letter-spacing:.04em;color:#858093}.run-ident code{font-size:11px;color:#5d537c;overflow-wrap:anywhere;}
.run-overview,.run-grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:12px;}
.run-overview>div,.run-grid>div{border:1px solid #e9e5ef;border-radius:8px;padding:12px;min-width:0;display:flex;flex-direction:column;gap:4px;}
.run-overview span,.run-grid span{font-size:11px;color:#777487}.run-overview strong,.run-grid strong{font-size:15px;overflow-wrap:anywhere;color:#383049}.run-overview small,.run-grid small{font-size:11px;color:#777487;margin:0;overflow-wrap:anywhere;}
.run-group{margin-top:20px}.run-group h4{font-size:14px;margin:0 0 12px;font-weight:650}.run-group h4 small{font-weight:400;font-size:11px;color:#777487;display:inline;margin:0 0 0 8px;}
.budget-metric{margin:10px 0}.budget-metric>div:first-child{display:flex;justify-content:space-between;gap:10px;font-size:12px}.budget-metric strong{font-weight:600;font-variant-numeric:tabular-nums}.metric-track{height:5px;border-radius:5px;background:#eeeaf5;margin-top:5px;overflow:hidden}.metric-track i{display:block;background:#8a78bf;height:100%;border-radius:5px;}
.run-content .run-note{font-size:11px;color:#777487;line-height:1.6;margin:8px 0;}
.receipt-row{border-top:1px solid #ebe7f0;padding:8px 0!important;}.receipt-row summary{display:flex;align-items:center;gap:8px;justify-content:space-between;flex-wrap:wrap;cursor:pointer;}.receipt-row summary strong{font-size:12px;}.receipt-meta{display:flex;gap:8px;flex-wrap:wrap;font-size:10px;color:#6b647c}.receipt-detail{padding:10px 0;display:flex;flex-direction:column;gap:6px;font-size:11px;color:#66647a;overflow-wrap:anywhere;}.receipt-detail code{font-size:10px;}
@media(max-width:600px){.run-overview,.run-grid{grid-template-columns:1fr}}

.run-inspector{margin:12px 0 0;padding:14px 0 0;box-shadow:none}
.run-head{display:flex;align-items:center;justify-content:space-between;gap:10px;font-size:14px}
.run-key-metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:12px 0}
.run-key-metrics>div{padding:10px 12px;background:#f7f5fb;border-radius:9px;min-width:0}
.run-key-metrics span{display:block;font-size:12px;color:#777487;margin-bottom:5px}
.run-key-metrics strong{font-size:15px;color:#383049;overflow-wrap:anywhere}
.run-advanced>summary{cursor:pointer;color:#7561ad;font-size:13px;list-style:none;padding:10px 0;display:flex;justify-content:space-between;border-top:1px solid #eeeaf3}
.run-advanced>summary::-webkit-details-marker{display:none}.run-advanced>summary:after{content:'⌄'}.run-advanced[open]>summary:after{content:'⌃'}
.run-advanced .run-content{margin-top:8px}.run-content .run-note{font-size:12px}.run-group{border-top:1px solid #eeeaf3;padding-top:14px}
@media(max-width:480px){.run-key-metrics{grid-template-columns:1fr 1fr}.run-key-metrics>div:first-child{grid-column:1/-1}}
</style>
