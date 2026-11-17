<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">变更台账</h1>
        <p class="page-desc">
          登记换版动作与车间通知，留痕后主单进入「已登记台账」。
          <b>发布必须由人点击触发</b>，不设定时或后台自动发布。
        </p>
      </div>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-select v-model="selectedId" placeholder="请选择 ECN" filterable style="width: 380px" @change="onEcnChange">
          <el-option v-for="e in ecnOptions" :key="e.id"
            :label="`${e.ecn_no} | ${e.part_no ?? ''} | ${statusLabel(e.status)}`" :value="e.id" />
        </el-select>
        <el-tag v-if="currentEcn" :type="statusTagType(currentEcn.status)" size="small">
          {{ statusLabel(currentEcn.status) }}
        </el-tag>
        <span class="toolbar-spacer" />
        <el-button v-if="canLog" type="primary" :icon="EditPen" @click="openLog">登记台账</el-button>
        <el-button v-if="canPublish" type="danger" :icon="Promotion" @click="onPublish">人工发布</el-button>
        <el-button v-if="canFollowUp" type="primary" plain :icon="EditPen" @click="onFollowUp">
          {{ followUpLabel }}
        </el-button>
      </div>

      <template v-if="currentEcn">
        <div class="panel state-panel">
          <div class="meta-grid">
            <div class="meta-item">
              <div class="meta-label">当前状态</div>
              <div class="meta-value">
                <el-tag :type="statusTagType(currentEcn.status)" size="small">{{ statusLabel(currentEcn.status) }}</el-tag>
              </div>
            </div>
            <div class="meta-item">
              <div class="meta-label">零件版本</div>
              <div class="meta-value">{{ currentEcn.part_version || '—' }}</div>
            </div>
            <div class="meta-item">
              <div class="meta-label">发布时刻</div>
              <div class="meta-value" :class="{ 'is-dim': !publishedAt }">
                <span class="mono">{{ publishedAt ? formatTime(publishedAt) : '尚未发布' }}</span>
              </div>
            </div>
            <div class="meta-item">
              <div class="meta-label">台账条数</div>
              <div class="meta-value">{{ logs.length }} 条</div>
            </div>
            <div class="meta-item is-wide">
              <div class="meta-label">变更摘要</div>
              <div class="meta-value is-dim">{{ currentEcn.summary || '—' }}</div>
            </div>
          </div>
        </div>

        <!-- 换版展示：每条台账的 A → B 版本变更、通知状态、操作人、发布时刻 -->
        <div class="section-title logs-title">台账与换版记录<small>按登记时间倒序，最近动作在前</small></div>

        <div v-if="logs.length" class="log-list">
          <div v-for="log in sortedLogs" :key="log.id" class="log-row">
            <div class="lr-rail"><span class="lr-dot" :class="{ 'is-published': !!log.published_at }"></span></div>
            <div class="lr-body">
              <div class="lr-top">
                <span class="lr-ver">
                  <template v-if="log.from_version || log.to_version">
                    <span class="ver ver-from">{{ log.from_version || '—' }}</span>
                    <el-icon class="ver-arrow"><Right /></el-icon>
                    <span class="ver ver-to">{{ log.to_version || '—' }}</span>
                  </template>
                  <span v-else class="lr-nover">无版本变更</span>
                </span>
                <el-tag v-if="log.action === '换版登记'" :type="log.workshop_notified === 1 ? 'success' : 'info'" size="small">
                  {{ log.workshop_notified === 1 ? '已通知车间换版' : '未通知车间' }}
                </el-tag>
                <el-tag v-else-if="isFollowUp(log.action)" type="primary" size="small">跟进留痕</el-tag>
              </div>
              <div class="lr-meta">
                <span class="lr-kv"><span class="k">动作</span>{{ log.action || '—' }}</span>
                <span class="lr-kv"><span class="k">操作人</span>{{ displayName(log.operator) }}</span>
                <span class="lr-kv"><span class="k">登记时间</span><span class="mono">{{ formatTime(log.created_at) }}</span></span>
                <span v-if="log.published_at" class="lr-kv"><span class="k">发布时刻</span><span class="mono">{{ formatTime(log.published_at) }}</span></span>
              </div>
            </div>
          </div>
        </div>
        <div v-else class="empty-state">
          <span class="es-icon"><el-icon><Tickets /></el-icon></span>
          <div class="es-text">暂无台账记录。提交会签、登记台账或人工发布后会在此逐条留痕。</div>
        </div>
      </template>
      <div v-else class="empty-state">
        <span class="es-icon"><el-icon><Tickets /></el-icon></span>
        <div class="es-text">请先选择一份 ECN。</div>
      </div>
    </div>

    <!-- 登记台账弹窗：signed → logged -->
    <el-dialog v-model="dialogVisible" title="登记台账" width="520px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-position="top">
        <el-form-item label="动作" prop="action"><el-input v-model="formData.action" /></el-form-item>
        <div class="grid grid-2 form-row">
          <el-form-item label="原版本（from）" prop="from_version"><el-input v-model="formData.from_version" /></el-form-item>
          <el-form-item label="新版本（to）" prop="to_version"><el-input v-model="formData.to_version" placeholder="如 B" /></el-form-item>
        </div>
        <el-form-item label="通知车间换版" prop="workshop_notified">
          <!-- 勾选项对应 change_log.workshop_notified（0/1），保存时转换 -->
          <el-checkbox v-model="formData.workshop_notified">已通知车间换版</el-checkbox>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveLog">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { EditPen, Promotion, Right, Tickets } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { logAction } from '@/stores/userAudit'
