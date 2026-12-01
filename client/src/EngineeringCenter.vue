<template>
  <section class="eng-page" :class="`eng-theme-${page}`">
    <header class="eng-header">
      <div>
        <small class="eng-eyebrow">{{ { mcp: 'MODEL CONTEXT PROTOCOL', skill: 'AGENT SKILLS', harness: 'EXECUTION GOVERNANCE' }[page] }}</small>
        <h1>{{ titles[page] }}</h1>
        <p>{{ descriptions[page] }}</p>
      </div>
      <div class="eng-heading-art" aria-hidden="true">
        <svg v-if="page === 'mcp'" viewBox="0 0 110 90" class="eng-illustration">
          <circle cx="55" cy="44" r="41" fill="#f0edf9" stroke="none"/>
          <g stroke="#b5a7dc" stroke-width="1.5" fill="#fff">
            <path d="M55 32V24M40 51L25 65M70 51L85 65" fill="none"/>
            <rect x="38" y="28" width="34" height="28" rx="7" fill="#e2daf4"/>
            <rect x="44" y="8" width="22" height="19" rx="5"/>
            <rect x="13" y="61" width="24" height="20" rx="5"/>
            <rect x="73" y="61" width="24" height="20" rx="5"/>
          </g>
          <circle cx="55" cy="42" r="5" fill="#9785cb" stroke="none"/>
          <path d="M94 10v8m-4-4h8" stroke="#b5a9de" stroke-width="1.5"/>
        </svg>
        <svg v-else-if="page === 'skill'" viewBox="0 0 110 90" class="eng-illustration">
          <circle cx="55" cy="44" r="41" fill="#f0edf9" stroke="none"/>
          <rect x="30" y="11" width="53" height="60" rx="7" fill="#ded8f3" stroke="none" transform="rotate(9 55 41)"/>
          <rect x="20" y="18" width="55" height="60" rx="7" fill="#fff" stroke="#bcb1df" stroke-width="1.5"/>
          <path d="M31 33h31m-31 10h31m-31 10h20" stroke="#c8bce7" stroke-width="3"/>
          <circle cx="77" cy="61" r="16" fill="#c9bdec" stroke="#fff" stroke-width="3"/>
          <path d="M77 53v16m-8-8h16" stroke="#7562b3" stroke-width="2"/>
          <path d="M94 10v8m-4-4h8" stroke="#b5a9de" stroke-width="1.5"/>
        </svg>
        <svg v-else viewBox="0 0 110 90" class="eng-illustration">
          <circle cx="55" cy="44" r="41" fill="#f0edf9" stroke="none"/>
          <ellipse cx="55" cy="74" rx="31" ry="9" fill="#e6def5" stroke="none"/>
          <path d="M55 10Q69 18 82 19V39Q82 61 55 75Q28 61 28 39V19Q41 18 55 10Z" fill="#d2c5ee" stroke="#bcb1df" stroke-width="1.5"/>
          <path d="M55 19L74 26V39Q74 56 55 66Q36 56 36 39V26Z" fill="#a894d6" stroke="none"/>
          <path d="m44 40 8 8 15-17" stroke="#fff" stroke-width="4"/>
          <path d="M94 10v8m-4-4h8" stroke="#b5a9de" stroke-width="1.5"/>
        </svg>
      </div>
    </header>

    <nav class="eng-nav" aria-label="工程中心顶部导航">
      <button
        v-for="(title, key) in titles"
        :key="key"
        type="button"
        :class="{ active: page === key }"
        :aria-current="page === key ? 'page' : undefined"
        @click="$emit('navigate', key)"
      >
        {{ title }}
      </button>
      <button v-if="!(page === 'harness' && ['evaluation', 'faults'].includes(tab))" class="eng-refresh eng-nav-refresh" type="button" :disabled="loading || demo" @click="refresh">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2 6M20 4v7h-7"/></svg>
        {{ loading ? '读取中…' : '刷新配置' }}
      </button>
    </nav>

    <div v-if="(demo || loading || error) && !(page === 'harness' && ['evaluation', 'faults'].includes(tab))" class="eng-status" :class="{ error: !!error }" role="status">
      <span v-if="loading" class="eng-spinner"></span>
      {{ demo ? '演示模式 · 当前不读取真实运行数据' : error || '正在读取 Pi Agent 实际配置…' }}
    </div>

    <template v-if="page === 'mcp' && snapshot">
      <section class="eng-card section-tight">
        <div class="section-title-row">
          <div>
            <h2>工具概览</h2>
          </div>
        </div>
        <div class="mcp-stats">
          <article class="stat-card">
            <div class="stat-icon">
              <svg viewBox="0 0 24 24"><path d="M12 3l9 5-9 5-9-5zM3 8v8l9 5 9-5V8M12 13v8"/></svg>
            </div>
            <div>
              <small>已注册工具</small>
              <strong>{{ snapshot.tools.length }}</strong>
            </div>
          </article>
          <article class="stat-card">
            <div class="stat-icon">
              <svg viewBox="0 0 24 24"><path d="M4 12h16M12 4l8 8-8 8"/></svg>
            </div>
            <div>
              <small>通信方式</small>
              <strong>{{ snapshot.transport || 'stdio' }}</strong>
            </div>
          </article>
          <article class="stat-card">
            <div class="stat-icon">
              <svg viewBox="0 0 24 24"><path d="M12 3l9 5-9 5-9-5zM3 12l9 5 9-5M3 16l9 5 9-5"/></svg>
            </div>
            <div>
              <small>连接范围</small>
              <strong>任务级复用</strong>
            </div>
          </article>
        </div>
      </section>

      <section class="eng-card">
        <div class="section-title-row">
          <div>
            <h2>已注册工具（{{ snapshot.tools.length }}）</h2>
          </div>
        </div>
        <div class="tool-detail-grid">
          <details v-for="tool in snapshot.tools" :key="tool.name" class="tool-detail">
            <summary>
              <svg class="tool-list-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l9 5-9 5-9-5zM3 8v8l9 5 9-5V8M12 13v8"/></svg>
              <div class="tool-detail-main">
                <strong>{{ toolMeta(tool.name).title }}</strong>
                <code>{{ tool.name }}</code>
              </div>
              <span class="summary-arrow">
                <svg viewBox="0 0 20 20"><path d="m5 7 5 6 5-6"/></svg>
              </span>
            </summary>
            <div class="tool-detail-body">
              <p>{{ toolMeta(tool.name).desc }}</p>
              <p><strong>主要参数：</strong>{{ toolMeta(tool.name).args }}</p>
              <p><strong>授权 Skill：</strong>{{ tool.skills.join(' · ') }}</p>
            </div>
          </details>
        </div>
      </section>

      <div class="panel-grid two-col">
        <section class="eng-card">
          <div class="section-title-row compact">
            <div>
              <h2>连接与授权说明</h2>
            </div>
          </div>
          <div class="info-list">
            <div class="info-item"><strong>连接方式</strong><span>通过 stdio 与 Python MCP Server 建立任务级连接，按需启动，无需常驻。</span></div>
            <div class="info-item"><strong>授权范围</strong><span>工具调用受当前用户、视频和 Skill 白名单共同约束。</span></div>
            <div class="info-item"><strong>连接复用</strong><span>MCP Connection Reuse 已接入，同一任务内复用连接，减少连接开销。</span></div>
          </div>
        </section>

        <section class="eng-card">
          <div class="section-title-row compact">
            <div>
              <h2>配置与连接测试</h2>
            </div>
          </div>
          <div class="info-note">当前目录来自 Pi Agent 实际配置。若需要连通性验证，可选择一个视频执行 initialize / tools/list 测试。</div>
          <label class="field-inline">
            <span>授权视频</span>
            <select v-model="probeMedia">
              <option :value="null">请选择视频</option>
              <option v-for="video in videos" :key="video.id" :value="Number(video.id)">{{ video.filename || ('视频 ' + video.id) }}</option>
            </select>
          </label>
          <button class="eng-refresh secondary" type="button" :disabled="!probeMedia || probing || demo" @click="probe">
            {{ probing ? '连接测试中…' : '测试连接并发现工具' }}
          </button>
          <p v-if="probeError" class="inline-error" role="alert">{{ probeError }}</p>
          <div v-if="probeResult" class="probe-result">
            <strong>测试结果</strong>
            <p>发现 {{ probeResult.tools.length }} 个工具，用时 {{ probeResult.elapsedMs }} ms<span v-if="probeResult.hasMore">，存在后续分页</span>。</p>
            <details v-for="tool in probeResult.tools" :key="tool.name" class="schema-detail">
              <summary>
                <span>{{ tool.name }}</span>
                <span class="summary-arrow">
                  <svg viewBox="0 0 20 20"><path d="m5 7 5 6 5-6"/></svg>
                </span>
              </summary>
              <pre>{{ JSON.stringify(tool.inputSchema, null, 2) }}</pre>
            </details>
          </div>
        </section>
      </div>

    </template>

    <template v-else-if="page === 'skill' && snapshot">
      <div class="skill-card-grid">
        <button
          v-for="skill in snapshot.skills"
          :key="skill.name"
          type="button"
          class="skill-card"
          :class="{ active: selected === skill.name }"
          @click="selected = skill.name"
        >
          <div class="skill-card-head">
            <div class="skill-card-icon">
              <svg viewBox="0 0 24 24"><path :d="skillIcons[skill.name] || skillIcons['video-research']"/></svg>
            </div>
            <span class="skill-card-count">{{ skill.tools.length }} 个工具</span>
          </div>
          <strong>{{ skillLabels[skill.name] || skill.name }}</strong>
          <code>{{ skill.name }}</code>
          <p>{{ skillDescriptions[skill.name] }}</p>
        </button>
      </div>

      <section v-if="activeSkill" class="eng-card skill-detail-card">
        <div class="skill-detail-header">
          <div>
            <h2>{{ activeSkill.name }}</h2>
            <p>{{ skillDescriptions[activeSkill.name] }}</p>
          </div>
          <div class="skill-hash-line" :title="activeSkill.hash"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11a9 9 0 0 1 18 0M6 15v-4a6 6 0 0 1 12 0v4M9 20c1-3 1-5 1-9a2 2 0 0 1 4 0c0 5-1 8-2 10M17 19l1-2M4 18l1-3"/></svg>SHA-256: {{ shortHash(activeSkill.hash) }}</div>
        </div>

        <div class="skill-detail-section">
          <h3>工具白名单</h3>
          <div class="tool-chip-wrap chips-soft">
            <span v-for="tool in activeSkill.tools" :key="tool" class="tool-chip soft">
              {{ tool }}
            </span>
          </div>
        </div>

        <div class="skill-detail-section">
          <h3>技能执行链路</h3>
          <div class="skill-flow">
            <span>Task Router</span>
            <em>→</em>
            <span>Skill Loader</span>
            <em>→</em>
            <span>Tool Registry</span>
            <em>→</em>
            <span>Pi Agent</span>
          </div>
        </div>

        <details class="schema-detail expanded-block">
          <summary>
            <span>查看实际 SKILL.md 内容与完整指纹</span>
            <span class="summary-arrow">
              <svg viewBox="0 0 20 20"><path d="m5 7 5 6 5-6"/></svg>
            </span>
          </summary>
          <p class="full-hash">{{ activeSkill.hash }}</p>
          <pre>{{ activeSkill.content }}</pre>
        </details>

        <div class="info-note">仅展示当前实际加载的技能配置，不会在前端直接修改工具权限或技能内容。</div>
      </section>
    </template>

    <template v-else-if="page === 'harness'">
      <div class="harness-tabbar simple-tabs" role="group" aria-label="Harness 数据视图">
        <button v-for="item in simpleTabs" :key="item.key" type="button" :class="{ active: tab === item.key }" :aria-pressed="tab === item.key" @click="tab = item.key">{{ item.label }}</button>
      </div>
      <template v-if="tab === 'overview'">
        <div class="simple-capabilities">
          <details v-for="group in simpleGroups" :key="group.key" class="simple-capability">
            <summary>
              <span class="simple-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path :d="group.icon"/></svg></span>
              <span class="simple-copy"><strong>{{ group.title }}</strong><small>{{ group.summary }}</small></span>
              <span class="simple-chevron" aria-hidden="true">⌄</span>
            </summary>
            <div class="simple-items">
              <div v-for="item in group.items" :key="item.key" class="simple-item">
                <strong>{{ item.title }}</strong><span>{{ item.desc }}</span><small v-if="item.key === 'cache'">实际配置：{{ harnessStatus(item.key) }}</small>
              </div>
            </div>
          </details>
        </div>
        <section class="simple-flow">
          <h2>Agent 如何运行</h2>
          <div class="simple-flow-line"><span>用户请求</span><b>→</b><span class="simple-flow-core">Pi Agent</span><b>→</b><span>工具执行</span><b>→</b><span>返回结果</span></div>
          <p>Harness 在执行过程中检查权限、限制资源、记录操作，并保护最终结果。</p>
        </section>
        <details class="simple-secondary"><summary>查看实际预算配置</summary>
      <section v-if="snapshot" class="eng-card">
        <div class="section-title-row">
          <div>
            <h2>当前服务预算</h2>
          </div>
          <span class="section-muted">从正在运行的 Pi Agent 读取</span>
        </div>
        <div class="budget-grid">
          <article v-for="budget in snapshot.budgets" :key="budget.mode" class="budget-card">
            <h3>{{ budget.mode === 'research' ? '深度研究' : '智能问答' }}</h3>
            <dl>
              <div><dt>工具调用上限</dt><dd>{{ budget.toolLimit }}</dd></div>
              <div><dt>Token 上限</dt><dd>{{ budget.tokens.toLocaleString() }}</dd></div>
              <div><dt>执行时限</dt><dd>{{ budget.durationMs / 1000 }} 秒</dd></div>
              <div><dt>估算费用上限</dt><dd>{{ budget.cost === 0 ? '未启用' : budget.cost + ' USD' }}</dd></div>
            </dl>
          </article>
        </div>
        <p class="footnote">Evidence Cache：{{ snapshot.cacheEnabled ? '已启用' : '未启用' }} · 智能问答 TTL 60 秒、深度研究 TTL 300 秒；默认容量 32 条，限定于同一任务及授权范围（Step 189D 实现默认值）。</p>
      </section>

          <p v-if="!snapshot" class="footnote">暂未读取到实际配置，请刷新配置。</p>
        </details>
        <details class="simple-secondary"><summary>查看运行账本</summary>
      <section class="eng-card">
        <div class="section-title-row">
          <div>
            <h2>MySQL 运行账本</h2>
          </div>
        </div>
        <label class="field-inline wide">
          <span>视频</span>
          <select v-model="mediaId">
            <option :value="null">请选择视频</option>
            <option v-for="video in videos" :key="video.id" :value="Number(video.id)">{{ video.filename || ('视频 ' + video.id) }}</option>
          </select>
        </label>
        <RunLedgerHistory v-if="mediaId && !demo" :key="mediaId" :media-id="mediaId" :active="true"/>
        <p v-else class="footnote">选择一个已授权视频后再查看运行账本。没有视频时不会发起查询。</p>
      </section>

        </details>
        <details class="simple-secondary"><summary>查看完整执行架构</summary>
        </details>
        <p class="footnote">能力说明不代表实时健康状态，具体运行结果请查看运行评估与可靠性验证。</p>
      </template>
      <EngineeringMetrics v-else :view="tab" :videos="videos" :demo="demo" />
    </template>
  </section>
