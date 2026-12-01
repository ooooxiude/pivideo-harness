import assert from 'node:assert/strict'
import test from 'node:test'
import { createBackendProxy } from '../vite.config.js'

const publicRoutes = ['/user', '/media', '/analysis', '/admin', '/health']

test('all public API route families default to FastAPI on port 8000', () => {
  const proxy = createBackendProxy({})
  assert.deepEqual(Object.keys(proxy), publicRoutes)
  for (const route of publicRoutes) {
    assert.deepEqual(proxy[route], { target: 'http://localhost:8000', changeOrigin: true })
  }
  assert.equal(proxy['/internal'], undefined)
})

test('Python proxy override applies to every public API route', () => {
  const proxy = createBackendProxy({
    VITE_PYTHON_PROXY_TARGET: 'http://localhost:8100',
    VITE_DEV_PROXY_TARGET: 'http://localhost:8200'
  })
  assert.deepEqual(new Set(Object.values(proxy).map(value => value.target)), new Set(['http://localhost:8100']))
})

test('shared proxy override is used when a Python target is absent', () => {
  const proxy = createBackendProxy({ VITE_DEV_PROXY_TARGET: 'http://localhost:8200' })
  assert.deepEqual(new Set(Object.values(proxy).map(value => value.target)), new Set(['http://localhost:8200']))
})

test('empty overrides retain the FastAPI default', () => {
  const proxy = createBackendProxy({ VITE_PYTHON_PROXY_TARGET: '', VITE_DEV_PROXY_TARGET: '' })
  assert.equal(proxy['/analysis'].target, 'http://localhost:8000')
})
