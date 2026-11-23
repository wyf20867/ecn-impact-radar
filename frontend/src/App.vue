<template>
  <div class="app-root">
    <!-- 登录态：左侧分组导航 + 顶栏 + 内容区（登录页不套外壳，避免双重布局） -->
    <template v-if="showShell">
      <aside class="app-sidebar" :class="{ 'is-collapsed': sidebarCollapsed }">
        <div class="brand" @click="router.push('/ecn')">
          <span class="brand-logo"><el-icon :size="19"><Aim /></el-icon></span>
          <span class="brand-text">
            <span class="brand-name">ECN 影响雷达</span>
            <span class="brand-sub">IMPACT RADAR</span>
          </span>
        </div>

        <nav class="side-nav">
          <template v-for="group in navGroups" :key="group.title">
            <div class="nav-group-title" @click="toggleGroup(group.title)">
              <span>{{ group.title }}</span>
              <el-icon class="group-arrow" :class="{ open: isGroupOpen(group.title) }"><ArrowDown /></el-icon>
            </div>
            <template v-if="isGroupOpen(group.title)">
              <div
                v-for="(item, idx) in group.items"
                :key="item.path"
                class="nav-item"
                :class="{ active: route.path === item.path, done: currentStep > idx && !group.adminOnly }"
                @click="go(item)"
              >
                <span class="nav-ico-box"><el-icon class="nav-ico"><component :is="item.icon" /></el-icon></span>
                <span class="nav-text">
                  <span class="nav-label">{{ item.title }}</span>
                  <span class="nav-sub">{{ item.sub }}</span>
                </span>
              </div>
            </template>
          </template>

          <!-- 待办概览：真实 ECN 状态计数，兼作侧栏下半部的视觉锚点（只读） -->
          <div class="flow-card">
            <div class="flow-head">
              <span class="flow-title">待办概览</span>
              <span class="flow-count">共 {{ ecnTotal }}</span>
            </div>
            <div class="stat-list">
              <div v-for="row in summaryRows" :key="row.key" class="stat-row">
                <span class="stat-dot" :class="'tone-' + row.tone"></span>
                <span class="stat-label">{{ row.label }}</span>
                <span class="stat-value">{{ ecnCounts[row.key] ?? 0 }}</span>
              </div>
            </div>
            <div class="flow-foot">数据来自当前演示库，只读统计</div>
          </div>
        </nav>

        <div class="side-user">
          <div class="side-avatar">{{ (authState.user?.username || 'U').charAt(0).toUpperCase() }}</div>
          <div class="side-user-meta">
            <div class="side-user-name">{{ authState.user?.username }}</div>
            <div class="side-user-role">{{ currentRole }}</div>
          </div>
          <el-icon class="side-logout" title="退出登录" @click="onLogout"><SwitchButton /></el-icon>
        </div>
      </aside>

      <div class="app-body">
        <header class="app-topbar">
          <div class="crumbs">
            <button
              class="sidebar-toggle"
              type="button"
              :title="sidebarCollapsed ? '展开左侧导航' : '收起左侧导航'"
              :aria-expanded="!sidebarCollapsed"
              @click="toggleSidebar"
            >
              <el-icon :size="16"><component :is="sidebarCollapsed ? Expand : Fold" /></el-icon>
            </button>
            <span class="crumb-root">ECN 影响雷达</span>
            <span class="crumb-sep">/</span>
            <span class="crumb-cur">{{ route.meta?.title || '工作台' }}</span>
          </div>
          <div class="top-right">
            <span class="svc-status"><span class="svc-dot"></span>服务正常</span>
            <span class="top-role">{{ currentRole }}</span>
          </div>
        </header>

        <main class="app-content">
          <router-view v-slot="{ Component }">
            <transition name="fade" mode="out-in">
              <component :is="Component" />
            </transition>
          </router-view>
        </main>
      </div>
    </template>

    <!-- 未登录 / 登录页：全屏独立渲染 -->
    <template v-else>
      <router-view />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '@/api'
import {
  Aim, Document, Stamp, Tickets, UserFilled, SwitchButton, Fold, Expand, ArrowDown,
} from '@element-plus/icons-vue'
import { authState, clearAuth, markAuthSwitch } from '@/stores/auth'
import { roleLabel } from '@/labels'

