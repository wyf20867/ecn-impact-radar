import { ElMessage } from 'element-plus'
import { clearAuth, getToken, isAuthSwitching } from '@/stores/auth'
import type { Resp } from '@/types'

// 统一请求层：BASE_URL 用相对路径 '/'，由 vite dev proxy 把业务前缀转发到 8000。
// 所有响应都按后端 {code, msg, data} 处理：
//   - 非 0 code → ElMessage.error(msg)；
//   - 401 / 1001 → 清 token 并跳登录；
//   - 列表接口返回 data: {items, total, page, page_size}（见 types.ts 的 PageData）。
interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  body?: unknown
  params?: Record<string, string | number | undefined | null>
  // 登录 / 注册接口的 401 只表示「用户名或密码错误」，不能触发清 token 跳登录
  skipAuthRedirect?: boolean
}

function buildUrl(path: string, params?: RequestOptions['params']): string {
  const url = new URL(path, window.location.origin)
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== '') {
        url.searchParams.set(key, String(value))
      }
    }
  }
  return url.pathname + url.search
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, params, skipAuthRedirect = false } = options
  // multipart 不能手动设置 Content-Type（浏览器需自带 boundary），也不能 JSON.stringify。
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData
  const headers: Record<string, string> = isForm ? {} : { 'Content-Type': 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`

  const response = await fetch(buildUrl(path, params), {
    method,
    headers,
    body: body !== undefined ? (isForm ? body : JSON.stringify(body)) : undefined,
  })

  let payload: Resp<T>
  try {
    payload = (await response.json()) as Resp<T>
  } catch {
    payload = {
      code: response.status,
      msg: `请求失败（HTTP ${response.status}）`,
      data: null as unknown as T,
    }
  }

  // 401 / 1001：登录失效 → 清 token 并跳登录；登录接口自身失败不跳转。
  // 这里用 location.assign 而不是 router.push，避免 http.ts 与 router 形成循环依赖；
  // 清 token 后整页回到登录页，由未登录守卫接管后续导航。
  const unauthorized = response.status === 401 || payload.code === 1001
  if (unauthorized && !skipAuthRedirect) {
    clearAuth()
    // 主动退出 / 切账号时，旧账号在途请求的 401 属于预期，静默处理；
    // 真正被动失效（token 过期等）仍提示，并跳登录。
    if (!isAuthSwitching() && window.location.pathname !== '/login') {
      ElMessage.error(payload.msg || '登录已失效，请重新登录')
    }
    if (window.location.pathname !== '/login') {
      window.location.assign('/login')
    }
    return Promise.reject(new Error(payload.msg || '未登录'))
  }

  // 业务失败（含 403 / 404 / 409 / 422 及各类业务码）：统一展示后端 msg。
  if (payload.code !== 0) {
    ElMessage.error(payload.msg || '请求失败')
    return Promise.reject(new Error(payload.msg || `业务错误码 ${payload.code}`))
  }

  return payload.data
}
