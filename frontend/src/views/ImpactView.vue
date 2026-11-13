<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">影响项核对</h1>
        <p class="page-sub">召回优先：宁可多列，不能漏列停线；依据须「文件 + 页码」可回链。</p>
      </div>
    </div>

    <!-- 三条红线提示：soft-alert 彩色 callout（漏列=红 / 必列=橙 / 人工确认点=蓝），不再三个并列大 alert -->
    <div class="soft-alert danger">
      <el-icon class="sa-ico"><WarningFilled /></el-icon>
      <span><b>漏列不可接受、误列可接受：</b>阈值往「多列」偏，宁可多问一句，不能漏列停线。</span>
    </div>
    <div class="soft-alert warning">
      <el-icon class="sa-ico"><Warning /></el-icon>
      <span><b>BOM 节点 + 作业指导书必须列：</b>提交会签前后端会强制校验，缺一即拒绝（1003）。</span>
    </div>
    <div class="soft-alert info">
      <el-icon class="sa-ico"><EditPen /></el-icon>
      <span><b>人工确认点在提交会签之前：</b>增删改与依据回链都在此页完成，提交后清单锁定。</span>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-select v-model="selectedId" placeholder="请选择 ECN" filterable style="width: 360px" @change="onEcnChange">
          <el-option v-for="e in ecnOptions" :key="e.id"
            :label="`${e.ecn_no} | ${e.part_no ?? ''} | ${statusLabel(e.status)}`" :value="e.id" />
        </el-select>
        <template v-if="currentEcn">
          <el-tag :type="statusTagType(currentEcn.status)">{{ statusLabel(currentEcn.status) }}</el-tag>
          <el-tag v-if="currentEcn.safety_flag === 1" type="danger">安全件</el-tag>
        </template>
        <span style="flex: 1" />
        <el-button v-if="canWrite" type="success" @click="openCreate">新增影响项</el-button>
        <el-button v-if="canSubmit" type="primary" @click="onSubmitForSign">提交会签</el-button>
      </div>

      <div v-if="!canWrite && currentEcn" class="soft-alert info" style="margin-top: 0">
        <el-icon class="sa-ico"><InfoFilled /></el-icon>
        <span>清单只读：仅工艺员（ENGINEER）在草稿（draft）状态可增删改 / 回填影响项。</span>
      </div>

      <!-- ECN 要点卡片化 -->
      <div v-if="currentEcn" class="card card-pad ecn-card">
        <div class="section-title">ECN 要点</div>
        <el-descriptions :column="3" border>
          <el-descriptions-item label="ECN 编号">{{ currentEcn.ecn_no }}</el-descriptions-item>
          <el-descriptions-item label="标题">{{ currentEcn.title }}</el-descriptions-item>
          <el-descriptions-item label="零件号 / 版本">{{ currentEcn.part_no }} / {{ currentEcn.part_version }}</el-descriptions-item>
          <el-descriptions-item label="变更摘要" :span="3">{{ currentEcn.summary || '—' }}</el-descriptions-item>
        </el-descriptions>
      </div>

      <el-table :data="items" v-loading="loading" border stripe>
        <el-table-column label="对象类型" width="150">
          <template #default="{ row }">{{ objectTypeLabel(row.object_type) }}</template>
        </el-table-column>
        <el-table-column prop="object_ref" label="影响对象" min-width="150" />
        <el-table-column prop="evidence_file" label="依据文件" min-width="150" />
        <el-table-column prop="evidence_page" label="页码" width="80" />
        <el-table-column prop="evidence_bom_row" label="BOM 行号(补充)" width="130" />
        <el-table-column prop="source" label="来源" width="90" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">{{ itemStatusLabel(row.status) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="290" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="openDrawer(row)">查看依据</el-button>
            <el-button v-if="canWrite" size="small" type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="canWrite" size="small" type="danger" @click="onDelete(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty">该 ECN 暂无影响项，点击「新增影响项」开始核对。</div>
        </template>
      </el-table>
      <el-pagination class="pager" background layout="total, prev, pager, next"
        :total="itemTotal" v-model:current-page="itemPage" :page-size="itemPageSize" @current-change="fetchItems" />
    </div>

    <!-- 增删改弹窗：表单校验强制 object_type / object_ref / evidence_file / evidence_page -->
    <el-dialog v-model="dialogVisible" :title="editingId === null ? '新增影响项' : '编辑影响项'" width="560px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="120px">
        <el-form-item label="对象类型" prop="object_type">
          <el-select v-model="formData.object_type" placeholder="选择对象类型" style="width: 100%">
            <el-option v-for="o in OBJECT_TYPE_OPTIONS" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="影响对象" prop="object_ref"><el-input v-model="formData.object_ref" /></el-form-item>
        <el-form-item label="依据文件" prop="evidence_file"><el-input v-model="formData.evidence_file" placeholder="文件名，如 WI-DEMO-PART-001-A.pdf" /></el-form-item>
        <el-form-item label="依据页码" prop="evidence_page"><el-input v-model="formData.evidence_page" placeholder="页码，如 P12" /></el-form-item>
        <el-form-item label="BOM 行号(补充)" prop="evidence_bom_row"><el-input v-model="formData.evidence_bom_row" placeholder="可选，仅补充定位" /></el-form-item>
        <el-form-item label="来源" prop="source"><el-input v-model="formData.source" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 依据回链抽屉：显示该行 evidence_file + page，检索命中 → 预览原文 → 人工回填依据 -->
    <el-drawer v-model="drawerVisible" title="依据回链 · 本地复现用模拟数据" size="52%">
      <div class="soft-alert info" style="margin-top: 0">
        <el-icon class="sa-ico"><InfoFilled /></el-icon>
        <span>依据来自只读文档索引（PLM 只读）；文件 + 页码即为有效依据，BOM 行号只作补充定位。</span>
      </div>
      <template v-if="currentRow">
        <div class="card card-pad" style="margin-bottom: 14px">
          <div class="section-title">当前影响项的依据出处</div>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item label="依据文件">{{ currentRow.evidence_file || '（空）' }}</el-descriptions-item>
            <el-descriptions-item label="页码">{{ currentRow.evidence_page || '（空）' }}</el-descriptions-item>
            <el-descriptions-item label="影响对象">{{ currentRow.object_ref }}</el-descriptions-item>
            <el-descriptions-item label="对象类型">{{ objectTypeLabel(currentRow.object_type) }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <div class="toolbar" style="margin-bottom: 12px">
          <el-input v-model="q" style="width: 280px" placeholder="文件名 / 对象号 / 零件号" @keyup.enter="runSearch" />
          <el-button type="primary" :loading="searching" @click="runSearch">检索</el-button>
        </div>
        <p class="tip">检索走 MCP doc_search（真实 RAG，/docs/search），命中按 file_name / page 列出；「查看原文」调 /docs/preview，依据须在 doc_index 登记，否则 404。</p>
        <div v-if="widened" class="soft-alert warning" style="margin-top: 10px">
          <el-icon class="sa-ico"><Warning /></el-icon>
          <span>已放宽到零件号兜底检索（召回优先、宁可多列）。</span>
        </div>

        <div class="card card-pad" v-if="hits.length" style="margin-bottom: 14px; padding: 8px">
          <el-table :data="hits" border size="small" highlight-current-row @row-click="onHitClick">
            <el-table-column prop="file_name" label="文件名" min-width="150" />
            <el-table-column prop="page" label="页码" width="70" />
            <el-table-column prop="doc_version" label="版本" width="90" />
            <el-table-column prop="score" label="相关度" width="90" />
            <el-table-column label="操作" width="120">
              <template #default="{ row }">
                <el-button size="small" type="primary" link @click.stop="onPreview(row)">查看原文</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
        <el-empty v-else description="无命中或依据出处未在 doc_index 登记，可人工核对后用命中回填" :image-size="80" />

        <div v-if="preview" class="card card-pad" style="margin-bottom: 14px">
          <div class="section-title">该页原文（模拟）</div>
          <el-descriptions :column="2" border size="small" style="margin-bottom: 10px">
            <el-descriptions-item label="文件">{{ preview.file_name }}</el-descriptions-item>
            <el-descriptions-item label="页码">{{ preview.page }}</el-descriptions-item>
            <el-descriptions-item label="文档类型">{{ preview.doc_type || '—' }}</el-descriptions-item>
            <el-descriptions-item label="零件号/版本">{{ preview.part_no || '—' }} / {{ preview.doc_version || '—' }}</el-descriptions-item>
          </el-descriptions>
          <pre class="preview-text mono">{{ preview.text }}</pre>
          <p class="tip">simulated = {{ String(preview.simulated) }}，本页为本地复现用模拟数据，无真实 PDF。</p>
          <div class="block" style="margin-bottom: 0">
            <el-button type="success" :loading="backfilling" :disabled="!selectedHit || !canWrite" @click="backfill">用该命中回填依据</el-button>
            <span v-if="!canWrite" class="tip" style="margin-left: 8px">仅草稿态工艺员可回填</span>
          </div>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { WarningFilled, Warning, InfoFilled, EditPen } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import {
  statusLabel, statusTagType, objectTypeLabel, itemStatusLabel, OBJECT_TYPE_OPTIONS,
} from '@/labels'
import type {
  Ecn, ImpactItem, ImpactItemCreatePayload, ImpactItemUpdatePayload, DocHit, DocPreviewData,
} from '@/types'

const route = useRoute()
const ecnOptions = ref<Ecn[]>([])
const selectedId = ref<number | null>(null)
const currentEcn = computed<Ecn | null>(() => ecnOptions.value.find((e) => e.id === selectedId.value) ?? null)

const items = ref<ImpactItem[]>([])
const itemTotal = ref(0)
const itemPage = ref(1)
const itemPageSize = 100
const loading = ref(false)

const isEngineer = computed(() => authState.user?.role === 'ENGINEER')
// 增删改与回填只在「草稿 + 工艺员」开放（后端 impact_items._assert_editable 同样约束）
const canWrite = computed(() => isEngineer.value && currentEcn.value?.status === 'draft')
const canSubmit = computed(() => isEngineer.value && currentEcn.value?.status === 'draft')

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
onMounted(() => { void loadEcnOptions() })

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
const selectedHit = ref<DocHit | null>(null)
const backfilling = ref(false)
// 是否已触发零件号兜底检索：仅用于界面标注，单次检索最多兜底一次
const widened = ref(false)

function openDrawer(row: ImpactItem): void {
  currentRow.value = row
  // 召回优先：默认检索词优先用影响对象号（object_ref，语料正文里有），
  // 依据文件名只作次选，避免文件名按字面匹配导致零命中。
  q.value = row.object_ref || row.evidence_file || ''
  hits.value = []
  preview.value = null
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
.pager { margin-top: 16px; justify-content: flex-end; }
.ecn-card { margin-bottom: 16px; }
.preview-text {
  white-space: pre-wrap; word-break: break-all; background: #f5f7fa;
  padding: 12px; border-radius: 6px; max-height: 260px; overflow: auto;
  font-size: 12px; line-height: 1.7; margin: 0;
}
.block { margin-bottom: 16px; }
</style>
