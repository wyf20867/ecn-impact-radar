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
  '/audit',
  '/agent',
  '/health',
]
// bypass：浏览器「页面导航」请求（Accept 含 text/html，如直接输入 /ecn 或刷新）
// 不能转发给后端——否则 SPA 路由 /ecn 会被 dev proxy 劫持成裸 JSON；
// 返回 '/index.html' 交给 SPA 接管，真正的 API 调用（Accept 为 json）仍正常转发。
const proxy = Object.fromEntries(
  prefixes.map((p) => [
    p,
    {
      target: backend,
      changeOrigin: true,
      bypass(req) {
        // PDF 即使在浏览器新标签/iframe 中打开，Accept 也含 text/html；
        // 必须放行给后端，否则会被 SPA 兜底成 index.html 并跳回 /ecn。
        const url = String(req.url ?? '')
        if (url.startsWith('/docs/pdf/')) return undefined
        const accept = String(req.headers.accept ?? '')
        if (accept.includes('text/html')) return '/index.html'
        return undefined
      },
    },
  ]),
) as Record<string, ProxyOptions>

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: { proxy },
})
