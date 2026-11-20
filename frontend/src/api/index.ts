import { request } from './http'
import { getToken } from '@/stores/auth'
import type {
  AdminUserCreatePayload,
  AdminUserUpdatePayload,
  ChangeLog,
  ChangeLogCreatePayload,
  DocPreviewData,
  DocSearchData,
  Ecn,
  EcnCreatePayload,
  EcnUpdatePayload,
  IdResult,
  ImpactItem,
  ImpactItemCreatePayload,
  ImpactItemUpdatePayload,
  LoginResult,
  PageData,
  Signoff,
  SignoffCreatePayload,
  SignoffResult,
  UserInfo,
} from '@/types'

// 业务接口集中在此，页面只调这里的函数；字段与后端 schemas.py / constants.py 对齐。
export const api = {
  // 认证
  register: (body: { username: string; password: string; role: string }) =>
    request<UserInfo>('/auth/register', { method: 'POST', body, skipAuthRedirect: true }),
  login: (body: { username: string; password: string }) =>
    request<LoginResult>('/auth/login', { method: 'POST', body, skipAuthRedirect: true }),
  me: () => request<UserInfo>('/auth/me'),

  // 用户管理（仅 ADMIN）：列表 / 新建 / 改角色与口令 / 删除
  listUsers: (params: { role?: string; keyword?: string; page: number; page_size: number }) =>
    request<PageData<UserInfo>>('/auth/users', { params }),
  createUser: (body: AdminUserCreatePayload) =>
    request<UserInfo>('/auth/users', { method: 'POST', body }),
  updateUser: (id: number, body: AdminUserUpdatePayload) =>
    request<UserInfo>(`/auth/users/${id}`, { method: 'PUT', body }),
  deleteUser: (id: number) => request<IdResult>(`/auth/users/${id}`, { method: 'DELETE' }),

  // 历史操作留痕（只读汇总现有业务表）
  auditHistory: () => request<{
    items: { at: string; module: string; action: string; target: string; detail: string; operator: string }[]
    total: number
  }>('/audit/history'),

  // ECN 主表
  listEcn: (params: { part_no?: string; status?: string; page: number; page_size: number }) =>
    request<PageData<Ecn>>('/ecn', { params }),
  // 新增表单辅助：建议编号 + 零件号/版本候选（只读）
  nextEcnNo: () => request<{ ecn_no: string }>('/ecn/next-no'),
  partCandidates: () => request<{ part_no: string[]; part_version: string[] }>('/ecn/part-candidates'),
  createEcn: (body: EcnCreatePayload) => request<Ecn>('/ecn', { method: 'POST', body }),
  updateEcn: (id: number, body: EcnUpdatePayload) =>
    request<Ecn>(`/ecn/${id}`, { method: 'PUT', body }),
  deleteEcn: (id: number) => request<IdResult>(`/ecn/${id}`, { method: 'DELETE' }),
  // 提交会签：人工确认点，页面必须 ElMessageBox.confirm 二次确认后才调用
  submitEcn: (id: number) => request<Ecn>(`/ecn/${id}/submit`, { method: 'POST' }),
  // 撤回提交：与「退回重算」不同，只在无人表态前收回提交，不写 signoff 留痕
  withdrawEcn: (id: number) => request<Ecn & { hint?: string }>(`/ecn/${id}/withdraw`, { method: 'POST' }),
  // 人工发布：只能由人点击触发，页面必须二次确认后才调用，系统无定时 / 后台触发点
  publishEcn: (id: number) => request<Ecn>(`/ecn/${id}/publish`, { method: 'POST' }),

  // 影响项
  listItems: (params: { ecn_id?: number; page: number; page_size: number }) =>
    request<PageData<ImpactItem>>('/impact-items', { params }),
  // 只读辅助：BOM 行号定位（按零件号）、已登记依据文件候选
  bomRows: (part_no: string) =>
    request<{ part_no: string; rows: { row_no: number; parent: string; child: string; version: string; qty: string; note: string }[]; source: string }>(
      '/impact-items/bom-rows', { params: { part_no } },
    ),
  docCandidates: () =>
    request<{ items: { file_name: string; page: string; title?: string }[] }>('/docs/candidates'),
  createItem: (body: ImpactItemCreatePayload) =>
    request<ImpactItem>('/impact-items', { method: 'POST', body }),
  updateItem: (id: number, body: ImpactItemUpdatePayload) =>
    request<ImpactItem>(`/impact-items/${id}`, { method: 'PUT', body }),
  deleteItem: (id: number) => request<IdResult>(`/impact-items/${id}`, { method: 'DELETE' }),

  // 智能体预核对（只读：跑 A1–A3 召回，不写库、不提交、不发布）
  previewAgents: (text: string) =>
    request<{
      ok: boolean
      stage?: string
      errors?: string[]
      ecn_no?: string
      part_no?: string
      part_version?: string
      summary?: string
      candidate_count?: number
      evidenced_count?: number
      candidates?: { object_type: string; object_ref: string; evidence_file: string; evidence_page: string; reason: string }[]
      tool_calls?: { tool: string; label?: string; hits?: number }[]
      runlog_records?: number
      runlog?: { seq: number; agent_id: string; 任务判断: string; 工具选择: string; 调用参数: unknown; 返回结果: unknown; 写操作: unknown; 失败处理: string }[]
      note?: string
    }>('/agent/preview', { method: 'POST', body: { text } }),

  // 文档检索（本地复现用模拟语料）
  searchDocs: (params: { q: string; part_no?: string; top_k: number }) =>
    request<DocSearchData>('/docs/search', { params }),
  previewDoc: (params: { file_name: string; page: number | string }) =>
    request<DocPreviewData>('/docs/preview', { params }),
  // PDF 用 blob 拉取：iframe 不会自动携带 Authorization，必须在 fetch 时显式带 token。
  fetchPdfBlob: async (fileName: string): Promise<Blob> => {
    const resp = await fetch(`/docs/pdf/${encodeURIComponent(fileName)}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    })
    if (!resp.ok) throw new Error(`PDF 读取失败（HTTP ${resp.status}）`)
    return resp.blob()
  },

  // 会签（append-only 留痕）
  listSignoffs: (params: { ecn_id?: number; page: number; page_size: number }) =>
    request<PageData<Signoff>>('/signoffs', { params }),
  createSignoff: (body: SignoffCreatePayload) =>
    request<SignoffResult>('/signoffs', { method: 'POST', body }),

  // 变更台账
  listLogs: (params: { ecn_id?: number; page: number; page_size: number }) =>
    request<PageData<ChangeLog>>('/change-logs', { params }),
  createLog: (body: ChangeLogCreatePayload) =>
    request<ChangeLog>('/change-logs', { method: 'POST', body }),
  // 发布后跟进：质量 / 采购 / 车间各登记一步（动作由后端按角色固定）
  createFollowUp: (body: { ecn_id: number; note?: string }) =>
    request<ChangeLog>('/change-logs/follow-up', { method: 'POST', body }),
}
