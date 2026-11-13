<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">用户管理</h1>
        <p class="page-sub">
          仅管理员可见。按角色开放菜单与操作权限：工艺员建单 / 质量·采购·车间会签 / 管理员管账号。
          本页可新建账号、改角色、重置口令、删除账号。
        </p>
      </div>
      <div class="tag-group">
        <span v-for="r in ROLE_OPTIONS_FULL" :key="r.value" class="chip">
          <span class="dot" :class="roleDot(r.value)"></span>{{ r.label }}
        </span>
      </div>
    </div>

    <div class="soft-alert warning">
      <el-icon class="sa-ico"><WarningFilled /></el-icon>
      <span>
        <b>为什么没有「禁用」开关？</b>
        本项目的 <code>sys_user</code> 属于已锁定的 6 张表之一，运行期只做行级读写、不增删列；
        启用 / 禁用状态位需要新增列，故未实现。管理动作保留：新建（可指定角色，含管理员）、改角色、重置口令、删除。
      </span>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-select v-model="filters.role" placeholder="全部角色" clearable style="width: 150px" @change="reload">
          <el-option v-for="r in ROLE_OPTIONS_FULL" :key="r.value" :label="r.label" :value="r.value" />
        </el-select>
        <el-input
          v-model="filters.keyword"
          placeholder="用户名搜索"
          clearable
          style="width: 220px"
          @keyup.enter="reload"
          @clear="reload"
        >
          <template #append><el-button :icon="Search" @click="reload" /></template>
        </el-input>
        <span class="muted">共 {{ total }} 个账号</span>
        <span style="flex: 1" />
        <el-button type="primary" :icon="Plus" @click="openCreate">新增用户</el-button>
        <el-button :icon="Refresh" @click="reload">刷新</el-button>
      </div>

      <el-table :data="list" v-loading="loading" border stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="username" label="用户名" min-width="150">
          <template #default="{ row }"><span class="mono">{{ row.username }}</span></template>
        </el-table-column>
        <el-table-column label="角色" width="140">
          <template #default="{ row }">
            <el-tag :type="roleTagType(row.role)" size="small" effect="plain">{{ roleLabel(row.role) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" min-width="170">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button
              link
              type="danger"
              :disabled="row.id === authState.user?.id || isProtected(row.username)"
              @click="onDelete(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="empty">暂无账号，点击「新增用户」创建第一个。</div>
        </template>
      </el-table>

      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @size-change="reload"
          @current-change="reload"
        />
      </div>
    </div>

    <!-- 新增 / 编辑对话框 -->
    <el-dialog v-model="dialog" :title="editing ? '编辑用户' : '新增用户'" width="520px" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" :disabled="editing" placeholder="3-64 位字母、数字或下划线" />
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
import { Plus, Refresh, Search, WarningFilled } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { roleLabel, formatTime } from '@/labels'
import type { Role, UserInfo } from '@/types'

// 角色下拉：含管理员（管理员可在后台建管理员账号；公开注册接口仍禁止）
const ROLE_OPTIONS_FULL = [
  { value: 'ENGINEER', label: '工艺员 ENGINEER' },
  { value: 'QUALITY', label: '质量 QUALITY' },
  { value: 'PURCHASE', label: '采购 PURCHASE' },
  { value: 'WORKSHOP', label: '车间 WORKSHOP' },
  { value: 'ADMIN', label: '管理员 ADMIN' },
]
// 角色对应彩色圆点 / 标签色，和全站一致
const ROLE_DOTS: Record<string, string> = {
  ENGINEER: 'primary', QUALITY: 'success', PURCHASE: 'warning', WORKSHOP: 'info', ADMIN: 'danger',
}
const ROLE_TAGS: Record<string, 'primary' | 'success' | 'warning' | 'info' | 'danger'> = {
  ENGINEER: 'primary', QUALITY: 'success', PURCHASE: 'warning', WORKSHOP: 'info', ADMIN: 'danger',
}
function roleDot(r: string): string {
  return ROLE_DOTS[r] ?? 'info'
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

// ---------- 对话框 ----------
const dialog = ref(false)
const editing = ref<UserInfo | null>(null)
const submitting = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({ username: '', password: '', role: 'ENGINEER' as Role | string })
const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入口令', trigger: 'blur' }],
  role: [{ required: true, message: '请选择角色', trigger: 'change' }],
}

function resetForm(): void {
  form.username = ''
  form.password = ''
  form.role = 'ENGINEER'
}

function openCreate(): void {
  editing.value = null
  resetForm()
  dialog.value = true
}

function openEdit(row: UserInfo): void {
  editing.value = row
  form.username = row.username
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
    if (editing.value) {
      const payload: { role: string; password?: string } = { role: form.role }
      if (form.password) payload.password = form.password
      await api.updateUser(editing.value.id, payload)
      ElMessage.success('用户已更新')
    } else {
      await api.createUser({ username: form.username, password: form.password, role: form.role })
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
    ElMessage.success('用户已删除')
    await reload()
  } catch {
    // http.ts 已统一提示（如「不能删除自己」「演示账号不可删除」「至少保留一个管理员」）
  }
}

onMounted(reload)
</script>

<style scoped>
.pager { display: flex; justify-content: flex-end; padding-top: 14px; }
.pager :deep(.el-pagination) { padding: 0; }
.soft-alert code { background: rgba(0,0,0,.04); padding: 1px 5px; border-radius: 4px; font-size: 12px; }
</style>
