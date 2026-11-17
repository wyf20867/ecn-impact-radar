import { reactive } from 'vue'
import type { UserInfo } from '@/types'

// 登录态单例：token / 用户信息写 localStorage；reactive 让 App.vue 顶部栏实时刷新。
const TOKEN_KEY = 'ecn_radar_token'
const USER_KEY = 'ecn_radar_user'

interface AuthState {
  token: string
  user: UserInfo | null
}

function readUser(): UserInfo | null {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? (JSON.parse(raw) as UserInfo) : null
  } catch {
    return null
  }
}

export const authState = reactive<AuthState>({
  token: localStorage.getItem(TOKEN_KEY) ?? '',
  user: readUser(),
})

export function getToken(): string {
  return authState.token
}

export function setAuth(token: string, user: UserInfo): void {
  authState.token = token
  authState.user = user
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

export function clearAuth(): void {
  authState.token = ''
  authState.user = null
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

// 主动退出 / 切换账号后，上一账号在途请求可能返回 401。这类 401 是预期内的，
// 不该再弹红色报错。标记一个短时间窗口，请求层只在这段窗口内静默 401。
let authSwitchUntil = 0
export function markAuthSwitch(): void {
  authSwitchUntil = Date.now() + 5000
}
export function isAuthSwitching(): boolean {
  return Date.now() < authSwitchUntil
}
