// 用户管理操作日志（仅浏览器本地留痕，不新增业务表、不改后端 6 张表）。
// 目的：管理员在本机能回看「谁在什么时候新建/改角色/重置口令/删除了哪个账号」。
// 注意：这是本地演示环境的辅助痕迹，不替代服务端审计；不对外发送任何数据。
export interface UserAuditEntry {
  id: string
  at: string
  action: string
  username: string
  detail: string
  operator: string
}

const KEY = 'ecn-user-audit-log'
const MAX = 100

function read(): UserAuditEntry[] {
  try {
    const raw = localStorage.getItem(KEY)
    return raw ? (JSON.parse(raw) as UserAuditEntry[]) : []
  } catch {
    return []
  }
}

function write(entries: UserAuditEntry[]): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(entries.slice(0, MAX)))
  } catch {
    // 存储不可用时静默降级，不影响主流程
  }
}

export const userAudit = {
  list(): UserAuditEntry[] {
    return read()
  },
  add(entry: Omit<UserAuditEntry, 'id' | 'at'>): void {
    const now = new Date()
    const at = now.toLocaleString('zh-CN', { hour12: false })
    const record: UserAuditEntry = {
      ...entry,
      id: `${now.getTime()}-${Math.random().toString(36).slice(2, 8)}`,
      at,
    }
    write([record, ...read()])
  },
  clear(): void {
    write([])
  },
}
