import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { getToken } from '@/stores/auth'

// 恰好 5 个页面路由，不新增第 6 个（抽屉 / 对话框不算页面）。
const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/ecn' },
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue') },
  { path: '/ecn', name: 'ecn', component: () => import('@/views/EcnView.vue') },
  { path: '/impact', name: 'impact', component: () => import('@/views/ImpactView.vue') },
  { path: '/signoff', name: 'signoff', component: () => import('@/views/SignoffView.vue') },
  { path: '/changelog', name: 'changelog', component: () => import('@/views/ChangeLogView.vue') },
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
