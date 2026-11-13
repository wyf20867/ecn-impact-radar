<template>
  <div class="app-root">
    <!-- 登录态：三段式布局（左侧分组导航 + 顶栏 + 红线横幅 + 内容区） -->
    <template v-if="authState.user">
      <aside class="app-sidebar" :class="{ 'is-collapsed': sidebarCollapsed }">
        <div class="brand" @click="router.push('/ecn')">
          <span class="brand-logo"><el-icon :size="20"><Aim /></el-icon></span>
          <span class="brand-name">ECN 影响雷达</span>
        </div>

        <nav class="side-nav">
          <template v-for="group in navGroups" :key="group.title">
            <div class="nav-group-title" @click="toggleGroup(group.title)">
              <span>{{ group.title }}</span>
              <el-icon class="group-arrow" :class="{ open: groupOpen[group.title] }"><ArrowDown /></el-icon>
            </div>
            <template v-if="groupOpen[group.title] !== false">
              <div
                v-for="item in group.items"
                :key="item.path"
                class="nav-item"
                :class="{ active: route.path === item.path }"
                @click="go(item)"
              >
                <el-icon class="nav-ico"><component :is="item.icon" /></el-icon>
                <span class="nav-label">{{ item.title }}</span>
              </div>
            </template>
          </template>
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
              <el-icon :size="17"><component :is="sidebarCollapsed ? Expand : Fold" /></el-icon>
            </button>
            <span class="crumb-root">ECN 影响雷达</span>
            <span class="crumb-sep">/</span>
            <span class="crumb-cur">{{ route.meta?.title || '工作台' }}</span>
          </div>
          <div class="top-right">
            <span class="sys-status"><span class="sys-dot"></span>系统运行中</span>
            <span class="top-role">{{ currentRole }}</span>
          </div>
        </header>

        <!-- 常驻红线横幅：顶栏下方，任何页面 / 任何角色均可见 -->
        <div class="redline-strip">
          <el-icon class="rl-ico"><WarningFilled /></el-icon>
          <span class="rl-text">
            发布必须由人点击触发，系统不会定时或后台发布
            <span class="rl-sep">·</span>
            PLM BOM 只读，导出数据不得改写
            <span class="rl-sep">·</span>
            安全件须质量部本人签，系统不得代签
            <span class="rl-sep">·</span>
            只在工厂内网（本地复现环境）
          </span>
        </div>

        <main class="app-content">
          <router-view v-slot="{ Component }">
            <transition name="fade" mode="out-in">
              <component :is="Component" />
            </transition>
          </router-view>
        </main>
      </div>
    </template>

    <!-- 未登录：登录页全屏（无布局） -->
    <template v-else>
      <router-view />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Aim, Document, Stamp, Tickets, UserFilled, SwitchButton, Fold, Expand, WarningFilled, ArrowDown,
} from '@element-plus/icons-vue'
import { authState, clearAuth } from '@/stores/auth'
import { roleLabel } from '@/labels'

const route = useRoute()
const router = useRouter()

const currentRole = computed(() => roleLabel(authState.user?.role ?? ''))

// 分组导航（响应式）：
// 业务操作对全员可见；「管理」分组仅管理员可见（用户管理）。
// 注意：按项目红线（禁止升维成平台/系统/中台），侧栏分组不得命名为「系统/平台/中台」。
// 原「账号 / 登录·注册」分组已移除——登录态下退出按钮已提供登出，登录页由登出后进入，无需常驻菜单项。
interface NavItem { path: string; title: string; icon: typeof Document }
interface NavGroup { title: string; items: NavItem[]; adminOnly?: boolean }
const isAdmin = computed(() => (authState.user?.role ?? '') === 'ADMIN')
const navGroups = computed<NavGroup[]>(() => {
  const groups: NavGroup[] = [
    {
      title: '业务操作',
      items: [
        { path: '/ecn', title: 'ECN 录入', icon: Document },
        { path: '/impact', title: '影响项核对', icon: Aim },
        { path: '/signoff', title: '会签', icon: Stamp },
        { path: '/changelog', title: '变更台账', icon: Tickets },
      ],
    },
  ]
  if (isAdmin.value) {
    groups.push({
      title: '管理',
      adminOnly: true,
      items: [{ path: '/users', title: '用户管理', icon: UserFilled }],
    })
  }
  return groups
})

// 分组折叠状态：默认全部展开；遇到未记录的组默认展开，避免动态出现的管理员分组不显示。
const groupOpen = reactive<Record<string, boolean>>({})
function toggleGroup(title: string): void {
  groupOpen[title] = groupOpen[title] === undefined ? false : !groupOpen[title]
}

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
  clearAuth()
  ElMessage.success('已退出登录')
  void router.push('/login')
}
</script>

<style scoped>
.app-root { height: 100vh; display: flex; }

