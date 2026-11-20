// 与后端 Pydantic V2 出参 / 入参逐字段对齐（见 backend/app/schemas.py、constants.py）。
// 状态 / 角色 / 对象类型全部用具体联合类型，编译期即可发现拼写错误，不用 any。

export type Role = 'ENGINEER' | 'QUALITY' | 'PURCHASE' | 'WORKSHOP' | 'ADMIN'
export type EcnStatus = 'draft' | 'pending' | 'signed' | 'logged' | 'published'
export type ItemStatus = 'draft' | 'confirmed' | 'signed' | 'rejected'
export type SignoffStatus = 'pending' | 'approved' | 'rejected'
export type SignoffAction = 'approve' | 'reject' | 'withdraw'
export type ObjectType = 'BOM_NODE' | 'WORK_INSTRUCTION' | 'PROCESS_CARD' | 'GAUGE_LIST'

export interface UserInfo {
  id: number
  username: string
  role: Role | string
  created_at: string | null
}

export interface LoginResult {
  access_token: string
  token_type: string
  user: UserInfo
}

// 管理员用户管理入参（仅 ADMIN 可用，对应 backend/app/routers/auth.py）
export interface AdminUserCreatePayload {
  username: string
  password: string
  role: Role | string
}
export interface AdminUserUpdatePayload {
  role?: Role | string | null
  password?: string | null
}

export interface Ecn {
  id: number
  ecn_no: string
  title: string | null
  part_no: string | null
  part_version: string | null
  summary: string | null
  safety_flag: number // 0 普通件 / 1 安全件
  status: EcnStatus | string
  created_by: string | null
  created_at: string | null
}
export interface EcnCreatePayload {
  ecn_no: string
  title: string
  part_no: string
  part_version: string
  summary: string | null
  safety_flag: number
}
export interface EcnUpdatePayload {
  title?: string
  part_no?: string
  part_version?: string
  summary?: string | null
  safety_flag?: number
}

export interface ImpactItem {
  id: number
  ecn_id: number
  object_type: ObjectType | string
  object_ref: string
  evidence_file: string | null
  evidence_page: string | null
  evidence_bom_row: string | null
  source: string | null
  status: ItemStatus | string
  updated_by: string | null
  updated_at: string | null
}
export interface ImpactItemCreatePayload {
  ecn_id: number
  object_type: ObjectType | string
  object_ref: string
  evidence_file?: string | null
  evidence_page?: string | null
  evidence_bom_row?: string | null
  source?: string
}
export interface ImpactItemUpdatePayload {
  object_type?: ObjectType | string
  object_ref?: string
  evidence_file?: string | null
  evidence_page?: string | null
  evidence_bom_row?: string | null
  source?: string
}

export interface Signoff {
  id: number
  ecn_id: number
  role: Role | string
  approver: string | null
  opinion: string | null
  status: SignoffStatus | string
  signed_at: string | null
}
export interface SignoffCreatePayload {
  ecn_id: number
  role: Role | string
  action: SignoffAction
  opinion?: string | null
}
// POST /signoffs 返回体在 Signoff 基础上附带后端 hint 与主单最新状态
export interface SignoffResult extends Signoff {
  hint?: {
    signoff_order?: string[]
    note?: string
    next?: string
    pending_roles?: string[]
  }
  ecn_status?: EcnStatus | string
}

export interface ChangeLog {
  id: number
  ecn_id: number
  action: string | null
  from_version: string | null
  to_version: string | null
  operator: string | null
  workshop_notified: number // 0 / 1
  published_at: string | null
  created_at: string | null
}
export interface ChangeLogCreatePayload {
  ecn_id: number
  action?: string | null
  from_version?: string | null
  to_version?: string | null
  workshop_notified: number
}

// /docs/search（D5 由另一线补强）与 /docs/preview 的返回；本地为复现用模拟语料。
export interface DocHit {
  title: string
  file_name: string
  // 后端 /docs/search 的 page 为字符串页码（如 "12"），契约中也可能以数字出现
  page: number | string
  excerpt: string
  score: number
  part_no: string | null
  doc_version: string | null
  chunk_id: string | null
  preview_url: string | null
}
export interface DocSearchData {
  query: string
  part_no: string | null
  top_k: number
  items: DocHit[]
  returned: number
  enabled: boolean
  source: string
  placeholder?: string
}
export interface DocPreviewData {
  title: string
  file_name: string
  page: number | string
  doc_type: string | null
  part_no: string | null
  doc_version: string | null
  text: string
  chunk_id: string | null
  simulated: boolean
  pdf_url: string | null
  pdf_page: number | null
  pdf_kind: string
  pdf_source_url: string | null
}

// 统一返回外壳与列表分页外壳
export interface Resp<T> {
  code: number
  msg: string
  data: T
}
export interface PageData<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}
export interface IdResult {
  id: number
}
