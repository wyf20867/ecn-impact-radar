<template>
  <div class="page">
    <h2>会签</h2>

    <el-alert type="warning" :closable="false" show-icon class="block"
      title="会签顺序：工艺 → 质量 → 采购 → 车间；四方最新有效会签全为确认才进入 signed。安全件须质量部本人签，管理员不得代签。" />
    <el-alert type="info" :closable="false" show-icon class="block"
      title="signoff 是 append-only 留痕表：每次确认 / 驳回都新增一行，历史行不可改写。" />

    <!-- 待签 ECN 列表 -->
    <el-form :inline="true" class="filter-bar" @submit.prevent>
      <el-form-item label="列表">
        <el-switch v-model="showOnlyPending" active-text="仅看待签" inactive-text="全部 ECN" />
      </el-form-item>
      <el-form-item>
        <el-button @click="loadEcn">刷新</el-button>
      </el-form-item>
    </el-form>
    <el-table :data="displayEcn" border stripe size="small" class="block" highlight-current-row
      :row-class-name="rowClass" @row-click="selectEcn">
      <el-table-column prop="ecn_no" label="ECN 编号" width="160" />
      <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip />
      <el-table-column label="安全件" width="90">
        <template #default="{ row }">
          <el-tag :type="row.safety_flag === 1 ? 'danger' : 'info'" size="small">
            {{ row.safety_flag === 1 ? '安全件' : '普通件' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="130">
        <template #default="{ row }">
          <el-tag :type="statusTagType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="100">
        <template #default="{ row }">
          <el-button size="small" type="primary" link @click.stop="selectEcn(row)">查看会签</el-button>
        </template>
      </el-table-column>
    </el-table>

    <template v-if="currentEcn">
      <el-divider content-position="left">{{ currentEcn.ecn_no }} · 四方会签状态</el-divider>

      <!-- 四方会签状态一览：每个角色取最新一条非 pending 的有效会签 -->
      <el-descriptions :column="4" border class="block" title="各角色最新有效会签">
        <el-descriptions-item v-for="cell in roleCells" :key="cell.role" :label="cell.label">
          <el-tag :type="signoffStatusTagType(cell.status)" size="small">{{ signoffStatusLabel(cell.status) }}</el-tag>
          <div class="tip">{{ cell.approver || '尚未签' }}</div>
        </el-descriptions-item>
      </el-descriptions>

      <el-alert v-if="isAdmin" type="error" :closable="false" show-icon class="block"
        title="管理员不得代签：会签只能由对应角色本人提交，后端对 ADMIN 一律 403 拒绝。" />
      <el-alert v-if="currentEcn.status === 'draft'" type="warning" :closable="false" show-icon class="block"
        title="清单已退回草稿：工艺员可重算影响清单并再次提交会签。" />
      <el-alert v-if="!isAdmin && currentEcn.status !== 'pending'" type="info" :closable="false" class="block"
        title="仅待签（pending）状态可会签，当前状态不可提交意见。" />

      <!-- 确认 / 驳回：role 取当前登录用户角色，带意见输入 -->
      <el-form class="block" @submit.prevent>
        <el-form-item label="会签意见">
          <el-input v-model="opinion" type="textarea" :rows="2" placeholder="填写确认或驳回理由（写入 append-only 留痕）" />
        </el-form-item>
        <el-form-item>
          <el-button type="success" :loading="signing" :disabled="!canSign" @click="doSign('approve')">确认</el-button>
          <el-button type="danger" :loading="signing" :disabled="!canSign" @click="doSign('reject')">驳回</el-button>
          <span class="tip" style="margin-left: 12px">当前登录角色：{{ roleLabel(currentRole) }}（{{ currentRole }}）</span>
        </el-form-item>
      </el-form>

      <!-- append-only 历史留痕 -->
      <el-divider content-position="left">历史留痕（append-only，历史行不可改写）</el-divider>
      <el-timeline v-if="orderedSignoffs.length">
        <el-timeline-item v-for="s in orderedSignoffs" :key="s.id" :timestamp="formatTime(s.signed_at)"
          placement="top" :type="s.status === 'approved' ? 'success' : s.status === 'rejected' ? 'danger' : 'info'">
          <el-card>
            <p style="margin: 0 0 6px">
              <b>{{ roleLabel(s.role) }}（{{ s.role }}）</b>
              · {{ s.approver || '系统占位，尚未签' }}
              <el-tag :type="signoffStatusTagType(s.status)" size="small" style="margin-left: 6px">
                {{ signoffStatusLabel(s.status) }}
              </el-tag>
            </p>
            <p class="tip" style="margin: 0">意见：{{ s.opinion || '—' }}</p>
          </el-card>
        </el-timeline-item>
      </el-timeline>
      <el-empty v-else description="暂无会签留痕" :image-size="80" />
    </template>
    <el-empty v-else description="请从上方列表选择一个 ECN" :image-size="80" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import {
  statusLabel, statusTagType, roleLabel, signoffStatusLabel, signoffStatusTagType,
  formatTime, SIGNOFF_ORDER,
} from '@/labels'
import type { Ecn, Signoff, SignoffAction } from '@/types'

const route = useRoute()
const allEcn = ref<Ecn[]>([])
const selectedId = ref<number | null>(null)
const showOnlyPending = ref(true)
const currentEcn = computed<Ecn | null>(() => allEcn.value.find((e) => e.id === selectedId.value) ?? null)
const displayEcn = computed(() =>
  showOnlyPending.value ? allEcn.value.filter((e) => e.status === 'pending') : allEcn.value,
)
const signoffs = ref<Signoff[]>([])
const opinion = ref('')
const signing = ref(false)

const currentRole = computed(() => authState.user?.role ?? '')
const isAdmin = computed(() => currentRole.value === 'ADMIN')
const isSignoffRole = computed(() => (SIGNOFF_ORDER as string[]).includes(currentRole.value))
// ADMIN 一律禁用；只能签自己角色那一栏，且仅在 ECN 待签态开放
const canSign = computed(() =>
  !!currentEcn.value && currentEcn.value.status === 'pending' && !isAdmin.value && isSignoffRole.value,
)

// 四方状态：每个角色取最新一条「非 pending」有效会签（seed 预置的 pending 占位不算已签）
const roleCells = computed(() => SIGNOFF_ORDER.map((role) => {
  const rec = signoffs.value
    .filter((s) => s.role === role && s.status !== 'pending')
    .sort((a, b) => b.id - a.id)[0]
  return {
    role,
    label: roleLabel(role),
    status: rec?.status ?? 'pending',
    approver: rec?.approver ?? '',
  }
}))
const orderedSignoffs = computed(() => signoffs.value.slice().sort((a, b) => a.id - b.id))

function rowClass({ row }: { row: Ecn }): string {
  return row.id === selectedId.value ? 'selected-row' : ''
}

async function loadEcn(): Promise<void> {
  try {
    const data = await api.listEcn({ page: 1, page_size: 100 })
    allEcn.value = data.items
    // 承接路由参数（如从其它页跳转）；否则默认选第一份待签 ECN
    const fromQuery = Number(route.query.ecn_id)
    if (fromQuery && data.items.some((e) => e.id === fromQuery)) {
      selectedId.value = fromQuery
    } else if (selectedId.value === null && data.items.length) {
      const firstPending = data.items.find((e) => e.status === 'pending')
      selectedId.value = (firstPending ?? data.items[0]).id
    }
    if (selectedId.value !== null) await fetchSignoffs()
  } catch {
    // 统一错误提示
  }
}
async function fetchSignoffs(): Promise<void> {
  if (selectedId.value === null) {
    signoffs.value = []
    return
  }
  try {
    const data = await api.listSignoffs({ ecn_id: selectedId.value, page: 1, page_size: 100 })
    signoffs.value = data.items
  } catch {
    // 统一错误提示
  }
}
function selectEcn(row: Ecn): void {
  selectedId.value = row.id
  void fetchSignoffs()
}
onMounted(() => { void loadEcn() })

async function doSign(action: SignoffAction): Promise<void> {
  const ecn = currentEcn.value
  if (!ecn || !canSign.value) return
  signing.value = true
  try {
    // role 必须是当前登录用户本人角色（后端校验跨角色 / ADMIN 一律拒绝）
    const result = await api.createSignoff({
      ecn_id: ecn.id,
      role: currentRole.value,
      action,
      opinion: opinion.value || null,
    })
    // 后端 hint.next 会说明「仍有角色待签」或「已退回草稿可重算」或「四方齐签进入 signed」
    ElMessage.success(result.hint?.next || (action === 'approve' ? '已确认' : '已驳回'))
    opinion.value = ''
    await loadEcn()
    await fetchSignoffs()
  } catch {
    // 统一错误提示
  } finally {
    signing.value = false
  }
}
</script>

<style scoped>
:deep(.selected-row) { background: #ecf5ff; }
</style>
