<script setup>
import { onMounted, ref } from 'vue'
const emit = defineEmits(['close'])
const status = ref(null), checks = ref([]), busy = ref(''), message = ref('')
const form = ref({ baseURL: 'http://127.0.0.1:8000', backendRoot: '', modelBaseURL: '', modelID: '', backgroundConsumers: true, apiKey: '', clearApiKey: false })
const hasApiKey = ref(false), hasEnvironmentFile = ref(false), encryptionAvailable = ref(false)
async function call(action, body) {
  const reply = await window.pivideo.runtime({ protocolVersion: 1, action, ...(body === undefined ? {} : { body }) })
  if (!reply.ok) throw new Error(reply.error?.message || '操作未完成，请重试')
  return reply.data
}
function applySettings(data) {
  for (const key of ['baseURL', 'backendRoot', 'modelBaseURL', 'modelID', 'backgroundConsumers']) if (data[key] !== undefined) form.value[key] = data[key]
  hasApiKey.value = data.hasApiKey; encryptionAvailable.value = data.encryptionAvailable; hasEnvironmentFile.value = data.hasEnvironmentFile
  form.value.apiKey = ''; form.value.clearApiKey = false
}
async function refresh() {
  busy.value = 'status'; message.value = ''
  try { const [settings, current] = await Promise.all([call('readSettings'), call('status')]); applySettings(settings); status.value = current }
  catch (error) { message.value = error.message }
  finally { busy.value = '' }
}
async function operate(action) {
  if (busy.value) return
  busy.value = action; message.value = ''
  try {
    if (action === 'saveSettings') {
      const { backendRoot, ...editable } = form.value
      const settings = await call(action, editable)
      applySettings(settings)
      message.value = '设置已保存。模型配置在应用托管的后台下次启动时生效；保存没有发送模型请求。'
      window.dispatchEvent(new Event('desktop-settings-updated'))
    } else if (['chooseEnvironment', 'clearEnvironment'].includes(action)) {
      const result = await call(action)
      if (result.cancelled) message.value = '已取消选择'
      else { applySettings(result); message.value = '已更新后台环境配置引用；托管后台下次启动时生效。' }
    } else if (action === 'doctor') { const data = await call(action); checks.value = data.checks || []; message.value = data.ok ? '运行条件检查通过' : '部分运行条件未满足，见下方检查结果' }
    else status.value = await call(action)
  } catch (error) { message.value = error.message }
  finally { form.value.apiKey = ''; busy.value = '' }
}
onMounted(refresh)
</script>

