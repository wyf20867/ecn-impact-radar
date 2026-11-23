<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">ECN 录入</h1>
        <p class="page-desc">
          工艺变更单建单入口。草稿态可编辑、可删除；提交会签后清单锁定，状态只能随流程前进。
          <span class="muted">当前角色：{{ currentRoleName }}</span>
        </p>
      </div>
      <div class="page-actions">
        <el-button v-if="isEngineer" @click="openPreview">智能体预核对</el-button>
        <el-button v-if="isEngineer" type="primary" :icon="Plus" @click="openCreate">新增 ECN</el-button>
      </div>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-input
          v-model="filters.part_no"
          placeholder="按零件号精确筛选"
          clearable
          style="width: 240px"
          @keyup.enter="reload"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="filters.status" placeholder="全部状态" clearable style="width: 160px">
          <el-option v-for="s in STATUS_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button :icon="Search" @click="reload">查询</el-button>
      </div>

      <el-table :data="list" v-loading="loading" :row-key="(r: Ecn) => r.id">
        <el-table-column prop="ecn_no" label="ECN 编号" width="196" show-overflow-tooltip>
          <template #default="{ row }"><span class="mono ecn-no">{{ row.ecn_no }}</span></template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="170" show-overflow-tooltip />
        <el-table-column label="零件号 / 版本" width="186" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="mono part-no">{{ row.part_no }}</span>
            <span v-if="row.part_version" class="ver-inline">{{ row.part_version }}</span>
          </template>
        </el-table-column>
        <el-table-column label="件类" width="86">
          <template #default="{ row }">
            <el-tag :type="row.safety_flag === 1 ? 'danger' : 'info'" size="small">
              {{ row.safety_flag === 1 ? '安全件' : '普通件' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="106">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="!compact" label="建单" width="176">
          <template #default="{ row }">
            <div class="build-cell">
              <span class="bc-name">{{ creatorName(row.created_by) }}</span>
              <span class="bc-time mono">{{ formatTime(row.created_at) }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="168" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button link type="primary" @click="goImpact(row.id)">进入核对</el-button>
              <span class="sep" />
              <el-button v-if="isEngineer" link :disabled="row.status !== 'draft'" @click="openEdit(row)">编辑</el-button>
              <el-button
                v-if="isEngineer" link type="danger"
                :disabled="row.status !== 'draft'" @click="onDelete(row)"
              >删除</el-button>
            </div>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty-state">
            <span class="es-icon"><el-icon><DocumentAdd /></el-icon></span>
            <div class="es-text">{{ isEngineer ? '暂无 ECN 主单，点击右上角「新增 ECN」建立第一份草稿。' : '暂无 ECN 主单。建单由工艺员完成。' }}</div>
          </div>
        </template>
      </el-table>

      <div class="pager">
        <el-pagination
          background
          layout="total, sizes, prev, pager, next"
          :total="total" v-model:current-page="page" v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50]" @current-change="fetchList" @size-change="reload"
        />
      </div>
    </div>

    <!-- 新增 / 编辑弹窗（复用同一表单，抽屉 / 对话框不算页面） -->
    <el-dialog v-model="dialogVisible" :title="editingId === null ? '新增 ECN' : '编辑 ECN 要点'" width="560px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-position="top">
        <el-form-item label="ECN 编号" prop="ecn_no">
          <el-input v-model="formData.ecn_no" :disabled="editingId !== null" placeholder="唯一编号，如 ECN-2026-001" />
        </el-form-item>
        <el-form-item label="标题" prop="title"><el-input v-model="formData.title" placeholder="一句话说明本次变更" /></el-form-item>
        <div class="grid grid-2 form-row">
          <el-form-item label="零件号" prop="part_no">
            <el-autocomplete v-model="formData.part_no" :fetch-suggestions="queryParts" placeholder="如 B1-CAL-4821（可模糊查找）" clearable style="width: 100%" />
          </el-form-item>
          <el-form-item label="零件版本" prop="part_version">
            <el-autocomplete v-model="formData.part_version" :fetch-suggestions="queryVersions" placeholder="如 A（可模糊查找）" clearable style="width: 100%" />
          </el-form-item>
        </div>
        <el-form-item label="变更摘要" prop="summary">
          <el-input v-model="formData.summary" type="textarea" :rows="3" placeholder="写在图纸 / 规格上到底改了什么" />
        </el-form-item>
        <el-form-item label="安全件标记" prop="safety_flag">
          <!-- safety_flag 后端是 0/1 整数，开关用 boolean，保存时转换 -->
          <el-switch v-model="safetySwitch" active-text="安全件（须质量部本人签）" inactive-text="普通件" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 智能体预核对：只读跑 A1–A5 五步判断，展示提交会签前的智能体建议 -->
    <el-dialog v-model="previewVisible" title="智能体预核对（只读）" width="820px"
      :close-on-click-modal="false" @close="onPreviewClose">
      <el-alert type="info" :closable="false" show-icon
        title="只读预览：先确定性路由分流并生成执行计划，再跑 A1 要点解析 → A2 BOM 邻域 → A3 依据检索 → A4 清单合规预检 → A5 会签/发布闸门；A1–A3 真实召回、A4/A5 规则预检，不写库、不提交会签、不发布。"
        style="margin-bottom: 14px" />
      <el-input v-model="previewText" type="textarea" :rows="3"
        placeholder="输入变更描述，如：B1-CAL-4821 版本 A，密封圈扭矩由 25N·m 调整为 30N·m，需同步修订作业指导书" />
      <div class="preview-controls">
        <span class="preview-ctrl-label">执行模式</span>
        <el-select v-model="previewMode" style="width: 180px">
          <el-option v-for="m in MODE_OPTIONS" :key="m.value" :label="m.label" :value="m.value" />
        </el-select>
        <el-button type="primary" :loading="previewing" @click="runPreview">开始预核对</el-button>
        <span class="preview-ctrl-hint">模式只影响检索侧重与展示，不改变 A1–A5 业务链</span>
      </div>

      <div v-if="previewResult" style="margin-top: 16px">
        <!-- 路由决策卡：先规划 -->
        <div v-if="previewResult.route" class="panel route-panel">
          <div class="section-title">路由决策 <small>确定性关键词分流 · 不调用模型选工具</small></div>
          <div class="meta-grid">
            <div class="meta-item">
              <div class="meta-label">模式</div>
              <div class="meta-value is-strong">
                {{ previewResult.route.label }}
                <span class="mono muted">({{ previewResult.route.mode }})</span>
              </div>
            </div>
            <div class="meta-item">
              <div class="meta-label">建议工具数</div>
              <div class="meta-value">{{ previewResult.route.tools?.length ?? 0 }} 项</div>
            </div>
            <div class="meta-item is-wide">
              <div class="meta-label">判定理由</div>
              <div class="meta-value is-dim">{{ previewResult.route.reason }}</div>
            </div>
            <div class="meta-item is-wide">
              <div class="meta-label">命中信号</div>
              <div class="meta-value">
                <span v-if="previewResult.route.signals?.length" class="tag-group">
                  <span v-for="s in previewResult.route.signals" :key="s" class="chip"><span class="dot primary" />{{ s }}</span>
                </span>
                <span v-else class="muted">无（按默认模式处理）</span>
              </div>
            </div>
            <div class="meta-item is-wide">
              <div class="meta-label">建议工具</div>
              <div class="meta-value">
                <span class="tag-group">
                  <span v-for="t in previewResult.route.tools" :key="t" class="chip"><span class="dot info" />{{ t }}</span>
                </span>
              </div>
            </div>
          </div>
        </div>

        <!-- 执行计划：步号 / 智能体 / 动作 / 依赖 -->
        <div v-if="previewResult.plan?.length" class="panel plan-panel">
          <div class="section-title">
            执行计划
            <small>共 {{ previewResult.steps ?? previewResult.plan.length }} 步 · 先规划再执行（规则生成，不改执行顺序）</small>
          </div>
          <el-table :data="previewResult.plan" size="small">
            <el-table-column prop="step" label="步号" width="60" />
            <el-table-column prop="agent" label="智能体" width="80" />
            <el-table-column prop="action" label="动作" min-width="300" show-overflow-tooltip />
            <el-table-column label="依赖" width="100">
              <template #default="{ row }">
                {{ row.depends_on?.length ? row.depends_on.map((n: number) => '#' + n).join('、') : '—' }}
              </template>
            </el-table-column>
          </el-table>
        </div>

        <!-- 原有召回与预检摘要：保留，不被问答/流式取代 -->
        <div class="preview-summary" style="margin-top: 14px">
          <span>识别零件：<b class="mono">{{ previewResult.part_no || '—' }}</b></span>
          <span>版本：{{ previewResult.part_version || '—' }}</span>
          <span>召回候选：<b>{{ previewResult.candidate_count ?? 0 }}</b></span>
          <span>带依据：<b>{{ previewResult.evidenced_count ?? 0 }}</b></span>
          <span>执行步数：<b>{{ previewResult.steps ?? 0 }}</b></span>
        </div>
        <div class="preview-summary" style="margin-top: 8px">
          <span>A4 清单预检：<b :style="{ color: previewResult.a4_precheck_pass ? 'var(--el-color-success)' : 'var(--el-color-danger)' }">{{ previewResult.a4_precheck_pass ? '通过' : '未通过' }}</b></span>
          <span>A5 闸门：<b>{{ previewResult.a5_gate || '—' }}</b></span>
          <span>工具清单：<b class="mono">{{ formatInventory(previewResult.tool_inventory) }}</b></span>
        </div>

        <!-- 运行记录：完整 6 段，可展开；首条 ROUTER 高亮；SSE 逐段出现 -->
        <div class="panel runlog-panel">
          <div class="section-title">
            运行记录
            <small>共 {{ expectedRunlog || (previewResult.runlog?.length ?? 0) }} 条 · 任务判断 → 工具选择 → 调用参数 → 返回结果 → 写操作 → 失败处理</small>
          </div>
          <div v-if="streaming" class="stream-indicator">
            <span class="stream-dot" />
            逐段输出中（{{ previewResult.runlog?.length ?? 0 }} / {{ expectedRunlog }}）…
          </div>
          <div v-else-if="streamDone" class="stream-done">运行记录已全部输出</div>
          <el-collapse v-if="previewResult.runlog?.length" v-model="runlogOpen" class="runlog-collapse">
            <el-collapse-item
              v-for="rec in previewResult.runlog" :key="rec.seq" :name="rec.seq"
              :class="{ 'is-router': rec.agent_id === 'ROUTER' }"
              class="runlog-item"
            >
              <template #title>
                <div class="rl-title">
                  <span class="rl-seq">#{{ rec.seq }}</span>
                  <span class="rl-agent">{{ rec.agent_id }}</span>
                  <span class="rl-brief">{{ rec.任务判断 }}</span>
                  <span class="rl-expand">展开 6 段详情 →</span>
                </div>
              </template>
              <div class="kv"><span class="kv-k">任务判断</span><span class="kv-v">{{ rec.任务判断 }}</span></div>
              <div class="kv"><span class="kv-k">工具选择</span><span class="kv-v">{{ rec.工具选择 }}</span></div>
              <div class="kv"><span class="kv-k">调用参数</span><span class="kv-v is-mono">{{ fmtValue(rec.调用参数) }}</span></div>
              <div class="kv"><span class="kv-k">返回结果</span><span class="kv-v is-mono">{{ fmtValue(rec.返回结果) }}</span></div>
              <div class="kv"><span class="kv-k">写操作</span><span class="kv-v">{{ fmtWrites(rec.写操作) }}</span></div>
              <div class="kv"><span class="kv-k">失败处理</span><span class="kv-v is-dim">{{ rec.失败处理 }}</span></div>
            </el-collapse-item>
          </el-collapse>
          <div v-else class="empty">运行记录输出中…</div>
          <div class="preview-note">完整 JSONL 落点：<span class="mono">{{ previewResult.runlog_path || '—' }}</span></div>
        </div>

        <div class="preview-summary" style="margin-top: 12px">召回候选明细：</div>
        <el-table :data="previewResult.candidates || []" size="small" max-height="280" style="margin-top: 10px">
          <el-table-column prop="object_type" label="类型" width="130" />
          <el-table-column prop="object_ref" label="影响对象" min-width="150" show-overflow-tooltip />
          <el-table-column label="依据出处" min-width="220" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="mono">{{ row.evidence_file }}</span>
              <span v-if="row.evidence_page" class="muted"> / {{ row.evidence_page }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="reason" label="召回理由" min-width="160" show-overflow-tooltip />
        </el-table>
        <div class="preview-note">{{ previewResult.note }}</div>
      </div>
      <template #footer>
        <el-button @click="onPreviewClose">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { DocumentAdd, Plus, Search } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { logAction } from '@/stores/userAudit'
import { useCompact } from '@/composables/useCompact'
import { STATUS_OPTIONS, statusLabel, statusTagType, formatTime, creatorName, roleLabel } from '@/labels'
import type { AgentMode, Ecn, EcnCreatePayload, EcnUpdatePayload, PreviewResult } from '@/types'

const router = useRouter()
// 窄屏隐藏「建单」列，避免固定操作列遮挡相邻列
const { compact } = useCompact()
const loading = ref(false)
const saving = ref(false)
const list = ref<Ecn[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const filters = reactive<{ part_no: string; status: string }>({ part_no: '', status: '' })

// 建单 / 改 / 删仅工艺员（后端同样只对草稿 + 工艺员开放）
const isEngineer = computed(() => authState.user?.role === 'ENGINEER')
const currentRoleName = computed(() => roleLabel(authState.user?.role ?? ''))

// 智能体预核对（只读）：结果类型与 /agent/preview 返回对齐（统一在 types.ts）
const MODE_OPTIONS: { value: AgentMode; label: string }[] = [
  { value: 'auto', label: '自动识别' },
  { value: 'routine', label: '常规核对' },
  { value: 'miss_scan', label: '漏项排查' },
  { value: 'version_change', label: '换版核对' },
]
const previewVisible = ref(false)
const previewing = ref(false)
const previewText = ref('')
const previewMode = ref<AgentMode>('auto')
const previewResult = ref<PreviewResult | null>(null)
// 流式输出状态：先拿 route/plan（规划），再逐段追加 runlog（执行）
const streaming = ref(false)
const streamDone = ref(false)
const expectedRunlog = ref(0)
const runlogOpen = ref<(string | number)[]>([1])
let streamAbort: AbortController | null = null
let streamCancelled = false

function fmtValue(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'string') return v
  try {
    return JSON.stringify(v)
  } catch {
    return String(v)
  }
}
function fmtWrites(v: unknown): string {
  if (Array.isArray(v)) return v.length ? v.join('；') : '无（只读，未写库）'
  if (v === null || v === undefined || v === '') return '无（只读，未写库）'
  return fmtValue(v)
}
function formatInventory(inv?: Record<string, number>): string {
  if (!inv || !Object.keys(inv).length) return '—'
  return Object.entries(inv).map(([k, n]) => `${k}×${n}`).join('，')
}

function openPreview(): void {
  previewResult.value = null
  previewMode.value = 'auto'
  previewText.value = 'B1-CAL-4821 版本 A，密封圈扭矩由 25N·m 调整为 30N·m，需同步修订作业指导书'
  previewVisible.value = true
}

function onPreviewClose(): void {
  // 关闭弹窗即停止未完成的 SSE 推送，避免后台继续追加
  streamCancelled = true
  streamAbort?.abort()
  streamAbort = null
  streaming.value = false
  previewVisible.value = false
}

async function runPreview(): Promise<void> {
  if (previewText.value.trim().length < 4) {
    ElMessage.warning('变更描述至少 4 个字')
    return
  }
  streamAbort?.abort()
  streamCancelled = false
  const controller = new AbortController()
  streamAbort = controller
  previewing.value = true
  streaming.value = true
  streamDone.value = false
  expectedRunlog.value = 0
  runlogOpen.value = [1]
  const text = previewText.value.trim()
  const mode = previewMode.value
  let base: PreviewResult | null = null
  try {
    // 阶段①：规划 —— /agent/preview 拿 route/plan/steps/工具清单与完整结果（兜底用）
    base = await api.previewAgents(text, mode)
    if (streamCancelled) return
    // runlog 先置空，由 SSE 逐段追加；失败时再回填 base.runlog
    previewResult.value = { ...base, runlog: [] }
    expectedRunlog.value = base.runlog?.length ?? base.plan?.length ?? 0
    logAction('智能体预核对', '预核对', text.slice(0, 40),
      `模式 ${mode}；只读召回 ${base.candidate_count ?? 0} 条候选（未写库）`, authState.user?.username ?? 'unknown')
    if (!base.ok) ElMessage.warning(`预核对在 ${base.stage ?? '?'} 阶段停止：${base.errors?.join('；') ?? ''}`)

    // 阶段②：执行展示 —— SSE 逐条追加 runlog，形成"逐段输出"效果
    await api.previewStream({
      text,
      mode,
      signal: controller.signal,
      onRecord: (rec) => {
        if (streamCancelled) return
        if (previewResult.value) {
          previewResult.value.runlog = [...(previewResult.value.runlog ?? []), rec]
        }
      },
      onDone: () => { streamDone.value = true },
    })
    if (streamCancelled) return
    streamDone.value = true
  } catch (e) {
    if (!streamCancelled) {
      // 兜底：SSE 不可用时，用 /agent/preview 已拿到的完整 runlog 一次展示
      if (base && previewResult.value && !previewResult.value.runlog?.length) {
        previewResult.value.runlog = base.runlog ?? []
      }
      streamDone.value = true
      ElMessage.warning(`逐段输出不可用，已一次性展示完整运行记录：${e instanceof Error ? e.message : String(e)}`)
    }
  } finally {
    if (!streamCancelled) {
      previewing.value = false
      streaming.value = false
      if (streamAbort === controller) streamAbort = null
    }
  }
}

async function fetchList(): Promise<void> {
  loading.value = true
  try {
    const data = await api.listEcn({
      part_no: filters.part_no || undefined,
      status: filters.status || undefined,
      page: page.value,
      page_size: pageSize.value,
    })
    list.value = data.items
    total.value = data.total
  } catch {
    // 错误已由 http.ts 统一展示
  } finally {
    loading.value = false
  }
}
function reload(): void {
  page.value = 1
  void fetchList()
}
onMounted(() => { void fetchList() })

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const formRef = ref<FormInstance>()
const safetySwitch = ref(false)
const formData = reactive({ ecn_no: '', title: '', part_no: '', part_version: '', summary: '' })
const formRules: FormRules = {
  ecn_no: [{ required: true, message: '请输入 ECN 编号', trigger: 'blur' }],
  title: [{ required: true, message: '请输入标题', trigger: 'blur' }],
  part_no: [{ required: true, message: '请输入零件号', trigger: 'blur' }],
}

// 零件号 / 版本候选（打开新增时加载一次，本地模糊过滤）
const partNoOptions = ref<{ value: string }[]>([])
const versionOptions = ref<{ value: string }[]>([])
async function loadCandidates(): Promise<void> {
  try {
    const data = await api.partCandidates()
    partNoOptions.value = data.part_no.map((v) => ({ value: v }))
    versionOptions.value = data.part_version.map((v) => ({ value: v }))
  } catch {
    // 候选加载失败不阻断建单，仍可手动输入
  }
}
function queryParts(q: string, cb: (items: { value: string }[]) => void): void {
  const kw = q.trim().toLowerCase()
  cb(kw ? partNoOptions.value.filter((o) => o.value.toLowerCase().includes(kw)) : partNoOptions.value)
}
function queryVersions(q: string, cb: (items: { value: string }[]) => void): void {
  const kw = q.trim().toLowerCase()
  cb(kw ? versionOptions.value.filter((o) => o.value.toLowerCase().includes(kw)) : versionOptions.value)
}

function resetForm(): void {
  formData.ecn_no = ''
  formData.title = ''
  formData.part_no = ''
  formData.part_version = ''
  formData.summary = ''
  safetySwitch.value = false
}
async function openCreate(): Promise<void> {
  editingId.value = null
  resetForm()
  dialogVisible.value = true
  // 自动按现有编号顺序填充建议值；候选供零件号 / 版本模糊查询
  await Promise.all([
    api.nextEcnNo().then((d) => { formData.ecn_no = d.ecn_no }).catch(() => undefined),
    loadCandidates(),
  ])
}
function openEdit(row: Ecn): void {
  editingId.value = row.id
  formData.ecn_no = row.ecn_no
  formData.title = row.title ?? ''
  formData.part_no = row.part_no ?? ''
  formData.part_version = row.part_version ?? ''
  formData.summary = row.summary ?? ''
  safetySwitch.value = row.safety_flag === 1
  dialogVisible.value = true
}

async function save(): Promise<void> {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    const safetyFlag = safetySwitch.value ? 1 : 0
    if (editingId.value === null) {
      const payload: EcnCreatePayload = {
        ecn_no: formData.ecn_no,
        title: formData.title,
        part_no: formData.part_no,
        part_version: formData.part_version,
        summary: formData.summary || null,
        safety_flag: safetyFlag,
      }
      await api.createEcn(payload)
      logAction('ECN 录入', '新增', formData.ecn_no,
        `零件号 ${formData.part_no}/${formData.part_version}；${safetyFlag ? '安全件' : '普通件'}`,
        authState.user?.username ?? 'unknown')
      ElMessage.success('已新增 ECN（草稿）')
    } else {
      // 编辑接口不允许改 status / ecn_no（后端 EcnUpdate），故不传 ecn_no
      const payload: EcnUpdatePayload = {
        title: formData.title,
        part_no: formData.part_no,
        part_version: formData.part_version,
        summary: formData.summary || null,
        safety_flag: safetyFlag,
      }
      await api.updateEcn(editingId.value, payload)
      logAction('ECN 录入', '编辑', formData.ecn_no,
        `零件号 ${formData.part_no}/${formData.part_version}；${safetyFlag ? '安全件' : '普通件'}`,
        authState.user?.username ?? 'unknown')
      ElMessage.success('已更新 ECN 要点')
    }
    dialogVisible.value = false
    await fetchList()
  } catch {
    // 统一错误提示
  } finally {
    saving.value = false
  }
}

async function onDelete(row: Ecn): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `确认删除 ECN「${row.ecn_no}」？仅无留痕的纯草稿可删除，删除后不可恢复。`,
      '删除确认', { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await api.deleteEcn(row.id)
    logAction('ECN 录入', '删除', row.ecn_no, `零件号 ${row.part_no}`, authState.user?.username ?? 'unknown')
    ElMessage.success('已删除')
    await fetchList()
  } catch {
    // 统一错误提示
  }
}

function goImpact(id: number): void {
  void router.push({ path: '/impact', query: { ecn_id: String(id) } })
}
</script>

<style scoped>
.ecn-no { font-size: 11.5px; color: var(--text-2); }
.part-no { font-size: 12.5px; color: var(--text); font-weight: 500; }
.ver-inline {
  display: inline-block; margin-left: 6px; padding: 0 6px; border-radius: 5px;
  background: #f2f5fa; color: var(--text-2);
  font-size: 11px; line-height: 18px; font-family: "JetBrains Mono", Consolas, monospace;
}
.build-cell { display: flex; flex-direction: column; line-height: 1.45; }
.bc-name { font-size: 12.5px; color: var(--text-2); }
.bc-time { font-size: 11px; color: var(--muted); }
.form-row :deep(.el-form-item) { margin-bottom: 18px; }
.preview-summary {
  display: flex; flex-wrap: wrap; gap: 18px; font-size: 12.5px; color: var(--text-2);
}
.preview-note { margin-top: 10px; font-size: 11.5px; color: var(--muted); line-height: 1.5; }

/* ---- 预核对增强：模式选择 / 路由 / 计划 / 逐段运行记录 ---- */
.preview-controls { display: flex; align-items: center; gap: 10px; margin-top: 10px; flex-wrap: wrap; }
.preview-ctrl-label { font-size: 12.5px; color: var(--text-2); }
.preview-ctrl-hint { font-size: 11.5px; color: var(--muted); }
.route-panel, .plan-panel { margin-bottom: 14px; }
.route-panel .chip { font-size: 11.5px; }
.runlog-panel { margin-top: 14px; }
.stream-indicator {
  display: flex; align-items: center; gap: 8px;
  margin-bottom: 10px; font-size: 12.5px; color: var(--brand-dark);
}
.stream-dot {
  width: 8px; height: 8px; border-radius: 50%; background: var(--brand);
  animation: pulse 0.9s ease-in-out infinite;
}
@keyframes pulse { 0%, 100% { opacity: 0.25; transform: scale(0.8); } 50% { opacity: 1; transform: scale(1.15); } }
.stream-done { margin-bottom: 10px; font-size: 12px; color: var(--success); }
.runlog-collapse :deep(.el-collapse-item__header) { height: auto; min-height: 38px; line-height: 1.5; padding: 6px 0; }
.rl-title { display: flex; align-items: center; gap: 10px; width: 100%; padding-right: 8px; font-size: 12.5px; }
.rl-seq { flex: none; font-family: "JetBrains Mono", Consolas, monospace; color: var(--muted); font-size: 11.5px; }
.rl-agent { flex: none; font-weight: 600; color: var(--text); min-width: 52px; }
.rl-brief { flex: 1; min-width: 0; color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rl-expand { flex: none; font-size: 11px; color: var(--muted); }
.runlog-item { animation: slide-in 0.22s ease-out; }
.runlog-item.is-router :deep(.el-collapse-item__header) {
  background: var(--brand-soft); border-radius: 6px; padding-left: 8px;
}
.runlog-item.is-router .rl-agent { color: var(--brand-dark); }
@keyframes slide-in { from { opacity: 0; transform: translateY(-4px); } to { opacity: 1; transform: none; } }
</style>
