<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">变更台账</h1>
        <p class="page-sub">登记换版、通知车间，并由人点击触发发布；发布后状态不可逆。</p>
      </div>
    </div>

    <div class="soft-alert warning">
      <el-icon class="sa-ico"><Warning /></el-icon>
      <span>发布必须由人点击触发：系统不会定时或后台发布；安全件须质量部本人签，缺签登记台账会被后端 1008 拒绝。</span>
    </div>

    <div class="card card-pad">
      <div class="toolbar">
        <el-select v-model="selectedId" placeholder="请选择 ECN" filterable style="width: 360px" @change="onEcnChange">
          <el-option v-for="e in ecnOptions" :key="e.id"
            :label="`${e.ecn_no} | ${e.part_no ?? ''} | ${statusLabel(e.status)}`" :value="e.id" />
        </el-select>
        <span style="flex: 1" />
        <el-button v-if="canLog" type="primary" @click="openLog">登记台账</el-button>
        <el-button v-if="canPublish" type="danger" @click="onPublish">人工发布</el-button>
      </div>

      <template v-if="currentEcn">
        <div v-if="currentEcn.safety_flag === 1" class="soft-alert danger" style="margin-top: 0">
          <el-icon class="sa-ico"><CircleCloseFilled /></el-icon>
          <span>安全件：缺质量部本人已批准会签时，登记台账会被后端以 1008 拒绝；系统不得代签。</span>
        </div>

        <div class="card card-pad" style="margin-bottom: 16px">
          <div class="section-title">当前 ECN 状态</div>
          <el-descriptions :column="3" border>
            <el-descriptions-item label="状态">
              <el-tag :type="statusTagType(currentEcn.status)">{{ statusLabel(currentEcn.status) }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="零件版本">{{ currentEcn.part_version || '—' }}</el-descriptions-item>
            <el-descriptions-item label="发布时刻">{{ formatTime(publishedAt) }}</el-descriptions-item>
            <el-descriptions-item label="变更摘要" :span="3">{{ currentEcn.summary || '—' }}</el-descriptions-item>
          </el-descriptions>
        </div>

        <!-- 换版展示：每条台账的 A → B 版本变更、通知状态、操作人、发布时刻 -->
        <div class="section-title">台账与换版记录</div>
        <el-timeline v-if="logs.length">
          <el-timeline-item v-for="log in logs" :key="log.id" :timestamp="formatTime(log.published_at)"
            placement="top" :type="log.published_at ? 'success' : 'primary'">
            <div class="card card-pad" style="padding: 14px 16px; box-shadow: none">
              <h4 style="margin: 0 0 10px">
                版本变更
                <span class="ver ver-from">{{ log.from_version || '—' }}</span>
                <el-icon class="ver-arrow"><Right /></el-icon>
                <span class="ver ver-to">{{ log.to_version || '—' }}</span>
              </h4>
              <el-descriptions :column="2" border size="small">
                <el-descriptions-item label="动作">{{ log.action || '—' }}</el-descriptions-item>
                <el-descriptions-item label="通知车间换版">
                  <el-tag :type="log.workshop_notified === 1 ? 'success' : 'info'" size="small">
                    {{ log.workshop_notified === 1 ? '已通知换版' : '未通知' }}
                  </el-tag>
                </el-descriptions-item>
                <el-descriptions-item label="操作人">{{ log.operator || '—' }}</el-descriptions-item>
                <el-descriptions-item label="发布时刻">{{ formatTime(log.published_at) }}</el-descriptions-item>
              </el-descriptions>
            </div>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无台账记录（提交会签 / 登记台账后会在此留痕）" :image-size="80" />
      </template>
      <el-empty v-else description="请选择一个 ECN" :image-size="80" />
    </div>

    <!-- 登记台账弹窗：signed → logged -->
    <el-dialog v-model="dialogVisible" title="登记台账" width="520px">
      <el-form ref="formRef" :model="formData" :rules="formRules" label-width="130px">
        <el-form-item label="动作" prop="action"><el-input v-model="formData.action" /></el-form-item>
        <el-form-item label="原版本 (from)" prop="from_version"><el-input v-model="formData.from_version" /></el-form-item>
        <el-form-item label="新版本 (to)" prop="to_version"><el-input v-model="formData.to_version" /></el-form-item>
        <el-form-item label="通知车间换版" prop="workshop_notified">
          <!-- 勾选项对应 change_log.workshop_notified（0/1），保存时转换 -->
          <el-checkbox v-model="formData.workshop_notified">通知车间换版</el-checkbox>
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
import { Warning, CircleCloseFilled, Right } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { statusLabel, statusTagType, formatTime } from '@/labels'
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

// 发布时刻取最后一条带 published_at 的台账（publish 接口会回写最新台账的该字段）
const publishedAt = computed<string | null>(() => {
  const rows = logs.value.filter((l) => !!l.published_at)
  return rows.length ? rows[rows.length - 1].published_at : null
})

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
    ElMessage.success('已人工发布，主单进入 published')
    await loadEcn()
    await fetchLogs()
  } catch {
    // 统一错误提示
  }
}
</script>

<style scoped>
.ver { display: inline-block; padding: 2px 10px; border-radius: 6px; font-size: 14px; font-weight: 600; }
.ver-from { background: #f1f5f9; color: #475467; }
.ver-to { background: #e8f1ff; color: var(--brand); }
.ver-arrow { color: var(--muted); margin: 0 4px; transform: translateY(2px); }
</style>
