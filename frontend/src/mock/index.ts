// 演示模式本地数据层（仅在 VITE_DEMO=1 构建时由 main.ts 安装）。
// 目的：静态部署时没有 FastAPI / MySQL / Chroma / MCP，用浏览器内存 + localStorage
// 模拟后端接口，让页面逻辑、路由与交互保持真实，可在公网完整点击体验。
// 数据均为「本地演示用模拟数据」，与真实业务无关。

import type {
  AbCompareData, AbHit, AgentMode, AgentRunlogRecord, ChangeLog, ChatCitation, ChatData,
  ChunksPreviewData, DocHit, DocPreviewData, Ecn, ImpactItem, LoginResult, PageData,
  PreviewResult, Signoff, SignoffResult, StrategiesData, UploadResult, UserInfo,
} from '@/types'

type Any = Record<string, any>

const DB_KEY = 'ecn-demo-db-v1'
const DEMO_PASSWORD = 'demo123456'

interface DemoUser extends UserInfo {
  password: string
}

interface DemoDb {
  users: DemoUser[]
  ecns: Ecn[]
  items: ImpactItem[]
  signoffs: Signoff[]
  logs: ChangeLog[]
  seq: Record<string, number>
}

interface DemoDocPage {
  page: number
  text: string
}

interface DemoDoc {
  file_name: string
  title: string
  part_no: string
  doc_version: string
  doc_type: string
  pages: DemoDocPage[]
}

interface DemoCtx {
  url: URL
  method: string
  body: Any | null
  form: FormData | null
  username: string
}

// ---------------- 种子数据 ----------------

const NOW = '2026-11-23T09:30:00'

function seedUsers(): DemoUser[] {
  const rows: Array<[string, string, string, string]> = [
    ['admin1', 'ADMIN', '2026-10-02T09:00:00', '孙管'],
    ['engineer1', 'ENGINEER', '2026-10-02T09:05:00', '张工'],
    ['quality1', 'QUALITY', '2026-10-02T09:06:00', '李质'],
    ['purchase1', 'PURCHASE', '2026-10-02T09:07:00', '王采'],
    ['workshop1', 'WORKSHOP', '2026-10-02T09:08:00', '赵车'],
    ['engineer2', 'ENGINEER', '2026-10-18T14:20:00', '陈工'],
    ['quality2', 'QUALITY', '2026-10-18T14:22:00', '周质'],
  ]
  return rows.map(([username, role, created_at], i) => ({
    id: i + 1,
    username,
    role,
    created_at,
    password: DEMO_PASSWORD,
  }))
}

function seedEcns(): Ecn[] {
  const rows: Array<[string, string, string, string, string, number, string, string]> = [
    ['ECN-2026-006', '传动轴花键热处理硬度下限调整', 'B5-SHF-6610', 'A', '花键表面硬度下限由 58HRC 提高到 60HRC，热处理回火温度同步下调 10℃。', 1, 'draft', '2026-11-22T10:12:00'],
    ['ECN-2026-005', 'ECU 支架冲压模具间隙调整', 'B4-BRK-2207', 'C', '冲压模具间隙由 0.12mm 调整为 0.10mm，解决毛刺超标问题。', 0, 'draft', '2026-11-21T16:40:00'],
    ['ECN-2026-001', '制动钳密封圈扭矩 25→30N·m', 'B1-CAL-4821', 'A', '密封圈压装扭矩由 25N·m 调整为 30N·m，需同步修订作业指导书与工序卡。', 1, 'pending', '2026-11-18T09:12:00'],
    ['ECN-2026-002', '卡簧材质改 60Si2Mn', 'B1-CAL-4821', 'A', '卡簧材料由 65Mn 更改为 60Si2Mn，需重新验证弹力衰减与盐雾性能。', 1, 'signed', '2026-11-15T11:05:00'],
    ['ECN-2026-003', '转向节表面处理改达克罗', 'B2-KNU-3301', 'B', '转向节表面处理由镀锌改为达克罗，膜厚 8-12μm，同步更换检具。', 0, 'logged', '2026-11-12T15:30:00'],
    ['ECN-2026-004', '制动钳支架壁厚 4.5→5.0mm', 'B3-BRK-1188', 'A', '支架壁厚由 4.5mm 增加到 5.0mm，重量增加约 6%，需复核装配间隙。', 1, 'published', '2026-11-05T08:50:00'],
  ]
  return rows.map(([ecn_no, title, part_no, part_version, summary, safety_flag, status, created_at], i) => ({
    id: i + 1,
    ecn_no,
    title,
    part_no,
    part_version,
    summary,
    safety_flag,
    status,
    created_by: 'engineer1',
    created_at,
  }))
}

function seedItems(): ImpactItem[] {
  // ecn_id 与 seedEcns 的 id 对齐：1=B5-SHF-6610，2=B4-BRK-2207，3=B1-CAL-4821 pending，
  // 4=B1-CAL-4821 signed，5=B2-KNU-3301 logged，6=B3-BRK-1188 published
  const rows: Array<[number, string, string, string | null, string | null, string, string]> = [
    [1, 'BOM_NODE', 'B5-SHF-6610-02', '作业指导书 · 传动轴花键热处理', '6', 'BOM_ROW_18', 'agent'],
    [2, 'BOM_NODE', 'B4-BRK-2207-01', '工序卡 · ECU 支架冲压', '4', 'BOM_ROW_9', 'manual'],
    [3, 'BOM_NODE', 'B1-CAL-4821-01', '作业指导书 · 制动钳总成装配', '3', 'BOM_ROW_12', 'agent'],
    [3, 'BOM_NODE', 'B1-CAL-4821-03', '作业指导书 · 制动钳总成装配', '3', 'BOM_ROW_12', 'agent'],
    [3, 'WORK_INSTRUCTION', 'WI-B1-CAL-4821-A', '作业指导书 · 制动钳总成装配', '7', 'BOM_ROW_12', 'agent'],
    [3, 'PROCESS_CARD', 'OP20', '工序卡 · 制动钳加工', '2', 'BOM_ROW_12', 'manual'],
    [3, 'GAUGE_LIST', 'G-205', '检具清单 · 制动钳', '1', 'BOM_ROW_15', 'agent'],
    [4, 'BOM_NODE', 'B1-CAL-4821-05', '作业指导书 · 卡簧装配', '5', 'BOM_ROW_21', 'agent'],
    [4, 'WORK_INSTRUCTION', 'WI-B1-CAL-4821-A', '作业指导书 · 卡簧装配', '5', 'BOM_ROW_21', 'agent'],
    [4, 'GAUGE_LIST', 'GL-B1-CAL-4821-A', '检具清单 · 卡簧弹力', '2', 'BOM_ROW_21', 'manual'],
    [5, 'BOM_NODE', 'B2-KNU-3301-01', '作业指导书 · 转向节涂覆', '4', 'BOM_ROW_7', 'agent'],
    [5, 'PROCESS_CARD', 'OP30', '工序卡 · 转向节涂覆', '3', 'BOM_ROW_7', 'manual'],
    [5, 'GAUGE_LIST', 'G-118', '检具清单 · 涂层测厚', '1', 'BOM_ROW_7', 'agent'],
    [6, 'BOM_NODE', 'B3-BRK-1188-02', '作业指导书 · 支架机加', '2', 'BOM_ROW_4', 'agent'],
    [6, 'PROCESS_CARD', 'PC-B3-BRK-1188-A', '工序卡 · 支架机加', '3', 'BOM_ROW_4', 'agent'],
    [6, 'GAUGE_LIST', 'GL-B3-BRK-1188-A', '检具清单 · 支架壁厚', '1', 'BOM_ROW_4', 'manual'],
  ]
  return rows.map(([ecn_id, object_type, object_ref, evidence_file, evidence_page, evidence_bom_row, source], i) => ({
    id: i + 1,
    ecn_id,
    object_type,
    object_ref,
    evidence_file,
    evidence_page,
    evidence_bom_row,
    source,
    status: 'confirmed',
    updated_by: 'engineer1',
    updated_at: '2026-11-19T10:00:00',
  }))
}

