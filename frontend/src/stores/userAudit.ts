// 业务操作日志（仅浏览器本地留痕，不新增业务表、不改后端 6 张表）。
// 记录本机的关键写操作：用户管理 / ECN 录入 / 影响项核对 / 会签 / 台账。
// 注意：本地演示环境的辅助痕迹，不替代服务端审计；不对外发送任何数据。
export interface UserAuditEntry {
  id: string
  at: string
  module: string      // 业务模块：用户管理 / ECN 录入 / 影响项 / 会签 / 台账
  action: string      // 动作：新增 / 编辑 / 删除 / 提交 / 确认 / 退回 / 发布 等
  username: string    // 操作对象（账号、ECN 编号、影响对象等）
  detail: string
  operator: string    // 操作人登录名
}

const KEY = 'ecn-user-audit-log'
const MAX = 200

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
  add(entry: Omit<UserAuditEntry, 'id' | 'at' | 'module'> & { module?: string }): void {
    const now = new Date()
    const at = now.toLocaleString('zh-CN', { hour12: false })
    const record: UserAuditEntry = {
      ...entry,
      module: entry.module ?? '用户管理',
      id: `${now.getTime()}-${Math.random().toString(36).slice(2, 8)}`,
      at,
    }
    write([record, ...read()])
  },
  clear(): void {
    write([])
  },
}

// 各业务页面统一调用：module=模块名, action=动作, target=操作对象, detail=变更详情
export function logAction(
  module: string,
  action: string,
  target: string,
  detail: string,
  operator: string,
): void {
  userAudit.add({ module, action, username: target, detail, operator })
}
