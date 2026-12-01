import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export function createBackendProxy(env) {
  const target = env.VITE_PYTHON_PROXY_TARGET || env.VITE_DEV_PROXY_TARGET || 'http://localhost:8000'
  return Object.fromEntries(
    ['/user', '/media', '/analysis', '/admin', '/health'].map(path => [
      path,
      { target, changeOrigin: true }
    ])
  )
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '..', '')
  return {
    envDir: '..',
    plugins: [vue()],
    server: {
      proxy: createBackendProxy(env)
    }
  }
})