function seedSignoffs(): Signoff[] {
  let id = 0
  const rows: Signoff[] = []
  const push = (ecn_id: number, role: string, status: string, approver: string | null, opinion: string | null, signed_at: string | null) => {
    rows.push({ id: ++id, ecn_id, role, approver, opinion, status, signed_at })
  }
  // ecn 3（待签）：工艺、质量已确认，采购与车间待签
  push(3, 'ENGINEER', 'approved', 'engineer1', '变更点已核对，清单齐全', '2026-11-18T10:02:00')
  push(3, 'QUALITY', 'approved', 'quality1', '安全件按 P0 处理，同意', '2026-11-18T14:20:00')
  push(3, 'PURCHASE', 'pending', null, null, null)
  push(3, 'WORKSHOP', 'pending', null, null, null)
  // ecn 4（已会签）：四方全签
  push(4, 'ENGINEER', 'approved', 'engineer1', '已核对', '2026-11-15T11:30:00')
  push(4, 'QUALITY', 'approved', 'quality1', '卡簧弹力验证通过', '2026-11-15T15:10:00')
  push(4, 'PURCHASE', 'approved', 'purchase1', '新料号已下单', '2026-11-16T09:05:00')
  push(4, 'WORKSHOP', 'approved', 'workshop1', '试装 50 件无异常', '2026-11-16T17:40:00')
  // ecn 5（已登台账）
  push(5, 'ENGINEER', 'approved', 'engineer1', '已核对', '2026-11-12T16:00:00')
  push(5, 'QUALITY', 'approved', 'quality1', '盐雾 480h 通过', '2026-11-13T10:15:00')
  push(5, 'PURCHASE', 'approved', 'purchase1', '供应商达克罗产线已审核', '2026-11-13T14:30:00')
  push(5, 'WORKSHOP', 'approved', 'workshop1', '换线试产正常', '2026-11-13T18:20:00')
  // ecn 6（已发布）
  push(6, 'ENGINEER', 'approved', 'engineer1', '已核对', '2026-11-05T09:30:00')
  push(6, 'QUALITY', 'approved', 'quality1', '安全件本人签', '2026-11-05T11:00:00')
  push(6, 'PURCHASE', 'approved', 'purchase1', '模具已改', '2026-11-05T15:20:00')
  push(6, 'WORKSHOP', 'approved', 'workshop1', '首件合格', '2026-11-06T09:10:00')
  return rows
}

function seedLogs(): ChangeLog[] {
  const rows: ChangeLog[] = [
    {
      id: 1, ecn_id: 5, action: '换版登记', from_version: 'A', to_version: 'B',
      operator: 'engineer1', workshop_notified: 1, published_at: null, created_at: '2026-11-14T09:00:00',
    },
    {
      id: 2, ecn_id: 5, action: '来料检验规范换版', from_version: 'A', to_version: 'B',
      operator: 'quality1', workshop_notified: 1, published_at: null, created_at: '2026-11-14T10:30:00',
    },
    {
      id: 3, ecn_id: 6, action: '换版登记', from_version: 'A', to_version: 'A1',
      operator: 'engineer1', workshop_notified: 1, published_at: null, created_at: '2026-11-06T10:00:00',
    },
    {
      id: 4, ecn_id: 6, action: '人工发布', from_version: 'A', to_version: 'A1',
      operator: 'engineer1', workshop_notified: 1, published_at: '2026-11-06T11:20:00', created_at: '2026-11-06T11:20:00',
    },
    {
      id: 5, ecn_id: 6, action: '采购切换跟进：已通知供应商切换 A1 版物料', from_version: 'A', to_version: 'A1',
      operator: 'purchase1', workshop_notified: 1, published_at: null, created_at: '2026-11-06T14:00:00',
    },
    {
      id: 6, ecn_id: 6, action: '车间换版跟进：工位 WI 已换 A1 版，旧版已回收', from_version: 'A', to_version: 'A1',
      operator: 'workshop1', workshop_notified: 1, published_at: null, created_at: '2026-11-07T08:40:00',
    },
  ]
  return rows
}

const DEMO_DOCS: DemoDoc[] = [
  {
    file_name: 'WI-B1-CAL-4821-A.pdf',
    title: '作业指导书 · 制动钳总成装配',
    part_no: 'B1-CAL-4821',
    doc_version: 'A',
    doc_type: 'work_instruction',
    pages: [
      { page: 3, text: '制动钳总成装配。工序 OP20 压装密封圈，压装扭矩 25N·m，保压 3 秒；扭矩扳手每班首件校核一次。若扭矩调整，须同步修订本作业指导书与工序卡 OP20。' },
      { page: 7, text: '密封圈装配前须涂覆专用润滑脂，禁止使用矿物油。密封圈型号 SM-4821-06，压装后目视检查无翻边、无切边，气密测试 0.6MPa 保压 30 秒。' },
    ],
  },
  {
    file_name: 'SOP-B1-CAL-4821-A.pdf',
    title: '标准作业程序 · 密封圈装配',
    part_no: 'B1-CAL-4821',
    doc_version: 'A',
    doc_type: 'sop',
    pages: [
      { page: 2, text: '密封圈装配标准步骤：取件 → 涂脂 → 定位 → 压装 25N·m → 保压 → 气密检测 → 记录。压装设备编号 EQ-4821-07。' },
    ],
  },
  {
    file_name: 'PC-B1-CAL-4821-A.pdf',
    title: '工序卡 · 制动钳加工',
    part_no: 'B1-CAL-4821',
    doc_version: 'A',
    doc_type: 'process_card',
    pages: [
      { page: 2, text: '工序 OP20 压装：设备 EQ-4821-07，扭矩 25N·m，节拍 42 秒。工序 OP30 气密检测：0.6MPa，保压 30 秒，泄漏率 ≤ 5mL/min。' },
      { page: 5, text: '工序 OP40 终检：外观、扭矩复核、气密复测。扭矩记录随工单保存三年。' },
    ],
  },
  {
    file_name: 'GL-B1-CAL-4821-A.pdf',
    title: '检具清单 · 制动钳',
    part_no: 'B1-CAL-4821',
    doc_version: 'A',
    doc_type: 'gauge_list',
    pages: [
      { page: 1, text: '检具清单：G-205 气密检测工装（校准周期 6 个月）、G-206 扭矩校验仪、G-207 密封圈压装深度检具。扭矩调整后须复核 G-206 量程与校准状态。' },
    ],
  },
  {
    file_name: '工艺更改说明-B1-CAL-4821-A.pdf',
    title: '工艺更改说明 · 密封圈扭矩调整',
    part_no: 'B1-CAL-4821',
    doc_version: 'A',
    doc_type: 'change_note',
    pages: [
      { page: 1, text: '本次变更将制动钳密封圈压装扭矩由 25N·m 调整为 30N·m，目的是提升密封可靠性。安全件，按 P0 处理，四方会签后方可发布。' },
      { page: 2, text: '受影响文件：WI-B1-CAL-4821-A 第 3 页、PC-B1-CAL-4821-A 第 2 页、SOP-B1-CAL-4821-A 第 2 页。检具 G-206 需重新确认量程覆盖 30N·m。' },
    ],
  },
  {
    file_name: 'WI-B2-KNU-3301-B.pdf',
    title: '作业指导书 · 转向节涂覆',
    part_no: 'B2-KNU-3301',
    doc_version: 'B',
    doc_type: 'work_instruction',
    pages: [
      { page: 4, text: '转向节表面处理由镀锌改为达克罗，膜厚 8-12μm，盐雾试验 480 小时无红锈。涂覆前须除油、抛丸，禁止与镀锌件混线。' },
    ],
  },
  {
    file_name: 'PC-B2-KNU-3301-B.pdf',
    title: '工序卡 · 转向节涂覆',
    part_no: 'B2-KNU-3301',
    doc_version: 'B',
    doc_type: 'process_card',
    pages: [
      { page: 3, text: '工序 OP30 达克罗涂覆：浸甩式，烧结 320℃×30min，膜厚检测按每批首中末三件。' },
    ],
  },
  {
    file_name: 'GL-B3-BRK-1188-A.pdf',
    title: '检具清单 · 支架壁厚',
    part_no: 'B3-BRK-1188',
    doc_version: 'A',
    doc_type: 'gauge_list',
    pages: [
      { page: 1, text: '支架壁厚检具 GL-B3-BRK-1188-A，量程 3-8mm，精度 0.01mm。壁厚由 4.5mm 调整为 5.0mm 后须重新确认检具量程。' },
    ],
  },
  {
    file_name: 'WI-B3-BRK-1188-A.pdf',
    title: '作业指导书 · 支架机加',
    part_no: 'B3-BRK-1188',
    doc_version: 'A',
    doc_type: 'work_instruction',
    pages: [
      { page: 2, text: '支架机加：毛坯壁厚 5.0mm，加工余量 0.4mm，装配后与副车架间隙 ≥ 2mm。' },
    ],
  },
  {
    file_name: 'SOP-B4-BRK-2207-C.pdf',
    title: '标准作业程序 · ECU 支架冲压',
    part_no: 'B4-BRK-2207',
    doc_version: 'C',
    doc_type: 'sop',
    pages: [
      { page: 2, text: 'ECU 支架冲压：模具间隙 0.10mm，冲裁力 120kN，毛刺高度 ≤ 0.05mm。模具间隙调整后须首件确认并留样。' },
    ],
  },
]