</template>

<script setup>
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import { apiRequest, captureAuthSession } from './api'
import RunLedgerHistory from './RunLedgerHistory.vue'
import EngineeringMetrics from './EngineeringMetrics.vue'

const props = defineProps({
  page: { type: String, required: true },
  videos: { type: Array, default: () => [] },
  demo: Boolean,
})

defineEmits(['navigate'])

const titles = {
  mcp: 'MCP 工具中心',
  skill: 'Skill 技能中心',
  harness: 'Harness 治理中心',
}

const descriptions = {
  mcp: '管理 Agent 可调用的工具，查看注册、授权与连接配置。',
  skill: '管理与查看已注册的 Agent Skill，包含技能能力、工具配置与执行链路。',
  harness: '让 Agent 安全、可控、可靠地运行。',
}

const skillLabels = {
  'video-research': '视频研究',
  'task-monitor': '任务监控',
  'research-memory': '研究记忆',
}

const skillDescriptions = {
  'video-research': '视频内容分析与片段研究。',
  'task-monitor': '监控任务执行状态与资源使用。',
  'research-memory': '管理研究过程中的上下文与记忆。',
}

const toolInfo = {
  search_video_segments: ['语义证据检索', '检索与查询相关的视频证据。', 'query'],
  get_segment_context: ['片段上下文', '读取时间戳附近的原始证据。', 'timestamp_ms / before_ms / after_ms'],
  get_video_metadata: ['视频元数据', '读取授权视频信息。', '任务授权范围'],
  get_transcription_status: ['转写状态', '读取转写任务状态。', '任务授权范围'],
  get_analysis_status: ['分析状态', '读取分析任务状态。', '任务授权范围'],
  get_analysis_history: ['历史研究', '查询已保存的研究记录。', 'limit / offset'],
  get_analysis_report: ['研究报告', '读取指定历史报告。', 'digest'],
}

