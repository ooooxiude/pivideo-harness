<script setup>
import { ref } from 'vue'
import DesktopBackend from './DesktopBackend.vue'

const activePage = ref('workspace')
const healthBusy = ref(false)
const healthMessage = ref('尚未检查桌面连接')

async function checkDesktopConnection() {
  if (healthBusy.value) return
  healthBusy.value = true
  healthMessage.value = '正在检查桌面连接…'
  try {
    const response = await window.pivideo?.healthCheck({ protocolVersion: 1 })
    healthMessage.value = response?.ok ? '桌面连接正常' : (response?.error?.message || '桌面连接暂不可用，请重试')
  } catch {
    healthMessage.value = '桌面连接暂不可用，请重试'
  } finally { healthBusy.value = false }
}
</script>

<template>
  <div class="desktop-shell">
    <aside class="desktop-sidebar">
      <div class="desktop-brand"><svg class="brand-play" width="26" height="26" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11" fill="currentColor"/><path d="M9 7.5 17 12 9 16.5Z" fill="white"/></svg><span>PIVideo · Harness</span></div>
      <p class="desktop-caption">长视频知识助手</p>
      <nav aria-label="主导航">
        <button :aria-current="activePage === 'workspace' ? 'page' : undefined" @click="activePage = 'workspace'">工作台</button>
        <button :aria-current="activePage === 'guide' ? 'page' : undefined" @click="activePage = 'guide'">使用指南</button>
      </nav>
      <p class="desktop-platform">Windows x64 · Electron</p>
    </aside>
    <main class="desktop-content">
      <template v-if="activePage === 'workspace'">
        <header class="desktop-header">
          <div><p class="desktop-eyebrow">你的学习与研究空间</p><h1>视频工作台</h1></div>
          <span class="desktop-badge" role="status">桌面预览</span>
        </header>
        <section class="desktop-health" aria-label="桌面连接检查">
          <div>
            <p role="status" aria-live="polite">{{ healthMessage }}</p>
            <small>此检查仅验证桌面连接，后台状态见下方。</small>
          </div>
          <button type="button" :disabled="healthBusy" @click="checkDesktopConnection">{{ healthBusy ? '检查中…' : '检查桌面连接' }}</button>
        </section>
        <DesktopBackend />
        <section class="desktop-card" aria-labelledby="welcome-title">
          <span class="desktop-mark" aria-hidden="true">▶</span>
          <h2 id="welcome-title">从一个视频开始</h2>
          <p>整理长视频中的要点，保留证据，逐步建立自己的知识库。</p>
          <button class="desktop-primary" disabled>导入视频</button>
          <p class="desktop-note">上方可读取已有视频和分析结果；桌面导入与新分析提交尚未接入。</p>
        </section>
      </template>
      <template v-else>
        <header class="desktop-header"><div><p class="desktop-eyebrow">开始之前</p><h1>使用指南</h1></div></header>
        <section class="desktop-card desktop-guide">
          <h2>当前可以做什么</h2>
          <p>在左侧切换页面；拖动、缩放窗口；通过右上角关闭按钮退出应用。</p>
          <h2>视频功能将逐步接入</h2>
          <p>已有后台连接、账号登录、视频列表和已有分析读取。点击视频的“查看已有分析”，填写原目标和实际模式后读取状态与结果；当前入口不提交新分析。</p>
          <h2>可以继续扩展</h2>
          <p>笔记、检索与报告等功能可以随新版本增加。现有网页端仍可独立使用。</p>
        </section>
      </template>
    </main>
  </div>
</template>

<style>
body { background: #fafafa; color: #171717; font-family: 'Segoe UI', 'Microsoft YaHei', sans-serif; }
* { box-sizing: border-box; }
.desktop-shell { min-height: 100vh; display: grid; grid-template-columns: 230px 1fr; }
.desktop-sidebar { padding: 34px 22px 24px; background: #ffffff; border-right: 1px solid #e5e5e5; display: flex; flex-direction: column; }
.desktop-brand { font-size: 20px; font-weight: 650; letter-spacing: -.5px; }
.desktop-caption, .desktop-platform { color: #737373; font-size: 13px; }
.desktop-sidebar nav { display: grid; gap: 8px; margin-top: 38px; }
.desktop-sidebar button { border: 0; border-radius: 7px; padding: 13px 16px; color: #404040; background: transparent; text-align: left; cursor: pointer; }
.desktop-sidebar button:hover { background: #f5f5f5; }
.desktop-sidebar button[aria-current='page'] { background: #eeeeee; color: #262626; }
.desktop-platform { margin-top: auto; padding-top: 40px; }
.desktop-content { padding: 44px 48px; max-width: 1250px; width: 100%; }
.desktop-header { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 36px; }
.desktop-eyebrow { font-size: 13px; color: #737373; margin: 0 0 10px; }
.desktop-header h1 { font-size: 28px; font-weight: 600; margin: 0; }
.desktop-badge { color: #737373; border: 1px solid #d4d4d4; padding: 7px 12px; border-radius: 20px; font-size: 12px; }
.desktop-health { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 20px; padding: 18px 22px; border: 1px solid #e5e5e5; border-radius: 10px; }
.desktop-health p { margin: 0 0 7px; font-size: 14px; }
.desktop-health small { color: #737373; font-size: 12px; }
.desktop-health button { padding: 10px 16px; border: 1px solid #d4d4d4; border-radius: 7px; background: #f5f5f5; color: #262626; cursor: pointer; white-space: nowrap; }
.desktop-health button:disabled { cursor: wait; opacity: .55; }
.desktop-card { border: 1px solid #e5e5e5; background: #ffffff; border-radius: 12px; padding: 52px 34px; text-align: center; }
.desktop-mark { display: inline-grid; place-items: center; width: 64px; height: 64px; background: #f5f5f5; color: #262626; border-radius: 16px; font-size: 25px; }
.desktop-card h2 { font-weight: 550; font-size: 20px; margin-top: 26px; }
.desktop-card p { color: #737373; font-size: 14px; line-height: 1.9; }
.desktop-primary { background: #262626; color: #ffffff; border: 0; border-radius: 7px; margin: 22px 0 10px; padding: 12px 30px; }
.desktop-primary:disabled { opacity: .5; cursor: not-allowed; }
.desktop-card .desktop-note { font-size: 12px; color: #737373; }
.desktop-guide { text-align: left; padding: 20px 34px 30px; }
@media (max-width: 900px) { .desktop-shell { grid-template-columns: 190px 1fr; } .desktop-content { padding: 36px 28px; } }
.desktop-brand { display: flex; align-items: center; gap: 8px; font-size: 16px; }
.desktop-brand .brand-play { flex-shrink: 0; }
.desktop-primary { cursor: pointer; }

.desktop-primary { background: var(--ui-primary); color: var(--ui-primary-text); }
.desktop-primary:disabled { background: #e4e4e7; color: #71717a; opacity: 1; }

/* V3: layered light theme */
body, .desktop-shell { background: var(--ui-bg); }.desktop-sidebar { background: var(--ui-panel); border-color: var(--ui-divider); }.desktop-sidebar button[aria-current='page'] { background: var(--ui-primary); color: #fff; }.desktop-card, .desktop-health { background: var(--ui-surface); border-color: var(--ui-border); box-shadow: var(--ui-shadow); }.desktop-mark { background: var(--ui-primary-soft); color: var(--ui-primary); }

/* V4 */
.desktop-card, .desktop-health { border-radius: 12px; } .desktop-sidebar { background: #fff; }
</style>