const route = useRoute()
const router = useRouter()

// 登录页是独立全屏页：即使本地仍有登录态，也不套「侧栏 + 顶栏」外壳。
const showShell = computed(() => !!authState.user && route.path !== '/login')

const currentRole = computed(() => roleLabel(authState.user?.role ?? ''))

// 分组导航（响应式）：
// 业务操作对全员可见；「管理」分组仅管理员可见（用户管理）。
// 注意：按项目红线（禁止升维成平台/系统/中台），侧栏分组不得命名为「系统/平台/中台」。
interface NavItem { path: string; title: string; sub: string; icon: typeof Document }
interface NavGroup { title: string; items: NavItem[]; adminOnly?: boolean }
const isAdmin = computed(() => (authState.user?.role ?? '') === 'ADMIN')
const navGroups = computed<NavGroup[]>(() => {
  const groups: NavGroup[] = [
    {
      title: '业务操作',
      items: [
        { path: '/ecn', title: 'ECN 录入', sub: 'ECN ENTRY', icon: Document },
        { path: '/impact', title: '影响项核对', sub: 'IMPACT CHECK', icon: Aim },
        { path: '/signoff', title: '会签', sub: 'SIGNOFF', icon: Stamp },
        { path: '/changelog', title: '变更台账', sub: 'CHANGE LOG', icon: Tickets },
      ],
    },
  ]
  if (isAdmin.value) {
    groups.push({
      title: '管理',
      adminOnly: true,
      items: [{ path: '/users', title: '用户管理', sub: 'USER ADMIN', icon: UserFilled }],
    })
  }
  return groups
})

// 分组折叠状态：默认全部展开；遇到未记录的组默认展开，避免动态出现的管理员分组不显示。
const groupOpen = reactive<Record<string, boolean>>({})
// 以函数统一判定展开状态：undefined 视为展开，避免"菜单展开但箭头朝右"的指示矛盾。
function isGroupOpen(title: string): boolean {
  return groupOpen[title] !== false
}
function toggleGroup(title: string): void {
  groupOpen[title] = !isGroupOpen(title)
}

// 待办概览：侧栏下半部的真实信息锚点，只读展示各状态 ECN 数量。
// 通过 GET /ecn/summary 一次 GROUP BY 获取，不新增表、不放常驻提示条、不触发写操作。
interface StatusCount { key: string; label: string; tone: string }
const summaryRows: StatusCount[] = [
  { key: 'draft', label: '草稿', tone: 'draft' },
  { key: 'pending', label: '待会签', tone: 'pending' },
  { key: 'signed', label: '已会签', tone: 'logged' },
  { key: 'logged', label: '已登记台账', tone: 'logged' },
  { key: 'published', label: '已发布', tone: 'published' },
]
const ecnCounts = reactive<Record<string, number>>({})
const ecnTotal = ref(0)
async function loadSummary(): Promise<void> {
  try {
    const data = await api.ecnSummary()
    Object.assign(ecnCounts, data.counts ?? {})
    ecnTotal.value = data.total ?? 0
  } catch {
    // 侧栏概览为非关键辅助信息：拉取失败静默留空，不影响导航与主流程。
  }
}
onMounted(() => { void loadSummary() })
// 路由切换时刷新，保证新增/发布后侧栏计数跟随更新。
watch(() => route.path, () => { void loadSummary() })

const currentStep = computed(() =>
  (navGroups.value[0]?.items ?? []).findIndex((s) => s.path === route.path),
)


// 整条侧栏折叠：状态存 localStorage，刷新后保持；窄屏（<1100px）默认折叠。
const SIDEBAR_KEY = 'ecn-radar-sidebar-collapsed'
const savedSidebar = localStorage.getItem(SIDEBAR_KEY)
const sidebarCollapsed = ref(savedSidebar === null ? window.innerWidth < 1100 : savedSidebar === '1')
function toggleSidebar(): void {
  sidebarCollapsed.value = !sidebarCollapsed.value
  localStorage.setItem(SIDEBAR_KEY, sidebarCollapsed.value ? '1' : '0')
  // 侧栏宽度有过渡动画，期间内容区宽度持续变化，多次派发 resize 让表格/图表重绘。
  ;[0, 60, 140, 230, 300, 360].forEach((ms) => {
    setTimeout(() => window.dispatchEvent(new Event('resize')), ms)
  })
}

