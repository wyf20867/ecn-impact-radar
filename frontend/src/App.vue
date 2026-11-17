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
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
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
.side-nav { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 2px 10px 14px; }

.brand {
  display: flex; align-items: center; gap: 10px;
  padding: 18px 16px 16px; cursor: pointer;
}
.brand-logo {
  width: 32px; height: 32px; border-radius: 9px;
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
  padding: 12px 10px 6px; cursor: pointer; user-select: none;
  transition: color 0.15s;
}
.nav-group-title:hover { color: var(--text-2); }
.group-arrow { font-size: 12px; color: #c3cbd8; transition: transform 0.2s ease; }
.group-arrow.open { transform: rotate(0deg); }
.group-arrow:not(.open) { transform: rotate(-90deg); }

.nav-item {
  position: relative;
  display: flex; align-items: center; gap: 10px;
  padding: 8px 10px; margin: 1px 0; border-radius: 8px;
  font-size: 13.5px; color: var(--text-2); cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.nav-item:hover { background: #f5f7fb; color: var(--text); }
.nav-item.active { background: #eef4fa; color: var(--navy-2); font-weight: 600; }
.nav-item.active::before {
  content: ""; position: absolute; left: -10px; top: 50%; transform: translateY(-50%);
  width: 3px; height: 16px; border-radius: 0 3px 3px 0; background: var(--steel);
}
.nav-ico { font-size: 15.5px; color: #93a1b5; transition: color 0.15s; }
.nav-item:hover .nav-ico { color: var(--text-2); }
.nav-item.active .nav-ico { color: var(--steel); }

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
