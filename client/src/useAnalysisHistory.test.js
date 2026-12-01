import assert from 'node:assert/strict'
import test, { beforeEach } from 'node:test'
import { useAnalysisHistory } from './useAnalysisHistory.js'
import { setAuthToken } from './api.js'

const json = data => Response.json({ code: 0, message: 'success', data })
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done }); return { promise, resolve } }
beforeEach(() => {
  const storage = new Map()
  globalThis.localStorage = { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v) }
  setAuthToken('test-token')
})

test('history uses read-only requests and paginates', async () => {
  const urls = []
  globalThis.fetch = async (url, options) => {
    assert.equal(options.method, undefined)
    urls.push(url)
    return json({ items: [{ mediaId: urls.length }], hasMore: urls.length === 1 })
  }
  const history = useAnalysisHistory()
  await history.load()
  await history.load(true)
  assert.match(urls[1], /offset=1/)
  assert.equal(history.items.value.length, 2)
  assert.equal(history.hasMore.value, false)
})

test('switching records or returning rejects late detail responses', async () => {
  const first = deferred()
  globalThis.fetch = async url => url.endsWith('/old') ? first.promise : json({ available: true, content: 'new report' })
  const history = useAnalysisHistory()
  const old = history.open({ mediaId: 8, digest: 'old' })
  await history.open({ mediaId: 8, digest: 'new' })
  first.resolve(json({ available: true, content: 'old report' }))
  await old
  assert.equal(history.selected.value.content, 'new report')
  const late = deferred()
  globalThis.fetch = () => late.promise
  const pending = history.open({ mediaId: 8, digest: 'late' })
  history.back()
  late.resolve(json({ available: true, content: 'late report' }))
  await pending
  assert.equal(history.selected.value, null)
})

test('account changes and unmount reject late lists', async () => {
  const response = deferred()
  globalThis.fetch = () => response.promise
  const history = useAnalysisHistory()
  const pending = history.load()
  setAuthToken('another-user')
  history.dispose()
  response.resolve(json({ items: [{ goal: 'private' }], hasMore: false }))
  await pending
  assert.deepEqual(history.items.value, [])
})

test('failed loads remain retryable', async () => {
  globalThis.fetch = async () => { throw new Error('offline') }
  const history = useAnalysisHistory()
  await history.load()
  assert.ok(history.error.value)
  assert.equal(history.loading.value, false)
  globalThis.fetch = async () => json({ items: [], hasMore: false })
  await history.load()
  assert.equal(history.error.value, '')
})
