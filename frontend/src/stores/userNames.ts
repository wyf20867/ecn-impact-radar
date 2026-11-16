// 用户中文姓名映射：sys_user 属于锁定的 6 张表，运行期不增删列，
// 故姓名只在展示层维护——内置演示账号姓名 + 浏览器本地自定义（管理员新增/编辑时填写）。
// 不新增业务表、不改数据库，不对外发送任何数据。
const KEY = 'ecn-user-display-names'

const DEFAULT_NAMES: Record<string, string> = {
  admin1: '孙管',
  engineer1: '张工',
  quality1: '李质',
  purchase1: '王采',
  workshop1: '赵车',
  'local-seed': '陈工',
  'local-admin': '本地管理员',
  tests_rules: '规则测试',
}

function readExtra(): Record<string, string> {
  try {
    const raw = localStorage.getItem(KEY)
    return raw ? (JSON.parse(raw) as Record<string, string>) : {}
  } catch {
    return {}
  }
}

function writeExtra(map: Record<string, string>): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(map))
  } catch {
    // 存储不可用时静默降级，不影响主流程
  }
}

export function displayName(username: string | null | undefined): string {
  if (!username) return '—'
  return readExtra()[username] ?? DEFAULT_NAMES[username] ?? username
}

export function builtInName(username: string): string {
  return DEFAULT_NAMES[username] ?? ''
}

export function setUserName(username: string, name: string): void {
  const trimmed = name.trim()
  const map = readExtra()
  if (trimmed) map[username] = trimmed
  else delete map[username]
  writeExtra(map)
}

export function removeUserName(username: string): void {
  const map = readExtra()
  delete map[username]
  writeExtra(map)
}
