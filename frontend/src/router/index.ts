import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { getToken, authState } from '@/stores/auth'
import { homeRouteForRole } from '@/labels'

// 页面路由：5 个业务页 + 1 个仅管理员可见的用户管理页（D6 应要求放开「≤5」自锁，
// 让角色差异在导航上可见）；登录页不计入业务导航。「抽屉 / 对话框」不算页面。
const routes: RouteRecordRaw[] = [
  { path: '/', redirect: () => homeRouteForRole(authState.user?.role ?? '') },
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { title: '登录 / 注册' } },
  { path: '/ecn', name: 'ecn', component: () => import('@/views/EcnView.vue'), meta: { title: 'ECN 录入' } },
  { path: '/impact', name: 'impact', component: () => import('@/views/ImpactView.vue'), meta: { title: '影响项核对' } },
  { path: '/signoff', name: 'signoff', component: () => import('@/views/SignoffView.vue'), meta: { title: '会签' } },
  { path: '/changelog', name: 'changelog', component: () => import('@/views/ChangeLogView.vue'), meta: { title: '变更台账' } },
  {
    path: '/users',
    name: 'users',
    component: () => import('@/views/UsersView.vue'),
    meta: { title: '用户管理', roles: ['ADMIN'] },
  },
  { path: '/:pathMatch(.*)*', redirect: () => homeRouteForRole(authState.user?.role ?? '') },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 未登录守卫：除登录页外一律要求 token；清 token 后所有业务页都跳回登录。
// 角色守卫：标注了 meta.roles 的页面（用户管理）仅对应角色可进，越权回各自工作台。
router.beforeEach((to) => {
  if (to.path === '/login') return true
  if (!getToken()) return '/login'
  const allowRoles = to.meta?.roles as string[] | undefined
  if (allowRoles && allowRoles.length > 0) {
    const role = authState.user?.role ?? ''
    if (!allowRoles.includes(role)) {
      return homeRouteForRole(role) // 越权：回角色工作台，不展示无权限页
    }
  }
  return true
})

export default router
