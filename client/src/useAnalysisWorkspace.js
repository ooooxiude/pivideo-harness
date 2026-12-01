import { computed, ref } from 'vue'
import { apiRequest, captureAuthSession } from './api.js'
import { DEMO_EVALUATION, DEMO_ITEM, DEMO_PLAN, DEMO_RESULT, DEMO_TRACE } from './demoData.js'
import { renderMarkdown } from './markdown.js'

const DEFAULT_GOAL = '理解视频核心内容，提炼关键结论，并给出带时间戳的证据和可执行建议'

// 分析模式选项。GENERAL/LEARNING/REVIEW/CREATION 与后端 AnalysisMode 枚举一一对应,value 直接作为 mode 参数;
// AUTO 是纯前端选项:提交前先调 /analysis/route 让 AI 判定出具体模式,再据此发起分析——
// AUTO 本身绝不会作为 mode 发到任何带 key 的后端接口,从根上避免读写端 key 不对称。
const ANALYSIS_MODES = [
  { value: 'AUTO', title: '自动', description: 'AI 按目标智能选择模式' },
  { value: 'GENERAL', title: '通用', description: '结论 · 时间戳证据 · 建议' },
  { value: 'LEARNING', title: '学习', description: '知识点大纲 · 重点难点 · 自测题' },
  { value: 'REVIEW', title: '审查', description: '逻辑漏洞 · 夸大表述 · 遗漏点' },
  { value: 'CREATION', title: '创作', description: '爆点片段 · 标题 · 口播脚本' }
]
const GOAL_PRESETS = [
  {
    title: '学习笔记',
    description: '章节、知识点与复习建议',
    prompt: '生成结构化学习笔记，按章节提炼知识点，引用关键时间戳，并给出复习建议'
  },
  {
    title: '会议纪要',
    description: '结论、分歧与待办事项',
    prompt: '生成会议纪要，整理核心议题、明确结论、分歧点和待办事项，并引用对应时间戳'
  },
  {
    title: '操作手册',
    description: '步骤、条件与异常处理',
    prompt: '生成可执行操作手册，提取前置条件、操作步骤、注意事项和异常处理，并引用对应时间戳'
  }
]
const STAGE_LABELS = {
  VIDEO_CONTEXT: '解析语音与画面',
  RETRIEVAL: '检索相关证据',
  PLANNER: '拆解分析任务',
  EXECUTOR: '生成结构化结果',
  CRITIC: '核验结论与证据'
}

function createSidebarState() {
  return {
    visible: false,
    type: 'ai',
    mode: 'compose',
    title: '',
    content: '',
    error: '',
    loading: false,
    statusMessage: '',
    streamOffline: false,
    streamRetry: 0,
    mediaId: null,
    goal: DEFAULT_GOAL,
    analysisMode: 'GENERAL',
    playbackUrl: '',
    playbackLoading: false,
    playbackError: '',
    workspaceTab: 'ask',
    quickPrompt: '',
    quickAnswer: '',
    quickView: null,
    quickError: '',
    quickLoading: false,
    quickMeta: null,
    quickRunId: null,
    quickStopping: false,
    quickStatus: '',
    quickNotice: '',
    quickStopError: '',
    researchTaskId: null,
    researchStatus: '',
    researchStopping: false,
    researchStopError: '',
    followUp: '',
    followUpLoading: false,
    evidenceQuery: '',
    evidenceLoading: false,
    evidenceResults: [],
    evidenceError: '',
    plan: null,
    trace: null,
    evaluation: null,
    feedback: null,
    feedbackLoading: false,
  }
}

