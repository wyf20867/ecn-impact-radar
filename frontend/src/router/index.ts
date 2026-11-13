import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { getToken } from '@/stores/auth'

// 恰好 5 个页面路由，不新增第 6 个（抽屉 / 对话框不算页面）。
const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/ecn' },
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { title: '登录 / 注册' } },
  { path: '/ecn', name: 'ecn', component: () => import('@/views/EcnView.vue'), meta: { title: 'ECN 录入' } },
  { path: '/impact', name: 'impact', component: () => import('@/views/ImpactView.vue'), meta: { title: '影响项核对' } },
  { path: '/signoff', name: 'signoff', component: () => import('@/views/SignoffView.vue'), meta: { title: '会签' } },
  { path: '/changelog', name: 'changelog', component: () => import('@/views/ChangeLogView.vue'), meta: { title: '变更台账' } },
  { path: '/:pathMatch(.*)*', redirect: '/ecn' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 未登录守卫：除登录页外一律要求 token；清 token 后所有业务页都跳回登录。
router.beforeEach((to) => {
  if (to.path === '/login') return true
  if (!getToken()) return '/login'
  return true
})

export default router
