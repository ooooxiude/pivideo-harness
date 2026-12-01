<template>
  <section class="history-page unified-page" aria-label="分析历史记录">
    <div class="resource-page-heading">
      <div class="resource-page-copy"><span class="resource-eyebrow">RESEARCH HISTORY</span><h1>历史记录</h1><p>回顾已保存的研究成果，随时查阅报告与核验状态。</p></div>
      <button v-if="selected" class="history-text-action" type="button" @click="back()">← 返回记录列表</button>
      <svg class="page-illustration" viewBox="0 0 110 90" aria-hidden="true"><circle cx="55" cy="44" r="41" fill="#f0edf9"/><rect x="28" y="12" width="58" height="62" rx="7" fill="#ded8f3" transform="rotate(9 57 43)"/><rect x="18" y="19" width="58" height="62" rx="7" fill="#fff" stroke="#bcb1df" stroke-width="1.5"/><path d="M29 32h34m-34 10h34m-34 10h23m-23 10h20" stroke="#d1c8e8" stroke-width="3" stroke-linecap="round"/><circle cx="77" cy="62" r="17" fill="#c9bdec" stroke="#fff" stroke-width="3"/><path d="M77 51v11l7 4" fill="none" stroke="#7562b3" stroke-width="2.5" stroke-linecap="round"/><path d="M94 10v8m-4-4h8" stroke="#b5a9de" stroke-width="1.5"/></svg>
    </div>

    <template v-if="!selected">
      <div class="history-toolbar">
        <div><h2>已保存报告</h2><p>按最近更新时间排序 · 已加载 {{ items.length }} 份</p></div>
        <button type="button" :disabled="loading" @click="load()">刷新记录</button>
      </div>
      <p v-if="error" class="history-error" role="alert">{{ error }} <button type="button" :disabled="loading" @click="load()">重试</button></p>
      <p v-if="loading && !items.length" role="status">正在加载历史分析…</p>
      <div v-else-if="!items.length && !error" class="history-empty">
        <h2>还没有保存的分析</h2><p>回到主页，选择视频并让 Pi Agent 完成一次分析，之后就可以在这里查看。</p>
      </div>
      <div v-if="items.length" class="history-list-label"><span>研究报告</span><span>查看详情</span></div>
      <div class="history-list">
        <button v-for="item in items" :key="`${item.mediaId}:${item.digest}`" type="button" class="history-card" @click="open(item)">
          <svg class="history-row-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8m-8 4h5"/></svg>
          <div class="history-row-copy">
            <h2>{{ item.title }}</h2>
            <p class="history-goal">{{ item.goal || item.error }}</p>
            <div class="history-row-meta"><span>{{ item.filename }}</span><span>{{ modeLabel(item.mode) }}</span><time>{{ formatTime(item.updatedAt) }}</time><span :class="['history-review', !item.available ? 'unavailable' : item.warning ? 'warning' : 'passed']">{{ !item.available ? '读取异常' : item.warning ? '部分结论待核验' : '历史审核已通过' }}</span></div>
          </div>
          <span class="history-row-arrow" aria-hidden="true">→</span>
        </button>
      </div>
      <button v-if="hasMore" class="history-more" type="button" :disabled="loading" @click="load(true)">{{ loading ? '正在加载…' : '加载更多' }}</button>
    </template>
    <article v-else class="history-detail">
      <p class="history-detail-meta">{{ selected.filename }} · {{ modeLabel(selected.mode) }} · 更新于 {{ formatTime(selected.updatedAt) }}</p>
      <h2>{{ selected.title }}</h2>
      <div class="history-question"><span>当时的分析目标</span><p>{{ selected.goal || '未能读取' }}</p></div>
      <p v-if="detailLoading" role="status">正在读取已保存的分析…</p>
      <p v-else-if="detailError" class="history-error" role="alert">{{ detailError }} <button type="button" @click="open(selected)">重新读取</button></p>
      <div v-else class="history-markdown" v-html="savedMarkdown(selected.content)"></div>
    </article>
  </section>
</template>

<script setup>
import { onMounted, onUnmounted } from 'vue'
import { useAnalysisHistory } from './useAnalysisHistory.js'
import { renderMarkdown } from './markdown.js'
defineEmits(['close'])
const props = defineProps({ initialItem: { type: Object, default: null } })
const { items, loading, error, hasMore, selected, detailLoading, detailError, load, open, back, dispose } = useAnalysisHistory()
const modeLabel = mode => ({ GENERAL: '通用分析', LEARNING: '学习分析', REVIEW: '观点审查', CREATION: '创作分析' })[mode] || '已保存分析'
const formatTime = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '时间未知'
// This read-only reader has no player; keep timestamps as text rather than dead seek links.
const savedMarkdown = content => {
  const template = document.createElement('template')
  template.innerHTML = renderMarkdown(content)
  template.content.querySelectorAll('a[href^="#video-t="]').forEach(anchor => anchor.replaceWith(document.createTextNode(anchor.textContent)))
  return template.innerHTML
}
onMounted(() => {
  load()
  if (props.initialItem) open(props.initialItem)
})
onUnmounted(dispose)
</script>