const skillIcons = {
  'video-research': 'M4 5h16v14H4zM10 9l5 3-5 3z',
  'task-monitor': 'M4 5h16v14H4zM7 14l3-3 2 2 5-6',
  'research-memory': 'M5 3h14v18H5zM8 8h8m-8 4h8m-8 4h5',
}

const mechanismIcons = {"lifecycle":"M3 12h4l3-7 4 14 3-7h4", "capability": "m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3zM4 7.5l8 4.5 8-4.5M12 12v9", "structured": "M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM8 12l3 3 5-6", "critic": "m3 7 9-4 9 4-9 4-9-4zM3 12l9 4 9-4M3 17l9 4 9-4", "budget": "M4 6a8 3 0 0 0 16 0 8 3 0 0 0-16 0zM4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0", "deadline": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2", "mcp-reuse": "m13 2-9 12h7l-1 8 10-12h-7l1-8z", "cache": "M4 6a8 3 0 0 0 16 0 8 3 0 0 0-16 0zM4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0", "receipt": "M5 3h14v18l-3-2-4 2-4-2-3 2zM8 8h8M8 12h8M8 16h4", "ledger": "M12 6C9 4 6 4 3 5v14c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1zM12 6v14"}

Object.assign(mechanismIcons, {
  routing: 'M4 5h6v6H4zM14 13h6v6h-6zM10 8h7v5',
  gate: 'M12 3l8 4v5q0 6-8 9-8-3-8-9V7zM8 12h8',
  cancel: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9 9h6v6H9z',
  publication: 'M5 3h14v18H5zM8 12l3 3 5-6',
})
const governanceGroups = [
  {
    key: 'security',
    title: '安全与可靠性',
    summary: '确保任务输出可信、可控、可用。',
    theme: 'theme-purple',
    icon: 'M12 21s-8-4-8-10V5l8-3 8 3v6c0 6-8 10-8 10z',
    items: [
      { key: 'routing', title: 'Skill Routing / Tool Allowlist', desc: '按任务意图选择 Skill，并只开放该技能声明的工具。' },
      { key: 'gate', title: 'Tool Gate', desc: '在工具执行前检查停止状态并扣减工具预算；超额时中止后续执行。' },
      { key: 'capability', title: 'Capability', desc: '用户、视频与授权范围绑定，控制能力访问边界。' },
      { key: 'structured', title: '结构化输出校验', desc: '校验模型输出的格式与字段完整性，减少解析错误。' },
      { key: 'critic', title: '双层证据审核', desc: '深度研究结合 Critic 与后端证据检查，识别不受支持的结论。' },
    ],
  },
  {
    key: 'performance',
    title: '资源与性能',
    summary: '合理约束资源消耗，提升任务执行效率。',
    theme: 'theme-blue',
    icon: 'M3 7.5 12 3l9 4.5-9 4.5-9-4.5zM3 12l9 4.5 9-4.5M3 16.5 12 21l9-4.5',
    items: [
      { key: 'budget', title: 'Tool / Token Budget', desc: '限制工具调用次数，按模型响应累计 Token 并检查预算。' },
      { key: 'deadline', title: 'Execution Deadline', desc: '设置任务执行时限，避免长时间阻塞。' },
      { key: 'mcp-reuse', title: 'MCP Connection Reuse', desc: '复用任务级 MCP 连接，降低连接开销，提升执行稳定性。' },
    ],
  },
  {
    key: 'audit',
    title: '审计与追踪',
    summary: '证据复用与执行记录，支持追踪与审计。',
    theme: 'theme-green',
    icon: 'M8 5H6a2 2 0 0 0-2 2v13h16V7a2 2 0 0 0-2-2h-2M8 3h8v4H8zM8 12l1 1 2-2m2 2h4M8 17l1 1 2-2m2 2h4',
    items: [
      { key: 'cache', title: 'Evidence Cache / SingleFlight', desc: '对证据进行缓存与并发去重，避免重复计算与请求。' },
      { key: 'receipt', title: 'Tool Receipt', desc: '工具完成后增量写入 MySQL，记录状态、输入输出指纹及耗时；异常终止时保留已提交凭证。' },
      { key: 'ledger', title: 'Run Ledger', desc: '通过 MySQL 保存 Agent 执行状态、资源统计和工具凭证；Research Task Ledger 独立管理业务任务。' },
      { key: 'lifecycle', title: 'Run Heartbeat / Recovery', desc: '任务每次心跳续约 90 秒；失去租约的记录由扫描器标记异常中断，禁止迟到提交覆盖终态。' },
      { key: 'cancel', title: 'Cancellation / State Barrier', desc: '智能问答与深度研究均支持协作式取消；停止状态持久化，Agent 感知后清理资源并提交终态。' },
      { key: 'publication', title: 'Publication Barrier', desc: '事务内检查任务状态、租约与 attempt，阻止取消或过期执行发布正式报告。' },
    ],
  },
]

const simpleTabs = [{key:'overview',label:'能力概览'},{key:'evaluation',label:'运行评估'},{key:'faults',label:'可靠性验证'}]
const mechanismByKey = Object.fromEntries(governanceGroups.flatMap(g => g.items).map(item => [item.key, item]))
const simpleGroups = [
  {key:'security',title:'安全控制',summary:'只允许授权范围内的操作',icon:governanceGroups[0].icon,keys:['routing','capability','gate']},
  {key:'budget',title:'资源管理',summary:'限制调用次数、消耗和执行时间',icon:'M4 17a8 8 0 1 1 16 0M12 13l4-4M12 17h.01',keys:['budget','deadline']},
  {key:'performance',title:'效率优化',summary:'减少重复检索和连接开销',icon:mechanismIcons['mcp-reuse'],keys:['cache','mcp-reuse']},
  {key:'reliability',title:'任务可靠性',summary:'可追踪、可停止、可回收',icon:governanceGroups[2].icon,keys:['structured','critic','receipt','ledger','lifecycle','cancel','publication']},
].map(group => ({...group,items:group.keys.map(key => mechanismByKey[key])}))
const simpleNames = {routing:'技能与工具白名单',capability:'访问权限',gate:'工具执行检查',budget:'工具与 Token 预算',deadline:'执行时限',cache:'证据缓存与并发去重','mcp-reuse':'MCP 连接复用',structured:'结构化输出校验',critic:'双层证据审核',receipt:'工具凭证',ledger:'运行账本',lifecycle:'心跳与租约回收',cancel:'任务取消',publication:'报告发布保护'}
for (const group of simpleGroups) group.items = group.items.map(item => ({...item,title:simpleNames[item.key] || item.title}))

const architecture = [
  ['Task Router', '识别任务类型并决定执行模式'],
  ['Skill Loader', '加载技能与工具白名单'],
  ['Pi Agent + Harness', '执行推理、预算、缓存与执行凭证治理'],
  ['Python MCP Server', '通过 stdio 暴露工具服务'],
  ['FastAPI', '承接业务接口与账本事务'],
  ['MySQL / Redis / Qdrant / MinIO', '负责持久化与向量 / 对象数据存储'],
]

const snapshot = ref(null)
const selected = ref('')
const tab = ref('overview')
const mediaId = ref(null)
const loading = ref(false)
const error = ref('')
const probeMedia = ref(null)
const probing = ref(false)
const probeError = ref('')
const probeResult = ref(null)

const activeSkill = computed(() => snapshot.value?.skills.find(skill => skill.name === selected.value))

let controller
let probeController

const shortHash = hash => (hash ? `${hash.slice(0, 8)}…${hash.slice(-6)}` : '—')
const toolMeta = name => {
  const [title, desc, args] = toolInfo[name] || [name, '查看实现说明。', '查看实现']
  return { title, desc, args }
}

function harnessStatus(key) {
  if (key === 'cache' && snapshot.value) return snapshot.value.cacheEnabled ? '已启用' : '未启用'
  return key === 'cache' ? '待确认' : '已实现'
}

function resetProbe() {
  probeController?.abort()
  probeController = undefined
  probing.value = false
  probeError.value = ''
  probeResult.value = null
}

watch(probeMedia, resetProbe, { flush: 'sync' })

watch(
  () => props.videos,
  videos => {
    if (mediaId.value && !videos.some(video => Number(video.id) === mediaId.value)) mediaId.value = null
    if (probeMedia.value && !videos.some(video => Number(video.id) === probeMedia.value)) probeMedia.value = null
  },
)

async function probe() {
  if (props.demo || !probeMedia.value || probing.value) return
  resetProbe()
  const currentProbe = new AbortController()
  probeController = currentProbe
  const session = captureAuthSession()
  const targetMedia = probeMedia.value
  const stillCurrent = () => probeController === currentProbe && !currentProbe.signal.aborted && session() && probeMedia.value === targetMedia
  probing.value = true
  try {
    const response = await apiRequest('/analysis/engineering/mcp-test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mediaId: targetMedia }),
      signal: currentProbe.signal,
    })
    if (!response.ok) throw new Error((await response.text()) || '连接测试失败')
    const data = await response.json()
    if (!Array.isArray(data?.tools)) throw new Error('无效工具发现结果')
    if (stillCurrent()) probeResult.value = data
  } catch (err) {
    if (stillCurrent()) probeError.value = err.message || '连接测试失败'
  } finally {
    if (stillCurrent()) probing.value = false
  }
}

