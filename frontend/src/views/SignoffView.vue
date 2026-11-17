<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h1 class="page-title">会签</h1>
        <p class="page-desc">
          四方顺序：工艺 → 质量 → 采购 → 车间。四方最新会签全部确认后才进入「已会签」；
          安全件必须质量部本人签，管理员不得代签。
        </p>
      </div>
      <div class="page-actions">
        <span class="toolbar-note">当前角色：{{ roleLabel(currentRole) }}（{{ currentRole }}）</span>
        <el-button :icon="Refresh" @click="loadEcn">刷新</el-button>
      </div>
    </div>

    <div class="signoff-layout">
      <!-- 左：待签队列 -->
      <div class="card queue-card">
        <div class="queue-head">
          <span class="section-title queue-title">ECN 队列<small class="st-count">{{ displayEcn.length }}</small></span>
          <el-switch v-model="showOnlyPending" size="small" />
        </div>
        <div class="queue-filter">
          <span class="muted">{{ showOnlyPending ? '仅看待处理' : '全部 ECN' }}</span>
        </div>

        <div v-if="displayEcn.length" class="queue-list">
          <button
            v-for="e in displayEcn" :key="e.id" type="button"
            class="q-item" :class="{ active: e.id === selectedId }"
            @click="selectEcn(e)"
          >
            <div class="q-row">
              <span class="q-no mono">{{ e.ecn_no }}</span>
              <el-tag :type="statusTagType(e.status)" size="small">{{ ecnStatusText(e.status) }}</el-tag>
            </div>
            <div class="q-title" :title="e.title ?? ''">{{ e.title || '（无标题）' }}</div>
            <div class="q-meta">
              <span v-if="e.safety_flag === 1" class="q-safety">安全件</span>
              <span class="q-part mono">{{ e.part_no }}</span>
              <span class="q-ver">{{ e.part_version }}</span>
            </div>
          </button>
        </div>
        <div v-else class="empty-state queue-empty">
          <span class="es-icon"><el-icon><Stamp /></el-icon></span>
          <div class="es-text">没有待处理的 ECN。切到「全部」可查看已登记台账 / 已发布的主单。</div>
        </div>
      </div>

      <!-- 右：会签详情 -->
      <div class="detail-col">
        <template v-if="currentEcn">
          <div class="card card-pad">
            <div class="detail-head">
              <div class="dh-main">
                <div class="dh-no mono">{{ currentEcn.ecn_no }}</div>
                <div class="dh-title">{{ currentEcn.title || '（无标题）' }}</div>
                <div class="dh-meta">
                  <span>{{ currentEcn.part_no }}<template v-if="currentEcn.part_version"> / {{ currentEcn.part_version }}</template></span>
                  <span class="dh-dot">·</span>
                  <span>{{ ecnStatusText(currentEcn.status, true) }}</span>
                </div>
              </div>
              <el-tag v-if="currentEcn.safety_flag === 1" type="danger">安全件</el-tag>
            </div>

            <div class="section-title roles-title">
              四方会签状态
              <small>每逢确认 / 退回各留一行，历史行不可改写</small>
            </div>
            <div class="grid grid-4 role-grid">
              <div
                v-for="(cell, idx) in roleCells" :key="cell.role"
                class="role-tile" :class="'is-' + cell.status"
              >
                <div class="rt-top">
                  <span class="rt-role">{{ cell.label }}<i class="rt-step">0{{ idx + 1 }}</i></span>
                  <el-tag :type="signoffStatusTagType(cell.status)" size="small">{{ signoffStatusLabel(cell.status) }}</el-tag>
                </div>
                <div class="rt-approver" :class="{ 'has-value': !!cell.approver }">
                  {{ cell.approver ? displayName(cell.approver) : '尚未签' }}
                </div>
              </div>
            </div>

            <div class="opinion-block">
              <div class="op-head">
                <span class="op-label">{{ isEngineer ? '会签意见（签字视同清单自查通过）' : '会签意见' }}</span>
                <span class="tip">写入 append-only 留痕</span>
              </div>
              <el-input
                v-model="opinion" type="textarea" :rows="2"
                placeholder="填写确认理由，或说明为何撤回确认"
              />
              <div class="op-actions">
                <el-button type="success" :icon="Select" :loading="signing" :disabled="!canApprove" @click="doSign('approve')">确认</el-button>
                <el-button type="danger" plain :icon="RefreshLeft" :loading="signing" :disabled="!canReject" @click="doSign('withdraw')">
                  {{ rejectLabel }}
                </el-button>
                <el-button
                  v-if="canReject" link type="danger" :loading="signing"
                  @click="doSign('reject')"
                >退回工艺员重算</el-button>
                <el-button v-if="isEngineer" :icon="Back" :loading="signing" :disabled="!canWithdraw" @click="doWithdraw">
                  撤回提交
                </el-button>
                <span v-if="iApproved" class="tip op-block-hint approved-hint">
                  你已确认本单（{{ displayName(myCell?.approver) }}）；确认不可重复，如需修改请点「撤回确认」。
                </span>
                <span v-else-if="withdrawTip" class="tip op-block-hint">{{ withdrawTip }}</span>
                <span v-else-if="rejectTip" class="tip op-block-hint">{{ rejectTip }}</span>
                <span v-else-if="signTip" class="tip op-block-hint">{{ signTip }}</span>
              </div>
            </div>
          </div>

          <div class="card card-pad">
            <div class="section-title">历史留痕<small>append-only，历史行不可改写 · 最近在前</small></div>
            <div v-if="orderedSignoffs.length" class="trace-scroll">
            <el-timeline>
              <el-timeline-item
                v-for="s in orderedSignoffs" :key="s.id"
                :timestamp="formatTime(s.signed_at)" placement="top"
                :type="s.status === 'approved' ? 'success' : s.status === 'rejected' ? 'danger' : 'info'"
              >
                <div class="trace-item">
                  <div class="ti-head">
                    <b>{{ roleLabel(s.role) }}</b>
                    <span class="ti-role mono">{{ s.role }}</span>
                    <span class="ti-sep">·</span>
                    <span class="ti-approver">{{ s.approver ? displayName(s.approver) : '尚未签' }}</span>
                    <el-tag :type="signoffStatusTagType(s.status)" size="small">
                      {{ signoffStatusLabel(s.status) }}
                    </el-tag>
                  </div>
                  <div class="ti-opinion">{{ s.opinion || '—' }}</div>
                </div>
              </el-timeline-item>
            </el-timeline>
            </div>
            <div v-else class="empty-state">
              <span class="es-icon"><el-icon><Clock /></el-icon></span>
              <div class="es-text">暂无会签留痕。第一位会签人确认后，此处开始逐条累积。</div>
            </div>
          </div>
        </template>

        <div v-else class="card card-pad">
          <div class="empty-state">
            <span class="es-icon"><el-icon><Stamp /></el-icon></span>
            <div class="es-text">从左侧队列选择一份 ECN 查看会签状态。</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Clock, Refresh, RefreshLeft, Select, Stamp, Back } from '@element-plus/icons-vue'
