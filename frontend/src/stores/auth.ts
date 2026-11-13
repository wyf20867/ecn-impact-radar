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