const DEMO_STRATEGIES: StrategiesData = {
  available: [
    { id: 'query_expand', label: '查询扩展', desc: '把零件号、版本、工艺关键词扩展为同义表达后再召回' },
    { id: 'part_filter', label: '零件号过滤', desc: '召回阶段按当前 ECN 零件号做元数据过滤' },
    { id: 'rerank', label: '重排', desc: '对召回结果按依据强度与页码相关度重排' },
    { id: 'keyword_boost', label: '关键词加权', desc: '对扭矩、工序、检具等工艺关键词提高权重' },
  ],
  enabled: ['part_filter', 'rerank'],
  modules: [
    { id: 'matches', label: '召回匹配', desc: '向量 + 关键词混合召回，分块 400 字、重叠 80', enabled: true },
    { id: 'rerank', label: '重排', desc: '按 bge-reranker 口径对 TopK 结果重排', enabled: true },
    { id: 'truncate', label: '上下文截断', desc: '拼接证据时按字数截断，避免超长', enabled: true },
  ],
}

// ---------------- 数据读写 ----------------

function seedDb(): DemoDb {
  return {
    users: seedUsers(),
    ecns: seedEcns(),
    items: seedItems(),
    signoffs: seedSignoffs(),
    logs: seedLogs(),
    seq: {
      user: 7, ecn: 6, item: 16, signoff: 16, log: 6,
    },
  }
}

let db: DemoDb | null = null

function loadDb(): DemoDb {
  if (db) return db
  try {
    const raw = localStorage.getItem(DB_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as DemoDb
      if (parsed && Array.isArray(parsed.ecns) && Array.isArray(parsed.users)) {
        db = parsed
        return db
      }
    }
  } catch {
    // 解析失败按种子重建
  }
  db = seedDb()
  saveDb()
  return db
}

function saveDb(): void {
  if (!db) return
  try {
    localStorage.setItem(DB_KEY, JSON.stringify(db))
  } catch {
    // 存储不可用时只在内存里运行
  }
}

function nextId(kind: keyof DemoDb['seq']): number {
  const d = loadDb()
  d.seq[kind] = (d.seq[kind] ?? 0) + 1
  saveDb()
  return d.seq[kind]
}

// ---------------- HTTP 基础 ----------------

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify({ code: 0, msg: 'ok', data }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function bizError(code: number, msg: string, status = 200): Response {
  return new Response(JSON.stringify({ code, msg, data: null }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function paginate<T>(rows: T[], url: URL): PageData<T> {
  const page = Number(url.searchParams.get('page') ?? 1) || 1
  const pageSize = Number(url.searchParams.get('page_size') ?? 10) || 10
  const start = (page - 1) * pageSize
  return { items: rows.slice(start, start + pageSize), total: rows.length, page, page_size: pageSize }
}

function nowText(): string {
  const d = new Date()
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

function sseResponse(frames: string[], intervalMs = 260): Response {
  const encoder = new TextEncoder()
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      let i = 0
      const timer = setInterval(() => {
        try {
          if (i >= frames.length) {
            clearInterval(timer)
            controller.close()
            return
          }
          controller.enqueue(encoder.encode(frames[i] + '\n\n'))
        } catch {
          clearInterval(timer)
        }
        i += 1
      }, intervalMs)
    },
  })
  return new Response(stream, {
    headers: { 'Content-Type': 'text/event-stream; charset=utf-8', 'Cache-Control': 'no-cache' },
  })
}

function tokenOf(headers: Headers): string {
  const auth = headers.get('Authorization') ?? ''
  return auth.startsWith('Bearer ') ? auth.slice(7) : ''
}

function usernameOf(headers: Headers): string {
  const token = tokenOf(headers)
  return token.startsWith('demo.') ? token.slice(5) : ''
}

function findUser(username: string): DemoUser | undefined {
  return loadDb().users.find((u) => u.username === username)
}

// ---------------- 文档检索（模拟 RAG） ----------------

function docHit(doc: DemoDoc, page: DemoDocPage, score: number): DocHit {
  return {
    title: doc.title,
    file_name: doc.file_name,
    page: page.page,
    excerpt: page.text.slice(0, 160),
    score: Number(score.toFixed(3)),
    part_no: doc.part_no,
    doc_version: doc.doc_version,
    chunk_id: `${doc.file_name}#p${page.page}`,
    preview_url: `/docs/preview?file_name=${encodeURIComponent(doc.file_name)}&page=${page.page}`,
  }
}

function searchDocs(query: string, partNo: string | null, topK: number): DocHit[] {
  const tokens = query.toLowerCase().split(/[\s,，、;；]+/).filter((t) => t.length >= 2)
  const hits: DocHit[] = []
  for (const doc of DEMO_DOCS) {
    const corpus = `${doc.title} ${doc.file_name} ${doc.pages.map((p) => p.text).join(' ')}`.toLowerCase()
    for (const page of doc.pages) {
      const pageText = `${doc.title} ${doc.file_name} ${page.text}`.toLowerCase()
      let score = 0
      for (const t of tokens) {
        if (pageText.includes(t)) score += 0.22
        else if (corpus.includes(t)) score += 0.05
      }
      if (partNo && doc.part_no === partNo) score += 0.28
      if (score > 0) hits.push(docHit(doc, page, Math.min(0.98, score)))
    }
  }
  hits.sort((a, b) => b.score - a.score)
  return hits.slice(0, Math.max(1, topK))
}

function findDoc(fileName: string): DemoDoc | undefined {
  return DEMO_DOCS.find((d) => d.file_name === fileName)
}

// 极简合法 PDF（ASCII 文本），供「打开 PDF」按钮演示用
function buildPdf(lines: string[]): Blob {
  const escape = (s: string) => s.replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)')
  const ascii = (s: string) => s.replace(/[^\x20-\x7E]/g, '?')
  const content = ['BT', '/F1 11 Tf', '16 TL', '40 800 Td']
  for (const line of lines) content.push(`(${escape(ascii(line))}) Tj T*`)
  content.push('ET')
  const stream = content.join('\n')
  const objs = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
  ]
  let pdf = '%PDF-1.4\n'
  const offsets: number[] = []
  objs.forEach((obj, i) => {
    offsets.push(pdf.length)
    pdf += `${i + 1} 0 obj\n${obj}\nendobj\n`
  })
  const xref = pdf.length
  pdf += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n`
  for (const off of offsets) pdf += `${String(off).padStart(10, '0')} 00000 n \n`
  pdf += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`
  return new Blob([pdf], { type: 'application/pdf' })
}

// ---------------- 智能体预核对（模拟） ----------------

const MODE_LABEL: Record<string, string> = {
  auto: '自动识别',
  routine: '常规核对',
  miss_scan: '漏项排查',
  version_change: '换版核对',
}

function resolveMode(text: string, mode: AgentMode): string {
  if (mode !== 'auto') return mode
  if (/换版|版本|改版/.test(text)) return 'version_change'
  if (/漏|遗漏|是否还有/.test(text)) return 'miss_scan'
  return 'routine'
}

