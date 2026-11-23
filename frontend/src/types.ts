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

// ============================================================
// 项目二：RAG 检索策略 / A-B 对比 / 切块预览 / 多轮对话辅助
// ============================================================

/** 一条可开关的检索策略 */
export interface RagStrategy {
  id: string
  label: string
  desc: string
}

/** 检索管线中的一个处理模块（matches / rerank 等），enabled 为当前是否启用 */
export interface RagModule {
  id: string
  label: string
  desc: string
  enabled: boolean
}

/** GET /docs/strategies */
export interface StrategiesData {
  available: RagStrategy[]
  enabled: string[]
  modules: RagModule[]
}

/** PUT /docs/strategies */
export interface StrategiesUpdateResult {
  enabled: string[]
  message: string
}

/** A/B 对比中单条命中（citation 字段 + score），结构与 DocHit 的回链字段一致 */
export interface AbHit {
  title: string
  file_name: string
  page: number | string
  excerpt: string
  score: number
  preview_url: string | null
}

export interface AbSide {
  items: AbHit[]
  returned: number
  /** 回答级对比：用默认 engineer 模板按本侧 citations 拼装的答案 */
  answer: string
}

/** GET /docs/ab-compare */
export interface AbCompareData {
  query: string
  before: AbSide
  after: AbSide
  enabled: string[]
  note: string
}

/** GET /docs/chunks-preview 中的单个切块 */
export interface ChunkItem {
  idx: number
  page: number | string
  text_len: number
  preview: string
}

/** GET /docs/chunks-preview */
export interface ChunksPreviewData {
  file_name: string
  chunk_size: number
  overlap: number
  chunks: ChunkItem[]
  supported_formats: string[]
  note: string
}

/** POST /docs/chat 引用出处（每条可点回原文） */
export interface ChatCitation {
  title: string
  file_name: string
  page: string
  preview_url: string
  excerpt: string
}

/** 对话历史消息：content 为本轮文本，role 为 user/assistant */
export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

/** POST /docs/chat 出参 / 入参共用的模板口径：custom 表示使用自定义模板正文 */
export type ChatTemplate = 'engineer' | 'audit' | 'custom'

/** POST /docs/chat */
export interface ChatData {
  answer: string
  citations: ChatCitation[]
  template: ChatTemplate
  query: string
  mode: string
  /** 自定义模板正文（template=custom 时生效，含 {query}/{citations} 占位符） */
  template_text?: string | null
}

/** POST /docs/chat-stream 的 citations 事件载荷 */
export interface ChatCitationEvent {
  event: 'citations'
  citations: ChatCitation[]
}

/** POST /docs/chat-stream 的逐字分片事件载荷 */
export interface ChatDeltaEvent {
  delta: string
}

/** POST /docs/upload 成功返回：仅解析预览，不入库 */
export interface UploadResult {
  file_name: string
  size_bytes: number
  supported_formats: string[]
  doc_type: string
  pages: { page: string; text: string }[]
  preview: string
  accepted: boolean
  note: string
}

/** POST /docs/chat-compare 单侧结果 */
export interface ChatCompareSide {
  answer: string
  citations: ChatCitation[]
}

/** POST /docs/chat-compare */
export interface ChatCompareData {
  query: string
  engineer: ChatCompareSide
  audit: ChatCompareSide
  same_citations: boolean
  note: string
}

// ============================================================
// 项目三：智能体意图路由 / 执行计划 / 完整运行记录
// ============================================================

export type AgentMode = 'auto' | 'routine' | 'miss_scan' | 'version_change'

/** 确定性路由决策：mode / 中文标签 / 理由 / 命中关键词 / 建议工具 */
export interface RouteDecision {
  mode: string
  label: string
  reason: string
  signals: string[]
  tools: string[]
}

/** 执行计划中的一步 */
export interface PlanStep {
  step: number
  agent: string
  action: string
  depends_on: number[]
}

/** 运行记录：6 段中文字段 + 序号 / 智能体标识（首条为 ROUTER） */
export interface AgentRunlogRecord {
  seq: number
  agent_id: string
  任务判断: string
  工具选择: string
  调用参数: unknown
  返回结果: unknown
  写操作: unknown
  失败处理: string
}

/** POST /agent/preview 返回体（旧字段全部保留，新增 Trace/Plan 字段） */
export interface PreviewResult {
  ok: boolean
  stage?: string
  errors?: string[]
  ecn_no?: string
  ecn_id?: number
  final_status?: string
  part_no?: string
  part_version?: string
  summary?: string
  candidate_count?: number
  evidenced_count?: number
  candidates?: {
    object_type: string
    object_ref: string
    evidence_file: string
    evidence_page: string
    reason: string
  }[]
  tool_calls?: { tool: string; label?: string; hits?: number }[]
  a4_precheck_pass?: boolean
  a5_gate?: string
  runlog_records?: number
  runlog_ok?: boolean
  route?: RouteDecision
  plan?: PlanStep[]
  steps?: number
  tool_inventory?: Record<string, number>
  runlog_path?: string
  runlog?: AgentRunlogRecord[]
  note?: string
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