<template>
  <div class="desktop-settings-shade" @click.self="emit('close')">
    <section class="desktop-settings" role="dialog" aria-modal="true" aria-label="桌面运行设置" @keydown.esc="emit('close')">
      <header><div><h2>桌面运行设置</h2><p>连接现有后台，或由应用启动本机后台。</p></div><button @click="emit('close')">关闭设置</button></header>
      <section aria-label="后台运行">
        <h3>后台运行</h3>
        <p role="status">{{ status ? ({ external: '已连接外部服务', owned: '应用托管服务', none: '尚未连接服务' }[status.ownership]) + ' · ' + ({ running: '运行中', stopped: '未运行', starting: '启动中', stopping: '停止中', failed: '启动失败' }[status.state] || status.state) : '正在检查…' }}</p>
        <p class="desktop-settings-note">{{ status?.message }}</p>
        <div class="desktop-settings-actions"><button :disabled="!!busy" @click="operate('start')">连接或启动后台</button><button :disabled="!!busy || status?.ownership !== 'owned'" @click="operate('stop')">停止应用后台</button><button :disabled="!!busy" @click="refresh">刷新状态</button><button :disabled="!!busy" @click="operate('doctor')">检查运行条件</button></div>
        <p class="desktop-settings-note">已有后台由原启动方式管理；关闭桌面只停止应用自己启动的进程。</p>
      </section>
      <form @submit.prevent="operate('saveSettings')">
        <h3>连接与模型</h3>
        <label>本机后台地址<input v-model="form.baseURL" placeholder="http://127.0.0.1:8000" required /></label>
        <p class="desktop-settings-note">后台程序：{{ form.backendRoot || '使用随安装包提供的后台' }}</p>
        <div class="desktop-settings-actions"><button type="button" :disabled="!!busy" @click="operate('chooseEnvironment')">选择后台 .env 配置</button><button type="button" :disabled="!!busy" @click="operate('clearEnvironment')">恢复默认配置引用</button></div>
        <p class="desktop-settings-note">{{ hasEnvironmentFile ? '已登记环境配置；数据库等凭据不会显示在页面。' : '未登记额外配置。开发版使用项目配置，安装版可选择现有 .env。' }}</p>
        <label>模型服务地址<input v-model="form.modelBaseURL" placeholder="留空沿用后台环境配置" /></label>
        <label>模型 ID<input v-model="form.modelID" placeholder="留空沿用后台环境配置" /></label>
        <label>模型 API Key<input v-model="form.apiKey" type="password" autocomplete="off" :placeholder="hasApiKey ? '已加密保存；留空保留' : '留空沿用后台环境配置'" /></label>
        <label class="desktop-settings-check"><input v-model="form.clearApiKey" type="checkbox" />清除桌面保存的 Key</label>
        <label class="desktop-settings-check"><input v-model="form.backgroundConsumers" type="checkbox" />托管后台启用视频分析消费者</label>
        <p class="desktop-settings-note">{{ encryptionAvailable ? 'Key 由 Windows 系统加密保护；保存 Key 时必须同时填写模型服务地址。' : '当前系统加密不可用，不能持久保存 Key。' }}保存后需重启应用托管后台；外部后台请通过原启动方式应用配置。</p>
        <button :disabled="!!busy" type="submit">保存桌面设置</button>
      </form>
      <p v-if="busy" role="status">{{ busy === 'doctor' ? '正在检查运行条件，请稍候…' : '正在处理…' }}</p>
      <p v-if="message" role="status" class="desktop-settings-message">{{ message }}</p>
      <ul v-if="checks.length" aria-label="运行条件检查结果"><li v-for="item in checks" :key="item.id"><strong>{{ item.name }}</strong><span>{{ item.status }}</span><p>{{ item.message }}</p></li></ul>
    </section>
  </div>
</template>

<style scoped>
.desktop-settings-shade { position: fixed; inset: 0; z-index: 10000; padding: 4vh 20px; background: #000b; display: flex; justify-content: center; }
.desktop-settings { width: min(760px, 100%); max-height: 92vh; overflow-y: auto; padding: 28px; color: #171717; border: 1px solid #d4d4d4; border-radius: 14px; background: #ffffff; box-shadow: 0 20px 80px #0008; }
header, .desktop-settings-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
header { margin-bottom: 25px; } h2 { font-size: 22px; } h3 { font-size: 16px; margin: 22px 0 12px; }
header p, .desktop-settings-note { font-size: 12px; line-height: 1.8; color: #737373; margin: 8px 0 14px; overflow-wrap: anywhere; }
button { padding: 9px 13px; border-radius: 6px; border: 1px solid #d4d4d4; background: #f5f5f5; color: #262626; cursor: pointer; }
button:disabled { opacity: .5; cursor: wait; } label { display: grid; gap: 7px; margin: 14px 0; font-size: 13px; }
input { width: 100%; border: 1px solid #d4d4d4; border-radius: 6px; color: #171717; background: #fafafa; padding: 11px; }
.desktop-settings-check { display: flex; align-items: center; gap: 9px; }.desktop-settings-check input { width: auto; }
.desktop-settings-message { margin: 16px 0; color: #92400e; font-size: 13px; line-height: 1.8; } ul { list-style: none; padding: 0; } li { padding: 12px 0; border-top: 1px solid #e5e5e5; font-size: 13px; } li span { margin-left: 12px; } li p { color: #737373; margin-top: 7px; }

button[type="submit"] { background: var(--ui-primary); color: var(--ui-primary-text); border-color: var(--ui-primary); }

/* V3: layered light theme */
.desktop-settings { border-color: var(--ui-border); } input { background: var(--ui-muted); border-color: var(--ui-border); } li { border-color: var(--ui-border); }

/* V4 */
.desktop-settings { box-shadow: 0 16px 48px #18233430; }
</style>