function buildPreview(text: string, mode: AgentMode): PreviewResult {
  const partMatch = text.match(/[A-Z]\d-[A-Z]{3}-\d{4}/i)
  const partNo = partMatch ? partMatch[0].toUpperCase() : 'B1-CAL-4821'
  const verMatch = text.match(/版本\s*([A-Za-z])|([A-Za-z])\s*版/)
  const partVersion = (verMatch?.[1] ?? verMatch?.[2] ?? 'A').toUpperCase()
  const resolved = resolveMode(text, mode)
  const hits = searchDocs(`${partNo} ${text}`, partNo, 5)
  const candidates = hits.map((h, i) => ({
    object_type: i === 0 ? 'BOM_NODE' : i === 1 ? 'WORK_INSTRUCTION' : i === 2 ? 'PROCESS_CARD' : 'GAUGE_LIST',
    object_ref: i === 0 ? `${partNo}-01` : i === 1 ? `WI-${partNo}-${partVersion}` : i === 2 ? 'OP20' : `G-${205 + i}`,
    evidence_file: h.file_name,
    evidence_page: String(h.page),
    reason: `检索命中「${h.excerpt.slice(0, 24)}…」，与变更点强相关`,
  }))
  const plan = [
    { step: 1, agent: 'A1', action: `解析变更要点：识别零件号 ${partNo} / 版本 ${partVersion}，抽取工艺参数与受影响文件`, depends_on: [] },
    { step: 2, agent: 'A2', action: '沿 BOM 取父件与子件邻域，定位受牵连的装配节点', depends_on: [1] },
    { step: 3, agent: 'A3', action: '按零件号 + 关键词召回作业指导书 / 工序卡 / 检具清单依据', depends_on: [2] },
    { step: 4, agent: 'A4', action: '清单合规预检：BOM 节点与作业指导书是否至少各 1 条、依据是否文件 + 页码齐全', depends_on: [3] },
    { step: 5, agent: 'A5', action: '会签 / 发布闸门：安全件是否已有质量本人签，是否满足四方会签前置条件', depends_on: [3, 4] },
  ]
  const runlog: AgentRunlogRecord[] = [
    {
      seq: 1,
      agent_id: 'ROUTER',
      任务判断: `确定性关键词路由：「${text.slice(0, 24)}」→ ${MODE_LABEL[resolved]} 模式`,
      工具选择: '无（只做意图路由，不调用模型选工具）',
      调用参数: { text, mode },
      返回结果: { mode: resolved, signals: resolved === 'routine' ? ['扭矩', '作业指导书'] : ['版本', '换版'] },
      写操作: [],
      失败处理: '关键词为空时回落 routine 默认模式',
    },
    {
      seq: 2,
      agent_id: 'A1',
      任务判断: `解析变更要点并识别零件：${partNo} / ${partVersion}`,
      工具选择: 'part_lookup',
      调用参数: { text },
      返回结果: { part_no: partNo, part_version: partVersion, change_points: ['压装扭矩 25→30N·m', '同步修订作业指导书'] },
      写操作: [],
      失败处理: '零件号缺失时按最近一次建单零件兜底，并在 errors 中提示',
    },
    {
      seq: 3,
      agent_id: 'A2',
      任务判断: '沿 BOM 取父件与子件邻域，找出受牵连的装配节点',
      工具选择: 'bom_neighbors',
      调用参数: { part_no: partNo, depth: 2 },
      返回结果: { neighbors: candidates.filter((c) => c.object_type === 'BOM_NODE').length, rows: ['BOM_ROW_12', 'BOM_ROW_15'] },
      写操作: [],
      失败处理: 'BOM 无快照时降级为仅按零件号检索，不阻断流程',
    },
    {
      seq: 4,
      agent_id: 'A3',
      任务判断: '召回作业指导书 / 工序卡 / 检具清单依据',
      工具选择: 'doc_search',
      调用参数: { q: `${partNo} ${text}`, top_k: 5 },
      返回结果: { returned: hits.length, files: hits.map((h) => `${h.file_name}#p${h.page}`) },
      写操作: [],
      失败处理: '零命中自动放宽到仅零件号再检索一次，仍无命中标记「无法取证」',
    },
    {
      seq: 5,
      agent_id: 'A4',
      任务判断: '清单合规预检：BOM 节点与作业指导书是否齐全，依据是否文件 + 页码',
      工具选择: 'rule_check',
      调用参数: { candidates: candidates.length },
      返回结果: { pass: true, missing: [] },
      写操作: [],
      失败处理: '缺依据时返回 pass=false 并列出缺失项，禁止提交',
    },
    {
      seq: 6,
      agent_id: 'A5',
      任务判断: '会签 / 发布闸门：安全件是否已有质量本人签',
      工具选择: 'gate_check',
      调用参数: { safety_flag: 1 },
      返回结果: { gate: '需质量本人签，四方齐签后方可登记台账' },
      写操作: [],
      失败处理: '安全件缺质量签字时闸门关闭，提示补齐后重试',
    },
  ]
  return {
    ok: true,
    stage: 'A5',
    errors: [],
    ecn_no: '（预核对未落库）',
    part_no: partNo,
    part_version: partVersion,
    summary: text.slice(0, 80),
    candidate_count: candidates.length,
    evidenced_count: candidates.length,
    candidates,
    tool_calls: [
      { tool: 'part_lookup', label: '零件解析', hits: 1 },
      { tool: 'bom_neighbors', label: 'BOM 邻域', hits: 2 },
      { tool: 'doc_search', label: '依据检索', hits: hits.length },
    ],
    a4_precheck_pass: true,
    a5_gate: '待四方会签；安全件须质量本人签',
    runlog_records: runlog.length,
    runlog_ok: true,
    route: {
      mode: resolved,
      label: MODE_LABEL[resolved] ?? resolved,
      reason: '按确定性关键词分流，只影响检索侧重与展示，不改变 A1–A5 业务链',
      signals: resolved === 'routine' ? ['扭矩', '作业指导书'] : ['版本', '换版', '受影响文件'],
      tools: ['part_lookup', 'bom_neighbors', 'doc_search', 'rule_check', 'gate_check'],
    },
    plan,
    steps: plan.length,
    tool_inventory: { part_lookup: 1, bom_neighbors: 1, doc_search: 1, rule_check: 1, gate_check: 1 },
    runlog_path: 'demo://runlog/preview-demo.jsonl',
    runlog,
    note: '演示模式：以上为依据召回与规则预检的模拟结果，A4/A5 为规则判断，不写库、不提交会签、不发布。',
  }
}

function buildCitations(docHits: DocHit[]): ChatCitation[] {
  return docHits.slice(0, 3).map((h) => ({
    title: h.title,
    file_name: h.file_name,
    page: String(h.page),
    preview_url: h.preview_url ?? '',
    excerpt: h.excerpt,
  }))
}

function buildAnswer(query: string, citations: ChatCitation[], template: string): string {
  const refs = citations.map((c, i) => `[${i + 1}] ${c.title} ${c.file_name} 第 ${c.page} 页`).join('；')
  const head = template === 'audit'
    ? `审计口径：仅依据已召回依据作答，共 ${citations.length} 条可回链依据。`
    : `结论：按召回优先口径，与「${query}」直接相关的依据共 ${citations.length} 条。`
  const body = citations.length
    ? `依据要点：${citations.map((c) => c.excerpt.slice(0, 40)).join(' / ')}。`
    : '未召回可用依据，按规则标记为「无法取证」，不编造引用。'
  return `${head}${body}出处：${refs || '无'}。`
}

// ---------------- 业务处理 ----------------