/* ---------- 侧边栏 ---------- */
.app-sidebar {
  width: 224px;
  flex: none;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-right: 1px solid var(--line);
  overflow: hidden;
  transition: width .22s ease, opacity .18s ease, border-color .22s ease;
}
.app-sidebar.is-collapsed { width: 0; opacity: 0; border-right: 0; pointer-events: none; }
.app-sidebar > * { flex: none; width: 224px; }
.side-nav { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 4px 12px 12px; }

.brand {
  display: flex; align-items: center; gap: 10px;
  padding: 18px 20px 14px; cursor: pointer;
}
.brand-logo {
  width: 34px; height: 34px; border-radius: 10px;
  background: linear-gradient(135deg, var(--steel), var(--steel-dark));
  color: #fff; display: inline-flex; align-items: center; justify-content: center;
}
.brand-name { font-size: 18px; font-weight: 700; color: var(--text); letter-spacing: 0.5px; }

/* 分组标题：框式可折叠 */
.nav-group-title {
  display: flex; align-items: center; justify-content: space-between;
  font-size: 13px; font-weight: 600; color: #6b7280;
  padding: 9px 12px; margin: 10px 0 4px;
  border: 1px solid var(--line); border-radius: 8px;
  background: #fafafa; cursor: pointer; user-select: none;
  transition: background .15s, border-color .15s, color .15s;
}
.nav-group-title:first-child { margin-top: 4px; }
.nav-group-title:hover { color: #4b5563; border-color: #c9dcec; background: #f7f7f9; }
.group-arrow { font-size: 14px; color: #b7bdc9; transition: transform .2s; }
.nav-group-title:hover .group-arrow { color: var(--steel-dark); }
.group-arrow.open { transform: rotate(0deg); }
.group-arrow:not(.open) { transform: rotate(-90deg); }

.nav-item {
  display: flex; align-items: center; gap: 10px;
  padding: 9px 12px; margin: 2px 0; border-radius: 8px;
  font-size: 13.5px; color: #4b5563; cursor: pointer;
  transition: background .15s, color .15s;
}
.nav-item:hover { background: #f5f5f7; color: var(--text); }
.nav-item.active { background: var(--nav-active-bg); color: var(--nav-active); font-weight: 600; }
.nav-ico { font-size: 16px; }

.side-user { display: flex; align-items: center; gap: 10px; padding: 12px 16px; border-top: 1px solid #f0f0f2; }
.side-avatar {
  width: 32px; height: 32px; border-radius: 50%;
  background: linear-gradient(135deg, var(--steel), var(--steel-dark));
  color: #fff; font-size: 14px; display: inline-flex; align-items: center; justify-content: center;
}
.side-user-meta { flex: 1; min-width: 0; }
.side-user-name { font-size: 13px; font-weight: 600; color: var(--text); }
.side-user-role { font-size: 11px; color: #9aa1ad; }
.side-logout { color: #9aa1ad; cursor: pointer; }
.side-logout:hover { color: var(--danger); }

/* ---------- 顶栏 + 内容 ---------- */
.app-body { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.app-topbar {
  height: 56px; flex: none; background: #fff; border-bottom: 1px solid var(--line);
  display: flex; align-items: center; justify-content: space-between; padding: 0 24px;
}
.crumbs { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.sidebar-toggle {
  display: inline-flex; align-items: center; justify-content: center;
  width: 28px; height: 28px; margin-right: 4px; padding: 0;
  border: 1px solid #e8edf3; border-radius: 8px; background: #fff; color: #6b7280;
  cursor: pointer; flex: none; transition: background .15s, color .15s, border-color .15s;
}
.sidebar-toggle:hover { background: #eef5fc; color: var(--steel); border-color: #c9dcec; }
.crumb-root { color: #9aa1ad; }
.crumb-sep { color: #d3d7de; }
.crumb-cur { color: var(--text); font-weight: 600; }
.top-right { display: flex; align-items: center; gap: 16px; font-size: 12.5px; }
.sys-status { display: inline-flex; align-items: center; gap: 6px; color: var(--success); }
.sys-dot {
  width: 7px; height: 7px; border-radius: 50%; background: #22c55e;
  box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.15);
}
.top-role { color: var(--steel); font-weight: 600; }

/* ---------- 常驻红线横幅（顶栏下方） ---------- */
.redline-strip {
  flex: none;
  display: flex; align-items: center; gap: 8px;
  padding: 8px 24px;
  background: #fffbeb;
  border-bottom: 1px solid #fde68a;
  font-size: 12px; line-height: 1.6; color: #92400e;
}
.redline-strip .rl-ico { flex: none; color: var(--warning); font-size: 15px; }
.redline-strip .rl-text { flex: 1; }
.redline-strip .rl-sep { color: #d4a843; margin: 0 2px; }

.app-content { flex: 1; min-width: 0; overflow-y: auto; overflow-x: hidden; padding: 20px 24px; }

.fade-enter-active, .fade-leave-active { transition: opacity .18s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
</style>