import { api } from '@/api'
import { authState } from '@/stores/auth'
import { displayName } from '@/stores/userNames'
import { logAction } from '@/stores/userAudit'
import {
  statusLabel, statusTagType, roleLabel, signoffStatusLabel, signoffStatusTagType,
  formatTime, SIGNOFF_ORDER,
} from '@/labels'
import type { Ecn, Signoff, SignoffAction } from '@/types'

const route = useRoute()
const router = useRouter()
const allEcn = ref<Ecn[]>([])
const selectedId = ref<number | null>(null)
const showOnlyPending = ref(true)
const currentEcn = computed<Ecn | null>(() => allEcn.value.find((e) => e.id === selectedId.value) ?? null)
// 待处理 = 会签中(pending) + 已会签(signed，签字人可撤回自己那栏纠错)；
// 已登台账 / 已发布不再出现在待处理队列。
const displayEcn = computed(() =>
  showOnlyPending.value
    ? allEcn.value.filter((e) => e.status === 'pending' || e.status === 'signed')
    : allEcn.value,
)
const signoffs = ref<Signoff[]>([])
const opinion = ref('')
const signing = ref(false)

const currentRole = computed(() => authState.user?.role ?? '')
const isAdmin = computed(() => currentRole.value === 'ADMIN')
// 工艺员是制单人：他那一栏的 reject 是「自查后退回重算」，不是驳回别人
const isEngineer = computed(() => currentRole.value === 'ENGINEER')
const isSignoffRole = computed(() => (SIGNOFF_ORDER as string[]).includes(currentRole.value))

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