function handleEcn(ctx: DemoCtx): Response {
  const d = loadDb()
  const { url, method, body, username } = ctx
  const path = url.pathname

  if (path === '/ecn/next-no') {
    const max = d.ecns.reduce((acc, e) => {
      const m = e.ecn_no.match(/(\d+)$/)
      return m ? Math.max(acc, Number(m[1])) : acc
    }, 0)
    return json({ ecn_no: `ECN-2026-${String(max + 1).padStart(3, '0')}` })
  }

  if (path === '/ecn/part-candidates') {
    const parts = Array.from(new Set([...d.ecns.map((e) => e.part_no ?? ''), 'B1-CAL-4821', 'B2-KNU-3301', 'B3-BRK-1188', 'B4-BRK-2207', 'B5-SHF-6610'])).filter(Boolean)
    const versions = Array.from(new Set([...d.ecns.map((e) => e.part_version ?? ''), 'A', 'B', 'C'])).filter(Boolean)
    return json({ part_no: parts, part_version: versions })
  }

  // 侧栏待办概览：与后端 GET /ecn/summary 同口径的只读状态计数（静态演示用）。
  if (path === '/ecn/summary' && method === 'GET') {
    const keys = ['draft', 'pending', 'signed', 'logged', 'published'] as const
    const counts: Record<string, number> = {}
    for (const key of keys) counts[key] = d.ecns.filter((e) => e.status === key).length
    return json({ counts, total: d.ecns.length })
  }

  if (path === '/ecn' && method === 'GET') {
    const partNo = url.searchParams.get('part_no') ?? ''
    const status = url.searchParams.get('status') ?? ''
    let rows = d.ecns.slice().sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))
    if (partNo) rows = rows.filter((e) => (e.part_no ?? '') === partNo)
    if (status) rows = rows.filter((e) => e.status === status)
    return json(paginate(rows, url))
  }

  if (path === '/ecn' && method === 'POST') {
    const p = body ?? {}
    if (!p.ecn_no || !p.title || !p.part_no) return bizError(1002, 'ECN 编号、标题、零件号必填')
    if (d.ecns.some((e) => e.ecn_no === p.ecn_no)) return bizError(1002, `ECN 编号 ${p.ecn_no} 已存在`)
    const row: Ecn = {
      id: nextId('ecn'),
      ecn_no: p.ecn_no,
      title: p.title,
      part_no: p.part_no,
      part_version: p.part_version ?? '',
      summary: p.summary ?? null,
      safety_flag: p.safety_flag ? 1 : 0,
      status: 'draft',
      created_by: username || 'engineer1',
      created_at: nowText(),
    }
    d.ecns.push(row)
    saveDb()
    return json(row)
  }

  const idMatch = path.match(/^\/ecn\/(\d+)$/)
  if (idMatch) {
    const id = Number(idMatch[1])
    const row = d.ecns.find((e) => e.id === id)
    if (!row) return bizError(1004, 'ECN 不存在')
    if (method === 'PUT') {
      if (row.status !== 'draft') return bizError(1005, '仅草稿可编辑，请先撤回提交')
      const p = body ?? {}
      row.title = p.title ?? row.title
      row.part_no = p.part_no ?? row.part_no
      row.part_version = p.part_version ?? row.part_version
      row.summary = p.summary ?? row.summary
      row.safety_flag = p.safety_flag ?? row.safety_flag
      saveDb()
      return json(row)
    }
    if (method === 'DELETE') {
      if (row.status !== 'draft') return bizError(1006, '仅无留痕的纯草稿可删除')
      d.ecns = d.ecns.filter((e) => e.id !== id)
      d.items = d.items.filter((i) => i.ecn_id !== id)
      d.signoffs = d.signoffs.filter((s) => s.ecn_id !== id)
      saveDb()
      return json({ id })
    }
  }

  const actionMatch = path.match(/^\/ecn\/(\d+)\/(submit|withdraw|publish)$/)
  if (actionMatch && method === 'POST') {
    const id = Number(actionMatch[1])
    const action = actionMatch[2]
    const row = d.ecns.find((e) => e.id === id)
    if (!row) return bizError(1004, 'ECN 不存在')

    if (action === 'submit') {
      if (row.status !== 'draft') return bizError(1007, '仅草稿可提交会签')
      const items = d.items.filter((i) => i.ecn_id === id)
      if (!items.length) return bizError(1009, '影响清单为空，至少登记 1 条再提交会签')
      const missing = items.find((i) => !i.evidence_file || !i.evidence_page)
      if (missing) return bizError(1010, `影响项「${missing.object_ref}」缺少依据文件 / 页码，不可提交`)
      if (!items.some((i) => i.object_type === 'BOM_NODE') || !items.some((i) => i.object_type === 'WORK_INSTRUCTION')) {
        return bizError(1011, '清单须至少各含 1 条 BOM 节点与作业指导书')
      }
      row.status = 'pending'
      d.signoffs = d.signoffs.filter((s) => s.ecn_id !== id)
      for (const role of ['ENGINEER', 'QUALITY', 'PURCHASE', 'WORKSHOP']) {
        d.signoffs.push({
          id: nextId('signoff'), ecn_id: id, role,
          approver: null, opinion: null, status: 'pending', signed_at: null,
        })
      }
      saveDb()
      return json(row)
    }

    if (action === 'withdraw') {
      if (row.status !== 'pending') return bizError(1012, '仅会签中的 ECN 可撤回提交')
      row.status = 'draft'
      d.signoffs = d.signoffs.filter((s) => s.ecn_id !== id)
      saveDb()
      return json({ ...row, hint: '已撤回提交：主单回到草稿，影响清单恢复可编辑' })
    }

    if (action === 'publish') {
      if (row.status !== 'logged') return bizError(1013, '仅已登记台账的 ECN 可发布')
      row.status = 'published'
      const latest = d.logs.filter((l) => l.ecn_id === id).slice(-1)[0]
      if (latest) latest.published_at = nowText()
      d.logs.push({
        id: nextId('log'), ecn_id: id, action: '人工发布',
        from_version: row.part_version, to_version: row.part_version,
        operator: username || 'engineer1', workshop_notified: 1,
        published_at: nowText(), created_at: nowText(),
      })
      saveDb()
      return json(row)
    }
  }

  return bizError(404, '接口不存在（演示模式）')
}

function handleItems(ctx: DemoCtx): Response {
  const d = loadDb()
  const { url, method, body } = ctx
  const path = url.pathname

  if (path === '/impact-items/bom-rows') {
    const partNo = url.searchParams.get('part_no') ?? ''
    if (!partNo) return json({ part_no: '', rows: [], source: 'BOM 只读快照' })
    const rows = [
      { row_no: 12, parent: 'B1-CAL-4821', child: 'B1-CAL-4821-01', version: 'A', qty: '1', note: '密封圈座' },
      { row_no: 12, parent: 'B1-CAL-4821', child: 'B1-CAL-4821-03', version: 'A', qty: '2', note: '导向套' },
      { row_no: 15, parent: 'B1-CAL-4821', child: 'B1-CAL-4821-06', version: 'A', qty: '1', note: '密封圈 SM-4821-06' },
      { row_no: 18, parent: 'B5-SHF-6610', child: 'B5-SHF-6610-02', version: 'A', qty: '1', note: '花键轴' },
      { row_no: 21, parent: 'B1-CAL-4821', child: 'B1-CAL-4821-05', version: 'A', qty: '1', note: '卡簧' },
      { row_no: 4, parent: 'B3-BRK-1188', child: 'B3-BRK-1188-02', version: 'A', qty: '1', note: '支架本体' },
      { row_no: 7, parent: 'B2-KNU-3301', child: 'B2-KNU-3301-01', version: 'B', qty: '1', note: '转向节本体' },
      { row_no: 9, parent: 'B4-BRK-2207', child: 'B4-BRK-2207-01', version: 'C', qty: '1', note: 'ECU 支架' },
    ]
    const kw = partNo.toLowerCase()
    const filtered = rows.filter((r) => r.parent.toLowerCase().includes(kw) || r.child.toLowerCase().includes(kw))
    return json({ part_no: partNo, rows: filtered.length ? filtered : rows.slice(0, 3), source: 'BOM 只读快照（演示）' })
  }

  if (path === '/impact-items' && method === 'GET') {
    const ecnId = Number(url.searchParams.get('ecn_id') ?? 0)
    const rows = d.items.filter((i) => i.ecn_id === ecnId).sort((a, b) => a.id - b.id)
    return json(paginate(rows, url))
  }

  if (path === '/impact-items' && method === 'POST') {
    const p = body ?? {}
    const ecn = d.ecns.find((e) => e.id === p.ecn_id)
    if (!ecn) return bizError(1004, 'ECN 不存在')
    if (ecn.status !== 'draft') return bizError(1005, '清单已锁定：仅草稿可增删改')
    if (!p.object_ref || !p.evidence_file || !p.evidence_page) {
      return bizError(1010, '影响对象、依据文件、依据页码必填')
    }
    const row: ImpactItem = {
      id: nextId('item'),
      ecn_id: p.ecn_id,
      object_type: p.object_type,
      object_ref: p.object_ref,
      evidence_file: p.evidence_file ?? null,
      evidence_page: p.evidence_page ?? null,
      evidence_bom_row: p.evidence_bom_row ?? null,
      source: p.source ?? 'manual',
      status: 'draft',
      updated_by: ctx.username,
      updated_at: nowText(),
    }
    d.items.push(row)
    saveDb()
    return json(row)
  }

  const idMatch = path.match(/^\/impact-items\/(\d+)$/)
  if (idMatch) {
    const id = Number(idMatch[1])
    const row = d.items.find((i) => i.id === id)
    if (!row) return bizError(1004, '影响项不存在')
    const ecn = d.ecns.find((e) => e.id === row.ecn_id)
    if (ecn && ecn.status !== 'draft') return bizError(1005, '清单已锁定：仅草稿可增删改')
    if (method === 'PUT') {
      const p = body ?? {}
      Object.assign(row, {
        object_type: p.object_type ?? row.object_type,
        object_ref: p.object_ref ?? row.object_ref,
        evidence_file: p.evidence_file ?? row.evidence_file,
        evidence_page: p.evidence_page ?? row.evidence_page,
        evidence_bom_row: p.evidence_bom_row ?? row.evidence_bom_row,
        source: p.source ?? row.source,
        updated_by: ctx.username,
        updated_at: nowText(),
      })
      saveDb()
      return json(row)
    }
    if (method === 'DELETE') {
      d.items = d.items.filter((i) => i.id !== id)
      saveDb()
      return json({ id })
    }
  }

  return bizError(404, '接口不存在（演示模式）')
}