export function useAnalysisWorkspace({
  demoMode,
  taskStreams,
  showMessage,
  refreshMediaList,
  findMediaItem,
  onResearchCompleted = () => {},
  onAnswerAppended = () => {}
}) {
  const sidebar = ref(createSidebarState())
  let evidenceRequestVersion = 0
  let historyRequestVersion = 0
  let metadataRequestVersion = 0
  // Keep a generation for view reuse: the same video/goal can be opened twice
  // while an earlier request is still in flight.
  let workspaceVersion = 0
  let quickController = null
  let quickJob = null
  const cancelQuick = () => {
    quickController?.abort()
    quickController = null
    quickJob = null
    sidebar.value.quickLoading = false
    sidebar.value.quickStopping = false
  }
  const captureWorkspace = () => {
    const version = workspaceVersion
    const isCurrentSession = captureAuthSession()
    return () => version === workspaceVersion && isCurrentSession()
  }
  const traceStages = computed(() => Object.entries(sidebar.value.trace?.stageDurationMs || {})
    .map(([stage, duration]) => [STAGE_LABELS[stage] || stage, formatDuration(duration)]))
  const renderedMarkdown = computed(() => renderMarkdown(sidebar.value.content))
  const renderedQuickAnswer = computed(() => renderMarkdown(sidebar.value.quickAnswer || ''))
  const isCurrentWorkspace = (id, type, goal = null, analysisMode = null) => sidebar.value.mediaId === id
    && sidebar.value.type === type
    && (goal === null || sidebar.value.goal === goal)
    && (analysisMode === null || sidebar.value.analysisMode === analysisMode)

  const openSidebar = (type, title) => {
    cancelQuick()
    workspaceVersion += 1
    historyRequestVersion += 1
    sidebar.value.visible = true
    sidebar.value.type = type
    sidebar.value.title = title
    sidebar.value.loading = true
    sidebar.value.content = ''
    sidebar.value.error = ''
    sidebar.value.statusMessage = ''
    sidebar.value.streamOffline = false
    sidebar.value.streamRetry = 0
  }

  const closeSidebar = () => {
    cancelQuick()
    if (sidebar.value.type === 'ai' && sidebar.value.mediaId) {
      // goal 与 mode 一起持久化:二者共同决定任务身份,重开时必须成对恢复,
      // 否则会用错模式去查状态,导致"上次的非通用分析结果查不到"。
      saveGoalDraft(sidebar.value.mediaId, sidebar.value.goal)
      saveModeDraft(sidebar.value.mediaId, sidebar.value.analysisMode)
    }
    evidenceRequestVersion += 1
    historyRequestVersion += 1
    sidebar.value.evidenceLoading = false
    sidebar.value.visible = false
  }

  const loadPlayback = async id => {
    const panel = sidebar.value
    const isCurrentSession = captureAuthSession()
    const isCurrent = () => sidebar.value === panel && isCurrentSession()
    sidebar.value.playbackLoading = true
    sidebar.value.playbackError = ''
    try {
      const response = await apiRequest(`/media/playback?id=${id}`)
      const url = await response.text()
      if (!response.ok) throw new Error(url || '视频加载失败')
      if (isCurrent() && sidebar.value.mediaId === id) {
        sidebar.value.playbackUrl = url
        sidebar.value.playbackError = ''
      }
    } catch (error) {
      console.warn('Video preview unavailable', error)
      if (isCurrent() && sidebar.value.mediaId === id) {
        sidebar.value.playbackUrl = ''
        sidebar.value.playbackError = error.message || '原视频暂时无法加载'
      }
    } finally {
      if (isCurrent() && sidebar.value.mediaId === id) sidebar.value.playbackLoading = false
    }
  }

  const refreshAgentMeta = async (
    id,
    goal,
    includeEvaluation,
    analysisMode = sidebar.value.analysisMode || 'GENERAL'
  ) => {
    const isCurrent = captureWorkspace()
    const version = ++metadataRequestVersion
    const params = new URLSearchParams({ id: String(id), goal, mode: analysisMode })
    const requests = [
      apiRequest(`/analysis/agent-plan?${params}`),
      apiRequest(`/analysis/agent-trace?${params}`)
    ]
    if (includeEvaluation) requests.push(apiRequest(`/analysis/agent-evaluation?${params}`))

    const settled = await Promise.allSettled(requests)
    const [plan, trace, evaluation] = await Promise.all(settled.map(readSettledJson))
    if (!isCurrent() || version !== metadataRequestVersion
      || !isCurrentWorkspace(id, 'ai', goal, analysisMode)) return
    if (plan) sidebar.value.plan = plan
    if (trace) sidebar.value.trace = trace
    if (includeEvaluation && evaluation) sidebar.value.evaluation = evaluation
  }

  const startTaskStream = (id, type, goal = '', analysisMode = 'GENERAL', researchTaskId = null) => {
    const isCurrentSession = captureAuthSession()
    const resolvedMode = analysisMode || 'GENERAL'
    const scope = type === 'ai' ? analysisScope(goal, resolvedMode) : ''
    const isCurrentTask = () => isCurrentSession() && isCurrentWorkspace(
      id, type, type === 'ai' ? goal : null, type === 'ai' ? resolvedMode : null)
      && (type !== 'ai' || sidebar.value.mode === 'result')
    const taskLabel = type === 'ai' ? 'AI 分析' : '文字提取'
    const finish = async (result, failed = false, signal) => {
      if (!isCurrentSession() || signal?.aborted) return
      const watching = sidebar.value.visible && isCurrentTask()
      if (watching) {
        sidebar.value.content = failed ? '' : result
        sidebar.value.loading = false
        sidebar.value.statusMessage = ''
        sidebar.value.streamOffline = false
        sidebar.value.streamRetry = 0
        sidebar.value.error = failed ? result : ''
        if (type === 'ai') { sidebar.value.researchStopping = false; sidebar.value.researchStopError = '' }
        if (failed && type === 'ai') sidebar.value.mode = 'compose'
        if (type === 'ai' && !failed) await refreshAgentMeta(id, goal, true, resolvedMode)
      }
      if (!isCurrentSession() || signal?.aborted) return
      // 用户可能已经关掉面板去看别的视频，带上文件名才知道是哪个任务结束了。
      const filename = watching ? '' : findMediaItem(id)?.filename || ''
      const suffix = filename ? ` · ${filename}` : ''
      showMessage(
        failed
          ? `${taskLabel}失败${suffix}：${result || '请稍后重试'}`
          : `${taskLabel}完成${suffix}`,
        failed
      )
    }

    const params = new URLSearchParams({ id: String(id) })
    if (type === 'ai') {
      params.set('goal', goal)
      params.set('mode', resolvedMode)
      if (researchTaskId) params.set('taskId', researchTaskId)
    }
    const path = type === 'ai'
      ? `/analysis/analysis-events?${params}`
      : `/analysis/transcription-events?${params}`

    taskStreams.start(id, type, scope, path, async (status, signal) => {
      if (!isCurrentSession() || signal?.aborted) return
      if (researchTaskId && status.taskId !== researchTaskId) return
      if (isCurrentTask()) {
        if (type === 'ai' && status.taskId) {
          sidebar.value.researchTaskId = status.taskId
          sidebar.value.researchStatus = status.researchStatus || ''
          if (status.researchStatus === 'STOP_REQUESTED') sidebar.value.researchStopError = ''
        }
        // 收到任何事件都说明连接是通的，先把“重连中”提示撤掉。
        sidebar.value.streamOffline = false
        sidebar.value.streamRetry = 0
        if (status.message && (status.state === 'PROCESSING' || status.state === 'QUEUED')) {
          sidebar.value.statusMessage = status.message
        }
      }
      if (type === 'ai' && status.stage && status.state === 'PROCESSING' && isCurrentTask()) {
        if (status.taskId) void refreshAgentMeta(id, goal, false, resolvedMode).catch(() => {})
        else await refreshAgentMeta(id, goal, false, resolvedMode)
      }
      if (!isCurrentSession() || signal?.aborted) return
      if (status.state === 'CANCELLED' && type === 'ai') {
        if (isCurrentTask()) {
          Object.assign(sidebar.value, {loading:false, mode:'compose', content:'', statusMessage:'', error:'研究已取消，可以重新提交', researchStatus:'CANCELLED', researchStopping:false, researchStopError:''})
        }
        showMessage('深度研究已取消')
      } else if (status.state === 'COMPLETED') {
        if (type === 'ai') onResearchCompleted()
        await refreshMediaList()
        await finish(status.result || (type === 'ai' ? '分析完成' : ''), false, signal)
      } else if (status.state === 'FAILED') {
        await finish(status.message || '任务执行失败', true, signal)
      }
    }, (error, attempt, terminal = false) => {
      // isCurrentTask 保证用户已切换视频或关闭面板时，旧任务的错误不会写到新页面上。
      if (terminal) {
        console.warn('task event stream stopped', error)
        if (!isCurrentTask()) return
        sidebar.value.streamOffline = false
        sidebar.value.streamRetry = 0
        sidebar.value.loading = false
        sidebar.value.error = error?.message || '任务事件流已断开，请稍后重试'
        sidebar.value.statusMessage = ''
        if (type === 'ai') sidebar.value.mode = 'compose'
        return
      }
      console.warn('task event stream reconnecting', error)
      if (!isCurrentTask()) return
      sidebar.value.streamOffline = true
      sidebar.value.streamRetry = attempt || 1
    })
  }

  const transcribe = async id => {
    const item = findMediaItem(id)
    if (demoMode) {
      openSidebar('text', 'ASR 转写结果')
      sidebar.value.content = item?.transcriptText || DEMO_ITEM.transcriptText
      sidebar.value.loading = false
      return
    }
    const panelTitle = item?.filename ? `全量文字提取 · ${item.filename}` : '全量文字提取'
    if (taskStreams.has(id, 'text')) {
      openSidebar('text', panelTitle)
      sidebar.value.mediaId = id
      sidebar.value.statusMessage = '文字提取正在后台继续，进度会自动同步'
      return
    }

    openSidebar('text', panelTitle)
    sidebar.value.mediaId = id
    const isCurrent = captureWorkspace()
    const isCurrentSession = captureAuthSession()
    sidebar.value.statusMessage = '提取任务已提交，正在识别语音'
    try {
      const current = await apiRequest(`/analysis/transcription-status?id=${id}`)
      if (!current.ok) throw new Error(await current.text())
      const currentStatus = await current.json()
      if (!isCurrentSession()) return
      if (currentStatus.state === 'COMPLETED') {
        if (isCurrent() && isCurrentWorkspace(id, 'text')) {
          sidebar.value.content = currentStatus.result || ''
          sidebar.value.statusMessage = ''
          sidebar.value.loading = false
        }
        return
      }
      if (currentStatus.state === 'QUEUED' || currentStatus.state === 'PROCESSING') {
        if (isCurrent() && isCurrentWorkspace(id, 'text') && currentStatus.message) {
          sidebar.value.statusMessage = currentStatus.message
        }
        startTaskStream(id, 'text')
        return
      }
      const response = await apiRequest(`/analysis/transcribe?id=${id}`, { method: 'POST' })
      if (!response.ok) throw new Error(await response.text())
      if (!isCurrentSession()) return
      startTaskStream(id, 'text')
    } catch (error) {
      if (isCurrent() && isCurrentWorkspace(id, 'text')) {
        sidebar.value.content = ''
        sidebar.value.statusMessage = ''
        sidebar.value.error = error.message || '文字提取失败，请稍后重试'
        sidebar.value.loading = false
      }
    }
  }

  const analyze = async (id, goal, mode = 'GENERAL') => {
    const isCurrentSession = captureAuthSession()
    const isCurrent = captureWorkspace()
    const resolvedMode = mode || 'GENERAL'
    const scope = analysisScope(goal, resolvedMode)
    if (taskStreams.has(id, 'ai', scope)) {
      sidebar.value.mode = 'result'
      sidebar.value.loading = true
      sidebar.value.statusMessage = '这个目标已有分析在进行，正在接管进度'
      return
    }

    Object.assign(sidebar.value, {researchTaskId:null,researchStatus:'',researchStopping:false,researchStopError:''})
    sidebar.value.loading = true
    sidebar.value.mode = 'result'
    sidebar.value.content = ''
    sidebar.value.statusMessage = '任务已提交，正在排队进入 Agent 流水线'
    sidebar.value.streamOffline = false
    sidebar.value.streamRetry = 0
    try {
      const params = new URLSearchParams({ id: String(id), goal, mode: resolvedMode })
      const response = await apiRequest(`/analysis/ai?${params}`, { method: 'POST' })
      const message = await response.text()
      if (!isCurrentSession()) return
      if (response.status === 409) {
        const currentResponse = await apiRequest(`/analysis/analysis-status?${params}`)
        if (!currentResponse.ok) throw new Error('未确认现有研究任务，请重新打开工作台')
        const state = await currentResponse.json()
        if (!isCurrentSession()) return
        const taskId = state?.taskId || null
        if (isCurrent() && isCurrentWorkspace(id, 'ai', goal, resolvedMode)) {
          sidebar.value.researchTaskId = taskId
          sidebar.value.researchStatus = state?.researchStatus || ''
        }
        startTaskStream(id, 'ai', goal, resolvedMode, taskId)
        refreshAgentMeta(id, goal, false, resolvedMode)
        return
      }
      if (!response.ok) {
        if (isCurrent() && isCurrentWorkspace(id, 'ai', goal, resolvedMode)) {
          showMessage(message, true)
          sidebar.value.loading = false
          sidebar.value.statusMessage = ''
          sidebar.value.mode = 'compose'
          sidebar.value.error = message
        }
        return
      }
      const accepted = await response.json().catch(() => null)
      if (!isCurrentSession()) return
      const taskId = accepted?.taskId || null
      if (isCurrent() && isCurrentWorkspace(id, 'ai', goal, resolvedMode)) sidebar.value.researchTaskId = taskId
      startTaskStream(id, 'ai', goal, resolvedMode, taskId)
      refreshAgentMeta(id, goal, false, resolvedMode)
    } catch (error) {
      if (isCurrent() && isCurrentWorkspace(id, 'ai', goal, resolvedMode)) {
        sidebar.value.mode = 'compose'
        sidebar.value.error = error.message || String(error)
        sidebar.value.loading = false
        sidebar.value.statusMessage = ''
      }
    }
  }

  const openVideo = item => {
    cancelQuick()
    workspaceVersion += 1
    historyRequestVersion += 1
    evidenceRequestVersion += 1
    sidebar.value = {
      ...createSidebarState(),
      visible: true,
      type: 'playback',
      title: `视频详情 · ${item.filename}`,
      mediaId: item.id
    }
    if (!demoMode) loadPlayback(item.id)
    else sidebar.value.playbackError = '演示模式不提供真实视频播放。'
  }

  const openAgent = async item => {
    cancelQuick()
    workspaceVersion += 1
    const historyVersion = ++historyRequestVersion
    const isCurrent = captureWorkspace()
    evidenceRequestVersion += 1
    const goal = loadGoalDraft(item.id)
    // 恢复上次使用的模式,与 goal 一起构成任务身份;缺省为通用模式。
    const analysisMode = loadModeDraft(item.id)
    sidebar.value = {
      ...createSidebarState(),
      visible: true,
      title: `Video Agent · ${item.filename}`,
      mediaId: item.id,
      goal,
      analysisMode
    }
    if (demoMode) return

    loadPlayback(item.id)
    try {
      const params = new URLSearchParams({ id: String(item.id), goal, mode: sidebar.value.analysisMode || 'GENERAL' })
      const response = await apiRequest(`/analysis/analysis-status?${params}`)
      if (!response.ok) {
        const detail = await response.text()
        throw new Error(detail || '历史分析状态加载失败')
      }
      const status = await response.json()
      if (!isCurrent() || historyVersion !== historyRequestVersion || sidebar.value.mediaId !== item.id
        || sidebar.value.goal !== goal
        || sidebar.value.analysisMode !== analysisMode) return

      if (status.state === 'COMPLETED') {
        if (!sidebar.value.quickPrompt.trim() && !sidebar.value.quickLoading) sidebar.value.workspaceTab = 'research'
        sidebar.value.mode = 'result'
        sidebar.value.content = status.result || ''
        sidebar.value.loading = false
        await refreshAgentMeta(item.id, goal, true, analysisMode)
      } else if (status.state === 'QUEUED' || status.state === 'PROCESSING') {
        if (!sidebar.value.quickPrompt.trim() && !sidebar.value.quickLoading) sidebar.value.workspaceTab = 'research'
        sidebar.value.mode = 'result'
        sidebar.value.loading = true
        sidebar.value.statusMessage = status.message || '正在恢复上一次未完成的分析任务'
        sidebar.value.researchTaskId = status.taskId || null
        sidebar.value.researchStatus = status.researchStatus || ''
        startTaskStream(item.id, 'ai', goal, analysisMode, sidebar.value.researchTaskId)
        await refreshAgentMeta(item.id, goal, false, analysisMode)
      } else if (status.state === 'FAILED' || status.state === 'CANCELLED') {
        if (status.state === 'CANCELLED' && !sidebar.value.quickLoading && !sidebar.value.quickPrompt.trim()) sidebar.value.workspaceTab = 'research'
        sidebar.value.error = status.message || '上次分析未完成，可以重新提交'
      }
    } catch (error) {
      console.warn('Previous analysis unavailable', error)
      if (isCurrent() && historyVersion === historyRequestVersion && sidebar.value.mediaId === item.id
        && sidebar.value.goal === goal
        && sidebar.value.analysisMode === analysisMode) {
        sidebar.value.error = error.message || '历史分析状态加载失败，可以重新提交'
      }
    }
  }

  const showDemoResult = () => {
    sidebar.value.workspaceTab = 'research'
    sidebar.value.mode = 'result'
    sidebar.value.loading = false
    sidebar.value.content = DEMO_RESULT
    if (!sidebar.value.plan) sidebar.value.plan = DEMO_PLAN
    sidebar.value.trace = DEMO_TRACE
    sidebar.value.evaluation = DEMO_EVALUATION
  }

  // AUTO 模式的意图路由:仅凭目标文本让后端 AI 判定出具体模式。apiRequest 已解包信封,
  // response.json() 直接就是 { mode, reason }。失败由调用方兜底,这里只负责发起请求。
  const routeMode = async goal => {
    const response = await apiRequest('/analysis/route', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ goal })
    })
    if (!response.ok) throw new Error(await response.text())
    return response.json()
  }

  // Every quick question reserves one exact run before sending the model request.
  const currentQuick = job => quickJob === job && sidebar.value === job.panel
    && job.panel.visible && job.session() && quickController === job.controller
  const quickUrl = job => `/analysis/run-ledger/${encodeURIComponent(job.id)}?mediaId=${job.mediaId}`
  const runControl = async (job, path, options = {}) => {
    if (!job.session()) throw new Error('登录状态已变化')
    const ctl = new AbortController()
    const timer = setTimeout(() => ctl.abort(), 15000)
    try {
      const res = await apiRequest(path, { ...options, signal: ctl.signal })
      if (!res.ok) {
        const raw = await res.text()
        let message = raw
        try { const parsed = JSON.parse(raw); if (typeof parsed?.detail === 'string') message = parsed.detail } catch {}
        const failure = new Error(message || `请求失败 (${res.status})`)
        failure.httpStatus = res.status
        throw failure
      }
      const value = await res.json()
      if (value?.runId !== job.id || value.mediaId !== job.mediaId || typeof value.status !== 'string') {
        const failure = new Error('任务身份确认失败')
        failure.identityMismatch = true
        throw failure
      }
      return value.status
    } catch (error) {
      if (ctl.signal.aborted) {
        const failure = new Error('任务控制接口响应超时（15 秒）')
        failure.controlTimeout = true
        throw failure
      }
      throw error
    } finally { clearTimeout(timer) }
  }
  const prepareQuick = async job => {
    const path = '/analysis/run-ledger/prepare'
    const options = { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ requestId: job.id, mediaId: job.mediaId }) }
    const canContinue = () => job.session() && (currentQuick(job) || job.stopIntent)
    const uncertain = error => !error.identityMismatch && (!error.httpStatus || error.httpStatus >= 500 || [408, 429].includes(error.httpStatus))
    const verify = () => runControl(job, quickUrl(job))
    try { return await runControl(job, path, options) }
    catch (firstError) {
      if (!canContinue() || !uncertain(firstError)) throw firstError
      // The reservation may already be committed even when the HTTP response is lost.
      // Read only this UUID before retrying the idempotent reservation.
      try { return await verify() }
      catch (lookupError) {
        if (!canContinue() || !(lookupError.httpStatus === 404 || uncertain(lookupError))) throw lookupError
      }
      try { return await runControl(job, path, options) }
      catch (retryError) {
        if (!canContinue() || !uncertain(retryError)) throw retryError
        try { return await verify() }
        catch (finalError) {
          if (!uncertain(finalError) && finalError.httpStatus !== 404) throw finalError
          throw new Error('任务登记未确认，未提交模型请求。请查看历史运行记录并检查后端连接。')
        }
      }
    }
  }
  const confirmCancelled = job => {
    if (!currentQuick(job)) return
    Object.assign(job.panel, { quickStatus: 'CANCELLED', quickNotice: '本次问答已取消，可以修改问题后重新发送。',
      quickError: '', quickStopError: '', quickStopping: false, quickLoading: false })
    // Only disconnect the answer request after the backend has confirmed a terminal cancellation.
    job.controller.abort()
    quickController = null
    quickJob = null
  }
  const applyStopState = (job, state) => {
    if (!currentQuick(job)) return
    const panel = job.panel
    if (state === 'CANCELLED') { confirmCancelled(job); return }
    if (state === 'STOP_REQUESTED') {
      panel.quickStatus = state
      panel.quickNotice = '停止请求已受理，等待 Agent 确认。'
      panel.quickStopping = true
      panel.quickStopError = ''
      return
    }
    panel.quickStopping = false
    if (state === 'SUCCEEDED') panel.quickNotice = '任务已先完成，无法再停止。'
    else if (state === 'FAILED' || state === 'INTERRUPTED') panel.quickNotice = '任务已结束，请查看历史运行记录。'
    else panel.quickStopError = '停止尚未确认，可以再次尝试。'
  }
  const issueQuickStop = job => {
    if (job.stopPromise) return job.stopPromise
    if (!job.prepared || !job.session()) return Promise.resolve()
    job.stopPromise = (async () => {
      try {
        const state = await runControl(job, `/analysis/run-ledger/${encodeURIComponent(job.id)}/stop?mediaId=${job.mediaId}`, { method: 'POST' })
        if (!['STOP_REQUESTED', 'CANCELLED'].includes(state)) throw new Error('取消响应无效')
        applyStopState(job, state)
      } catch (error) {
        // A lost HTTP response is not proof that STOP failed. Read this exact run, never the latest run.
        try {
          const observed = await runControl(job, quickUrl(job))
          if (['PENDING', 'DISPATCHING', 'RUNNING'].includes(observed) && job.session()) {
            // First STOP may not have reached the server. Retry the exact identity once.
            try { applyStopState(job, await runControl(job, `/analysis/run-ledger/${encodeURIComponent(job.id)}/stop?mediaId=${job.mediaId}`, { method: 'POST' })) }
            catch { applyStopState(job, await runControl(job, quickUrl(job))) }
          } else applyStopState(job, observed)
        }
        catch {
          if (currentQuick(job)) {
            job.panel.quickStopping = false
            job.panel.quickStopError = '停止状态未确认，请再次尝试或查看历史运行记录。'
          }
        }
      } finally { job.stopPromise = null }
    })()
    return job.stopPromise
  }
  const stopQuickQuestion = async () => {
    const job = quickJob
    if (!job || !currentQuick(job) || !job.panel.quickLoading || job.panel.quickStopping) return
    job.stopIntent = true
    job.panel.quickStopping = true
    job.panel.quickStopError = ''
    job.panel.quickNotice = job.prepared ? '正在提交停止请求…' : '正在登记任务，登记完成后将取消，不启动模型。'
    if (job.prepared) await issueQuickStop(job)
  }
  const submitQuickQuestion = async () => {
    const panel = sidebar.value
    const prompt = panel.quickPrompt.trim()
    const mediaId = panel.mediaId
    if (!prompt || !Number.isSafeInteger(mediaId) || mediaId <= 0 || panel.quickLoading) return
    if (demoMode) {
      panel.quickError = '演示模式不调用真实 Agent，请登录后选择已上传的视频。'
      return
    }
    let id
    try { id = createQuickRunId() }
    catch { panel.quickError = '浏览器无法生成安全任务标识，请使用 localhost 或 HTTPS。'; return }
    const controller = new AbortController()
    const job = { id, mediaId, panel, controller, session: captureAuthSession(), prepared: false, dispatched: false, stopIntent: false, stopPromise: null }
    quickController = controller
    quickJob = job
    Object.assign(panel, { quickLoading: true, quickError: '', quickAnswer: '', quickView: null, quickMeta: null,
      quickRunId: id, quickStopping: false, quickStatus: 'PREPARING', quickNotice: '', quickStopError: '' })
    const started = performance.now()
    try {
      const state = await prepareQuick(job)
      job.prepared = true
      // Honour a click made during reservation even if the panel was subsequently closed.
      if (job.stopIntent) {
        if (state === 'CANCELLED') confirmCancelled(job)
        else await issueQuickStop(job)
        return
      }
      if (!currentQuick(job)) return
      if (state === 'CANCELLED') { confirmCancelled(job); return }
      if (state !== 'PENDING') throw new Error('任务标识已使用，请重新提问')
      job.dispatched = true
      panel.quickStatus = 'RUNNING'
      const response = await apiRequest('/analysis/pi-agent/video-search', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mediaId, prompt, requestId: id }), signal: controller.signal
      })
      if (!response.ok) throw new Error((await response.text()) || 'Agent 问答失败')
      const data = await response.json()
      if (typeof data?.answer !== 'string' || !data.answer.trim() || data.success === false || data.execution?.runId !== id || data.execution?.ledgerStatus !== 'CONFIRMED') {
        throw new Error('Agent 未返回与本次任务匹配的已确认回答')
      }
      if (!currentQuick(job)) return
      panel.quickAnswer = data.answer
      panel.quickView = data.answerView?.version === 1 && Array.isArray(data.answerView.sections) ? data.answerView : null
      panel.quickMeta = {
        execution: data.execution, elapsedMs: Math.round(performance.now() - started),
        toolCalls: Number.isSafeInteger(data.toolCalls) && data.toolCalls >= 0 ? data.toolCalls : null,
        model: typeof data.model === 'string' ? data.model : null
      }
      Object.assign(panel, { quickStatus: 'SUCCEEDED', quickStopping: false, quickNotice: '', quickStopError: '' })
    } catch (error) {
      if (!currentQuick(job)) return
      // If preparation ACK was lost, the model was never dispatched; an early stop may still have a reserved row.
      if (job.stopIntent && !job.prepared) {
        try {
          const state = await runControl(job, quickUrl(job))
          job.prepared = true
          if (state === 'CANCELLED') confirmCancelled(job)
          else await issueQuickStop(job)
          return
        } catch { /* Do not dispatch after an uncertain reservation. */ }
      }
      if (!currentQuick(job)) return
      if (job.dispatched) {
        try {
          const state = await runControl(job, quickUrl(job))
          if (!currentQuick(job)) return
          if (state === 'CANCELLED') { confirmCancelled(job); return }
          if (state === 'STOP_REQUESTED') {
            panel.quickNotice = '停止已受理，但终态尚未确认，请在历史运行记录中刷新查看。'
            panel.quickStatus = state
          } else if (state === 'INTERRUPTED') {
            panel.quickStatus = state
            panel.quickNotice = '本次运行已中断，请查看历史运行记录。'
          } else if (state === 'SUCCEEDED') {
            panel.quickStatus = state
            panel.quickNotice = '账本显示任务已完成，但回答未能返回，请查看历史运行记录。'
          } else panel.quickStatus = state
        } catch { if (currentQuick(job)) panel.quickStatus = 'UNKNOWN' }
      }
      if (currentQuick(job) && !['STOP_REQUESTED', 'INTERRUPTED'].includes(panel.quickStatus)) {
        panel.quickError = job.stopIntent && !job.dispatched ? `未启动模型；登记或取消未确认：${error.message || '请求失败'}。请查看历史运行记录。` : (error.message || 'Agent 问答失败')
      }
    } finally {
      if (currentQuick(job)) {
        // If early cancellation could not be confirmed, never send the question anyway.
        if (job.stopIntent && !job.dispatched && panel.quickStatus !== 'CANCELLED') {
          panel.quickNotice = '未启动模型；如登记已写入，请查看历史运行记录确认状态。'
        }
        panel.quickLoading = false
        panel.quickStopping = false
        quickController = null
        quickJob = null
      }
    }
  }

  const stopResearch = async () => {
    const panel = sidebar.value
    const taskId = panel.researchTaskId
    if (!panel.loading || !taskId || panel.researchStopping || panel.researchStatus === 'STOP_REQUESTED') return
    const current = captureWorkspace()
    const matches = () => current() && sidebar.value === panel && panel.researchTaskId === taskId && panel.loading
    panel.researchStopping = true
    panel.researchStopError = ''
    try {
      const response = await apiRequest(`/analysis/research-tasks/${encodeURIComponent(taskId)}/stop?mediaId=${panel.mediaId}`, {method:'POST',signal:AbortSignal.timeout(15000)})
      if (!response.ok) throw new Error(await response.text() || '停止请求未确认')
      const data = await response.json()
      if (data?.taskId !== taskId || !['STOP_REQUESTED','CANCELLED'].includes(data.researchStatus)) throw new Error('停止响应未确认')
      if (matches()) {
        panel.researchStatus = data.researchStatus === 'CANCELLED' ? 'STOP_REQUESTED' : data.researchStatus
        panel.statusMessage = '停止已受理，等待服务端终态确认…'
      }
    } catch (error) {
      if (matches()) panel.researchStopError = '停止请求未确认，请重试或等待状态更新。'
    } finally {
      if (matches()) panel.researchStopping = false
    }
  }

  const submitAgent = async () => {
    const goal = sidebar.value.goal.trim()
    if (!goal || sidebar.value.loading) return
    historyRequestVersion += 1
    workspaceVersion += 1
    metadataRequestVersion += 1
    const isCurrent = captureWorkspace()
    const mediaId = sidebar.value.mediaId
    // 后端、SSE scope 与异步回调必须使用同一份归一化目标，否则前后空格会让当前任务判定失配。
    sidebar.value.goal = goal
    sidebar.value.error = ''
    saveGoalDraft(mediaId, goal)
    Object.assign(sidebar.value, {
      plan: null, trace: null, evaluation: null, feedback: null,
      followUp: '', followUpLoading: false, feedbackLoading: false,
    })
    if (demoMode) {
      sidebar.value.mode = 'result'
      sidebar.value.loading = true
      sidebar.value.plan = DEMO_PLAN
      sidebar.value.trace = DEMO_TRACE
      setTimeout(() => { if (isCurrent()) showDemoResult() }, 450)
      return
    }
    let mode = sidebar.value.analysisMode || 'GENERAL'
    if (mode === 'AUTO') {
      // 先把 AUTO 落定成具体模式,再提交。落定结果写回 sidebar.analysisMode,
      // 之后的状态查询 / 重跑 / 元信息刷新都用它,确保与提交端 key 完全一致。
      sidebar.value.mode = 'result'
      sidebar.value.loading = true
      sidebar.value.content = ''
      sidebar.value.statusMessage = '正在识别分析意图…'
      let decision = null
      try {
        decision = await routeMode(goal)
      } catch (error) {
        console.warn('intent routing failed', error)
      }
      // 路由是异步的,用户可能已切到别的视频或改了目标;仅当仍停留在同一任务时才落定并继续。
      if (!isCurrent() || sidebar.value.mediaId !== mediaId || sidebar.value.goal.trim() !== goal) return
      if (decision && decision.mode) {
        mode = decision.mode
        showMessage(`AI 已识别为「${modeTitle(mode)}」模式：${decision.reason || ''}`.trim())
      } else {
        mode = 'GENERAL'
        showMessage('意图识别暂不可用，已按通用模式分析', true)
      }
      sidebar.value.analysisMode = mode
    }
    // 记住这次实际使用的具体模式,重开面板时据此恢复,保证能查回本次分析结果。
    saveModeDraft(mediaId, mode)
    await analyze(mediaId, goal, mode)
  }

  const startNewAnalysis = () => {
    historyRequestVersion += 1
    workspaceVersion += 1
    sidebar.value.mode = 'compose'
    sidebar.value.loading = false
    sidebar.value.error = ''
  }

  const submitFollowUp = async () => {
    const isCurrent = captureWorkspace()
    const question = sidebar.value.followUp.trim()
    if (!question || sidebar.value.followUpLoading || sidebar.value.loading) return
    if (demoMode) {
      sidebar.value.content += `\n\n## 追问\n${question}\n\n根据 08:42 的讲解，迭代写法使用显式栈保存待访问节点，时间复杂度仍为 O(n)，额外空间复杂度为 O(h)。`
      sidebar.value.followUp = ''
      onAnswerAppended()
      return
    }

    const mediaId = sidebar.value.mediaId
    const goal = sidebar.value.goal
    const analysisMode = sidebar.value.analysisMode || 'GENERAL'
    sidebar.value.followUpLoading = true
    try {
      const params = new URLSearchParams({
        id: String(mediaId),
        question,
        goal,
        mode: analysisMode
      })
      const response = await apiRequest(`/analysis/follow-up?${params}`, { method: 'POST' })
      const answer = await response.text()
      if (!response.ok) throw new Error(answer || '追问失败')
      if (isCurrent() && isCurrentWorkspace(mediaId, 'ai', goal, analysisMode)) {
        sidebar.value.content += `\n\n## 追问\n${question}\n\n${answer}`
        sidebar.value.followUp = ''
        // 答案追加在长文末尾，主动带用户滚过去，否则会以为“点了没反应”。
        onAnswerAppended()
      }
    } catch (error) {
      if (isCurrent() && isCurrentWorkspace(mediaId, 'ai', goal, analysisMode)) {
        showMessage(`❌ ${error.message}`, true)
      }
    } finally {
      if (isCurrent() && isCurrentWorkspace(mediaId, 'ai', goal, analysisMode)) sidebar.value.followUpLoading = false
    }
  }

  const searchEvidence = async () => {
    const query = sidebar.value.evidenceQuery.trim()
    if (!query || sidebar.value.evidenceLoading) return
    const requestVersion = ++evidenceRequestVersion
    const mediaId = sidebar.value.mediaId
    sidebar.value.evidenceLoading = true
    sidebar.value.evidenceError = ''
    sidebar.value.evidenceResults = []
    try {
      if (demoMode) {
        const demoResults = [{
          startMs: 522000,
          endMs: 582000,
          source: 'ASR+OCR',
          snippet: '迭代遍历使用显式栈保存待访问节点，画面展示了前序遍历顺序。',
          transcript: '迭代遍历使用显式栈保存待访问节点。',
          ocrTexts: ['前序遍历：根节点、左子树、右子树']
        }]
        if (requestVersion === evidenceRequestVersion) {
          sidebar.value.evidenceResults = demoResults
        }
        return
      }
      const params = new URLSearchParams({
        id: String(mediaId),
        query
      })
      const response = await apiRequest(`/analysis/evidence-search?${params}`)
      if (!response.ok) {
        const detail = await response.text()
        throw new Error(detail || '视频证据检索失败')
      }
      const results = await response.json()
      if (requestVersion !== evidenceRequestVersion || sidebar.value.mediaId !== mediaId) return
      sidebar.value.evidenceResults = Array.isArray(results) ? results : []
      if (!sidebar.value.evidenceResults.length) {
        sidebar.value.evidenceError = '没有找到匹配的视频证据'
      }
    } catch (error) {
      if (requestVersion !== evidenceRequestVersion || sidebar.value.mediaId !== mediaId) return
      sidebar.value.evidenceResults = []
      sidebar.value.evidenceError = error.message || '视频证据检索失败'
    } finally {
      if (requestVersion === evidenceRequestVersion && sidebar.value.mediaId === mediaId) {
        sidebar.value.evidenceLoading = false
      }
    }
  }

  const sendFeedback = async rating => {
    const isCurrent = captureWorkspace()
    if (sidebar.value.feedbackLoading || sidebar.value.feedback === rating) return
    if (demoMode) {
      sidebar.value.feedback = rating
      showMessage('演示反馈已记录')
      return
    }
    const mediaId = sidebar.value.mediaId
    const goal = sidebar.value.goal
    const analysisMode = sidebar.value.analysisMode || 'GENERAL'
    sidebar.value.feedbackLoading = true
    try {
      const response = await apiRequest('/analysis/agent-feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mediaId, goal, mode: analysisMode, rating })
      })
      if (!response.ok) throw new Error(await response.text())
      if (isCurrent() && isCurrentWorkspace(mediaId, 'ai', goal, analysisMode)) {
        sidebar.value.feedback = rating
        showMessage('反馈已记录')
      }
    } catch (error) {
      if (isCurrent() && isCurrentWorkspace(mediaId, 'ai', goal, analysisMode)) {
        showMessage(`❌ ${error.message}`, true)
      }
    } finally {
      if (isCurrent() && isCurrentWorkspace(mediaId, 'ai', goal, analysisMode)) sidebar.value.feedbackLoading = false
    }
  }

  const retryPlayback = () => {
    if (sidebar.value.mediaId && !sidebar.value.playbackLoading) {
      loadPlayback(sidebar.value.mediaId)
    }
  }

  const handlePlaybackError = () => {
    if (!sidebar.value.playbackUrl) return
    sidebar.value.playbackUrl = ''
    sidebar.value.playbackError = '视频无法播放：可能是播放地址不可用，或视频编码不受当前浏览器支持。请重新加载；链接导入的视频可重新导入后再试。'
  }

  const resetWorkspace = () => {
    cancelQuick()
    workspaceVersion += 1
    historyRequestVersion += 1
    evidenceRequestVersion += 1
    sidebar.value = createSidebarState()
  }

  const discardMediaWorkspace = mediaId => {
    taskStreams.stopMedia(mediaId)
    try {
      localStorage.removeItem(goalDraftKey(mediaId))
      localStorage.removeItem(modeDraftKey(mediaId))
    } catch {
      // Storage being unavailable should not block media deletion.
    }
    if (sidebar.value.mediaId === mediaId) resetWorkspace()
  }

  return {
    sidebar,
    goalPresets: GOAL_PRESETS,
    analysisModes: ANALYSIS_MODES,
    traceStages,
    renderedMarkdown,
    renderedQuickAnswer,
    transcribe,
    closeSidebar,
    openAgent,
    openVideo,
    submitAgent,
    stopResearch,
    submitQuickQuestion,
    stopQuickQuestion,
    startNewAnalysis,
    showDemoResult,
    submitFollowUp,
    searchEvidence,
    sendFeedback,
    retryPlayback,
    handlePlaybackError,
    resetWorkspace,
    discardMediaWorkspace,
    formatPercent: value => `${Math.round((Number(value) || 0) * 100)}%`
  }
}