<style scoped>
.history-page { max-width: 1000px; margin: 32px auto 80px; color: var(--text-main); }
.history-heading,.history-toolbar,.history-card-top,.history-card-bottom { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.history-heading h1 { font-size: 32px; margin: 6px 0 16px; }
.history-eyebrow { color: var(--accent-lime); letter-spacing: .16em; font-size: 12px; }
.history-page button { font: inherit; cursor: pointer; color: var(--text-main); background: transparent; border: 1px solid var(--border-tech); border-radius: 8px; padding: 10px 16px; }
.history-page button:hover { border-color: var(--accent-lime); }
.history-page button:focus-visible { outline: 2px solid var(--accent-lime); outline-offset: 3px; }
.history-page button:disabled { opacity: .5; cursor: wait; }
.history-note,.history-toolbar,.history-detail-meta { color: var(--text-sub); font-size: 13px; line-height: 1.7; }
.history-note { margin-bottom: 28px; }
.history-toolbar { margin-bottom: 16px; }
.history-list { display: grid; gap: 14px; }
.history-page .history-card { display: block; width: 100%; text-align: left; padding: 24px; background: #ffffff; }
.history-card-top { color: var(--text-sub); font-size: 12px; }
.history-card-top > span { color: var(--accent-lime); }
.history-card h2 { font-size: 19px; margin: 16px 0 10px; overflow-wrap: anywhere; }
.history-goal { color: #404040; font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.history-card-bottom { border-top: 1px solid var(--border-tech); padding-top: 16px; margin-top: 18px; font-size: 12px; color: var(--text-sub); }
.history-card-bottom span:first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.history-card-bottom span:last-child { flex-shrink: 0; color: var(--accent-lime); }
.history-empty { padding: 60px 20px; text-align: center; border: 1px dashed var(--border-tech); color: var(--text-sub); }
.history-empty h2 { color: var(--text-main); font-size: 20px; }
.history-error { color: #b91c1c; line-height: 1.8; }
.history-more { display: block; margin: 24px auto; }
.history-detail { padding: 28px; border: 1px solid var(--border-tech); border-radius: 12px; }
.history-question { padding: 18px; margin: 24px 0; background: rgba(38, 38, 38, 0.04); border-left: 2px solid var(--accent-lime); overflow-wrap: anywhere; }
.history-question span { font-size: 12px; color: var(--text-sub); }
.history-question p { margin-top: 10px; line-height: 1.7; white-space: pre-wrap; }
.history-markdown { line-height: 1.85; overflow-wrap: anywhere; }
.history-markdown :deep(h2),.history-markdown :deep(h3) { color: var(--accent-lime); margin: 24px 0 12px; }
.history-markdown :deep(ul),.history-markdown :deep(ol) { padding-left: 24px; }
.history-markdown :deep(p) { margin-bottom: 14px; }
.history-markdown :deep(a) { color: var(--accent-lime); }
.history-markdown :deep(pre),.history-markdown :deep(table) { max-width: 100%; overflow-x: auto; display: block; }
@media (max-width: 600px) { .history-page { margin-top: 20px; } .history-page .history-card,.history-detail { padding: 18px; } .history-card-top,.history-card-bottom { flex-wrap: wrap; gap: 8px; } .history-heading h1 { font-size: 26px; } }

.history-page .history-card:hover { border-color: var(--ui-primary); }
.history-card-bottom span:last-child { color: var(--ui-primary); }

/* V3: layered light theme */
.history-page .history-card, .history-detail { background: var(--ui-surface); border-color: var(--ui-border); box-shadow: var(--ui-shadow); }.history-question { background: var(--ui-primary-soft); border-left-color: var(--ui-primary); }.history-page button { background: var(--ui-surface); }

/* V4 */
.history-heading { background: #fff; border: 1px solid var(--ui-border); border-radius: 12px; padding: 18px; } .history-page .history-card { border-radius: 10px; }
/* Shared page geometry; history uses the same shell as library and research. */
.history-page.unified-page {font-family:var(--ui-font);color:var(--ui-text);}
.history-heading {background:transparent;border:0;border-bottom:1px solid var(--ui-divider);border-radius:0;padding:0 0 20px;margin:0 0 20px;align-items:center;}
.history-heading h1 {font-size:var(--page-title-size);font-weight:700;line-height:1.3;margin:0;letter-spacing:-.025em;}
.history-note {font-size:1rem;margin:8px 0 0;color:var(--ui-secondary);}
.history-toolbar {font-size:1rem;margin:0 0 16px;}
.history-page button {min-height:48px;padding:12px 20px;font-size:1rem;border-radius:12px;border-color:var(--ui-border);}
.history-page .history-card {min-height:var(--page-row-height);padding:20px 24px;border-radius:14px;background:#faf9fd;box-shadow:none;}
.history-card h2 {font-size:1.15rem;line-height:1.4;margin:10px 0 8px;}
.history-card-top,.history-card-bottom {font-size:.9rem;}
.history-goal {font-size:1rem;}
.history-detail {padding:24px;border-radius:14px;box-shadow:none;}
@media(max-width:780px){.history-heading{flex-wrap:wrap}.history-page .history-card{padding:16px}.history-note{font-size:.9rem}.history-page button{padding:10px 14px;}}

.history-markdown {font-size:15px;line-height:1.8;}
.history-markdown :deep(h1) {font-size:18px;font-weight:600;line-height:1.5;margin:18px 0 10px;}
.history-markdown :deep(h2) {font-size:17px;font-weight:600;line-height:1.5;margin:18px 0 10px;}
.history-markdown :deep(h3) {font-size:16px;font-weight:600;line-height:1.5;margin:18px 0 10px;}
.history-markdown :deep(strong) {font-weight:600;}
.history-markdown :deep(td),.history-markdown :deep(th) {padding:8px 10px;border:1px solid var(--ui-border);min-width:90px;}

/* V3.16 shared resource-page visual system */
.resource-page-heading { display:flex; align-items:center; justify-content:space-between; gap:24px; padding:0 0 24px; margin:0 0 24px; border-bottom:1px solid #e8e7ed; }
.resource-page-copy { min-width:0; }
.resource-eyebrow { display:block; font-size:12px; font-weight:600; letter-spacing:.11em; color:#756bb5; margin:0 0 8px; }
.resource-page-heading .resource-page-copy h1 { font-size:var(--page-title-size, clamp(24.8px,2.5vw,32px)); font-weight:700; line-height:1.3; letter-spacing:-.025em; color:#202238; margin:0 0 8px; }
.resource-page-heading .resource-page-copy p { font-size:15px; line-height:1.7; font-weight:400; color:#64748b; margin:0; }
.page-illustration { width:112px; height:92px; flex:0 0 auto; }
@media(max-width:600px){.resource-page-heading{gap:12px;padding-bottom:18px;margin-bottom:18px}.page-illustration{width:68px;height:60px}.resource-page-heading .resource-page-copy p{font-size:14px}}

.history-page.unified-page { max-width:none; margin:0; color:#202a3b; }
.history-toolbar h2 { font-size:20px; font-weight:600; margin:0; color:#202a3b; }
.history-toolbar p { font-size:13px; margin:5px 0 0; color:#64748b; }
.history-page .history-toolbar button,.history-page .history-text-action,.history-page .history-more { background:transparent; border:0; box-shadow:none; color:#65539c; font-size:15px; text-decoration:none; padding:10px 0; }
.history-list-label { display:flex; justify-content:space-between; background:#f7f7fa; color:#64748b; font-size:13px; padding:10px 14px; border-radius:6px; }
.history-list { display:block; }
.history-page .history-card,.history-page .history-card:hover { display:flex; align-items:center; gap:14px; width:100%; min-height:76px; padding:16px 0; background:transparent; border:0; border-bottom:1px solid #e8e9ee; border-radius:0; box-shadow:none; text-decoration:none; }
.history-page .history-card:hover { background:#f8f7fb; }
.history-page .history-card:last-child { border-bottom:0; }
.history-row-icon { width:26px; height:26px; color:#64748b; flex-shrink:0; }
.history-row-copy { flex:1; min-width:0; }
.history-page .history-card h2 { font-size:17px; font-weight:600; line-height:1.5; margin:0 0 4px; color:#202a3b; }
.history-goal { font-size:14px; color:#64748b; margin:4px 0 8px; -webkit-line-clamp:2; }
.history-row-meta { display:flex; align-items:center; flex-wrap:wrap; gap:6px 14px; font-size:13px; color:#64748b; overflow-wrap:anywhere; }
.history-review::before { content:''; display:inline-block; width:6px; height:6px; border-radius:50%; background:currentColor; margin-right:6px; vertical-align:middle; }
.history-review.passed { color:#278464; }.history-review.warning { color:#9a661f; }.history-review.unavailable { color:#b91c1c; }
.history-row-arrow { font-size:22px; color:#65539c; flex-shrink:0; }
.history-detail { border:0; border-radius:0; padding:0; background:transparent; box-shadow:none; }
.history-detail>h2 { font-size:22px; font-weight:600; margin:12px 0; }
.history-page button:focus-visible { outline:2px solid #8b79bd; outline-offset:3px; }
@media(max-width:600px){.history-page .history-card{gap:10px;padding:14px 0}.history-row-meta{gap:5px 10px}.history-page .history-text-action{font-size:13px;white-space:nowrap}.resource-page-heading:has(.history-text-action) .page-illustration{display:none}}

</style>