async function handleDocs(ctx: DemoCtx): Promise<Response> {
  const { url, method, body } = ctx
  const path = url.pathname

  if (path === '/docs/candidates') {
    return json({
      items: DEMO_DOCS.map((doc) => ({ file_name: doc.file_name, title: doc.title, page: String(doc.pages[0].page) })),
    })
  }

  if (path === '/docs/search') {
    const q = url.searchParams.get('q') ?? ''
    const partNo = url.searchParams.get('part_no')
    const topK = Number(url.searchParams.get('top_k') ?? 5) || 5
    const items = searchDocs(q, partNo && partNo.trim() ? partNo : null, topK)
    return json({
      query: q, part_no: partNo, top_k: topK, items, returned: items.length,
      enabled: true, source: 'demo-rag', placeholder: '',
    })
  }

  if (path === '/docs/preview') {
    const fileName = url.searchParams.get('file_name') ?? ''
    const doc = findDoc(fileName) ?? DEMO_DOCS[0]
    const pageParam = url.searchParams.get('page') ?? String(doc.pages[0].page)
    const page = doc.pages.find((p) => String(p.page) === String(pageParam)) ?? doc.pages[0]
    const result: DocPreviewData = {
      title: doc.title,
      file_name: doc.file_name,
      page: page.page,
      doc_type: doc.doc_type,
      part_no: doc.part_no,
      doc_version: doc.doc_version,
      text: page.text,
      chunk_id: `${doc.file_name}#p${page.page}`,
      simulated: true,
      pdf_url: `/docs/pdf/${encodeURIComponent(doc.file_name)}`,
      pdf_page: page.page,
      pdf_kind: 'simulated',
      pdf_source_url: null,
    }
    return json(result)
  }

  if (path === '/docs/strategies' && method === 'GET') return json(DEMO_STRATEGIES)
  if (path === '/docs/strategies' && method === 'PUT') {
    const enabled = Array.isArray(body?.enabled) ? (body?.enabled as string[]) : []
    DEMO_STRATEGIES.enabled = enabled
    return json({ enabled, message: `已启用 ${enabled.length} 项策略（演示模式，仅前端生效）` })
  }

  if (path === '/docs/ab-compare') {
    const q = url.searchParams.get('q') ?? ''
    const partNo = url.searchParams.get('part_no')
    const topK = Number(url.searchParams.get('top_k') ?? 5) || 5
    const all = searchDocs(q, partNo && partNo.trim() ? partNo : null, topK + 2)
    const beforeItems: AbHit[] = all.slice(0, Math.min(2, all.length)).map((h) => ({
      title: h.title, file_name: h.file_name, page: h.page, excerpt: h.excerpt,
      score: Number((h.score - 0.12 > 0 ? h.score - 0.12 : 0.05).toFixed(3)), preview_url: h.preview_url,
    }))
    const afterItems: AbHit[] = all.map((h) => ({
      title: h.title, file_name: h.file_name, page: h.page, excerpt: h.excerpt,
      score: h.score, preview_url: h.preview_url,
    }))
    const result: AbCompareData = {
      query: q,
      before: { items: beforeItems, returned: beforeItems.length, answer: buildAnswer(q, buildCitations(beforeItems as unknown as DocHit[]), 'engineer') },
      after: { items: afterItems, returned: afterItems.length, answer: buildAnswer(q, buildCitations(afterItems as unknown as DocHit[]), 'engineer') },
      enabled: DEMO_STRATEGIES.enabled,
      note: '演示模式：before 为关闭策略的召回，after 为启用策略后的召回。',
    }
    return json(result)
  }

  if (path === '/docs/chunks-preview') {
    const fileName = url.searchParams.get('file_name') ?? ''
    const doc = findDoc(fileName) ?? DEMO_DOCS[0]
    const chunkSize = Number(url.searchParams.get('chunk_size') ?? 0) || 120
    const overlap = Number(url.searchParams.get('overlap') ?? 0) || 20
    const fullText = doc.pages.map((p) => p.text).join('\n')
    const chunks: ChunksPreviewData['chunks'] = []
    let idx = 0
    for (let start = 0; start < fullText.length; start += Math.max(1, chunkSize - overlap)) {
      const text = fullText.slice(start, start + chunkSize)
      if (!text) break
      chunks.push({
        idx: ++idx,
        page: doc.pages[Math.min(idx - 1, doc.pages.length - 1)].page,
        text_len: text.length,
        preview: text.slice(0, 60),
      })
      if (chunks.length >= 12) break
    }
    return json({
      file_name: doc.file_name, chunk_size: chunkSize, overlap, chunks,
      supported_formats: ['pdf', 'txt', 'md', 'json'],
      note: '演示模式：按固定窗口切分，仅预览不写库。',
    })
  }

  if (path === '/docs/upload' && method === 'POST') {
    const file = (ctx.form?.get('file') as File | null) ?? null
    if (!file) return bizError(1003, '未收到文件')
    const text = await file.text()
    const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
    const pages = [{ page: '1', text: text.slice(0, 800) }]
    const result: UploadResult = {
      file_name: file.name,
      size_bytes: file.size,
      supported_formats: ['.txt', '.md', '.json'],
      doc_type: ext.replace('.', '') || 'txt',
      pages,
      preview: text.slice(0, 200),
      accepted: true,
      note: '演示模式：仅解析预览，不入库。',
    }
    return json(result)
  }

  if (path === '/docs/chat' && method === 'POST') {
    const q = String(body?.q ?? '')
    const topK = Number(body?.top_k ?? 5) || 5
    const partNo = String(body?.part_no ?? '')
    const hits = searchDocs(q, partNo || null, topK)
    const citations = buildCitations(hits)
    const result: ChatData = {
      answer: buildAnswer(q, citations, String(body?.template ?? 'engineer')),
      citations, template: (body?.template ?? 'engineer') as ChatData['template'],
      query: q, mode: 'demo', template_text: (body?.template_text ?? null) as string | null,
    }
    return json(result)
  }

  if (path === '/docs/chat-compare' && method === 'POST') {
    const q = String(body?.q ?? '')
    const hits = searchDocs(q, null, Number(body?.top_k ?? 5) || 5)
    const citations = buildCitations(hits)
    return json({
      query: q,
      engineer: { answer: buildAnswer(q, citations, 'engineer'), citations },
      audit: { answer: buildAnswer(q, citations, 'audit'), citations },
      same_citations: true,
      note: '演示模式：同一批 citations，按工程师 / 审计两种模板拼装答案。',
    })
  }

  return bizError(404, '接口不存在（演示模式）')
}

