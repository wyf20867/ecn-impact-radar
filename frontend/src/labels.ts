import type { Role } from '@/types'
import { displayName } from '@/stores/userNames'

// 与 backend/app/constants.py 对齐的展示映射，集中管理，避免各页面重复与跑偏。
export type TagType = 'success' | 'info' | 'warning' | 'danger' | 'primary'

export const STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'pending', label: '待签' },
  { value: 'signed', label: '已会签' },
  { value: 'logged', label: '已登记台账' },
  { value: 'published', label: '已发布' },
] as const

const STATUS_LABELS: Record<string, string> = {
  draft: '草稿', pending: '待签', signed: '已会签',
  logged: '已登记台账', published: '已发布',
}
export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}
const STATUS_TYPES: Record<string, TagType> = {
  draft: 'info', pending: 'warning', signed: 'primary',
  logged: 'primary', published: 'success',
}
export function statusTagType(status: string): TagType {
  return STATUS_TYPES[status] ?? 'info'
}
// 状态对应的彩色圆点类名，供页面图例 chip 使用
const STATUS_DOTS: Record<string, string> = {
  draft: 'info', pending: 'warning', signed: 'primary',
  logged: 'primary', published: 'success',
}
export function statusDot(status: string): string {
  return STATUS_DOTS[status] ?? 'info'
}

// 注册可选角色：管理员不允许通过注册接口创建（后端会拒绝），故不提供
export const ROLE_OPTIONS = [
  { value: 'ENGINEER', label: '工艺员 ENGINEER' },
  { value: 'QUALITY', label: '质量 QUALITY' },
  { value: 'PURCHASE', label: '采购 PURCHASE' },
  { value: 'WORKSHOP', label: '车间 WORKSHOP' },
] as const
export const ROLE_LABELS: Record<string, string> = {
  ENGINEER: '工艺员', QUALITY: '质量', PURCHASE: '采购',
  WORKSHOP: '车间', ADMIN: '管理员',
}
export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role
}

// 创建人展示名：created_by 存登录名用于留痕，仅展示层映射到中文姓名；
// 映射集中在 stores/userNames，与用户管理页姓名列保持一致；未映射账号原样显示。
export function creatorName(username: string | null | undefined): string {
  return displayName(username)
}

// 会签顺序：工艺 → 质量 → 采购 → 车间（与 backend/app/constants.py 一致）
export const SIGNOFF_ORDER: Role[] = ['ENGINEER', 'QUALITY', 'PURCHASE', 'WORKSHOP']

// 登录后按角色落地到「最贴合其职责」的页面，让不同角色进入不同的工作台：
// 工艺员建单 → ECN 录入；质量 / 采购 / 车间会签 → 会签；管理员 → 用户管理。
export function homeRouteForRole(role: string): string {
  switch (role) {
    case 'ADMIN':
      return '/users'
    case 'QUALITY':
    case 'PURCHASE':
    case 'WORKSHOP':
      return '/signoff'
    default:
      return '/ecn'
  }
}

export const OBJECT_TYPE_OPTIONS = [
  { value: 'BOM_NODE', label: 'BOM 节点 · 清单至少 1 条' },
  { value: 'WORK_INSTRUCTION', label: '作业指导书 · 清单至少 1 条' },
  { value: 'PROCESS_CARD', label: '工序卡 · 可选' },
  { value: 'GAUGE_LIST', label: '检具清单 · 可选' },
] as const
const OBJECT_TYPE_LABELS: Record<string, string> = {
  BOM_NODE: 'BOM 节点', WORK_INSTRUCTION: '作业指导书',
  PROCESS_CARD: '工序卡', GAUGE_LIST: '检具清单',
}
export function objectTypeLabel(type: string): string {
  return OBJECT_TYPE_LABELS[type] ?? type
}

const ITEM_STATUS_LABELS: Record<string, string> = {
  draft: '草稿', confirmed: '已确认', signed: '已会签', rejected: '已驳回',
}
export function itemStatusLabel(status: string): string {
  return ITEM_STATUS_LABELS[status] ?? status
}
const SIGNOFF_STATUS_LABELS: Record<string, string> = {
  pending: '待签', approved: '已确认',
  withdrawn: '已撤回', rejected: '已驳回',
}
export function signoffStatusLabel(status: string): string {
  return SIGNOFF_STATUS_LABELS[status] ?? status
}
const SIGNOFF_STATUS_TYPES: Record<string, TagType> = {
  pending: 'info', approved: 'success', withdrawn: 'info', rejected: 'danger',
}
export function signoffStatusTagType(status: string): TagType {
  return SIGNOFF_STATUS_TYPES[status] ?? 'info'
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  return value.replace('T', ' ').slice(0, 19)
}
