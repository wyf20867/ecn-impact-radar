<template>
  <el-container class="app-shell">
    <!-- 登录后显示顶部导航：恰好 5 个入口 -->
    <el-header v-if="authState.user" class="app-header">
      <div class="brand">ECN 影响雷达</div>
      <el-menu
        class="app-nav"
        mode="horizontal"
        :default-active="activePath"
        :ellipsis="false"
        router
      >
        <el-menu-item index="/ecn">ECN 录入</el-menu-item>
        <el-menu-item index="/impact">影响项核对</el-menu-item>
        <el-menu-item index="/signoff">会签</el-menu-item>
        <el-menu-item index="/changelog">变更台账</el-menu-item>
        <el-menu-item index="/login">登录 / 注册</el-menu-item>
      </el-menu>
      <div class="app-user">
        <el-tag type="info" size="small">{{ currentRole }}</el-tag>
        <span class="username">{{ authState.user.username }}</span>
        <el-button size="small" type="danger" plain @click="onLogout">退出</el-button>
      </div>
    </el-header>

    <el-main class="app-main">
      <router-view />

      <!-- 常驻红线说明：四条红线在任何页面、任何角色下都可见 -->
      <el-alert class="redline" type="warning" :closable="false" title="红线约束（本地为复现环境）">
        <template #default>
          <ul class="redline-list">
            <li>不得自动发布到车间：发布必须由人点击触发，系统不会定时或后台发布。</li>
            <li>PLM BOM 只读：导出数据只读引用，不得改写 PLM 里的 BOM。</li>
            <li>安全件须质量部本人签：系统不得代签，缺质量部本人签不得登记台账。</li>
            <li>只在工厂内网：不对外发送数据，本地是复现环境。</li>
          </ul>
        </template>
      </el-alert>
    </el-main>
  </el-container>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { authState, clearAuth } from '@/stores/auth'
import { roleLabel } from '@/labels'

const route = useRoute()
const router = useRouter()

// 顶部导航高亮跟随当前路由；退出只清本地登录态，不触发任何后台写操作。
const activePath = computed(() => route.path)
const currentRole = computed(() => roleLabel(authState.user?.role ?? ''))

function onLogout(): void {
  clearAuth()
  ElMessage.success('已退出登录')
  void router.push('/login')
}
</script>