function handleSignoffs(ctx: DemoCtx): Response {
  const d = loadDb()
  const { url, method, body, username } = ctx

  if (url.pathname === '/signoffs' && method === 'GET') {
    const ecnId = Number(url.searchParams.get('ecn_id') ?? 0)
    const rows = d.signoffs.filter((s) => s.ecn_id === ecnId).sort((a, b) => a.id - b.id)
    return json(paginate(rows, url))
  }

  if (url.pathname === '/signoffs' && method === 'POST') {
    const p = body ?? {}
    const ecn = d.ecns.find((e) => e.id === p.ecn_id)
    if (!ecn) return bizError(1004, 'ECN 不存在')
    const user = findUser(username)
    if (!user) return bizError(1001, '登录已失效，请重新登录', 401)
    if (user.role === 'ADMIN') return bizError(1014, '管理员只做账号维护，不得代签任何一栏')
    if (user.role !== p.role) return bizError(1015, '只能以本人角色会签，不得跨角色代签')
    if (ecn.status !== 'pending' && ecn.status !== 'signed') return bizError(1016, '该主单不在会签阶段')

    const action = p.action as string
    const mine = d.signoffs
      .filter((s) => s.ecn_id === ecn.id && s.role === user.role && s.status !== 'pending')
      .sort((a, b) => b.id - a.id)[0]

    if (action === 'approve') {
      if (ecn.status === 'signed') return bizError(1017, '四方已签完，无需重复确认')
      if (mine?.status === 'approved') return bizError(1018, '你已确认过本单，如需修改请先撤回确认')
      const row: Signoff = {
        id: nextId('signoff'), ecn_id: ecn.id, role: user.role,
        approver: user.username, opinion: p.opinion ?? null,
        status: 'approved', signed_at: nowText(),
      }
      d.signoffs.push(row)
      const latestByRole = (role: string) => d.signoffs
        .filter((s) => s.ecn_id === ecn.id && s.role === role && s.status !== 'pending')
        .sort((a, b) => b.id - a.id)[0]
      const order = ['ENGINEER', 'QUALITY', 'PURCHASE', 'WORKSHOP']
      const pendingRoles = order.filter((role) => latestByRole(role)?.status !== 'approved')
      if (!pendingRoles.length) {
        ecn.status = 'signed'
      }
      saveDb()
      const result: SignoffResult = {
        ...row,
        ecn_status: ecn.status,
        hint: {
          signoff_order: order,
          pending_roles: pendingRoles,
          next: pendingRoles.length
            ? `已记录你的确认，仍待 ${pendingRoles.map((r) => ({ ENGINEER: '工艺', QUALITY: '质量', PURCHASE: '采购', WORKSHOP: '车间' } as Record<string, string>)[r]).join('、')} 确认。`
            : '四方齐签，主单进入「已会签」，可到变更台账登记换版。',
        },
      }
      return json(result)
    }

    if (action === 'reject') {
      if (mine?.status !== 'approved') return bizError(1019, '需先确认本单后才能撤回确认')
      const row: Signoff = {
        id: nextId('signoff'), ecn_id: ecn.id, role: user.role,
        approver: user.username, opinion: p.opinion ?? null,
        status: 'withdrawn', signed_at: nowText(),
      }
      d.signoffs.push(row)
      if (ecn.status === 'signed') ecn.status = 'pending'
      saveDb()
      const result: SignoffResult = {
        ...row,
        ecn_status: ecn.status,
        hint: { pending_roles: [user.role], next: '已撤回你的确认，主单保持「会签中」，可再次确认。' },
      }
      return json(result)
    }

    return bizError(1020, '不支持的会签动作')
  }

  return bizError(404, '接口不存在（演示模式）')
}

function handleLogs(ctx: DemoCtx): Response {
  const d = loadDb()
  const { url, method, body, username } = ctx

  if (url.pathname === '/change-logs' && method === 'GET') {
    const ecnId = Number(url.searchParams.get('ecn_id') ?? 0)
    const rows = d.logs.filter((l) => l.ecn_id === ecnId).sort((a, b) => a.id - b.id)
    return json(paginate(rows, url))
  }

  if (url.pathname === '/change-logs' && method === 'POST') {
    const p = body ?? {}
    const ecn = d.ecns.find((e) => e.id === p.ecn_id)
    if (!ecn) return bizError(1004, 'ECN 不存在')
    if (ecn.status !== 'signed') return bizError(1021, '四方齐签（已会签）后才能登记台账')
    if (ecn.safety_flag === 1) {
      const quality = d.signoffs
        .filter((s) => s.ecn_id === ecn.id && s.role === 'QUALITY' && s.status === 'approved')
        .sort((a, b) => b.id - a.id)[0]
      if (!quality) return bizError(1008, '安全件须质量部本人签后才能登记台账')
    }
    const row: ChangeLog = {
      id: nextId('log'),
      ecn_id: ecn.id,
      action: p.action ?? '换版登记',
      from_version: p.from_version ?? ecn.part_version,
      to_version: p.to_version ?? null,
      operator: username || 'engineer1',
      workshop_notified: p.workshop_notified ? 1 : 0,
      published_at: null,
      created_at: nowText(),
    }
    d.logs.push(row)
    ecn.status = 'logged'
    saveDb()
    return json(row)
  }

  if (url.pathname === '/change-logs/follow-up' && method === 'POST') {
    const p = body ?? {}
    const ecn = d.ecns.find((e) => e.id === p.ecn_id)
    if (!ecn) return bizError(1004, 'ECN 不存在')
    if (ecn.status !== 'published') return bizError(1022, '发布后才能登记发布跟进')
    const role = findUser(username)?.role ?? ''
    const labelMap: Record<string, string> = {
      QUALITY: '质量跟进', PURCHASE: '采购跟进', WORKSHOP: '车间跟进',
    }
    const row: ChangeLog = {
      id: nextId('log'),
      ecn_id: ecn.id,
      action: `${labelMap[role] ?? '发布跟进'}${p.note ? '：' + p.note : ''}`,
      from_version: ecn.part_version,
      to_version: ecn.part_version,
      operator: username || 'engineer1',
      workshop_notified: 1,
      published_at: null,
      created_at: nowText(),
    }
    d.logs.push(row)
    saveDb()
    return json(row)
  }

  return bizError(404, '接口不存在（演示模式）')
}

