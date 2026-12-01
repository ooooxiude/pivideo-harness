<template>
  <div class="answer-sections">
    <template v-if="view?.version === 1">
      <p v-if="view.format === 'fallback'" class="answer-notice">模型返回格式未通过校验。以下为原始回答，未核验的时间戳不提供跳转。</p>
      <section v-for="(section, i) in view.sections" v-show="section.items?.length" :key="i" class="answer-section">
        <h4>{{ section.title }}</h4>
        <ul v-if="view.format === 'structured'">
          <li v-for="(item,j) in section.items" :key="j">
            <span class="answer-text">{{ item.text }}</span>
            <span v-for="(citation,k) in item.citations" :key="k" class="answer-citation-wrap">
              <button v-if="validCitation(citation)" type="button" class="answer-citation" :title="citationTitle(citation)" @click="$emit('seek',citation.startMs)">{{ citationLabel(citation) }}</button>
              <small v-if="validCitation(citation)" class="citation-source">{{ sources[citation.source] || '证据' }}</small>
            </span>
          </li>
        </ul>
        <div v-else class="answer-fallback">{{ section.items?.[0]?.text }}</div>
      </section>
      <p v-if="!validDuration && hasCitations" class="answer-notice">视频时长尚未加载，时间戳等待校验。</p>
      <p v-if="view.droppedCitations || (validDuration && outOfBounds)" class="answer-notice">未匹配工具证据或超出视频范围的时间戳已隐藏。</p>
      <p v-if="missingCitations" class="answer-notice">部分结论没有可核验的时间引用，因此不显示时间戳。</p>
      <p v-if="view.kind === 'RESEARCH_MEMORY'" class="answer-notice">历史报告引用不代表本轮重新核验。<template v-if="view.historyWarning">原报告存在审核警告。</template><template v-if="view.historyTruncated">本次读取的报告内容已截断。</template></p>
    </template>
    <template v-else>
      <h4>回答内容</h4>
      <p class="answer-notice">当前服务未返回结构化回答。以下为兼容显示，不提供未经核验的时间戳跳转。</p>
      <div class="answer-fallback">{{ legacy }}</div>
    </template>
  </div>
</template>
<script setup>
import { computed } from 'vue'
import { boundedCitation, formatAnswerClock as clock } from './answerTimestamps.js'
const props = defineProps({ view: Object, legacy: String, durationMs: Number })
defineEmits(['seek'])
const sources = { SEARCH: '检索范围', CONTEXT: '原始片段', HISTORY: '历史引用' }
const validDuration = computed(() => Number.isFinite(props.durationMs) && props.durationMs > 0)
const allCitations = computed(() => (props.view?.sections || []).flatMap(s => (s.items || []).flatMap(x => x.citations || [])))
const hasCitations = computed(() => allCitations.value.length > 0)
const missingCitations = computed(() => props.view?.format === 'structured' && props.view?.kind !== 'TASK_MONITOR' && (props.view?.sections?.[1]?.items || []).some(x => !x.citations?.length))
const validCitation = c => boundedCitation(c, props.durationMs) !== null
const outOfBounds = computed(() => allCitations.value.some(c => !validCitation(c)))
function citationLabel(c) {
  const interval = boundedCitation(c, props.durationMs)
  if (!interval) return ''
  const start = clock(interval.startMs)
  const end = interval.endMs === null ? start : clock(interval.endMs)
  return start === end ? start : `${start}–${end}`
}
function citationTitle(c) {
  return `${sources[c.source] || '证据'} · 点击定位原视频${c.endMs > props.durationMs ? ' · 结束时间已限制在真实视频时长内' : ''}`
}
</script>
<style scoped>
.answer-section { margin: 20px 0; }
.answer-section h4,.answer-sections>h4 {font-size:16px;line-height:1.55;font-weight:650;color:var(--ui-text,#20243a);margin:0 0 12px;letter-spacing:0;}
.answer-section ul { padding:0 0 0 22px; margin:0; }
.answer-section li { margin:0 0 10px; font-size:15px; line-height:1.85; color:var(--ui-text,#20243a); overflow-wrap:anywhere; }
.answer-text { white-space:pre-wrap; }
.answer-citation-wrap { display:inline; }
.answer-citation { border:1px solid #ded9ef;background:#f1edf9;color:#6756a3;border-radius:5px;padding:1px 6px;cursor:pointer;font:inherit;font-size:12px;white-space:nowrap;margin:0 3px 0 6px; }
.answer-citation:hover { background:#e7e0f7; }
.answer-sections .citation-source {display:inline;font-size:11px;margin:0;color:#747187;white-space:nowrap;}
.answer-sections .answer-notice {border-left:2px solid #d5cbea;padding:7px 10px;background:#faf9fc;font-size:12px;color:#66647a;line-height:1.7;margin:10px 0;}
.answer-fallback {white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.85;font-size:15px;}
</style>