// 我这一栏的最新有效签字（status != pending；seed 的 pending 占位视为未签）
// 主单整体「待签」容易让人误以为自己没签：界面统一说「会签中」，
// 详情区再补一句剩几方，避免和「我已确认」混淆。
// 所有角色统一叫「撤回确认」：本质都是撤回本人已做出的确认，不是改别人的签字。
const rejectLabel = computed(() => '撤回确认')
const remainingRoles = computed(() => roleCells.value.filter((c) => c.status !== 'approved').length)
function ecnStatusText(status: string, withCount = false): string {
  if (status !== 'pending') return statusLabel(status)
  return withCount ? `会签中（剩 ${remainingRoles.value} 方）` : '会签中'
}

const myCell = computed(() => roleCells.value.find((c) => c.role === currentRole.value) ?? null)
const iApproved = computed(() => myCell.value?.status === 'approved')

// 基础可操作前提：待签态 + 非管理员 + 会签角色
const canOperate = computed(() =>
  !!currentEcn.value && currentEcn.value.status === 'pending' && !isAdmin.value && isSignoffRole.value,
)
// 确认：仅在会签中、未确认过才可点（已确认须先撤回，防重复签）
const canApprove = computed(() => canOperate.value && !iApproved.value)
// 撤回确认：pending 与 signed 都开放，但只能撤自己这一栏且必须已确认过。
// signed 态撤回＝签错后本人撤回确认，主单回 pending 重签，不改清单、不删历史留痕。
const canReject = computed(() =>
  !!currentEcn.value
  && (currentEcn.value.status === 'pending' || currentEcn.value.status === 'signed')
  && !isAdmin.value
  && isSignoffRole.value
  && iApproved.value,
)
// 不可操作时给出具体原因，避免按钮「灰着但不知道为什么」
const signTip = computed(() => {
  if (!currentEcn.value) return ''
  if (isAdmin.value) return '管理员只做账号维护，不得代签任何一栏。'
  if (!isSignoffRole.value) return '当前角色不在四方会签序列内。'
  if (currentEcn.value.status === 'signed') {
    return iApproved.value
      ? '四方已签完。若你签错了，点「撤回确认」撤回你这一栏，主单回到会签中后可重新确认。'
      : '四方已签完，且你未确认过本单；已登台账后本单不再开放会签。'
  }
  if (currentEcn.value.status !== 'pending') return '该主单不在「会签中」状态，会签入口已关闭。'
  if (iApproved.value) return '你已确认过本单；如需修改请点「撤回确认」，撤回后由工艺员改清单再重新提交。'
  return ''
})

// 退回按钮的置灰原因（与确认按钮分开提示）
const rejectTip = computed(() => {
  if (!currentEcn.value) return ''
  if (!isSignoffRole.value || isAdmin.value) return ''
  if (currentEcn.value.status !== 'pending') return ''
  if (!iApproved.value) return '需先「确认」本单后，才能撤回确认（只能撤回自己的确认）。'
  return ''
})

// 本轮是否已有人表态（含工艺员自己）
const anySigned = computed(() => roleCells.value.some((c) => c.status !== 'pending'))
// 撤回提交：制单人在「无人表态」前收回提交，不是退回、不写会签留痕
const canWithdraw = computed(() =>
  isEngineer.value && !!currentEcn.value && currentEcn.value.status === 'pending' && !anySigned.value,
)
const withdrawTip = computed(() => {
  if (!isEngineer.value || !currentEcn.value || currentEcn.value.status !== 'pending') return ''
  if (anySigned.value) return '已有会签表态，不能撤回提交；如需改清单请走「撤回确认」。'
  return ''
})

