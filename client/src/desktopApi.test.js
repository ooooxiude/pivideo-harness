import test from 'node:test'
import assert from 'node:assert/strict'
import { desktopRequest, desktopHasSession, desktopSetSession, desktopClearSession, captureDesktopSession } from './desktopApi.js'

test('desktop adapter maps fixed operations and never sends a browser bearer', async () => {
  const calls = []
  globalThis.window = new EventTarget()
  window.pivideo = { workspace: async input => { calls.push(input); return { ok: true, status: 200, data: input.action === 'login' ? { userInfo: { id: 1 }, authenticated: true } : [], error: null } } }
  const login = await desktopRequest('/user/login', { method: 'POST', body: JSON.stringify({ username: 'lab_user', password: 'fake-password', nickname: '' }) })
  assert.equal((await login.json()).token, 'desktop-session')
  desktopSetSession('desktop-session')
  await desktopRequest('/media/list?_t=123', { headers: { Authorization: 'Bearer forged' } })
  assert.deepEqual(calls[1], { protocolVersion: 1, action: 'mediaList', params: {}, body: null })
  assert.equal(Object.hasOwn(calls[0].body, 'nickname'), false)
  assert.equal(desktopHasSession(), true)
  await assert.rejects(desktopRequest('https://example.com/media/list'), /不支持/)
  await assert.rejects(desktopRequest('/internal/pi/runs/progress', { method: 'POST' }), /不支持/)
  desktopClearSession()
})

test('desktop uploads serialize only a bounded user-selected chunk', async () => {
  let seen
  window.pivideo.workspace = async input => { seen = input; return { ok: true, status: 200, data: null, error: null } }
  const form = new FormData()
  form.append('uploadId', 'lab-upload')
  form.append('chunkIndex', '0'); form.append('totalChunks', '1')
  form.append('file', new Blob(['sample bytes']))
  await desktopRequest('/media/upload-chunk', { method: 'POST', body: form })
  assert.equal(seen.action, 'uploadChunk')
  assert.equal(seen.body.uploadId, 'lab-upload')
  assert.equal(new TextDecoder().decode(seen.body.file.bytes), 'sample bytes')
  assert.ok(!JSON.stringify(seen).includes('filePath'))
})

test('desktop task events read status to a terminal state and support cancellation', async () => {
  const calls = []
  window.pivideo.workspace = async input => { calls.push(input); return { ok: true, status: 200, data: { state: 'COMPLETED', result: 'saved', message: 'done' }, error: null } }
  const response = await desktopRequest('/analysis/analysis-events?id=1&goal=summary&mode=GENERAL')
  const text = await response.text()
  assert.match(text, /data:.*COMPLETED/)
  assert.equal(calls[0].action, 'status')
  assert.equal(calls[0].params.goal, 'summary')
  const controller = new AbortController(); controller.abort()
  await assert.rejects(desktopRequest('/media/list', { signal: controller.signal }), e => e.name === 'AbortError')
})

test('a stale desktop 401 cannot clear a later session', async () => {
  desktopSetSession('desktop-session')
  let release
  window.pivideo.workspace = () => new Promise(resolve => { release = resolve })
  const before = captureDesktopSession()
  const pending = desktopRequest('/media/list')
  desktopSetSession('desktop-session')
  release({ ok: false, status: 401, data: null, error: 'expired' })
  await pending
  assert.equal(before(), false)
  assert.equal(desktopHasSession(), true)
  desktopClearSession()
})
