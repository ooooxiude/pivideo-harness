<script setup>
import { ref, watch, onBeforeUnmount } from 'vue'

const props = defineProps({ media: { type: Object, required: true } })
const emit = defineEmits(['auth-required', 'close'])
const goal = ref('理解视频核心内容，提炼关键结论，并给出带时间戳的证据和可执行建议')
const mode = ref('GENERAL')
const busy = ref(false)
const data = ref(null)
const error = ref('')
const saving = ref(false)
const saveMessage = ref('')
let revision = 0
const stateLabels = { NOT_STARTED: '尚未开始', QUEUED: '已排队', PROCESSING: '处理中', COMPLETED: '已完成', FAILED: '失败' }
const modeLabels = { GENERAL: '通用', LEARNING: '学习', REVIEW: '审查', CREATION: '创作' }

function clear() { revision += 1; data.value = null; error.value = ''; busy.value = false; saveMessage.value = '' }
watch([goal, mode, () => props.media.id], clear, { flush: 'sync' })
onBeforeUnmount(clear)

async function readResult() {
  if (busy.value) return
  clear()
  if (!goal.value.trim() || goal.value.length > 500) { error.value = '请填写原分析目标，最多 500 字'; return }
  const version = revision
  const query = { protocolVersion: 1, mediaId: props.media.id, goal: goal.value, mode: mode.value }
  busy.value = true
  try {
    const response = await window.pivideo.analysisStatus(query)
    if (version !== revision) return
    if (response.ok) data.value = response.data
    else {
      error.value = response.error.message
      if (response.error.code === 'AUTH_REQUIRED') emit('auth-required')
    }
  } catch { if (version === revision) error.value = '桌面连接暂不可用，请重试' }
  finally { if (version === revision) busy.value = false }
}

async function saveResult() {
  if (saving.value || data.value?.state !== 'COMPLETED') return
  const version = revision
  const current = data.value
  saving.value = true; saveMessage.value = ''
  try {
    const response = await window.pivideo.saveAnalysis({ protocolVersion: 1, mediaId: current.mediaId, goal: current.goal, mode: current.mode })
    if (version !== revision) return
    saveMessage.value = response.ok ? (response.data.status === 'saved' ? `已保存：${response.data.filename}` : '已取消保存') : response.error.message
    if (!response.ok && response.error.code === 'AUTH_REQUIRED') emit('auth-required')
  } catch { if (version === revision) saveMessage.value = '桌面连接暂不可用，请重试' }
  finally { saving.value = false }
}
</script>

<template>
  <section class="result-panel" aria-label="已有分析结果">
    <div class="result-heading"><h2>{{ media.filename }} · 已有分析</h2><button @click="emit('close')">关闭结果</button></div>
    <p class="result-caption">填写原任务的目标和模式。这里只读取已有状态与结果；若原任务使用自动模式，请选择当时实际采用的模式。</p>
    <form @submit.prevent="readResult">
      <label>原分析目标<textarea v-model="goal" maxlength="500" rows="3" required /></label>
      <div class="result-controls"><label>原分析模式<select v-model="mode" aria-label="原分析模式"><option v-for="(label, value) in modeLabels" :key="value" :value="value">{{ label }}</option></select></label><button type="submit" :disabled="busy">{{ busy ? '读取中…' : '读取已有结果' }}</button></div>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
    <div v-if="data" class="result-content">
      <p class="result-identity">视频 #{{ data.mediaId }} · {{ modeLabels[data.mode] }} · 目标：{{ data.goal }}</p>
      <p role="status">{{ stateLabels[data.state] }}</p>
      <p class="result-message">{{ data.message }}</p>
      <button v-if="data.state === 'COMPLETED' && data.result?.trim()" :disabled="saving" @click="saveResult">{{ saving ? '等待保存或取消…' : '保存 Markdown' }}</button>
      <p v-if="data.state === 'NOT_STARTED'" class="result-caption">该目标和模式下没有可读取的任务；请核对原任务条件。这里不会自动创建分析。</p>
      <pre v-if="data.result !== null">{{ data.result }}</pre>
    </div>
    <p v-if="saveMessage" role="status" class="result-message">{{ saveMessage }}</p>
  </section>
</template>

<style scoped>
.result-panel { border-top: 1px solid #d4d4d4; margin-top: 24px; padding-top: 22px; }
.result-heading, .result-controls { display: flex; justify-content: space-between; align-items: end; gap: 16px; }
h2 { font-size: 17px; font-weight: 550; margin: 0; overflow-wrap: anywhere; }
.result-caption, .result-identity { color: #737373; font-size: 12px; line-height: 1.8; overflow-wrap: anywhere; }
label { display: grid; gap: 8px; font-size: 13px; color: #404040; }
textarea, select { padding: 10px; color: #171717; background: #fafafa; border: 1px solid #d4d4d4; border-radius: 6px; font: inherit; }
textarea { width: 100%; resize: vertical; }
.result-controls { margin-top: 12px; }
button { padding: 10px 16px; color: #262626; background: #f5f5f5; border: 1px solid #d4d4d4; border-radius: 7px; cursor: pointer; white-space: nowrap; }
button:disabled { opacity: .5; cursor: wait; }
.result-message, [role=alert] { color: #92400e; font-size: 13px; line-height: 1.8; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; padding: 18px; border: 1px solid #e5e5e5; border-radius: 8px; background: #fafafa; font: 13px/1.9 'Segoe UI', 'Microsoft YaHei', sans-serif; }

.result-controls button[type="submit"] { background: var(--ui-primary); color: var(--ui-primary-text); border-color: var(--ui-primary); }

/* V3: layered light theme */
.result-panel { border-color: var(--ui-divider); } textarea, select, pre { background: var(--ui-muted); border-color: var(--ui-border); }

/* V4 */
.result-panel { background: #fff; border: 1px solid var(--ui-border); border-radius: 12px; padding: 18px; }
</style>