// 历史留痕倒序展示，最近一次确认 / 撤回在最上面；append-only 本身不变。
const orderedSignoffs = computed(() => signoffs.value.slice().sort((a, b) => b.id - a.id))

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
  if (!ecn || (action === 'approve' ? !canApprove.value : !canReject.value)) return
  if (action === 'reject') {
    try {
      await ElMessageBox.confirm(
        '这会整单退回草稿，工艺员必须修改影响清单后重新提交会签。确定要退回吗？',
        '退回工艺员重算 · 二次确认',
        { confirmButtonText: '确定退回', cancelButtonText: '取消', type: 'warning' },
      )
    } catch {
      return
    }
  }
  signing.value = true
  try {
    // role 必须是当前登录用户本人角色（后端校验跨角色 / ADMIN 一律拒绝）
    const result = await api.createSignoff({
      ecn_id: ecn.id,
      role: currentRole.value,
      action,
      opinion: opinion.value || null,
    })
    const actionName = action === 'approve' ? '确认' : (action === 'withdraw' ? '撤回确认' : '退回工艺员重算')
    logAction('会签', actionName,
      ecn.ecn_no, `${roleLabel(currentRole.value)}${opinion.value ? '：' + opinion.value : ''}`,
      authState.user?.username ?? 'unknown')
    // 后端 hint.next 会说明「仍有角色待签」或「已退回草稿可重算」或「四方齐签进入 signed」
    ElMessage.success(result.hint?.next || (action === 'approve' ? '已确认' : '已撤回确认'))
    if (action === 'withdraw') {
      // 本人撤回：主单保持会签中，不影响工艺员与其他角色
      ElMessageBox.alert(
        '已撤回你的确认，主单保持「会签中」，不影响工艺员和其他角色。核对后可重新点「确认」。',
        '已撤回确认',
        { confirmButtonText: '知道了', type: 'info' },
      ).catch(() => { /* 关闭提示 */ })
    } else if (action === 'reject') {
      // 真正的驳回：主单回 draft，影响清单回到可编辑，入口是「影响项核对」页
      const targetEcnId = ecn.id
      ElMessageBox.confirm(
        isEngineer.value
          ? '本单已退回草稿（draft）。请到「影响项核对」页修改影响清单，改完重新提交会签。'
          : '本单已退回草稿，等待工艺员到「影响项核对」页修改清单后重新提交会签；你的会签意见已留痕。',
        '退回后去哪里改？',
        { confirmButtonText: '去影响项核对页', cancelButtonText: '稍后', type: 'warning' },
      ).then(() => {
        void router.push({ path: '/impact', query: { ecn_id: targetEcnId } })
      }).catch(() => { /* 用户选择稍后 */ })
    }
    opinion.value = ''
    await loadEcn()
    await fetchSignoffs()
  } catch {
    // 统一错误提示
  } finally {
    signing.value = false
  }
}

