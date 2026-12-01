let authenticated = false
let sessionVersion = 0
export const isDesktopClient = () => typeof window !== 'undefined' && typeof window.pivideo?.workspace === 'function'
export const desktopHasSession = () => authenticated
export const desktopSetSession = () => { authenticated = true; sessionVersion += 1 }
export const desktopClearSession = () => { authenticated = false; sessionVersion += 1 }
export function captureDesktopSession() { const version = sessionVersion; return () => version === sessionVersion }

const actions = {
  'POST /user/login': 'login', 'POST /user/register': 'register', 'POST /user/logout': 'logout',
  'GET /media/list': 'mediaList', 'GET /media/playback': 'playback', 'DELETE /media/delete': 'deleteMedia',
  'POST /media/init-upload': 'initUpload', 'GET /media/upload-status': 'uploadStatus',
  'POST /media/upload-chunk': 'uploadChunk', 'POST /media/complete-upload': 'completeUpload', 'POST /media/upload-url': 'uploadURL',
  'POST /analysis/route': 'route', 'POST /analysis/ai': 'submit', 'GET /analysis/analysis-status': 'status',
  'GET /analysis/agent-plan': 'plan', 'GET /analysis/agent-evaluation': 'evaluation', 'GET /analysis/agent-trace': 'trace',
  'GET /analysis/agent-feedback': 'getFeedback', 'POST /analysis/agent-feedback': 'feedback', 'POST /analysis/agent-revise': 'revise',
  'GET /analysis/evidence-search': 'evidenceSearch', 'POST /analysis/follow-up': 'followUp',
  'POST /analysis/transcribe': 'transcribe', 'GET /analysis/transcription-status': 'transcriptionStatus',
}
const abortError = () => new DOMException('操作已取消', 'AbortError')
const checkAbort = signal => { if (signal?.aborted) throw abortError() }
function cancellable(promise, signal) {
  if (!signal) return promise
  checkAbort(signal)
  return new Promise((resolve, reject) => {
    const abort = () => reject(abortError())
    signal.addEventListener('abort', abort, { once: true })
    promise.then(resolve, reject).finally(() => signal.removeEventListener('abort', abort))
  })
}
function responseOf(reply) {
  const payload = reply.data ?? null
  return {
    ok: reply.ok, status: reply.status, headers: new Headers({ 'content-type': 'application/json' }),
    json: async () => payload,
    text: async () => reply.ok ? (typeof payload === 'string' ? payload : payload == null ? '' : JSON.stringify(payload)) : (reply.error || '请求失败，请重试'),
  }
}
async function invoke(action, params, body, signal) {
  checkAbort(signal)
  const isCurrent = captureDesktopSession()
  const reply = await cancellable(window.pivideo.workspace({ protocolVersion: 1, action, params, body }), signal)
  checkAbort(signal)
  if (!reply || typeof reply.ok !== 'boolean' || !Number.isInteger(reply.status)) throw new Error('桌面服务回执异常')
  if (reply.status === 401 && authenticated && isCurrent() && !['login', 'register', 'logout'].includes(action)) {
    desktopClearSession()
    window.dispatchEvent(new Event('auth-expired'))
  }
  if (action === 'login' && reply.ok && reply.data?.authenticated) reply.data = { ...reply.data, token: 'desktop-session' }
  return reply
}

async function eventResponse(action, params, signal) {
  const first = await invoke(action, params, null, signal)
  if (!first.ok) return responseOf(first)
  let stopped = false, timer, wake
  const encoder = new TextEncoder()
  const isCurrent = captureDesktopSession()
  const body = new ReadableStream({
    start(controller) {
      const stop = () => { if (stopped) return; stopped = true; clearTimeout(timer); wake?.(); try { controller.close() } catch {} }
      signal?.addEventListener('abort', stop, { once: true })
      const run = async () => {
        let reply = first
        try {
          while (!stopped && isCurrent()) {
            if (!reply.ok) { const error = new Error(reply.error || '状态查询失败'); error.status = reply.status; throw error }
            controller.enqueue(encoder.encode(`data: ${JSON.stringify(reply.data)}\n\n`))
            if (['COMPLETED', 'FAILED'].includes(reply.data?.state)) break
            await new Promise(resolve => { wake = resolve; timer = setTimeout(resolve, 1500) })
            if (stopped || !isCurrent()) break
            reply = await invoke(action, params, null, signal)
          }
          stop()
        } catch (error) {
          if (!stopped) { stopped = true; controller.error(error) }
        } finally { signal?.removeEventListener('abort', stop) }
      }
      run()
    },
    cancel() { stopped = true; clearTimeout(timer); wake?.() },
  })
  return new Response(body, { status: 200, headers: { 'content-type': 'text/event-stream' } })
}

export async function desktopRequest(route, options = {}) {
  if (typeof route !== 'string' || !route.startsWith('/') || route.startsWith('//')) throw new Error('桌面不支持此请求')
  const parsed = new URL(route, 'http://desktop.invalid')
  const method = (options.method || 'GET').toUpperCase()
  const params = Object.fromEntries(parsed.searchParams)
  delete params._t
  if (method === 'GET' && ['/analysis/analysis-events', '/analysis/transcription-events'].includes(parsed.pathname)) {
    return eventResponse(parsed.pathname.includes('transcription') ? 'transcriptionStatus' : 'status', params, options.signal)
  }
  const action = actions[`${method} ${parsed.pathname}`]
  if (!action) throw new Error('桌面不支持此请求')
  let body = null
  if (options.body instanceof FormData) {
    if (action === 'uploadChunk') {
      const file = options.body.get('file')
      if (!(file instanceof Blob) || !file.size || file.size > 5 * 1024 * 1024) throw new Error('上传分片大小无效')
      body = {
        uploadId: options.body.get('uploadId'), chunkIndex: options.body.get('chunkIndex'), totalChunks: options.body.get('totalChunks'),
        file: { name: file.name || 'chunk.bin', type: file.type || 'application/octet-stream', bytes: await file.arrayBuffer() },
      }
    } else body = Object.fromEntries(options.body)
  } else if (typeof options.body === 'string') {
    try { body = JSON.parse(options.body) } catch { throw new Error('请求内容无效') }
  } else if (options.body != null) throw new Error('请求内容无效')
  if (action === 'login' && body) body = { username: body.username, password: body.password }
  const reply = await invoke(action, params, body, options.signal)
  return responseOf(reply)
}

export async function restoreDesktopSession() {
  if (!isDesktopClient()) return null
  const reply = await invoke('session', {}, null)
  if (reply.ok && reply.data?.authenticated) { desktopSetSession(); return reply.data.userInfo }
  desktopClearSession()
  return null
}
