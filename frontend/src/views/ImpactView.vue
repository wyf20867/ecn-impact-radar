<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">影响项核对</h1>
        <p class="page-desc">
          逐条核对影响清单：<b>每条必须能回链到文件 + 页码</b>，BOM 行号只作补充定位。
          漏列不可接受、误列可以接受，确认点在提交会签之前。
        </p>
      </div>
      <div class="page-actions">
        <el-button v-if="canWrite" :icon="Plus" @click="openCreate">新增影响项</el-button>
        <el-button v-if="canSubmit" type="primary" :icon="Promotion" @click="onSubmitForSign">提交会签</el-button>
      </div>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-select v-model="selectedId" placeholder="请选择 ECN" filterable style="width: 380px" @change="onEcnChange">
          <el-option v-for="e in ecnOptions" :key="e.id"
            :label="`${e.ecn_no} | ${e.part_no ?? ''} | ${statusLabel(e.status)}`" :value="e.id" />
        </el-select>
        <template v-if="currentEcn">
          <el-tag :type="statusTagType(currentEcn.status)" size="small">{{ statusLabel(currentEcn.status) }}</el-tag>
          <el-tag v-if="currentEcn.safety_flag === 1" type="danger" size="small">安全件</el-tag>
        </template>
        <span class="toolbar-spacer" />
      </div>

      <!-- ECN 要点：键值列表，长编号与摘要都不会把标签挤成竖排 -->
      <div v-if="currentEcn" class="panel ecn-panel">
        <div class="kv">
          <span class="kv-k">ECN 编号</span>
          <span class="kv-v is-mono is-ellipsis" :title="currentEcn.ecn_no">{{ currentEcn.ecn_no }}</span>
        </div>
        <div class="kv">
          <span class="kv-k">零件号 / 版本</span>
          <span class="kv-v">
            {{ currentEcn.part_no }}<template v-if="currentEcn.part_version"> <span class="muted">/</span> {{ currentEcn.part_version }}</template>
          </span>
        </div>
        <div class="kv">
          <span class="kv-k">标题</span>
          <span class="kv-v">{{ currentEcn.title || '—' }}</span>
        </div>
        <div class="kv">
          <span class="kv-k">变更摘要</span>
          <span class="kv-v is-dim">{{ currentEcn.summary || '—' }}</span>
        </div>
      </div>

      <el-table :data="items" v-loading="loading" class="items-table">
        <el-table-column label="对象类型" width="136">
          <template #default="{ row }">
            <span class="obj-type" :class="'is-' + row.object_type.toLowerCase()">
              {{ objectTypeLabel(row.object_type) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="object_ref" label="影响对象" min-width="160" show-overflow-tooltip>
          <template #default="{ row }"><span class="mono obj-ref">{{ row.object_ref }}</span></template>
        </el-table-column>
        <el-table-column prop="evidence_file" label="依据文件" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.evidence_file" class="mono">{{ row.evidence_file }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column prop="evidence_page" label="页码" width="88">
          <template #default="{ row }">
            <span v-if="row.evidence_page" class="mono">{{ row.evidence_page }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column v-if="!compact" prop="evidence_bom_row" label="BOM 行号" width="120" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.evidence_bom_row" class="mono muted">{{ row.evidence_bom_row }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column v-if="!compact" prop="source" label="来源" width="88">
          <template #default="{ row }"><span class="src-text">{{ row.source === 'agent' ? '智能体' : '人工' }}</span></template>
        </el-table-column>
        <el-table-column label="状态" width="94">
          <template #default="{ row }">
            <el-tag :type="itemTagType(row.status)" size="small">{{ itemStatusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" :width="canWrite ? 180 : 116" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button link type="primary" @click="openDrawer(row)">查看依据</el-button>
              <span v-if="canWrite" class="sep" />
              <el-button v-if="canWrite" link @click="openEdit(row)">编辑</el-button>
              <el-button v-if="canWrite" link type="danger" @click="onDelete(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty-state">
            <span class="es-icon"><el-icon><Aim /></el-icon></span>
            <div class="es-text">
              {{ currentEcn ? '该 ECN 暂无影响项，点击右上角「新增影响项」开始核对。' : '请先选择一份 ECN。' }}
            </div>
          </div>
        </template>
      </el-table>
      <div class="pager">
        <el-pagination background layout="total, prev, pager, next"
          :total="itemTotal" v-model:current-page="itemPage" :page-size="itemPageSize" @current-change="fetchItems" />
      </div>
    </div>

    <!-- 增删改弹窗：表单校验强制 object_type / object_ref / evidence_file / evidence_page -->
    <el-dialog v-model="dialogVisible" :title="editingId === null ? '新增影响项' : '编辑影响项'" width="560px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-position="top">
        <el-form-item label="对象类型" prop="object_type">
          <el-select v-model="formData.object_type" placeholder="选择对象类型" style="width: 100%">
            <el-option v-for="o in OBJECT_TYPE_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="影响对象" prop="object_ref">
          <el-autocomplete v-model="formData.object_ref" :fetch-suggestions="queryBomObjects" placeholder="零件号 / 工序号 / 文件名，如 B1-CAL-4821-02（可模糊查找，自动带出 BOM 行号）" clearable style="width: 100%" @input="locateBomRows" @select="onBomObjectSelect" />
        </el-form-item>
        <div class="grid grid-2 form-row">
          <el-form-item label="依据文件" prop="evidence_file">
            <el-autocomplete v-model="formData.evidence_file" :fetch-suggestions="queryDocFiles" placeholder="如 WI-B1-CAL-4821-A.pdf（仅可选已登记文件）" clearable style="width: 100%" @select="onDocFileSelect" />
          </el-form-item>
          <el-form-item label="依据页码" prop="evidence_page">
            <el-input v-model="formData.evidence_page" placeholder="选依据文件后自动带出，可改" />
          </el-form-item>
        </div>
        <div class="grid grid-2 form-row">
          <el-form-item label="BOM 行号（补充定位）" prop="evidence_bom_row">
            <el-select v-model="formData.evidence_bom_row" placeholder="按影响对象自动定位，可手填" clearable filterable allow-create style="width: 100%" :disabled="bomRowOptions.length === 0">
              <el-option v-for="r in bomRowOptions" :key="r.value" :label="r.label" :value="r.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="来源">
            <el-select v-model="formData.source" style="width: 100%">
              <el-option label="人工录入" value="manual" />
              <el-option label="智能体生成" value="agent" />
            </el-select>
          </el-form-item>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 依据回链抽屉：显示该行 evidence_file + page，检索命中 → 预览原文 → 人工回填依据 -->
    <el-drawer v-model="drawerVisible" title="依据回链 · 本地复现用模拟数据" size="54%">
      <template v-if="currentRow">
        <div class="panel drawer-panel">
          <div class="section-title">
            当前影响项
            <small>右列即「有效依据」</small>
          </div>
          <div class="meta-grid drawer-meta">
            <div class="meta-item">
              <div class="meta-label">影响对象</div>
              <div class="meta-value is-mono">{{ currentRow.object_ref }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">对象类型</div>
              <div class="meta-value">{{ objectTypeLabel(currentRow.object_type) }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">依据文件</div>
              <div class="meta-value is-mono" :class="{ 'is-dim': !currentRow.evidence_file }">{{ currentRow.evidence_file || '（空）' }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">页码</div>
              <div class="meta-value is-mono" :class="{ 'is-dim': !currentRow.evidence_page }">{{ currentRow.evidence_page || '（空）' }}</div>
            </div>
          </div>
        </div>

        <div class="toolbar drawer-toolbar">
          <el-input v-model="q" style="width: 300px" placeholder="文件名 / 对象号 / 零件号" @keyup.enter="runSearch">
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
          <el-button type="primary" :loading="searching" @click="runSearch">检索</el-button>
          <span v-if="widened" class="toolbar-note">已按零件号兜底检索（召回优先）</span>
        </div>

        <div class="card hit-card" v-if="hits.length">
          <el-table :data="hits" size="small" highlight-current-row @row-click="onHitClick">
            <el-table-column prop="file_name" label="文件名" min-width="170" show-overflow-tooltip>
              <template #default="{ row }"><span class="mono">{{ row.file_name }}</span></template>
            </el-table-column>
            <el-table-column prop="page" label="页码" width="76" />
            <el-table-column prop="doc_version" label="版本" width="84" />
            <el-table-column prop="score" label="相关度" width="92">
              <template #default="{ row }"><span class="score">{{ Number(row.score).toFixed(3) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="100">
              <template #default="{ row }">
                <el-button size="small" type="primary" link @click.stop="onPreview(row)">查看原文</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
        <div v-else class="empty-state hit-empty">
          <span class="es-icon"><el-icon><Search /></el-icon></span>
          <div class="es-text">无命中，或依据出处未在 doc_index 登记。可人工核对后用命中结果回填。</div>
        </div>

        <div v-if="preview" class="card preview-card">
          <div class="section-title">
            该页原文
            <small>{{ preview.pdf_url ? 'PDF 可打开' : '仅文本' }}</small>
          </div>
          <div class="meta-grid preview-meta">
            <div class="meta-item">
              <div class="meta-label">文件</div>
              <div class="meta-value is-mono">{{ preview.file_name }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">页码</div>
              <div class="meta-value">{{ preview.page }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">文档类型</div>
              <div class="meta-value">{{ preview.doc_type || '—' }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">零件号 / 版本</div>
              <div class="meta-value">{{ preview.part_no || '—' }} / {{ preview.doc_version || '—' }}</div>
            </div>
          </div>
          <pre class="preview-text mono">{{ preview.text }}</pre>
          <div class="preview-foot">
            <el-button v-if="preview.pdf_url" type="primary" plain :loading="pdfLoading" @click="togglePdf">
              {{ pdfOpen ? '收起 PDF' : '查看 PDF' }}
            </el-button>
            <span v-if="backfillHint" class="tip lock-hint">{{ backfillHint }}</span>
            <el-button
              type="success" :icon="Check" :loading="backfilling"
              :disabled="!selectedHit || !canWrite" :title="backfillHint"
              @click="backfill"
            >
              用该命中回填依据
            </el-button>
          </div>
          <iframe
            v-if="pdfOpen && pdfUrl" :src="pdfUrl"
            class="pdf-frame" title="依据原文 PDF"
          />
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { Aim, Check, Plus, Promotion, Search } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { logAction } from '@/stores/userAudit'
import { useCompact } from '@/composables/useCompact'
import {
  statusLabel, statusTagType, objectTypeLabel, itemStatusLabel, OBJECT_TYPE_OPTIONS,
  type TagType,
} from '@/labels'
import type {
  Ecn, ImpactItem, ImpactItemCreatePayload, ImpactItemUpdatePayload, DocHit, DocPreviewData,
} from '@/types'

const route = useRoute()
// 窄屏隐藏「BOM 行号 / 来源」两列，避免固定操作列遮挡相邻列
const { compact } = useCompact()
const ecnOptions = ref<Ecn[]>([])
const selectedId = ref<number | null>(null)
const currentEcn = computed<Ecn | null>(() => ecnOptions.value.find((e) => e.id === selectedId.value) ?? null)

const items = ref<ImpactItem[]>([])
const itemTotal = ref(0)
const itemPage = ref(1)
const itemPageSize = 10 // 每页固定 10 条，超过则分页
const loading = ref(false)

const isEngineer = computed(() => authState.user?.role === 'ENGINEER')
// 增删改与回填只在「草稿 + 工艺员」开放（后端 impact_items._assert_editable 同样约束）
const canWrite = computed(() => isEngineer.value && currentEcn.value?.status === 'draft')
const canSubmit = computed(() => isEngineer.value && currentEcn.value?.status === 'draft')
// 回填按钮禁用时给出具体原因，避免用户误以为「命中」点不动。
const backfillHint = computed(() => {
  if (!selectedHit.value) return '请先选择一条检索命中'
  if (!isEngineer.value) return '仅工艺员可回填依据'
  const status = currentEcn.value?.status
  if (status && status !== 'draft') {
    return `当前为「${statusLabel(status)}」，影响项已锁定；需撤回提交回到草稿后才能回填`
  }
  return ''
})

// 影响项状态标签色（与会签语义一致：已确认=绿，已驳回=红）
function itemTagType(status: string): TagType {
  if (status === 'confirmed' || status === 'signed') return 'success'
  if (status === 'rejected') return 'danger'
  return 'info'
}

async function loadEcnOptions(): Promise<void> {
  try {
    const data = await api.listEcn({ page: 1, page_size: 100 })
    ecnOptions.value = data.items
    // 承接路由参数 /impact?ecn_id=xx（从 ECN 录入页「进入核对」跳转）
    const fromQuery = Number(route.query.ecn_id)
    if (fromQuery && data.items.some((e) => e.id === fromQuery)) {
      selectedId.value = fromQuery
    } else if (selectedId.value === null && data.items.length) {
      selectedId.value = data.items[0].id
    }
    if (selectedId.value !== null) await fetchItems()
  } catch {
    // 统一错误提示
  }
}
async function fetchItems(): Promise<void> {
  if (selectedId.value === null) {
    items.value = []
    itemTotal.value = 0
    return
  }
  loading.value = true
  try {
    const data = await api.listItems({ ecn_id: selectedId.value, page: itemPage.value, page_size: itemPageSize })
    items.value = data.items
    itemTotal.value = data.total
  } catch {
    // 统一错误提示
  } finally {
    loading.value = false
  }
}
function onEcnChange(): void {
  itemPage.value = 1
  void fetchItems()
}
// ---- 表单辅助候选：已登记依据文件（含页码）、BOM 只读快照行号 ----
interface DocCandidate { value: string; page: string }
const docFileCandidates = ref<DocCandidate[]>([])
async function loadDocCandidates(): Promise<void> {
  try {
    const data = await api.docCandidates()
    docFileCandidates.value = data.items.map((i) => ({ value: i.file_name, page: i.page }))
  } catch {
    // 候选加载失败不阻断手填
  }
}
function queryDocFiles(q: string, cb: (items: DocCandidate[]) => void): void {
  const kw = q.trim().toLowerCase()
  cb(kw ? docFileCandidates.value.filter((i) => i.value.toLowerCase().includes(kw)) : docFileCandidates.value)
}
function onDocFileSelect(item: DocCandidate): void {
  // 选文件后自动带出该文件的页码（仅作默认值，可改）
  if (item?.page) formData.evidence_page = item.page
}

const bomRowOptions = ref<{ value: string; label: string }[]>([])
const bomObjectPool = ref<{ value: string; rows: number[] }[]>([])
async function locateBomRows(partNo: string): Promise<void> {
  const kw = partNo.trim()
  if (!kw) { bomRowOptions.value = []; return }
  try {
    const data = await api.bomRows(kw)
    const grouped = new Map<string, number[]>()
    for (const r of data.rows) {
      for (const obj of [r.parent, r.child]) {
        if (!obj.toLowerCase().includes(kw.toLowerCase())) continue
        const arr = grouped.get(obj) ?? []
        if (!arr.includes(r.row_no)) arr.push(r.row_no)
        grouped.set(obj, arr)
      }
    }
    bomObjectPool.value = Array.from(grouped, ([value, rows]) => ({ value, rows }))
    const rows = Array.from(new Set(data.rows.map((r) => r.row_no))).sort((a, b) => a - b)
    bomRowOptions.value = rows.map((n) => ({ value: `BOM_ROW_${n}`, label: `BOM_ROW_${n}（${data.source}）` }))
  } catch {
    bomRowOptions.value = []
  }
}
function queryBomObjects(q: string, cb: (items: { value: string }[]) => void): void {
  const kw = q.trim().toLowerCase()
  cb(kw ? bomObjectPool.value.filter((o) => o.value.toLowerCase().includes(kw)) : bomObjectPool.value)
}
function onBomObjectSelect(item: { value: string; rows?: number[] }): void {
  if (item?.rows?.length) {
    formData.evidence_bom_row = item.rows.map((n) => `BOM_ROW_${n}`).join(',')
  }
}

onMounted(() => {
  void loadEcnOptions()
  void loadDocCandidates()
})

// ---- 增删改 ----
const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const formRef = ref<FormInstance>()
const saving = ref(false)
const formData = reactive({
  object_type: 'BOM_NODE', object_ref: '', evidence_file: '',
  evidence_page: '', evidence_bom_row: '', source: 'manual',
})
// 依据出处必须「文件 + 页码」都非空，BOM 行号只是补充定位，故文件与页码设为必填
const formRules: FormRules = {
  object_type: [{ required: true, message: '请选择对象类型', trigger: 'change' }],
  object_ref: [{ required: true, message: '请输入影响对象', trigger: 'blur' }],
  evidence_file: [{ required: true, message: '请输入依据文件', trigger: 'blur' }],
  evidence_page: [{ required: true, message: '请输入依据页码', trigger: 'blur' }],
}
function resetForm(): void {
  formData.object_type = 'BOM_NODE'
  formData.object_ref = ''
  formData.evidence_file = ''
  formData.evidence_page = ''
  formData.evidence_bom_row = ''
  formData.source = 'manual'
  bomObjectPool.value = []
  bomRowOptions.value = []
}
function openCreate(): void {
  if (!currentEcn.value) return
  editingId.value = null
  resetForm()
  dialogVisible.value = true
}
function openEdit(row: ImpactItem): void {
  editingId.value = row.id
  formData.object_type = row.object_type
  formData.object_ref = row.object_ref
  formData.evidence_file = row.evidence_file ?? ''
  formData.evidence_page = row.evidence_page ?? ''
  formData.evidence_bom_row = row.evidence_bom_row ?? ''
  formData.source = row.source ?? 'manual'
  void locateBomRows(row.object_ref)
  dialogVisible.value = true
}
async function save(): Promise<void> {
  if (!formRef.value || !currentEcn.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    if (editingId.value === null) {
      const payload: ImpactItemCreatePayload = {
        ecn_id: currentEcn.value.id,
        object_type: formData.object_type,
        object_ref: formData.object_ref,
        evidence_file: formData.evidence_file,
        evidence_page: formData.evidence_page,
        evidence_bom_row: formData.evidence_bom_row || null,
        source: formData.source || 'manual',
      }
      await api.createItem(payload)
      logAction('影响项核对', '新增影响项', currentEcn.value.ecn_no,
        `${objectTypeLabel(formData.object_type)}：${formData.object_ref}`, authState.user?.username ?? 'unknown')
      ElMessage.success('已新增影响项')
    } else {
      const payload: ImpactItemUpdatePayload = {
        object_type: formData.object_type,
        object_ref: formData.object_ref,
        evidence_file: formData.evidence_file,
        evidence_page: formData.evidence_page,
        evidence_bom_row: formData.evidence_bom_row || null,
        source: formData.source || 'manual',
      }
      await api.updateItem(editingId.value, payload)
      logAction('影响项核对', '编辑影响项', currentEcn.value.ecn_no,
        `${objectTypeLabel(formData.object_type)}：${formData.object_ref}`, authState.user?.username ?? 'unknown')
      ElMessage.success('已更新影响项')
    }
    dialogVisible.value = false
    await fetchItems()
  } catch {
    // 统一错误提示
  } finally {
    saving.value = false
  }
}
async function onDelete(row: ImpactItem): Promise<void> {
  try {
    await ElMessageBox.confirm(`确认删除影响项「${row.object_ref}」？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api.deleteItem(row.id)
    logAction('影响项核对', '删除影响项', currentEcn.value?.ecn_no ?? '',
      `${objectTypeLabel(row.object_type)}：${row.object_ref}`, authState.user?.username ?? 'unknown')
    ElMessage.success('已删除')
    await fetchItems()
  } catch {
    // 统一错误提示
  }
}

// ---- 提交会签（人工确认点）----
async function onSubmitForSign(): Promise<void> {
  const ecn = currentEcn.value
  if (!ecn) return
  // 二次人工确认：明确告知清单锁定与进入四方会签，防止误点
  try {
    await ElMessageBox.confirm(
      '一旦提交，影响清单将锁定、不再允许增删改，主单将进入四方会签（工艺 → 质量 → 采购 → 车间），'
      + '且后端会强制校验依据出处与 BOM 节点 / 作业指导书必列。确认提交？',
      '提交会签 · 人工二次确认',
      { type: 'warning', confirmButtonText: '确认提交', cancelButtonText: '返回核对' },
    )
  } catch {
    return
  }
  try {
    await api.submitEcn(ecn.id)
    logAction('影响项核对', '提交会签', ecn.ecn_no, `共 ${itemTotal.value} 条影响项，清单锁定`, authState.user?.username ?? 'unknown')
    ElMessage.success('已提交会签，清单锁定')
    await loadEcnOptions()
    await fetchItems()
  } catch {
    // 统一错误提示
  }
}

// ---- 依据回链 ----
const drawerVisible = ref(false)
const currentRow = ref<ImpactItem | null>(null)
const q = ref('')
const hits = ref<DocHit[]>([])
const searching = ref(false)
const preview = ref<DocPreviewData | null>(null)
const pdfOpen = ref(false)
const pdfLoading = ref(false)
const pdfUrl = ref<string | null>(null)
const selectedHit = ref<DocHit | null>(null)
const backfilling = ref(false)

function clearPdf(): void {
  if (pdfUrl.value) URL.revokeObjectURL(pdfUrl.value)
  pdfUrl.value = null
  pdfOpen.value = false
  pdfLoading.value = false
}
onBeforeUnmount(clearPdf)
// 是否已触发零件号兜底检索：仅用于界面标注，单次检索最多兜底一次
const widened = ref(false)

function openDrawer(row: ImpactItem): void {
  currentRow.value = row
  // 召回优先：默认检索词优先用影响对象号（object_ref，语料正文里有），
  // 依据文件名只作次选，避免文件名按字面匹配导致零命中。
  q.value = row.object_ref || row.evidence_file || ''
  hits.value = []
  preview.value = null
  clearPdf()
  selectedHit.value = null
  widened.value = false
  drawerVisible.value = true
  void runSearch()
}
// 单次检索：始终带当前 ECN 的零件号过滤（part_no），返回命中列表
async function doSearch(keyword: string): Promise<DocHit[]> {
  const data = await api.searchDocs({
    q: keyword,
    part_no: currentEcn.value?.part_no ?? undefined,
    top_k: 5,
  })
  return data.items ?? []
}
async function runSearch(): Promise<void> {
  if (!q.value.trim()) {
    ElMessage.warning('请输入检索关键词')
    return
  }
  searching.value = true
  preview.value = null
  clearPdf()
  selectedHit.value = null
  widened.value = false
  const keyword = q.value.trim()
  try {
    // 检索走 MCP doc_search（真实 RAG），命中按 file_name / page 列出，不伪造结果
    let result = await doSearch(keyword)
    // 首次零命中：召回优先（漏列不可接受、误列可接受），自动放宽到零件号再检索一次。
    // 只兜底一次：兜底直接调 doSearch，不回到 runSearch，避免无限重试。
    const partNo = currentEcn.value?.part_no?.trim()
    if (result.length === 0 && partNo && partNo !== keyword) {
      widened.value = true
      q.value = partNo
      result = await doSearch(partNo)
    }
    hits.value = result
  } catch {
    hits.value = []
  } finally {
    searching.value = false
  }
}
function onHitClick(row: DocHit): void {
  void onPreview(row)
}
async function onPreview(hit: DocHit): Promise<void> {
  selectedHit.value = hit
  try {
    preview.value = await api.previewDoc({ file_name: hit.file_name, page: hit.page })
  } catch {
    // 404 / 未命中：http.ts 已统一展示 msg，此处清空预览，提示人工核对后回填
    preview.value = null
    clearPdf()
  }
}
async function togglePdf(): Promise<void> {
  const file = preview.value?.pdf_url
  if (!file) return
  if (pdfOpen.value || pdfUrl.value) {
    clearPdf()
    return
  }
  pdfLoading.value = true
  try {
    const blob = await api.fetchPdfBlob(decodeURIComponent(file.split('/').pop() ?? ''))
    pdfUrl.value = URL.createObjectURL(blob)
    pdfOpen.value = true
  } catch {
    ElMessage.error('PDF 打开失败，请稍后重试')
  } finally {
    pdfLoading.value = false
  }
}

async function backfill(): Promise<void> {
  const row = currentRow.value
  const hit = selectedHit.value
  if (!row || !hit) return
  backfilling.value = true
  try {
    // 只写回「依据文件 + 页码」，PUT /impact-items/{id}；BOM 行号只是补充定位，不单独构成依据
    await api.updateItem(row.id, { evidence_file: hit.file_name, evidence_page: String(hit.page) })
    row.evidence_file = hit.file_name
    row.evidence_page = String(hit.page)
    logAction('影响项核对', '回填依据', currentEcn.value?.ecn_no ?? '',
      `${row.object_ref} ← ${hit.file_name} / ${hit.page}`, authState.user?.username ?? 'unknown')
    ElMessage.success('已用该命中回填依据')
    await fetchItems()
  } catch {
    // 统一错误提示
  } finally {
    backfilling.value = false
  }
}
</script>

<style scoped>
.ecn-panel { margin-bottom: 16px; }
.items-table { border-radius: var(--radius-sm); }

/* 对象类型：极简前缀标识，避免满屏彩色标签 */
.obj-type { font-size: 12.5px; color: var(--text-2); font-weight: 500; }
.obj-type.is-bom_node { color: #1f4b8f; }
.obj-type.is-work_instruction { color: #2f6b9d; }
.obj-ref { font-weight: 500; color: var(--text); }
.src-text { font-size: 12.5px; color: var(--muted); }

.form-row :deep(.el-form-item) { margin-bottom: 18px; }

/* 抽屉内部 */
.drawer-panel { margin-bottom: 16px; }
.drawer-meta { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 24px; }
.drawer-toolbar { margin-bottom: 14px; }
.hit-card { padding: 4px; margin-bottom: 16px; }
.hit-empty { border: 1px dashed var(--line-strong); border-radius: var(--radius-sm); margin-bottom: 16px; }
.score { font-variant-numeric: tabular-nums; color: var(--text-2); }

.preview-card { padding: 16px 18px; }
/* 抽屉宽度有限：原文信息固定两列，避免 3+1 落单 */
.preview-meta { grid-template-columns: repeat(2, minmax(0, 1fr)); margin-bottom: 12px; }
.preview-text {
  white-space: pre-wrap; word-break: break-word;
  background: #f8fafc; border: 1px solid var(--line);
  padding: 12px 14px; border-radius: var(--radius-sm);
  max-height: 240px; overflow: auto;
  font-size: 12px; line-height: 1.75; margin: 0; color: var(--text-2);
}
.preview-foot {
  display: flex; align-items: center; justify-content: space-between;
  gap: 12px; margin-top: 12px; flex-wrap: wrap;
}
.lock-hint { color: var(--color-text-warning, #854F0B); }
.pdf-frame {
  width: 100%; height: 520px; margin-top: 14px;
  border: 1px solid var(--line); border-radius: 8px; background: #fff;
}
</style>