// 撤回提交：与「退回重算」是两件事——退回是已签角色的表态、会写会签留痕；
// 撤回是制单人在无人表态前收回提交，只记台账事件，不污染 append-only 会签证据。
async function doWithdraw(): Promise<void> {
  const ecn = currentEcn.value
  if (!ecn || !canWithdraw.value) return
  try {
    await ElMessageBox.confirm(
      '撤回后本单回到草稿，影响清单恢复可编辑；本轮还没有任何人签字，因此不产生会签留痕。改完需重新提交会签。',
      '撤回提交？',
      { confirmButtonText: '撤回并去修改', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  const targetEcnId = ecn.id
  signing.value = true
  try {
    const result = await api.withdrawEcn(targetEcnId)
    logAction('会签', '撤回提交', ecn.ecn_no, '主单回草稿，清单可编辑', authState.user?.username ?? 'unknown')
    ElMessage.success(result.hint || '已撤回提交，清单回到可编辑')
    await loadEcn()
    await fetchSignoffs()
    // 就地给出去哪改的入口，避免「撤回了但不知道去哪儿改」
    void router.push({ path: '/impact', query: { ecn_id: targetEcnId } })
  } catch {
    // 统一错误提示
  } finally {
    signing.value = false
  }
}
</script>

<style scoped>
/* 左队列 / 右详情的审签台布局 */
.signoff-layout {
  display: grid;
  grid-template-columns: 336px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

/* ---------- 左：待签队列 ---------- */
.queue-card { padding: 16px 14px 10px; position: sticky; top: 0; }
.queue-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 0 4px; }
.queue-title { margin-bottom: 0; }
.queue-filter { padding: 4px 4px 10px; font-size: 12px; }
.queue-list { display: flex; flex-direction: column; gap: 6px; max-height: calc(100vh - 260px); overflow-y: auto; padding-right: 2px; }

.q-item {
  width: 100%;
  text-align: left;
  border: 1px solid var(--line);
  background: #fff;
  border-radius: 9px;
  padding: 10px 12px;
  cursor: pointer;
  font: inherit;
  color: inherit;
  transition: border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease;
}
.q-item:hover { border-color: #cfdcec; background: #fbfdff; }
.q-item.active {
  border-color: #b5d0ee;
  background: #f4f9ff;
  box-shadow: inset 3px 0 0 var(--steel);
}
.q-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.q-no { font-size: 11.5px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.q-title {
  margin-top: 5px; font-size: 13px; font-weight: 600; color: var(--text);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.q-meta { display: flex; align-items: center; gap: 8px; margin-top: 5px; font-size: 11.5px; color: var(--muted); }
.q-safety {
  color: #9b2c23; background: #fceeec; border-radius: 5px;
  padding: 0 6px; font-size: 11px; font-weight: 500; line-height: 17px;
}
.q-part { font-size: 11px; }
.q-ver::before { content: "· "; }
.queue-empty { padding: 26px 10px; }

/* ---------- 右：详情 ---------- */
.detail-col { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.detail-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.dh-no { font-size: 12px; color: var(--muted); letter-spacing: 0.2px; }
.dh-title { font-size: 17px; font-weight: 650; color: var(--text); margin-top: 4px; line-height: 1.4; }
.dh-meta { font-size: 12.5px; color: var(--muted); margin-top: 5px; }
.dh-dot { margin: 0 6px; color: #c3cbd8; }

.roles-title { margin: 18px 0 12px; }
.role-grid { gap: 12px; }

.opinion-block { margin-top: 18px; border-top: 1px solid var(--line); padding-top: 16px; }
.op-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin-bottom: 8px; }
.op-label { font-size: 13px; font-weight: 600; color: var(--text-2); }
.op-actions { display: flex; align-items: center; gap: 8px; margin-top: 12px; flex-wrap: wrap; }
.op-block-hint { margin-left: 2px; }
.approved-hint { color: #2f8f5b; }

/* ---------- 历史留痕 ---------- */
.trace-item { padding: 2px 0 2px 0; }
.ti-head { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; font-size: 13px; color: var(--text); }
.ti-role { font-size: 10.5px; color: #a4b0c2; letter-spacing: 0.3px; }
.ti-sep { color: #d5dce6; }
/* 留痕多了不撑长整页：固定高度内滚动，最近一条默认可见。 */
.trace-scroll { max-height: 420px; overflow-y: auto; padding-right: 6px; scrollbar-width: thin; }
.ti-approver { color: var(--text-2); }
.ti-opinion {
  margin-top: 6px; font-size: 12.5px; color: var(--text-2); line-height: 1.6;
  background: var(--panel); border: 1px solid var(--line); border-radius: 7px;
  padding: 8px 11px;
}

@media (max-width: 1180px) {
  .signoff-layout { grid-template-columns: 1fr; }
  .queue-card { position: static; }
  .queue-list { max-height: 260px; }
  .role-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
