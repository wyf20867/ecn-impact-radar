import { request } from './http'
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

  // ECN 主表
  listEcn: (params: { part_no?: string; status?: string; page: number; page_size: number }) =>
    request<PageData<Ecn>>('/ecn', { params }),
  createEcn: (body: EcnCreatePayload) => request<Ecn>('/ecn', { method: 'POST', body }),
  updateEcn: (id: number, body: EcnUpdatePayload) =>
    request<Ecn>(`/ecn/${id}`, { method: 'PUT', body }),
  deleteEcn: (id: number) => request<IdResult>(`/ecn/${id}`, { method: 'DELETE' }),
  // 提交会签：人工确认点，页面必须 ElMessageBox.confirm 二次确认后才调用
  submitEcn: (id: number) => request<Ecn>(`/ecn/${id}/submit`, { method: 'POST' }),
  // 人工发布：只能由人点击触发，页面必须二次确认后才调用，系统无定时 / 后台触发点
  publishEcn: (id: number) => request<Ecn>(`/ecn/${id}/publish`, { method: 'POST' }),

  // 影响项
  listItems: (params: { ecn_id?: number; page: number; page_size: number }) =>
    request<PageData<ImpactItem>>('/impact-items', { params }),
  createItem: (body: ImpactItemCreatePayload) =>
    request<ImpactItem>('/impact-items', { method: 'POST', body }),
  updateItem: (id: number, body: ImpactItemUpdatePayload) =>
    request<ImpactItem>(`/impact-items/${id}`, { method: 'PUT', body }),
  deleteItem: (id: number) => request<IdResult>(`/impact-items/${id}`, { method: 'DELETE' }),

  // 文档检索（本地复现用模拟语料）
  searchDocs: (params: { q: string; part_no?: string; top_k: number }) =>
    request<DocSearchData>('/docs/search', { params }),
  previewDoc: (params: { file_name: string; page: number | string }) =>
    request<DocPreviewData>('/docs/preview', { params }),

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
}
