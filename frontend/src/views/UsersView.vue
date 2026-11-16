<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">用户管理</h1>
        <p class="page-desc">
          维护登录账号与角色。<b>角色决定权责</b>：谁能建单、谁能签哪一栏、谁能发布。
          演示账号不可删除，且至少保留一个管理员。
        </p>
      </div>
      <div class="page-actions">
        <el-button type="primary" :icon="Plus" @click="openCreate">新增用户</el-button>
      </div>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-select v-model="filters.role" placeholder="全部角色" clearable style="width: 168px">
          <el-option v-for="r in ROLE_OPTIONS_FULL" :key="r.value" :label="r.label" :value="r.value" />
        </el-select>
        <el-input
          v-model="filters.keyword"
          placeholder="用户名 / 姓名"
          clearable
          style="width: 220px"
          @keyup.enter="onSearch"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button :icon="Search" @click="onSearch">查询</el-button>
        <el-button :icon="Refresh" @click="onReset">重置</el-button>
      </div>

      <el-table :data="list" v-loading="loading">
        <el-table-column prop="id" label="工号" width="76" align="center">
          <template #default="{ row }"><span class="mono userId">{{ row.id }}</span></template>
        </el-table-column>
        <el-table-column prop="username" label="用户名" min-width="150">
          <template #default="{ row }"><span class="mono username">{{ row.username }}</span></template>
        </el-table-column>
        <el-table-column label="姓名" min-width="120">
          <template #default="{ row }">{{ displayName(row.username) }}</template>
        </el-table-column>
        <el-table-column label="角色" min-width="120">
          <template #default="{ row }">
            <el-tag :type="roleTagType(row.role)" size="small">{{ roleLabel(row.role) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" min-width="170">
          <template #default="{ row }"><span class="mono time">{{ formatTime(row.created_at) }}</span></template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
              <span class="sep" />
              <el-button
                link type="danger"
                :disabled="row.id === authState.user?.id || isProtected(row.username)"
                @click="onDelete(row)"
              >删除</el-button>
            </div>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty-state">
            <span class="es-icon"><el-icon><UserFilled /></el-icon></span>
            <div class="es-text">没有符合条件的账号，调整筛选条件或新增用户。</div>
          </div>
        </template>
      </el-table>

      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          background
          @size-change="onSearch"
          @current-change="reload"
        />
      </div>
    </div>

    <!-- 用户管理操作日志：浏览器本地留痕，不新增业务表 -->
    <div class="card card-pad audit-card">
      <div class="section-title">
        <span>操作日志<small class="st-count">仅本机浏览器留痕，共 {{ auditList.length }} 条</small></span>
        <span class="audit-actions">
          <el-button size="small" :icon="Refresh" @click="loadAudit">刷新</el-button>
          <el-button size="small" type="danger" plain :disabled="auditList.length === 0" @click="clearAudit">清空</el-button>
        </span>
      </div>
      <el-table :data="auditList" size="small" max-height="260">
        <el-table-column prop="at" label="时间" width="160">
          <template #default="{ row }"><span class="mono time">{{ row.at }}</span></template>
        </el-table-column>
        <el-table-column prop="action" label="动作" width="100" />
        <el-table-column prop="username" label="账号" min-width="130">
          <template #default="{ row }"><span class="mono">{{ row.username }}</span></template>
        </el-table-column>
        <el-table-column prop="detail" label="变更内容" min-width="240" show-overflow-tooltip />
        <el-table-column prop="operator" label="操作人" width="120" />
        <template #empty>
          <div class="empty-state audit-empty">
            <div class="es-text">暂无操作记录。新建 / 编辑 / 删除用户后自动记录。</div>
          </div>
        </template>
      </el-table>
    </div>

    <!-- 新增 / 编辑对话框 -->
    <el-dialog v-model="dialog" :title="editing ? '编辑用户' : '新增用户'" width="520px" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" :disabled="editing" placeholder="3-64 位字母、数字或下划线" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="form.displayName" placeholder="中文姓名，如 张工" maxlength="20" />
        </el-form-item>
        <el-form-item :label="editing ? '重置口令（留空则不修改）' : '初始口令'" prop="password">
          <el-input v-model="form.password" type="password" show-password placeholder="至少 6 位" />
        </el-form-item>
        <el-form-item label="角色" prop="role">
          <el-select v-model="form.role" style="width: 100%">
            <el-option v-for="r in ROLE_OPTIONS_FULL" :key="r.value" :label="r.label" :value="r.value" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { Plus, Refresh, Search, UserFilled } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { userAudit, type UserAuditEntry } from '@/stores/userAudit'
import { displayName, setUserName, removeUserName } from '@/stores/userNames'
import { roleLabel, formatTime } from '@/labels'
import type { Role, UserInfo } from '@/types'

// 角色下拉：固定顺序 管理员 → 工艺员 → 质量 → 采购 → 车间（与列表、新增顺序一致）
const ROLE_OPTIONS_FULL = [
  { value: 'ADMIN', label: '管理员 ADMIN' },
  { value: 'ENGINEER', label: '工艺员 ENGINEER' },
  { value: 'QUALITY', label: '质量 QUALITY' },
  { value: 'PURCHASE', label: '采购 PURCHASE' },
  { value: 'WORKSHOP', label: '车间 WORKSHOP' },
]
// 角色标签色：工艺=蓝（主建单）、质量=绿（把关）、采购=橙、车间=灰、管理员=红（谨慎授）
const ROLE_TAGS: Record<string, 'primary' | 'success' | 'warning' | 'info' | 'danger'> = {
  ENGINEER: 'primary', QUALITY: 'success', PURCHASE: 'warning', WORKSHOP: 'info', ADMIN: 'danger',
}
function roleTagType(r: string): 'primary' | 'success' | 'warning' | 'info' | 'danger' {
  return ROLE_TAGS[r] ?? 'info'
}

const list = ref<UserInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const loading = ref(false)
const filters = reactive({ role: '', keyword: '' })

// 演示账号受保护：删除会破坏 90 秒演示的预置角色闭环
const PROTECTED = new Set(['engineer1', 'quality1', 'purchase1', 'workshop1', 'admin1'])
function isProtected(username: string): boolean {
  return PROTECTED.has(username)
}

async function reload(): Promise<void> {
  loading.value = true
  try {
    const data = await api.listUsers({
      role: filters.role || undefined,
      keyword: filters.keyword || undefined,
      page: page.value,
      page_size: pageSize.value,
    })
    list.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}
// 查询/重置：改条件后回到第 1 页
function onSearch(): void {
  page.value = 1
  void reload()
}
function onReset(): void {
  filters.role = ''
  filters.keyword = ''
  page.value = 1
  void reload()
}

// ---------- 对话框 ----------
const dialog = ref(false)
const editing = ref<UserInfo | null>(null)
const submitting = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({ username: '', displayName: '', password: '', role: 'ADMIN' as Role | string })
const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入口令', trigger: 'blur' }],
  role: [{ required: true, message: '请选择角色', trigger: 'change' }],
}

function resetForm(): void {
  form.username = ''
  form.displayName = ''
  form.password = ''
  form.role = 'ADMIN'
}

function openCreate(): void {
  editing.value = null
  resetForm()
  dialog.value = true
}

function openEdit(row: UserInfo): void {
  editing.value = row
  form.username = row.username
  form.displayName = displayName(row.username) === row.username ? '' : displayName(row.username)
  form.password = '' // 编辑时留空表示不改口令
  form.role = row.role as Role | string
  dialog.value = true
}

async function submit(): Promise<void> {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  submitting.value = true
  try {
    const operator = authState.user?.username ?? 'unknown'
    if (editing.value) {
      const payload: { role: string; password?: string } = { role: form.role }
      if (form.password) payload.password = form.password
      await api.updateUser(editing.value.id, payload)
      const oldName = displayName(editing.value.username)
      if (form.displayName.trim()) setUserName(editing.value.username, form.displayName)
      const changed: string[] = []
      if (form.displayName.trim() && form.displayName.trim() !== oldName) {
        changed.push(`姓名 ${oldName} → ${form.displayName.trim()}`)
      }
      if (editing.value.role !== form.role) {
        changed.push(`角色 ${roleLabel(editing.value.role)} → ${roleLabel(form.role)}`)
      }
      if (form.password) changed.push('重置口令')
      userAudit.add({
        action: '编辑用户', username: editing.value.username,
        detail: changed.join('；') || '无变更', operator,
      })
      ElMessage.success('用户已更新')
    } else {
      await api.createUser({ username: form.username, password: form.password, role: form.role })
      if (form.displayName.trim()) setUserName(form.username, form.displayName)
      userAudit.add({
        action: '新增用户', username: form.username,
        detail: `姓名 ${form.displayName.trim() || '未填'}；角色 ${roleLabel(form.role)}`, operator,
      })
      ElMessage.success('用户已创建')
    }
    dialog.value = false
    await reload()
  } finally {
    submitting.value = false
  }
}

async function onDelete(row: UserInfo): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `确认删除账号 ${row.username}？删除后该账号将无法登录。`,
      '删除用户',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await api.deleteUser(row.id)
    removeUserName(row.username)
    userAudit.add({
      action: '删除用户', username: row.username,
      detail: `角色 ${roleLabel(row.role)}`, operator: authState.user?.username ?? 'unknown',
    })
    ElMessage.success('用户已删除')
    await reload()
  } catch {
    // http.ts 已统一提示（如「不能删除自己」「演示账号不可删除」「至少保留一个管理员」）
  }
}

// ---------- 用户管理操作日志（本地留痕，不新增业务表） ----------
const auditList = ref<UserAuditEntry[]>([])
function loadAudit(): void {
  auditList.value = userAudit.list()
}
function clearAudit(): void {
  ElMessageBox.confirm('确认清空本浏览器的用户管理操作日志？', '清空日志', { type: 'warning' })
    .then(() => {
      userAudit.clear()
      loadAudit()
      ElMessage.success('日志已清空')
    })
    .catch(() => undefined)
}

onMounted(() => {
  reload()
  loadAudit()
})
</script>

<style scoped>
.userId { color: var(--muted); }
.username { color: var(--text); font-weight: 500; }
.time { color: var(--muted); }
.audit-card { margin-top: 16px; }
.audit-card :deep(.section-title) { margin-bottom: 12px; }
.audit-actions { display: inline-flex; gap: 8px; }
.audit-empty { padding: 22px 0; }
</style>