import { statusLabel, statusTagType, formatTime } from '@/labels'
import { displayName } from '@/stores/userNames'
import type { Ecn, ChangeLog, ChangeLogCreatePayload } from '@/types'

const route = useRoute()
const ecnOptions = ref<Ecn[]>([])
const selectedId = ref<number | null>(null)
const currentEcn = computed<Ecn | null>(() => ecnOptions.value.find((e) => e.id === selectedId.value) ?? null)
const logs = ref<ChangeLog[]>([])
const isEngineer = computed(() => authState.user?.role === 'ENGINEER')

// 登记台账仅 signed + 工艺员；人工发布仅 logged + 工艺员（对应后端状态机）
const canLog = computed(() => isEngineer.value && currentEcn.value?.status === 'signed')
const canPublish = computed(() => isEngineer.value && currentEcn.value?.status === 'logged')

// 发布后跟进：质量 / 采购 / 车间各登记自己也有一环（动作名与后端 FOLLOW_UP_ACTIONS 对齐）
const FOLLOW_UP_LABELS: Record<string, string> = {
  QUALITY: '质量换版确认',
  PURCHASE: '采购供应商通知',
  WORKSHOP: '车间换版完成',
}
const FOLLOW_UP_VALUES = Object.values(FOLLOW_UP_LABELS)
const currentRole = computed(() => authState.user?.role ?? '')
const followUpLabel = computed(() => FOLLOW_UP_LABELS[currentRole.value] ?? '登记跟进')
// 各角色说明不同，且直接预填到输入框，省去手写；用户仍可修改。
const FOLLOW_UP_DEFAULTS: Record<string, string> = {
  QUALITY: '来料检验规范已换 B 版，首件检验按新版执行',
  PURCHASE: '已通知供应商切换 B 版物料，旧版库存已隔离',
  WORKSHOP: '工位 WI 已换 B 版，旧版已回收',
}
const followUpDefault = computed(() => FOLLOW_UP_DEFAULTS[currentRole.value] ?? '')
const canFollowUp = computed(() =>
  currentRole.value in FOLLOW_UP_LABELS && currentEcn.value?.status === 'published',
)
function isFollowUp(action: string | null): boolean {
  return !!action && FOLLOW_UP_VALUES.some((v) => action.startsWith(v))
}

// 发布时刻取最后一条带 published_at 的台账（publish 接口会回写最新台账的该字段）
const publishedAt = computed<string | null>(() => {
  const rows = logs.value.filter((l) => !!l.published_at)
  return rows.length ? rows[rows.length - 1].published_at : null
})
// 接口按 id 升序返回，界面倒序展示，最近登记 / 跟进的一眼能看到。
const sortedLogs = computed(() => logs.value.slice().reverse())

async function loadEcn(): Promise<void> {
  try {
    const data = await api.listEcn({ page: 1, page_size: 100 })
    ecnOptions.value = data.items
    const fromQuery = Number(route.query.ecn_id)
    if (fromQuery && data.items.some((e) => e.id === fromQuery)) {
      selectedId.value = fromQuery
    } else if (selectedId.value === null && data.items.length) {
      selectedId.value = data.items[0].id
    }
    if (selectedId.value !== null) await fetchLogs()
  } catch {
    // 统一错误提示
  }
}
async function fetchLogs(): Promise<void> {
  if (selectedId.value === null) {
    logs.value = []
    return
  }
  try {
    const data = await api.listLogs({ ecn_id: selectedId.value, page: 1, page_size: 100 })
    logs.value = data.items
  } catch {
    // 统一错误提示
  }
}
function onEcnChange(): void {
  void fetchLogs()
}
onMounted(() => { void loadEcn() })

