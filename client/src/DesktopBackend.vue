<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import DesktopResult from './DesktopResult.vue'

const status = ref('尚未连接后台')
const checking = ref(false)
const user = ref(null)
const username = ref('')
const password = ref('')
const authBusy = ref(false)
const listing = ref(false)
const items = ref([])
const message = ref('')
const listLoaded = ref(false)
const selected = ref(null)
let epoch = 0
const request = { protocolVersion: 1 }

async function invoke(method, payload = request) {
  try {
    if (typeof window.pivideo?.[method] !== 'function') throw new Error()
    return await window.pivideo[method](payload)
  } catch { return { ok: false, error: { code: 'BRIDGE_UNAVAILABLE', message: '桌面连接暂不可用，请重试' } } }
}

async function refreshStatus() {
  if (checking.value) return
  checking.value = true
  const version = epoch
  const response = await invoke('backendStatus')
  if (version === epoch) {
    status.value = response.ok ? ({ ready: '后台已连接，账号与视频列表服务就绪', not_ready: '后台在线，业务依赖尚未就绪', unknown: '后台在线，业务就绪状态未验证' }[response.data.readiness]) : response.error.message
    if (response.ok) {
      const nextUser = response.data.user
      if (user.value?.id !== nextUser?.id) {
        epoch += 1
        items.value = []; listLoaded.value = false; listing.value = false; selected.value = null
      }
      user.value = nextUser
      if (nextUser) {
        username.value = nextUser.username
        if (!listLoaded.value) await refreshLibrary()
      }
    }
  }
  checking.value = false
}

async function refreshLibrary() {
  if (!user.value || listing.value) return
  const version = epoch
  listing.value = true
  const response = await invoke('listMedia')
  if (version !== epoch) return
  listing.value = false
  if (response.ok) {
    items.value = response.data.items
    if (selected.value && !items.value.some(item => item.id === selected.value.id)) selected.value = null
    listLoaded.value = true
    message.value = ''
  } else {
    items.value = []
    selected.value = null
    listLoaded.value = false
    message.value = response.error.message
    if (response.error.code === 'AUTH_REQUIRED') { user.value = null; epoch += 1 }
  }
}

async function login() {
  if (authBusy.value) return
  const version = ++epoch
  authBusy.value = true
  items.value = []; listLoaded.value = false; message.value = ''; selected.value = null
  const credentials = { protocolVersion: 1, username: username.value, password: password.value }
  password.value = ''
  const response = await invoke('login', credentials)
  credentials.password = ''
  if (version !== epoch) return
  authBusy.value = false
  if (!response.ok) { message.value = response.error.message; user.value = null; return }
  user.value = response.data.user
  await refreshLibrary()
}

async function logout() {
  epoch += 1
  user.value = null; items.value = []; listLoaded.value = false; listing.value = false; password.value = ''; selected.value = null
  authBusy.value = true
  const response = await invoke('logout')
  authBusy.value = false
  message.value = response.ok ? (response.data.revocation === 'confirmed' ? '已退出登录' : '已在本机退出，后台会话撤销未确认') : '已在本机退出，请稍后确认后台会话状态'
}

function authRequired() {
  epoch += 1
  user.value = null; items.value = []; selected.value = null; listLoaded.value = false; listing.value = false
  message.value = '请重新登录'
}

onMounted(refreshStatus)
onBeforeUnmount(() => { epoch += 1; password.value = '' })
</script>

<template>
  <section class="backend-panel" aria-label="后台与账号">
    <div class="backend-status"><p role="status">{{ status }}</p><button :disabled="checking" @click="refreshStatus">{{ checking ? '连接中…' : '重新连接后台' }}</button></div>
    <p class="backend-caption">读取现有后台账号、视频资料与已有分析。此入口暂不提交新分析。</p>
    <form v-if="!user" class="backend-login" @submit.prevent="login">
      <label>账号<input v-model="username" autocomplete="username" maxlength="32" :disabled="authBusy" required /></label>
      <label>密码<input v-model="password" type="password" autocomplete="current-password" maxlength="128" :disabled="authBusy" required /></label>
      <button :disabled="authBusy" type="submit">{{ authBusy ? '登录中…' : '登录后台' }}</button>
    </form>
    <div v-else class="backend-account"><span>已登录：{{ user.nickname || user.username }}</span><div><button :disabled="listing || authBusy" @click="refreshLibrary">刷新视频列表</button><button :disabled="authBusy" @click="logout">退出登录</button></div></div>
    <p v-if="message" role="alert" class="backend-message">{{ message }}</p>
    <p v-if="listing" role="status">正在读取视频列表…</p>
    <p v-else-if="user && listLoaded && !items.length">当前账号暂无视频，可在原有网页端导入后刷新。</p>
    <div v-if="user && items.length" class="backend-library">
      <h2>我的视频（{{ items.length }}）</h2>
      <ul><li v-for="item in items" :key="item.id"><strong>{{ item.filename }}</strong><span>{{ item.status }}</span><time>{{ item.uploadTime.replace('T', ' ') }}</time><button @click="selected = item">查看已有分析</button></li></ul>
    </div>
    <DesktopResult v-if="user && selected" :key="`${user.id}:${selected.id}`" :media="selected" @auth-required="authRequired" @close="selected = null" />
  </section>
</template>

<style scoped>
.backend-panel { padding: 22px; margin-bottom: 22px; border: 1px solid #e5e5e5; border-radius: 10px; background: #ffffff; }
.backend-status, .backend-account { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.backend-status p { margin: 0; font-size: 14px; }
.backend-caption { color: #737373; font-size: 12px; line-height: 1.8; }
button { padding: 10px 16px; background: #f5f5f5; color: #262626; border: 1px solid #d4d4d4; border-radius: 7px; cursor: pointer; white-space: nowrap; }
button:disabled { opacity: .5; cursor: wait; }
.backend-login { display: flex; align-items: end; gap: 12px; flex-wrap: wrap; margin-top: 18px; }
label { display: grid; gap: 6px; font-size: 12px; color: #404040; }
input { width: 175px; padding: 10px; background: #fafafa; border: 1px solid #d4d4d4; border-radius: 6px; color: #171717; }
.backend-account div { display: flex; gap: 10px; }
.backend-message { color: #92400e; font-size: 13px; }
.backend-library h2 { margin-top: 24px; font-size: 18px; }
ul { padding: 0; list-style: none; }
li { display: grid; grid-template-columns: 1fr auto; gap: 8px 18px; padding: 14px 0; border-top: 1px solid #e5e5e5; }
li strong { overflow-wrap: anywhere; font-weight: 500; }
li span, time { font-size: 12px; color: #737373; }
time { grid-column: 1 / -1; }

.backend-login button[type="submit"] { background: var(--ui-primary); color: var(--ui-primary-text); border-color: var(--ui-primary); }

/* V3: layered light theme */
.backend-panel { border-color: var(--ui-border); box-shadow: var(--ui-shadow); } input { background: var(--ui-muted); border-color: var(--ui-border); } li { border-color: var(--ui-border); }

/* V4 */
.backend-panel { border-radius: 12px; }
</style>