async function refresh() {
  if (props.demo) return
  controller?.abort()
  const currentController = new AbortController()
  controller = currentController
  const session = captureAuthSession()
  const stillCurrent = () => controller === currentController && !currentController.signal.aborted && session()
  loading.value = true
  error.value = ''
  snapshot.value = null
  try {
    const response = await apiRequest('/analysis/engineering', { signal: currentController.signal })
    if (!response.ok) throw new Error((await response.text()) || '工程目录读取失败')
    const data = await response.json()
    if (!Array.isArray(data?.skills) || !Array.isArray(data?.tools) || !Array.isArray(data?.budgets)) {
      throw new Error('工程目录格式无效')
    }
    if (stillCurrent()) {
      snapshot.value = data
      if (!data.skills.some(skill => skill.name === selected.value)) {
        selected.value = data.skills[0]?.name || ''
      }
    }
  } catch (err) {
    if (stillCurrent()) error.value = err.message || '读取失败'
  } finally {
    if (stillCurrent()) loading.value = false
  }
}

onMounted(refresh)
onUnmounted(() => {
  controller?.abort()
  resetProbe()
})
</script>

<style scoped>
.eng-page {
  --purple: #7862b6;
  --purple-soft: #f0ebfa;
  --purple-border: #e8e1f3;
  --text: #26253a;
  --muted: #6a687d;
  max-width: 1460px;
  margin: 0 auto;
  padding: 4px 10px 30px;
  color: var(--text);
  font-family: var(--ui-font, system-ui, sans-serif);
}
.eng-page * { box-sizing: border-box; }
.eng-page button,
.eng-page select,
.eng-page code,
.eng-page pre { font: inherit; }
.eng-page svg { fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.eng-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 14px; }
.eng-eyebrow { display: block; margin-bottom: 8px; color: var(--purple); letter-spacing: .14em; font-size: 12px; font-weight: 700; }
.eng-header h1 { margin: 0 0 8px; font-size: clamp(28px, 2.6vw, 36px); line-height: 1.18; font-weight: 700; color: #23213a; }
.eng-header p { margin: 0; font-size: 15px; line-height: 1.75; color: var(--muted); }
.eng-refresh { display: inline-flex; align-items: center; gap: 8px; padding: 11px 16px; border: 1px solid var(--purple-border); border-radius: 12px; background: #fff; color: var(--purple); font-weight: 600; cursor: pointer; white-space: nowrap; box-shadow: 0 10px 24px rgba(88, 74, 140, .06); }
.eng-refresh svg { width: 16px; height: 16px; }
.eng-refresh.secondary { margin-top: 12px; }
.eng-refresh:disabled { opacity: .6; cursor: default; }
.eng-nav { display: flex; gap: 10px; align-items: center; margin-bottom: 18px; padding-bottom: 14px; border-bottom: 1px solid var(--purple-border); }
.eng-nav button { border: 0; border-radius: 12px; background: transparent; color: #666378; padding: 12px 18px; font-weight: 600; cursor: pointer; }
.eng-nav button.active,
.eng-nav button:hover { background: var(--purple-soft); color: #684eb1; }
.eng-status { display: flex; align-items: center; gap: 10px; margin-bottom: 18px; padding: 13px 16px; border-radius: 14px; background: #f4effc; color: #6d5b97; }
.eng-status.error { background: #fff1f3; color: #a24651; }
.eng-spinner { width: 16px; height: 16px; border: 2px solid #d8ceef; border-top-color: var(--purple); border-radius: 50%; animation: spin .8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.eng-card,
.harness-hero,
.governance-card { background: rgba(255,255,255,.96); border: 1px solid var(--purple-border); border-radius: 22px; box-shadow: 0 12px 28px rgba(96, 83, 142, .05); }
.eng-card { padding: 22px 24px; margin-bottom: 16px; }
.section-tight { margin-bottom: 14px; }
.section-label { display: block; margin-bottom: 6px; font-size: 12px; letter-spacing: .12em; font-weight: 700; color: #8a7ab6; }
.section-title-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
.section-title-row.compact { margin-bottom: 12px; }
.section-title-row h2,
.harness-hero h2,
.governance-aside h3 { margin: 0; color: #2f2b45; }
.section-title-row h2,
.harness-hero h2 { font-size: 19px; font-weight: 700; }
.section-muted { color: var(--muted); font-size: 13px; }
.mcp-stats,
.skill-card-grid,
.budget-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.stat-card { display: flex; align-items: center; gap: 14px; padding: 18px; border-radius: 18px; background: #f8f5fd; border: 1px solid #eee8f8; }
.stat-icon { width: 50px; height: 50px; display: grid; place-items: center; border-radius: 16px; background: #efe9fb; color: var(--purple); }
.stat-icon svg { width: 24px; height: 24px; }
.stat-card small { display: block; color: var(--muted); font-size: 13px; }
.stat-card strong { display: block; margin-top: 4px; font-size: 18px; color: #2f2a44; }
.tool-chip-wrap { display: flex; flex-wrap: wrap; gap: 10px; }
.tool-chip { display: inline-flex; align-items: center; gap: 8px; padding: 9px 14px; border-radius: 999px; background: #f6f2fc; color: #664fb0; border: 1px solid #ece4f7; font-size: 14px; }
.tool-chip svg { width: 16px; height: 16px; }
.tool-chip.soft { background: #f4f0fa; }
.panel-grid.two-col { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.info-list { display: flex; flex-direction: column; gap: 12px; }
.info-item { display: grid; grid-template-columns: 96px 1fr; gap: 12px; padding-bottom: 12px; border-bottom: 1px solid #f1edf7; }
.info-item:last-child { padding-bottom: 0; border-bottom: 0; }
.info-item strong { color: #4f4770; }
.info-item span,
.info-note,
.footnote { color: var(--muted); line-height: 1.75; }
.info-note { padding: 12px 14px; border-radius: 14px; background: #faf7ff; }
.field-inline { display: flex; align-items: center; gap: 12px; margin-top: 14px; }
.field-inline.wide { margin-bottom: 14px; }
.field-inline span { flex-shrink: 0; font-weight: 600; color: #4f4770; }
.field-inline select { flex: 1; min-width: 0; padding: 11px 12px; border-radius: 12px; border: 1px solid #ddd6eb; background: #fcfbfe; color: #38334f; }
.inline-error { margin-top: 12px; color: #a24651; }
.probe-result { margin-top: 14px; padding-top: 14px; border-top: 1px solid #efebf7; }
.probe-result strong { display: block; margin-bottom: 8px; }
.tool-detail-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.tool-detail,
.schema-detail { border: 1px solid #ece6f5; border-radius: 16px; background: #fbf9fe; overflow: hidden; }
.tool-detail summary,
.schema-detail summary { list-style: none; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 15px 16px; cursor: pointer; }
.tool-detail summary::-webkit-details-marker,
.schema-detail summary::-webkit-details-marker { display: none; }
.tool-detail-main strong { display: block; color: #322d49; }
.tool-detail-main code { display: block; margin-top: 4px; color: #7b7490; font-size: 13px; }
.summary-arrow { width: 30px; height: 30px; display: grid; place-items: center; border-radius: 999px; background: #efe9fb; color: var(--purple); flex-shrink: 0; transition: transform .18s ease; }
.summary-arrow svg { width: 18px; height: 18px; }
.tool-detail[open] .summary-arrow,
.schema-detail[open] .summary-arrow { transform: rotate(180deg); }
.tool-detail-body { padding: 0 16px 16px; color: var(--muted); line-height: 1.75; }
.tool-detail-body p { margin: 0 0 8px; }
.tool-detail-body p:last-child { margin-bottom: 0; }
.schema-detail pre { margin: 0; padding: 0 16px 16px; white-space: pre-wrap; word-break: break-word; color: #514a68; }
.skill-card { text-align: left; border: 1px solid var(--purple-border); border-radius: 20px; background: rgba(255,255,255,.96); padding: 20px; cursor: pointer; color: #3b3552; box-shadow: 0 12px 28px rgba(96, 83, 142, .05); }
.skill-card.active { background: #f5f1fc; border-color: #bcaadf; }
.skill-card-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; }
.skill-card-icon { width: 52px; height: 52px; display: grid; place-items: center; border-radius: 16px; background: #efe9fb; color: var(--purple); }
.skill-card-icon svg { width: 24px; height: 24px; }
.skill-card-count { display: inline-flex; align-items: center; min-height: 32px; padding: 0 12px; border-radius: 999px; background: #f2eefb; color: #7058b4; font-size: 13px; }
.skill-card strong { display: block; font-size: 18px; color: #26233a; }
.skill-card code { display: block; margin-top: 4px; color: var(--muted); font-size: 13px; }
.skill-card p { margin: 12px 0 0; color: var(--muted); line-height: 1.75; }
.skill-detail-card { margin-top: 16px; }
.skill-detail-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; padding-bottom: 18px; border-bottom: 1px solid #eeebf4; }
.skill-detail-header h2 { margin: 0; font-size: 22px; }
.skill-detail-header p { margin: 8px 0 0; color: var(--muted); }
.skill-hash-line { display: inline-flex; align-items: center; padding: 10px 14px; border-radius: 999px; background: #f3eefb; color: #66508f; font-size: 14px; white-space: nowrap; }
.skill-detail-section { padding: 18px 0; border-bottom: 1px solid #eeebf4; }
.skill-detail-section:last-of-type { border-bottom: 0; }
.skill-detail-section h3 { margin: 0 0 14px; font-size: 18px; color: #302c46; }
.skill-flow { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.skill-flow span { padding: 11px 16px; border-radius: 14px; background: #f2eefb; color: #664fb0; font-weight: 600; }
.skill-flow em { color: #9387b6; font-style: normal; }
.full-hash { margin: 0 16px 14px; color: #6b6480; word-break: break-all; }
.expanded-block { margin-top: 18px; }
.harness-hero { display: grid; grid-template-columns: minmax(0, 1.2fr) 220px 220px; gap: 0; overflow: hidden; margin-bottom: 16px; }
.hero-main,
.hero-stat { padding: 24px 26px; }
.hero-main { display: flex; align-items: center; gap: 18px; }
.hero-main p { margin: 8px 0 0; color: var(--muted); line-height: 1.75; }
.hero-icon { width: 68px; height: 68px; display: grid; place-items: center; border-radius: 22px; background: linear-gradient(135deg, #e8dcff, #f6f2ff); color: #9f89df; }
.hero-icon svg { width: 34px; height: 34px; }
.hero-stat { display: flex; flex-direction: column; justify-content: center; border-left: 1px solid var(--purple-border); background: linear-gradient(180deg, #fff, #fbf8ff); }
.hero-stat small { color: var(--muted); font-size: 13px; }
.hero-stat strong { margin-top: 6px; font-size: 18px; color: #352f4b; }
.governance-card { display: grid; grid-template-columns: 290px minmax(0, 1fr); gap: 18px; padding: 16px; margin-bottom: 16px; }
.governance-aside { display: flex; align-items: center; gap: 14px; border-radius: 20px; padding: 24px 20px; }
.governance-aside p { margin: 8px 0 0; color: #66627a; line-height: 1.7; }
.governance-badge { width: 62px; height: 62px; display: grid; place-items: center; border-radius: 18px; }
.governance-badge svg { width: 30px; height: 30px; }
.theme-purple .governance-aside { background: linear-gradient(135deg, #f2eafe, #faf7ff); }
.theme-purple .governance-badge { background: #efe4ff; color: #8a68d0; }
.theme-blue .governance-aside { background: linear-gradient(135deg, #eef4ff, #f8fbff); }
.theme-blue .governance-badge { background: #dfeaff; color: #4e84df; }
.theme-green .governance-aside { background: linear-gradient(135deg, #edf9f1, #f8fffa); }
.theme-green .governance-badge { background: #dff5e5; color: #2eb65f; }
.governance-list { display: flex; flex-direction: column; justify-content: center; gap: 0; }
.governance-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 14px; align-items: center; padding: 15px 0; border-bottom: 1px solid #efebf6; }
.governance-row:last-child { border-bottom: 0; }
.row-copy strong { display: block; font-size: 18px; color: #2e2945; }
.row-copy span { display: block; margin-top: 6px; color: var(--muted); line-height: 1.7; }
.row-status { display: inline-flex; align-items: center; justify-content: center; min-width: 84px; padding: 8px 14px; border-radius: 999px; background: #eee8fb; color: #6a52b3; font-size: 13px; font-weight: 700; }
.row-status.off { background: #f4f1f8; color: #827b99; }
.harness-tabbar { display: flex; flex-wrap: wrap; gap: 10px; margin: 4px 0 16px; }
.harness-tabbar button { padding: 10px 16px; border: 1px solid var(--purple-border); border-radius: 999px; background: #fff; color: #6f6985; font-weight: 600; cursor: pointer; }
.harness-tabbar button.active,
.harness-tabbar button:hover { background: var(--purple-soft); color: #684eb1; }
.budget-card { padding: 18px; border-radius: 18px; background: #f8f5fd; border: 1px solid #eee8f8; }
.budget-card h3 { margin: 0 0 16px; font-size: 18px; color: #2f2b45; }
.budget-card dl { display: grid; gap: 10px; margin: 0; }
.budget-card dl div { display: flex; justify-content: space-between; gap: 12px; }
.budget-card dt { color: var(--muted); }
.budget-card dd { margin: 0; color: #342e4a; font-weight: 700; }
.architecture-flow { display: flex; flex-direction: column; align-items: center; gap: 10px; }
.architecture-node { width: min(100%, 640px); padding: 14px 16px; border-radius: 16px; background: #f6f2fc; text-align: center; }
.architecture-node strong { display: block; color: #3b3553; }
.architecture-node small { display: block; margin-top: 5px; color: var(--muted); }
.architecture-arrow { color: #8d81b2; }
@media (max-width: 1100px) {
  .harness-hero { grid-template-columns: 1fr; }
  .hero-stat { border-left: 0; border-top: 1px solid var(--purple-border); }
  .governance-card { grid-template-columns: 1fr; }
}
@media (max-width: 920px) {
  .mcp-stats,
  .skill-card-grid,
  .budget-grid,
  .tool-detail-grid,
  .panel-grid.two-col { grid-template-columns: 1fr; }
  .skill-detail-header,
  .eng-header { flex-direction: column; align-items: flex-start; }
}
@media (max-width: 640px) {
  .eng-page { padding: 0 2px 24px; }
  .eng-card { padding: 18px; }
  .eng-nav { gap: 8px; }
  .eng-nav button { padding: 10px 12px; font-size: 14px; }
  .governance-aside { padding: 18px; }
  .row-copy strong { font-size: 16px; }
  .governance-row { grid-template-columns: 1fr; }
  .field-inline,
  .info-item { grid-template-columns: 1fr; display: grid; }
}

/* V3.22.2 — reference-aligned governance panels */
.eng-page{font-size:14px;line-height:1.55;--purple:#795cc3;--muted:#706b80;padding-top:0}
.eng-header{margin-bottom:10px}.eng-header h1{font-size:clamp(27px,2.4vw,34px)}.eng-header p{font-size:14px}.eng-nav{padding-bottom:9px;margin-bottom:12px;gap:8px}.eng-nav button{padding:9px 16px;border-radius:9px;font-size:14px}.eng-nav button:not(.active){font-weight:500}
.harness-tabbar{margin:0 0 12px;gap:6px}.harness-tabbar button{border:0;background:transparent;border-radius:7px;padding:6px 12px;font-size:13px;font-weight:500}.harness-tabbar button.active{background:#eee9f9;color:#7257b4;font-weight:650}
.harness-hero{grid-template-columns:minmax(0,1.65fr) minmax(120px,.7fr) minmax(135px,.8fr);background:linear-gradient(110deg,#fcfbff,#f2edfd);border-radius:16px;min-height:100px;margin-bottom:12px;align-items:center;box-shadow:none}.hero-main,.hero-stat{padding:16px 20px}.hero-main{gap:16px}.hero-main p{font-size:12px;margin-top:4px}.hero-icon{width:54px;height:54px;flex-shrink:0;border-radius:15px}.hero-icon svg{width:34px;height:34px}.hero-stat{background:transparent;border-left:1px solid #e3dced;border-top:0}.hero-stat strong{font-size:19px}.harness-hero h2{font-size:18px}
.governance-card{grid-template-columns:minmax(205px,27%) minmax(0,1fr);gap:12px;padding:10px;margin-bottom:10px;border-radius:16px;border:1px solid #eae6f2;box-shadow:0 4px 12px #40306006}
.governance-aside{min-width:0;padding:14px 16px;border-radius:12px;gap:14px}.governance-aside h3{font-size:17px;font-weight:700;line-height:1.35;color:#29233e}.governance-aside p{font-size:12px;margin:5px 0 0;line-height:1.55;color:#706b80}.governance-badge{width:48px;height:48px;flex-shrink:0;border-radius:13px}.governance-badge svg{width:27px;height:27px;stroke-width:1.65}
.theme-purple .governance-aside{background:linear-gradient(115deg,#f6f1ff,#eee8fb)}.theme-purple .governance-badge{background:linear-gradient(135deg,#f3eaff,#e4d4fc);color:#8058c9}
.theme-blue .governance-aside{background:linear-gradient(115deg,#edf2fd,#e8ecfb)}.theme-blue .governance-badge{background:linear-gradient(135deg,#e4edff,#d4e0ff);color:#3478ee}
.theme-green .governance-aside{background:linear-gradient(115deg,#eaf7ef,#e9f4f4)}.theme-green .governance-badge{background:linear-gradient(135deg,#d8f6df,#c9efd2);color:#16a64d}
.governance-list{min-width:0;border:1px solid #eeebf4;border-radius:12px;padding:3px 12px;background:#fff9}.governance-row{grid-template-columns:minmax(0,1fr) 74px;gap:10px;padding:10px 0;min-height:49px}.row-copy{display:grid;grid-template-columns:minmax(160px,36%) minmax(0,1fr);gap:13px;align-items:center;min-width:0}.row-copy strong{font-size:14px;line-height:1.45;font-weight:650;overflow-wrap:anywhere;color:#29243b}.row-copy span{border-left:1px solid #e5e0ed;padding-left:14px;margin:0;font-size:13px;line-height:1.55;overflow-wrap:anywhere}.row-status{min-width:0;width:74px;padding:4px 6px;font-size:11px;border-radius:20px;white-space:nowrap;background:#f0eafa;color:#7054b0}.row-status.off{background:#f2f0f5;color:#827b91}
.skill-hash-line{gap:7px;font-size:13px}.skill-hash-line svg{width:19px;height:19px;color:#795cc3;flex-shrink:0}.summary-arrow{width:34px;height:34px;transition:transform .18s ease;flex:0 0 34px}.summary-arrow svg{width:21px;height:21px;stroke-width:2}.tool-detail summary,.schema-detail summary{min-height:54px}.tool-detail-grid{align-items:start}.eng-page summary:focus-visible,.eng-page button:focus-visible{outline:2px solid #9983cd;outline-offset:2px}.field-inline select{appearance:none;background:#fcfbfe url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23795cc3' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E") no-repeat right 12px center/20px;padding-right:44px}.budget-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
@media(max-width:1050px){.governance-card{grid-template-columns:minmax(180px,25%) minmax(0,1fr)}.governance-aside{padding:12px;gap:9px}.governance-badge{width:40px;height:40px}.row-copy{grid-template-columns:minmax(130px,39%) minmax(0,1fr)}}
@media(max-width:800px){.governance-card{grid-template-columns:1fr}.harness-hero{grid-template-columns:1fr 1fr}.hero-main{grid-column:1/-1}.hero-stat{border-top:1px solid #e3dced}.row-copy{grid-template-columns:minmax(0,1fr);gap:4px}.row-copy span{border:0;padding:0}.eng-nav{flex-wrap:wrap}.budget-grid{grid-template-columns:1fr}}
@media(prefers-reduced-motion:reduce){.summary-arrow{transition:none}}


/* V3.22.3 — colors sampled from the supplied reference */
.theme-purple .governance-aside{background:linear-gradient(115deg,#f6f2fd 0%,#f4edfd 48%,#efeafc 100%)}
.theme-purple .governance-badge{background:linear-gradient(135deg,#f3eafb,#e4d9f8);color:#906fc9}
.theme-blue .governance-aside{background:linear-gradient(115deg,#eff0fb 0%,#ecf3fc 48%,#ebedfe 100%)}
.theme-blue .governance-badge{background:linear-gradient(135deg,#e0e7fe,#d8e5fa);color:#477fd2}
.theme-green .governance-aside{background:linear-gradient(115deg,#edf9f2 0%,#eef8f2 48%,#eff7fa 100%)}
.theme-green .governance-badge{background:linear-gradient(135deg,#d7f7dc,#ceefd7);color:#29a44d}
.governance-aside{padding:16px 18px;gap:16px}.governance-aside h3{font-size:17px;color:#29243b}.governance-aside p{font-size:12px;color:#706b80}.governance-badge{width:49px;height:49px;border-radius:12px}.governance-badge svg{width:28px;height:28px;stroke-width:1.8}
.row-copy .mechanism-name{display:flex;align-items:center;gap:11px;min-width:0}.mechanism-name svg{width:19px;height:19px;flex:0 0 19px;color:#8b70ca;stroke-width:1.65}.row-copy .mechanism-name>span{border:0;padding:0;margin:0;font-size:inherit;color:inherit;line-height:inherit;font-weight:inherit}.row-copy{grid-template-columns:minmax(190px,38%) minmax(0,1fr)}
@media(max-width:1050px){.row-copy{grid-template-columns:minmax(155px,42%) minmax(0,1fr)}}
@media(max-width:800px){.row-copy{grid-template-columns:1fr}.governance-aside{padding:14px}}


/* V3.22.6 — shared PIVideo resource-page visual system. */
.eng-page {
  --accent:#8573b8; --accent-deep:#65529c; --tint:#f5f2fa;
  --tint-2:#ede8f8; --line:#e8e7ed; --paper:#faf9fc;
  --purple:#8170b5; --purple-soft:#eee9f8; --purple-border:#e8e7ed;
  --text:#202238; --muted:#64748b;
  width:100%; max-width:none; min-width:0; margin:0;
  padding:var(--page-padding,28px); border:1px solid #ffffffd9;
  border-radius:var(--page-radius,24px); background:#ffffffd9;
  box-shadow:0 9px 30px #514a8210; font-size:14px; line-height:1.6;
}
.eng-page .eng-header {align-items:center; flex-direction:row; gap:24px; padding:0 0 24px; margin:0 0 20px; border:0; border-bottom:1px solid var(--line); border-radius:0; background:none;}
.eng-header>div:first-child{min-width:0;flex:1;}
.eng-page .eng-eyebrow{font-size:12px;letter-spacing:.12em;color:var(--accent);margin-bottom:8px;}
.eng-page .eng-header h1{font-size:var(--page-title-size,clamp(24.8px,2.5vw,32px));font-weight:700;line-height:1.3;letter-spacing:-.025em;margin:0 0 8px;color:#202238;}
.eng-page .eng-header p{font-size:15px;line-height:1.7;color:var(--muted);}
.eng-heading-art{flex:0 0 auto;display:flex;align-items:center;justify-content:center;}
.eng-page .eng-illustration{display:block;width:110px;height:90px;overflow:visible;}
.eng-page .eng-nav{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:0 0 16px;margin:0 0 22px;border-bottom:1px solid var(--line);}
.eng-page .eng-nav button:not(.eng-nav-refresh){padding:10px 16px;font-size:14px;border-radius:9px;color:#69667a;}
.eng-page .eng-nav button.active,.eng-page .eng-nav button:not(.eng-nav-refresh):hover,.eng-page .harness-tabbar button.active,.eng-page .harness-tabbar button:hover{background:var(--tint-2);color:var(--accent-deep);}
.eng-page .eng-refresh{border:1px solid #e5e0ef;border-radius:9px;background:#fff;color:var(--accent-deep);box-shadow:none;padding:9px 13px;font-size:14px;}
.eng-page .eng-refresh:hover:not(:disabled){background:var(--tint);}
.eng-page .eng-nav-refresh{margin-left:auto;display:inline-flex;gap:7px;align-items:center;}
.eng-page .eng-card{background:transparent;border:0;border-radius:0;padding:0 0 22px;margin:0 0 22px;box-shadow:none;border-bottom:1px solid var(--line);}
.eng-page .eng-card:last-child{border-bottom:0;padding-bottom:0;margin-bottom:0;}
.eng-page .section-title-row{margin-bottom:14px;}
.eng-page .section-title-row h2,.eng-page .harness-hero h2{font-size:18px;line-height:1.45;font-weight:650;color:#302c42;}
.eng-page .stat-card{background:#f6f4fa;border:0;border-radius:12px;padding:17px 18px;box-shadow:none;}
.eng-page .stat-icon,.eng-page .skill-card-icon{background:#ebe5f7;color:#9580c8;border-radius:13px;}
.eng-page .stat-card strong{color:#40364f;font-size:20px;}
.eng-page .tool-detail-grid{grid-template-columns:1fr;gap:0;align-items:start;}
.eng-page .tool-detail{background:transparent;border:0;border-bottom:1px solid #eeedf2;border-radius:0;}
.eng-page .tool-detail:last-child{border-bottom:0;}
.eng-page .tool-detail summary{justify-content:flex-start;gap:14px;min-height:66px;padding:12px 8px;}
.eng-page .tool-detail summary:hover{background:#f8f6fc;border-radius:8px;}
.eng-page .tool-list-icon{width:23px;height:23px;flex:0 0 23px;color:#9580c8;}
.eng-page .tool-detail-main{flex:1;min-width:0;overflow-wrap:anywhere;}
.eng-page .tool-detail-main strong{font-size:15px;color:#363346;font-weight:600;}
.eng-page .tool-detail-main code{font-size:13px;color:#727080;}
.eng-page .tool-detail-body{padding:0 48px 14px;}
.eng-page .panel-grid.two-col{gap:24px;}
.eng-page .panel-grid.two-col>.eng-card{padding:18px;border:1px solid #eeebf3;border-radius:12px;margin:0;background:#fcfbfe;}
.eng-page .info-note,.eng-page .eng-status:not(.error){background:#f5f2fa;color:#74658f;}
.eng-page .skill-card-grid{gap:14px;margin-bottom:24px;}
.eng-page .skill-card{background:#faf9fc;border:1px solid #eeebf3;border-radius:13px;padding:18px;box-shadow:none;}
.eng-page .skill-card.active{background:#f0ebfa;border-color:#b3a2d8;}
.eng-page .skill-card strong{font-size:17px;color:#393348;}
.eng-page .skill-card code{font-size:13px;color:#706c80;}
.eng-page .skill-card-count,.eng-page .tool-chip,.eng-page .tool-chip.soft,.eng-page .skill-flow span,.eng-page .skill-hash-line{background:#f3eff9;color:#74628e;border-color:#ebe5f3;border-radius:8px;}
.eng-page .skill-detail-card{margin-top:0;}
.eng-page .skill-detail-header{border-top:1px solid var(--line);padding-top:20px;align-items:center;}
.eng-page .skill-detail-header h2{font-size:20px;}
.eng-page .skill-detail-section h3{font-size:16px;}
.eng-page .skill-hash-line svg{color:#9580c8;}
.eng-page .summary-arrow{background:#f1edf8;color:#8570b8;}
.eng-page .schema-detail{background:#faf9fc;border-color:#ece8f3;border-radius:10px;}
.eng-page .harness-tabbar{margin:0 0 16px;}
.eng-page .harness-tabbar button{font-size:13px;border-radius:8px;color:#69667a;}
.eng-page .harness-hero{background:#f6f3fb;border:0;border-radius:13px;box-shadow:none;margin-bottom:16px;}
.eng-page .hero-icon{background:#ebe5f7;color:#9580c8;}
.eng-page .hero-stat{border-color:#e5dfee;}
.eng-page .hero-stat strong{color:#5b4a83;}
.eng-page .governance-card{border:1px solid #edeaf2;background:#fff;border-radius:13px;box-shadow:none;padding:9px;gap:14px;margin-bottom:12px;}
.eng-page .governance-aside{background:#f6f4fa;border-radius:9px;padding:16px;gap:14px;}
.eng-page .governance-badge{background:#ebe5f7;color:#9380c3;border-radius:12px;}
.eng-page .governance-aside h3{color:#353043;font-size:17px;}
.eng-page .governance-aside p{color:#747184;font-size:13px;}
.eng-page .governance-list{border:0;background:#fff;padding:0 9px;}
.eng-page .governance-row{border-color:#efedf3;}
.eng-page .mechanism-name svg{color:#9580c8;}
.eng-page .row-copy strong{color:#393348;}
.eng-page .row-copy>span{color:#706d7e;border-color:#ebe8f1;}
.eng-page .row-status:not(.off){background:#f3eff9;color:#7561ad;}
.eng-page .budget-card,.eng-page .architecture-node{background:#f6f4fa;border-color:#eeebf3;}
.eng-page .field-inline select{border-color:#e5e0ed;background-color:#faf9fc;}
.eng-page button:focus-visible,.eng-page summary:focus-visible{outline-color:#9580c8;}
@media(max-width:1050px){.eng-page .governance-aside{padding:12px;gap:10px;}.eng-page .governance-aside p{font-size:12px;}}
@media(max-width:800px){.eng-page{padding:var(--page-padding,20px);}.eng-page .panel-grid.two-col{grid-template-columns:1fr;gap:14px;}.eng-page .eng-nav-refresh{margin-left:0;}.eng-page .skill-detail-header{flex-wrap:wrap;}.eng-page .tool-detail-body{padding-left:14px;padding-right:14px;}}
@media(max-width:600px){.eng-page{padding:16px;}.eng-page .eng-header{gap:12px;padding-bottom:18px;margin-bottom:16px;}.eng-page .eng-header p{font-size:14px;}.eng-page .eng-illustration{width:68px;height:60px;}.eng-page .eng-nav button:not(.eng-nav-refresh){padding:8px 10px;font-size:13px;}.eng-page .skill-card-grid,.eng-page .mcp-stats{grid-template-columns:1fr;}.eng-page .eng-nav{gap:6px;}}

.eng-evidence-links{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:16px 0}.eng-evidence-links button{display:flex;align-items:center;justify-content:space-between;gap:12px;text-align:left;padding:15px 18px;background:#fff;border:1px solid #edeaf2;border-radius:11px;font:inherit;cursor:pointer;color:#443b59}.eng-evidence-links button:hover{background:#f6f2fb}.eng-evidence-links button:focus-visible{outline:2px solid #8974bf;outline-offset:2px}.eng-evidence-links strong,.eng-evidence-links small{display:block}.eng-evidence-links strong{font-weight:650;font-size:14px}.eng-evidence-links small{margin-top:5px;color:#797386;font-size:12px}.eng-evidence-links svg{width:18px;height:18px;flex-shrink:0;fill:none;stroke:#8974bf;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}@media(max-width:650px){.eng-evidence-links{grid-template-columns:1fr}}

.eng-page .simple-tabs{gap:26px;border-bottom:1px solid #e8e5ee;margin:0 0 20px;padding:0 4px}.eng-page .simple-tabs button{border-radius:0;background:transparent!important;padding:11px 3px 12px;border-bottom:2px solid transparent;color:#777486;font-weight:500}.eng-page .simple-tabs button.active{border-bottom-color:#8974bf;color:#7257b4;font-weight:650}
.simple-capabilities{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start;margin-bottom:16px}.simple-capability,.simple-flow,.simple-secondary{background:#fff;border:1px solid #ebe8f0;border-radius:13px;padding:18px 20px;min-width:0}.simple-capability summary,.simple-secondary summary{cursor:pointer;list-style:none;display:flex;align-items:center;gap:14px}.simple-capability summary::-webkit-details-marker,.simple-secondary summary::-webkit-details-marker{display:none}.simple-icon{display:grid;place-items:center;width:42px;height:42px;flex:0 0 42px;background:#f2eef9;color:#8974bf;border-radius:11px}.simple-icon svg{width:23px;height:23px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}.simple-copy{flex:1;min-width:0;display:grid;gap:5px}.simple-copy strong{font-size:16px;color:#302c42;font-weight:650}.simple-copy small{font-size:12px;color:#777486;line-height:1.5}.simple-chevron{color:#9b92b0;font-size:20px}.simple-capability[open] .simple-chevron{transform:rotate(180deg)}.simple-items{border-top:1px solid #eeebf2;margin-top:16px;padding-top:4px}.simple-item{display:grid;gap:4px;padding:11px 0;border-bottom:1px solid #f1eef5}.simple-item:last-child{border:0}.simple-item strong{font-size:13px;color:#494357}.simple-item span,.simple-item small{font-size:12px;color:#777486;line-height:1.65}.simple-flow{margin-bottom:12px}.simple-flow h2{font-size:16px;margin:0 0 16px;color:#302c42}.simple-flow-line{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.simple-flow-line span{flex:1;min-width:70px;text-align:center;background:#f7f6fa;padding:13px 8px;border-radius:8px;color:#555064;font-size:13px}.simple-flow-line b{color:#b3a7cc;font-weight:400}.simple-flow-line .simple-flow-core{background:#eee9f8;color:#7257b4;font-weight:650}.simple-flow p{margin:14px 0 0;color:#777486;font-size:12px;line-height:1.6}.simple-secondary{margin-bottom:10px;padding:13px 18px}.simple-secondary summary{font-size:13px;color:#625777;font-weight:550;justify-content:space-between}.simple-secondary summary:after{content:'+';color:#8974bf;font-size:18px}.simple-secondary[open] summary:after{content:'−'}.simple-secondary .eng-card{margin:14px 0 0;padding:10px 0 0;border:0;box-shadow:none;background:transparent}.simple-secondary summary:focus-visible,.simple-capability summary:focus-visible{outline:2px solid #8974bf;outline-offset:4px;border-radius:4px}@media(max-width:680px){.simple-capabilities{grid-template-columns:1fr}.eng-page .simple-tabs{gap:18px}.simple-flow-line{gap:5px}.simple-flow-line span{min-width:62px;padding:10px 5px;font-size:12px}}
</style>