// ---- 登记台账 ----
const dialogVisible = ref(false)
const formRef = ref<FormInstance>()
const saving = ref(false)
const formData = reactive({
  action: '换版登记', from_version: '', to_version: '', workshop_notified: true,
})
const formRules: FormRules = {
  action: [{ required: true, message: '请输入动作', trigger: 'blur' }],
  to_version: [{ required: true, message: '请输入新版本', trigger: 'blur' }],
}
function openLog(): void {
  const ecn = currentEcn.value
  if (!ecn) return
  formData.action = '换版登记'
  formData.from_version = ecn.part_version ?? ''
  formData.to_version = ''
  formData.workshop_notified = true
  dialogVisible.value = true
}
async function saveLog(): Promise<void> {
  const ecn = currentEcn.value
  if (!formRef.value || !ecn) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    const payload: ChangeLogCreatePayload = {
      ecn_id: ecn.id,
      action: formData.action,
      from_version: formData.from_version || null,
      to_version: formData.to_version || null,
      workshop_notified: formData.workshop_notified ? 1 : 0,
    }
    await api.createLog(payload)
    logAction('台账', '登记台账', ecn.ecn_no,
      `${payload.action} ${payload.from_version ?? ''}→${payload.to_version ?? ''}${payload.workshop_notified ? '；通知车间' : ''}`,
      authState.user?.username ?? 'unknown')
    ElMessage.success('已登记台账，主单进入 logged')
    dialogVisible.value = false
    await loadEcn()
  } catch {
    // 统一错误提示（安全件缺质量本人签会收到后端 1008 的 msg）
  } finally {
    saving.value = false
  }
}

// ---- 人工发布（红线：只能由人点击触发）----
async function onPublish(): Promise<void> {
  const ecn = currentEcn.value
  if (!ecn) return
  // 二次人工确认：文案明确「系统不会定时或后台发布」
  try {
    await ElMessageBox.confirm(
      '发布只能由人点击触发，系统不会定时或后台发布。确认要把本 ECN 从 logged 推进到 published 吗？'
      + '发布后状态不可逆，请确认各车间换版已通知到位。',
      '人工发布 · 二次确认',
      { type: 'warning', confirmButtonText: '由我确认发布', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await api.publishEcn(ecn.id)
    logAction('台账', '人工发布', ecn.ecn_no, '由人点击发布，主单进入 published', authState.user?.username ?? 'unknown')
    ElMessage.success('已人工发布，主单进入 published')
    await loadEcn()
    await fetchLogs()
  } catch {
    // 统一错误提示
  }
}

// ---- 发布后跟进：质量 / 采购 / 车间各自的收口动作 ----
async function onFollowUp(): Promise<void> {
  const ecn = currentEcn.value
  if (!ecn || !canFollowUp.value) return
  let note = ''
  try {
    const res = await ElMessageBox.prompt(
      `已按你的角色预填${followUpLabel.value}说明，可直接登记或修改（200 字内）。`,
      followUpLabel.value,
      {
        confirmButtonText: '登记',
        cancelButtonText: '取消',
        inputValue: followUpDefault.value,
        inputPlaceholder: '可直接修改后登记',
        inputValidator: (v: string) => v.length <= 200 || '最多 200 字',
      },
    )
    note = (res.value ?? '').trim()
  } catch {
    return
  }
  try {
    await api.createFollowUp({ ecn_id: ecn.id, note: note || undefined })
    logAction('台账', followUpLabel.value, ecn.ecn_no, note, authState.user?.username ?? 'unknown')
    ElMessage.success('跟进已留痕')
    await fetchLogs()
  } catch {
    // 统一错误提示
  }
}
</script>

<style scoped>
.state-panel { margin-bottom: 20px; }
.logs-title { margin-top: 4px; }
.form-row :deep(.el-form-item) { margin-bottom: 18px; }

/* 台账列表：左侧竖轴 + 右侧扁平行，避免时间线节点过大 */
/* 记录多了不把页面撑长：固定高度内滚动，最近一条默认可见。 */
.log-list {
  display: flex; flex-direction: column;
  max-height: 420px; overflow-y: auto; padding-right: 6px;
  scrollbar-width: thin;
}
.log-row { display: flex; gap: 12px; }
.lr-rail {
  position: relative; flex: none; width: 12px;
  display: flex; justify-content: center;
}
.lr-rail::before {
  content: ""; position: absolute; top: 0; bottom: -1px; width: 1px; background: var(--line);
}
.log-row:first-child .lr-rail::before { top: 14px; }
.log-row:last-child .lr-rail::before { bottom: calc(100% - 14px); }
.lr-dot {
  position: relative; z-index: 1; margin-top: 8px;
  width: 9px; height: 9px; border-radius: 50%;
  background: #fff; border: 2px solid #c3cfdd;
}
.lr-dot.is-published { border-color: var(--success); background: var(--success); }

.lr-body {
  flex: 1; min-width: 0;
  border: 1px solid var(--line); border-radius: var(--radius-sm);
  padding: 12px 14px; margin-bottom: 10px; background: #fff;
}
.log-row:last-child .lr-body { margin-bottom: 0; }
.lr-top { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.lr-ver { display: inline-flex; align-items: center; gap: 0; }
.lr-nover { font-size: 12.5px; color: var(--muted); }
.lr-meta { display: flex; align-items: center; gap: 22px; flex-wrap: wrap; margin-top: 9px; font-size: 12.5px; color: var(--text-2); }
.lr-kv { display: inline-flex; align-items: center; gap: 6px; }
.lr-kv .k { color: var(--muted); font-size: 12px; }
</style>