async function readSettledJson(result) {
  if (result.status !== 'fulfilled' || !result.value.ok) return null
  try {
    return await result.value.json()
  } catch (error) {
    console.warn('Agent metadata response is invalid', error)
    return null
  }
}

function modeTitle(value) {
  return ANALYSIS_MODES.find(m => m.value === value)?.title || value
}

function analysisScope(goal, mode) {
  return `${mode || 'GENERAL'}:${goal}`
}

function formatDuration(value) {
  const milliseconds = Number(value) || 0
  if (milliseconds < 1000) return `${Math.round(milliseconds)} 毫秒`
  return `${(milliseconds / 1000).toFixed(milliseconds < 10_000 ? 1 : 0)} 秒`
}

function goalDraftKey(mediaId) {
  return `dovideo:goal:${mediaId}`
}

function loadGoalDraft(mediaId) {
  try {
    return localStorage.getItem(goalDraftKey(mediaId)) || DEFAULT_GOAL
  } catch {
    return DEFAULT_GOAL
  }
}

function saveGoalDraft(mediaId, goal) {
  if (!mediaId || !goal?.trim()) return
  try {
    localStorage.setItem(goalDraftKey(mediaId), goal.trim())
  } catch {
    // Private browsing can disable storage; the current session still works.
  }
}

function modeDraftKey(mediaId) {
  return `dovideo:mode:${mediaId}`
}

function loadModeDraft(mediaId) {
  try {
    return localStorage.getItem(modeDraftKey(mediaId)) || 'GENERAL'
  } catch {
    return 'GENERAL'
  }
}

// 只持久化“具体模式”。AUTO 是临时选择,落定后才是真实模式;绝不把 AUTO 写进草稿,
// 否则重开时会用 AUTO 去查状态(后端按 GENERAL 解析),反而查不回真正的结果。
function saveModeDraft(mediaId, mode) {
  if (!mediaId || !mode || mode === 'AUTO') return
  try {
    localStorage.setItem(modeDraftKey(mediaId), mode)
  } catch {
    // Private browsing can disable storage; the current session still works.
  }
}

function createQuickRunId() {
  if (typeof globalThis.crypto?.randomUUID === 'function') return globalThis.crypto.randomUUID()
  if (!globalThis.crypto?.getRandomValues) throw new Error('secure random unavailable')
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128
  const hex = Array.from(bytes, b => b.toString(16).padStart(2,'0')).join('')
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`
}
