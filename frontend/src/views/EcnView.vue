<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">ECN 录入</h1>
        <p class="page-sub">工艺员建立工程变更主单；仅工艺员可新增 / 修改 / 删除，其余角色只读。</p>
      </div>
      <div class="tag-group">
        <span v-for="s in STATUS_OPTIONS" :key="s.value" class="chip">
          <span class="dot" :class="statusDot(s.value)"></span>{{ s.label }}（{{ s.value }}）
        </span>
      </div>
    </div>

    <!-- 只读提示：写操作受后端 require_engineer 门禁，管理员也不获得写权 -->
    <div v-if="!isEngineer" class="soft-alert info">
      <el-icon class="sa-ico"><InfoFilled /></el-icon>
      <span>当前角色只读：仅工艺员（ENGINEER）可新增 / 修改 / 删除 ECN 要点。</span>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-input v-model="filters.part_no" placeholder="按 part_no 精确筛选" clearable style="width: 240px" />
        <el-select v-model="filters.status" placeholder="全部状态" clearable style="width: 170px">
          <el-option v-for="s in STATUS_OPTIONS" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button type="primary" @click="reload">查询</el-button>
        <el-button v-if="isEngineer" type="success" @click="openCreate">新增 ECN</el-button>
      </div>

      <el-table :data="list" v-loading="loading" border stripe>
        <el-table-column prop="ecn_no" label="ECN 编号" width="160" />
        <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip />
        <el-table-column prop="part_no" label="零件号" width="140" />
        <el-table-column prop="part_version" label="版本" width="80" />
        <el-table-column label="安全件" width="90">
          <template #default="{ row }">
            <el-tag :type="row.safety_flag === 1 ? 'danger' : 'info'" size="small">
              {{ row.safety_flag === 1 ? '安全件' : '普通件' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_by" label="创建人" width="120" />
        <el-table-column label="创建时间" width="170">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="250" fixed="right">
          <template #default="{ row }">
            <el-button size="small" @click="goImpact(row.id)">进入核对</el-button>
            <el-button v-if="isEngineer" size="small" type="primary" :disabled="row.status !== 'draft'" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="isEngineer" size="small" type="danger" :disabled="row.status !== 'draft'" @click="onDelete(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty">暂无 ECN 主单，点击「新增 ECN」建立第一份草稿。</div>
        </template>
      </el-table>

      <el-pagination class="pager" background layout="total, sizes, prev, pager, next"
        :total="total" v-model:current-page="page" v-model:page-size="pageSize"
        :page-sizes="[10, 20, 50]" @current-change="fetchList" @size-change="reload" />
    </div>

    <!-- 新增 / 编辑弹窗（复用同一表单，抽屉 / 对话框不算页面） -->
    <el-dialog v-model="dialogVisible" :title="editingId === null ? '新增 ECN' : '编辑 ECN 要点'" width="560px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="100px">
        <el-form-item label="ECN 编号" prop="ecn_no">
          <el-input v-model="formData.ecn_no" :disabled="editingId !== null" placeholder="唯一编号，如 ECN-2026-001" />
        </el-form-item>
        <el-form-item label="标题" prop="title"><el-input v-model="formData.title" /></el-form-item>
        <el-form-item label="零件号" prop="part_no"><el-input v-model="formData.part_no" /></el-form-item>
        <el-form-item label="零件版本" prop="part_version"><el-input v-model="formData.part_version" /></el-form-item>
        <el-form-item label="变更摘要" prop="summary">
          <el-input v-model="formData.summary" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="安全件标记" prop="safety_flag">
          <!-- safety_flag 后端是 0/1 整数，开关用 boolean，保存时转换 -->
          <el-switch v-model="safetySwitch" active-text="安全件" inactive-text="普通件" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { InfoFilled } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { STATUS_OPTIONS, statusLabel, statusTagType, statusDot, formatTime } from '@/labels'
import type { Ecn, EcnCreatePayload, EcnUpdatePayload } from '@/types'

const router = useRouter()
const loading = ref(false)
const saving = ref(false)
const list = ref<Ecn[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const filters = reactive<{ part_no: string; status: string }>({ part_no: '', status: '' })

const isEngineer = computed(() => authState.user?.role === 'ENGINEER')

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

function resetForm(): void {
  formData.ecn_no = ''
  formData.title = ''
  formData.part_no = ''
  formData.part_version = ''
  formData.summary = ''
  safetySwitch.value = false
}
function openCreate(): void {
  editingId.value = null
  resetForm()
  dialogVisible.value = true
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
.pager { margin-top: 16px; justify-content: flex-end; }
</style>
