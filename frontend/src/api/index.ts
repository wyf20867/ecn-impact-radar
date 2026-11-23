import { request } from './http'
import { getToken } from '@/stores/auth'
import type {
  AbCompareData,
  AdminUserCreatePayload,
  AdminUserUpdatePayload,
  AgentMode,
  AgentRunlogRecord,
  ChangeLog,
  ChangeLogCreatePayload,
  ChatCitation,
  ChatCitationEvent,
  ChatCompareData,
  ChatData,
  ChatDeltaEvent,
  ChatMessage,
  ChatTemplate,
  ChunksPreviewData,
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
  PreviewResult,
  Resp,
  Signoff,
  SignoffCreatePayload,
  SignoffResult,
  StrategiesData,
  StrategiesUpdateResult,
  UploadResult,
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
  // ECN 状态概览（侧栏待办卡，只读）：一次 GROUP BY 返回各状态计数
  ecnSummary: () =>
    request<{ counts: Record<string, number>; total: number }>('/ecn/summary'),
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
  // mode 指定确定性意图路由；返回体含 route/plan/tool_inventory 与完整 6 段 runlog。
  previewAgents: (text: string, mode: AgentMode = 'auto') =>
    request<PreviewResult>('/agent/preview', { method: 'POST', body: { text, mode } }),

  // 智能体预核对 · SSE 流式：逐条推送 runlog，末条 [DONE]。
  // 注意 SSE 不是 JSON 外壳，不能用 request<T> 解包；单独用 fetch + Authorization。
  previewStream: async (opts: {
    text: string
    mode: AgentMode
    onRecord: (record: AgentRunlogRecord) => void
    onDone?: () => void
    signal?: AbortSignal
  }): Promise<void> => {
    const params = new URLSearchParams({ text: opts.text, mode: opts.mode })
    const headers: Record<string, string> = { Accept: 'text/event-stream' }
    const token = getToken()
    if (token) headers.Authorization = `Bearer ${token}`
    const resp = await fetch(`/agent/preview-stream?${params.toString()}`, {
      headers,
      signal: opts.signal,
    })
    if (!resp.ok || !resp.body) {
      throw new Error(`流式预览失败（HTTP ${resp.status}）`)
    }
    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      // SSE 帧以空行分隔；逐帧解析，避免网络分片导致半包丢帧
      let sep = buffer.indexOf('\n\n')
      while (sep !== -1) {
        const frame = buffer.slice(0, sep)
        buffer = buffer.slice(sep + 2)
        const line = frame.split('\n').find((l) => l.startsWith('data:'))
        if (line) {
          const payload = line.slice(5).trim()
          if (payload === '[DONE]') {
            opts.onDone?.()
          } else {
            try {
              opts.onRecord(JSON.parse(payload) as AgentRunlogRecord)
            } catch {
              // 容错：忽略无法解析的非数据帧（如心跳注释）
            }
          }
        }
        sep = buffer.indexOf('\n\n')
      }
    }
  },

  // 项目二：RAG 检索策略（管理员可切换，进程内生效）
  getStrategies: () => request<StrategiesData>('/docs/strategies'),
  updateStrategies: (enabled: string[]) =>
    request<StrategiesUpdateResult>('/docs/strategies', { method: 'PUT', body: { enabled } }),
  // 同一 query 关闭/开启策略各检索一次，便于对比召回差异
  abCompare: (params: { q: string; part_no?: string; top_k?: number }) =>
    request<AbCompareData>('/docs/ab-compare', { params }),
  // 只读预览切块结果（不写库、不写 Chroma）
  chunksPreview: (params: { file_name: string; chunk_size?: number; overlap?: number }) =>
    request<ChunksPreviewData>('/docs/chunks-preview', { params }),
  // 多轮对话辅助：答案只由已检索依据拼装，history 仅作二次检索提示
  chatDocs: (body: {
    q: string
    history?: ChatMessage[]
    template: ChatTemplate
    top_k?: number
    template_text?: string | null
  }) => request<ChatData>('/docs/chat', { method: 'POST', body }),

  // 上传解析预览：multipart 字段名 file；仅解析字节返回 pages，不写任何表 / 库。
  // 用 request<T> 走统一 {code,msg} 外壳校验，FormData 由 http.ts 特殊处理。
  uploadDoc: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<UploadResult>('/docs/upload', { method: 'POST', body: form })
  },

  // 流式问答：SSE 不是 JSON 外壳，不能用 request<T> 解包；单独用 fetch + Authorization。
  // 返回 AbortController：调用方在取消发送 / 关闭抽屉时 abort() 即可终止流。
  // 事件顺序：多个 {"delta":"字"} → {"event":"citations",...} → [DONE]。
  chatStream: (opts: {
    q: string
    history?: ChatMessage[]
    template: ChatTemplate
    top_k?: number
    template_text?: string | null
    onDelta: (delta: string) => void
    onCitations: (citations: ChatCitation[]) => void
    onDone?: () => void
    onError?: (message: string) => void
  }): AbortController => {
    const controller = new AbortController()
    const body: Record<string, unknown> = {
      q: opts.q,
      template: opts.template,
      top_k: opts.top_k ?? 5,
    }
    if (opts.history?.length) body.history = opts.history
    if (opts.template === 'custom' && opts.template_text) body.template_text = opts.template_text

    void (async () => {
      try {
        const headers: Record<string, string> = {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream',
        }
        const token = getToken()
        if (token) headers.Authorization = `Bearer ${token}`
        const resp = await fetch('/docs/chat-stream', {
          method: 'POST',
          headers,
          body: JSON.stringify(body),
          signal: controller.signal,
        })
        if (!resp.ok || !resp.body) {
          let msg = `流式问答失败（HTTP ${resp.status}）`
          try {
            const payload = (await resp.json()) as Resp<unknown>
            if (payload.msg) msg = payload.msg
          } catch {
            // 非 JSON 错误体，保留默认信息
          }
          throw new Error(msg)
        }

        const reader = resp.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''
        while (true) {
          const { done, value } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          // SSE 帧以空行分隔；逐帧解析，避免网络分片导致半包丢帧
          let sep = buffer.indexOf('\n\n')
          while (sep !== -1) {
            const frame = buffer.slice(0, sep)
            buffer = buffer.slice(sep + 2)
            const line = frame.split('\n').find((l) => l.startsWith('data:'))
            if (line) {
              const payload = line.slice(5).trim()
              if (payload === '[DONE]') {
                opts.onDone?.()
              } else {
                try {
                  const evt = JSON.parse(payload) as ChatDeltaEvent | ChatCitationEvent
                  if ('delta' in evt && typeof evt.delta === 'string') {
                    opts.onDelta(evt.delta)
                  } else if ('event' in evt && evt.event === 'citations') {
                    opts.onCitations(evt.citations ?? [])
                  }
                } catch {
                  // 容错：忽略无法解析的非数据帧（如心跳注释）
                }
              }
            }
            sep = buffer.indexOf('\n\n')
          }
        }
      } catch (e) {
        // 主动取消属于预期，收尾交给调用方，不重复报错
        if (controller.signal.aborted) return
        opts.onError?.(e instanceof Error ? e.message : String(e))
      }
    })()

    return controller
  },

  // 双模板并列对比：同一 query 只检索一次，engineer / audit 共用同一批 citations。
  chatCompare: (body: {
    q: string
    history?: ChatMessage[]
    top_k?: number
    template_text?: string | null
  }) => request<ChatCompareData>('/docs/chat-compare', { method: 'POST', body }),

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