function go(item: NavItem): void {
  if (route.path !== item.path) void router.push(item.path)
}

// 退出只清本地登录态，不触发任何后台写操作。
function onLogout(): void {
  markAuthSwitch()
  clearAuth()
  ElMessage.success('已退出登录')
  void router.push('/login')
}
</script>

<style scoped>
.app-root { height: 100vh; display: flex; }

/* ---------- 侧边栏 ---------- */
.app-sidebar {
  width: 232px;
  flex: none;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-right: 1px solid var(--line);
  overflow: hidden;
  transition: width 0.22s ease, opacity 0.18s ease, border-color 0.22s ease;
}
.app-sidebar.is-collapsed { width: 0; opacity: 0; border-right: 0; pointer-events: none; }
.app-sidebar > * { flex: none; width: 232px; }
.side-nav { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 4px 10px 14px; }

.brand {
  display: flex; align-items: center; gap: 10px;
  padding: 18px 16px 16px; cursor: pointer;
  border-bottom: 1px solid var(--line);
}
.brand-logo {
  width: 34px; height: 34px; border-radius: 10px;
  background: linear-gradient(150deg, var(--steel), var(--navy-2));
  color: #fff; display: inline-flex; align-items: center; justify-content: center;
  box-shadow: 0 4px 12px -4px rgba(47, 107, 157, 0.55);
}
.brand-text { display: flex; flex-direction: column; line-height: 1.15; }
.brand-name { font-size: 16.5px; font-weight: 700; color: var(--text); letter-spacing: 0.2px; }
.brand-sub { font-size: 9.5px; color: #a4b0c2; letter-spacing: 1.4px; margin-top: 3px; }

/* 分组标题：弱化为小标签，不再做成按钮框 */
.nav-group-title {
  display: flex; align-items: center; justify-content: space-between;
  font-size: 11.5px; font-weight: 600; color: #98a2b3;
  letter-spacing: 0.8px;
  padding: 14px 10px 8px; cursor: pointer; user-select: none;
  transition: color 0.15s;
}
.nav-group-title:hover { color: var(--text-2); }
.group-arrow { font-size: 12px; color: #c3cbd8; transition: transform 0.2s ease; }
/* ArrowDown 默认朝下＝展开；收起时旋转 -90° 朝右，与实际状态一致 */
.group-arrow.open { transform: rotate(0deg); }
.group-arrow:not(.open) { transform: rotate(-90deg); }

.nav-item {
  position: relative;
  display: flex; align-items: center; gap: 9px;
  padding: 8px 10px; margin: 2px 0; border-radius: 8px;
  color: var(--text-2); cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.nav-item:hover { background: #f5f7fb; color: var(--text); }
.nav-item.active {
  background: #eaf3fc; color: var(--navy-2); font-weight: 600;
  box-shadow: inset 0 0 0 1px #d6e7f8;
}
.nav-item.active::before {
  content: ""; position: absolute; left: -10px; top: 50%; transform: translateY(-50%);
  width: 3px; height: 20px; border-radius: 0 3px 3px 0; background: var(--steel);
}
/* 图标底座：替代原数字列，作为左侧视觉锚点；浅底 chip 不抢文字，选中态随主题变色 */
.nav-ico-box {
  flex: none; width: 30px; height: 30px; border-radius: 8px;
  background: #f1f5fa; color: #8b9bb0;
  display: inline-flex; align-items: center; justify-content: center;
  transition: background 0.15s, color 0.15s;
}
.nav-item:hover .nav-ico-box { background: #e9f0f8; color: var(--text-2); }
.nav-item.active .nav-ico-box { background: #d7e8f8; color: var(--steel); }
.nav-ico { font-size: 17px; }
.nav-text { display: flex; flex-direction: column; min-width: 0; line-height: 1.3; }
.nav-label { font-size: 13.5px; }
.nav-sub { font-size: 9.5px; color: #adb9c9; letter-spacing: 0.7px; margin-top: 2px; }
.nav-item.active .nav-sub { color: #7c9fc0; }

/* ---------- 待办概览：只读状态计数，兼作侧栏下半部视觉锚点 ---------- */
.flow-card {
  margin: 30px 6px 10px;
  padding: 14px 12px 12px;
  background: linear-gradient(180deg, #fbfcfe, #f7f9fc);
  border: 1px solid var(--line);
  border-radius: 10px;
}
.flow-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
.flow-title { font-size: 11.5px; font-weight: 600; color: #8b97a9; letter-spacing: 0.8px; }
.flow-count { font-size: 10.5px; color: var(--steel); font-weight: 600; font-variant-numeric: tabular-nums; }
.stat-list { display: flex; flex-direction: column; }
.stat-row { display: flex; align-items: center; gap: 9px; padding: 7px 2px; }
.stat-row + .stat-row { border-top: 1px solid #edf1f7; }
.stat-dot { flex: none; width: 7px; height: 7px; border-radius: 50%; }
.stat-dot.tone-draft { background: #aab6c6; }
.stat-dot.tone-pending { background: var(--warning); }
.stat-dot.tone-logged { background: var(--steel); }
.stat-dot.tone-published { background: var(--success); }
.stat-label { flex: 1; font-size: 12px; color: #6f7f93; }
.stat-value { font-size: 14px; font-weight: 600; color: var(--navy-2); font-variant-numeric: tabular-nums; }
.flow-foot {
  margin-top: 10px; padding-top: 10px; border-top: 1px dashed #e3eaf3;
  font-size: 10.5px; line-height: 1.5; color: #a4b0c2;
}

.side-user {
  display: flex; align-items: center; gap: 10px;
  padding: 12px 14px; border-top: 1px solid var(--line);
  background: #fcfdfe;
}
.side-avatar {
  width: 30px; height: 30px; border-radius: 50%;
  background: linear-gradient(150deg, var(--steel), var(--navy-2));
  color: #fff; font-size: 13px; font-weight: 600;
  display: inline-flex; align-items: center; justify-content: center;
  flex: none;
}
.side-user-meta { flex: 1; min-width: 0; line-height: 1.3; }
.side-user-name { font-size: 12.5px; font-weight: 600; color: var(--text); overflow: hidden; text-overflow: ellipsis; }
.side-user-role { font-size: 11px; color: var(--muted); }
.side-logout { color: #a4b0c2; cursor: pointer; font-size: 15px; transition: color 0.15s; }
.side-logout:hover { color: var(--danger); }

/* ---------- 顶栏 + 内容 ---------- */
.app-body { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.app-topbar {
  height: 54px; flex: none; background: #fff; border-bottom: 1px solid var(--line);
  display: flex; align-items: center; justify-content: space-between;
  padding: 0 22px; gap: 16px;
}
.crumbs { display: flex; align-items: center; gap: 8px; font-size: 12.5px; min-width: 0; }
.sidebar-toggle {
  display: inline-flex; align-items: center; justify-content: center;
  width: 28px; height: 28px; margin-right: 2px; padding: 0;
  border: 1px solid var(--line); border-radius: 7px; background: #fff; color: #7b879b;
  cursor: pointer; flex: none; transition: background 0.15s, color 0.15s, border-color 0.15s;
}
.sidebar-toggle:hover { background: #f2f7fd; color: var(--steel); border-color: #cddfef; }
.crumb-root { color: #9aa6b8; white-space: nowrap; }
.crumb-sep { color: #d5dce6; }
.crumb-cur { color: var(--text); font-weight: 600; white-space: nowrap; }

.top-right { display: flex; align-items: center; gap: 14px; font-size: 12.5px; flex: none; }
.svc-status { display: inline-flex; align-items: center; gap: 6px; color: #5b8a76; }
.svc-dot {
  width: 6px; height: 6px; border-radius: 50%; background: #35a06f;
  box-shadow: 0 0 0 3px rgba(53, 160, 111, 0.14);
}
.top-role {
  color: var(--navy-2); font-weight: 600;
  background: #f1f5fa; border-radius: 6px; padding: 2px 9px;
}

.app-content { flex: 1; min-width: 0; overflow-y: auto; overflow-x: hidden; }
</style>