function handleAuth(ctx: DemoCtx): Response {
  const d = loadDb()
  const { url, method, body, username } = ctx

  if (url.pathname === '/auth/login' && method === 'POST') {
    const user = findUser(String(body?.username ?? ''))
    if (!user || user.password !== String(body?.password ?? '')) {
      return bizError(1001, '用户名或密码错误', 401)
    }
    const result: LoginResult = {
      access_token: `demo.${user.username}`,
      token_type: 'bearer',
      user: { id: user.id, username: user.username, role: user.role, created_at: user.created_at },
    }
    return json(result)
  }

  if (url.pathname === '/auth/register' && method === 'POST') {
    const name = String(body?.username ?? '').trim()
    if (!name || String(body?.password ?? '').length < 6) return bizError(1002, '用户名必填，口令至少 6 位')
    if (d.users.some((u) => u.username === name)) return bizError(1002, `账号 ${name} 已存在`)
    const row: DemoUser = {
      id: nextId('user'), username: name, role: String(body?.role ?? 'ENGINEER'),
      created_at: nowText(), password: String(body?.password ?? DEMO_PASSWORD),
    }
    d.users.push(row)
    saveDb()
    return json({ id: row.id, username: row.username, role: row.role, created_at: row.created_at })
  }

  if (url.pathname === '/auth/me' && method === 'GET') {
    const user = findUser(username)
    if (!user) return bizError(1001, '登录已失效，请重新登录', 401)
    return json({ id: user.id, username: user.username, role: user.role, created_at: user.created_at })
  }

  if (url.pathname === '/auth/users' && method === 'GET') {
    const role = url.searchParams.get('role') ?? ''
    const keyword = (url.searchParams.get('keyword') ?? '').trim().toLowerCase()
    let rows = d.users.slice().sort((a, b) => a.id - b.id)
    if (role) rows = rows.filter((u) => u.role === role)
    if (keyword) rows = rows.filter((u) => u.username.toLowerCase().includes(keyword))
    const sanitized = rows.map((u) => ({ id: u.id, username: u.username, role: u.role, created_at: u.created_at }))
    return json(paginate(sanitized as UserInfo[], url))
  }

  if (url.pathname === '/auth/users' && method === 'POST') {
    const name = String(body?.username ?? '').trim()
    if (!name) return bizError(1002, '用户名必填')
    if (d.users.some((u) => u.username === name)) return bizError(1002, `账号 ${name} 已存在`)
    const row: DemoUser = {
      id: nextId('user'), username: name, role: String(body?.role ?? 'ENGINEER'),
      created_at: nowText(), password: String(body?.password ?? DEMO_PASSWORD),
    }
    d.users.push(row)
    saveDb()
    return json({ id: row.id, username: row.username, role: row.role, created_at: row.created_at })
  }

  const idMatch = url.pathname.match(/^\/auth\/users\/(\d+)$/)
  if (idMatch) {
    const id = Number(idMatch[1])
    const row = d.users.find((u) => u.id === id)
    if (!row) return bizError(1004, '用户不存在')
    if (method === 'PUT') {
      if (body?.role) row.role = String(body.role)
      if (body?.password) row.password = String(body.password)
      saveDb()
      return json({ id: row.id, username: row.username, role: row.role, created_at: row.created_at })
    }
    if (method === 'DELETE') {
      if (row.username === username) return bizError(1023, '不能删除当前登录账号')
      d.users = d.users.filter((u) => u.id !== id)
      saveDb()
      return json({ id })
    }
  }

  if (url.pathname === '/audit/history' && method === 'GET') {
    const local: Array<{ at: string; module: string; action: string; target: string; detail: string; operator: string }> = []
    try {
      const raw = localStorage.getItem('ecn-user-audit-log')
      const parsed = raw ? (JSON.parse(raw) as Any[]) : []
      for (const e of parsed.slice(0, 80)) {
        local.push({
          at: String(e.at ?? ''), module: String(e.module ?? ''), action: String(e.action ?? ''),
          target: String(e.username ?? ''), detail: String(e.detail ?? ''), operator: String(e.operator ?? ''),
        })
      }
    } catch {
      // 本地留痕不可读时忽略
    }
    const seeded = d.logs.map((l) => ({
      at: l.created_at ?? '', module: '台账', action: l.action ?? '',
      target: `ECN#${l.ecn_id}`, detail: `${l.from_version ?? ''}→${l.to_version ?? ''}`, operator: l.operator ?? '',
    }))
    const items = [...local, ...seeded]
    return json({ items, total: items.length })
  }

  return bizError(404, '接口不存在（演示模式）')
}

function handleAgent(ctx: DemoCtx): Response {
  const { url, method, body } = ctx
  if (url.pathname === '/agent/preview-stream') {
    const text = url.searchParams.get('text') ?? ''
    const mode = (url.searchParams.get('mode') ?? 'auto') as AgentMode
    const preview = buildPreview(text, mode)
    const frames = (preview.runlog ?? []).map((rec) => `data: ${JSON.stringify(rec)}`)
    frames.push('data: [DONE]')
    return sseResponse(frames, 320)
  }
  if (url.pathname === '/agent/preview' && method === 'POST') {
    return json(buildPreview(String(body?.text ?? ''), (body?.mode ?? 'auto') as AgentMode))
  }
  return bizError(404, '接口不存在（演示模式）')
}

// ---------------- 入口 ----------------

const API_PREFIXES = [
  '/auth', '/ecn', '/impact-items', '/signoffs', '/change-logs', '/docs', '/audit', '/agent', '/health',
]

function isApiPath(path: string): boolean {
  return API_PREFIXES.some((p) => path === p || path.startsWith(p + '/'))
}

async function route(ctx: DemoCtx): Promise<Response> {
  const path = ctx.url.pathname
  if (path === '/health') return json({ status: 'ok', mode: 'demo' })
  if (path.startsWith('/agent/')) return handleAgent(ctx)
  if (path.startsWith('/auth/') || path === '/audit/history') return handleAuth(ctx)
  if (path.startsWith('/ecn')) return handleEcn(ctx)
  if (path.startsWith('/impact-items')) return handleItems(ctx)
  if (path.startsWith('/docs')) return handleDocs(ctx)
  if (path.startsWith('/signoffs')) return handleSignoffs(ctx)
  if (path.startsWith('/change-logs')) return handleLogs(ctx)
  return bizError(404, '接口不存在（演示模式）')
}

export function installMockApi(): void {
  const flag = '__ecnDemoMockInstalled'
  const w = window as unknown as Record<string, boolean>
  if (w[flag]) return
  w[flag] = true
  loadDb()

  const originalFetch = window.fetch.bind(window)
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    let urlText: string
    if (typeof input === 'string') urlText = input
    else if (input instanceof URL) urlText = input.toString()
    else urlText = input.url

    const url = new URL(urlText, window.location.origin)
    if (!isApiPath(url.pathname)) return originalFetch(input, init)

    const method = (init?.method ?? (typeof input !== 'string' && !(input instanceof URL) ? input.method : 'GET')).toUpperCase()
    const headers = new Headers(init?.headers ?? (typeof input !== 'string' && !(input instanceof URL) ? input.headers : undefined))
    const rawBody = init?.body ?? null
    let body: Any | null = null
    let form: FormData | null = null
    if (rawBody instanceof FormData) form = rawBody
    else if (typeof rawBody === 'string') {
      try {
        body = JSON.parse(rawBody) as Any
      } catch {
        body = null
      }
    }

    // PDF 走二进制响应，其余走 JSON / SSE
    if (url.pathname.startsWith('/docs/pdf/')) {
      const fileName = decodeURIComponent(url.pathname.replace('/docs/pdf/', ''))
      const doc = findDoc(fileName) ?? DEMO_DOCS[0]
      const lines = [
        `[DEMO] ${doc.file_name}`,
        doc.title,
        `part: ${doc.part_no}  version: ${doc.doc_version}`,
        '',
        ...doc.pages.flatMap((p) => [`--- page ${p.page} ---`, ...wrapAscii(p.text)]),
      ]
      return new Response(buildPdf(lines), { headers: { 'Content-Type': 'application/pdf' } })
    }

    if (url.pathname === '/docs/chat-stream' && method === 'POST') {
      const q = String(body?.q ?? '')
      const hits = searchDocs(q, String(body?.part_no ?? '') || null, Number(body?.top_k ?? 5) || 5)
      const citations = buildCitations(hits)
      const answer = buildAnswer(q, citations, String(body?.template ?? 'engineer'))
      const frames: string[] = []
      for (let i = 0; i < answer.length; i += 12) {
        frames.push(`data: ${JSON.stringify({ delta: answer.slice(i, i + 12) })}`)
      }
      frames.push(`data: ${JSON.stringify({ event: 'citations', citations })}`)
      frames.push('data: [DONE]')
      return sseResponse(frames, 90)
    }

    // 少量延迟，模拟真实网络时序
    await new Promise((resolve) => setTimeout(resolve, 120))
    try {
      return await route({
        url, method, body, form,
        username: usernameOf(headers) || (body?.username ? String(body.username) : ''),
      })
    } catch (e) {
      return bizError(1500, `演示数据层异常：${e instanceof Error ? e.message : String(e)}`)
    }
  }
}

function wrapAscii(text: string): string[] {
  const clean = text.replace(/[^\x20-\x7E]/g, '?')
  const out: string[] = []
  for (let i = 0; i < clean.length; i += 86) out.push(clean.slice(i, i + 86))
  return out.length ? out : ['']
}
