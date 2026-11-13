import { fileURLToPath, URL } from 'node:url'
import { defineConfig, type ProxyOptions } from 'vite'
import vue from '@vitejs/plugin-vue'

// 后端 FastAPI 地址（本地复现环境）。前端 BASE_URL 用相对路径 '/'，
// 下列业务前缀统一由 dev proxy 转发到 8000，避免跨域与硬编码 host。
const backend = 'http://127.0.0.1:8000'
const prefixes = [
  '/auth',
  '/ecn',
  '/impact-items',
  '/signoffs',
  '/change-logs',
  '/docs',
  '/health',
]
const proxy = Object.fromEntries(
  prefixes.map((p) => [p, { target: backend, changeOrigin: true }]),
) as Record<string, ProxyOptions>

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: { proxy },
})
