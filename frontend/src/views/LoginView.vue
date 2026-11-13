<template>
  <div class="login-wrap">
    <el-card class="login-card">
      <template #header><div class="card-title">ECN 影响雷达 · 登录 / 注册</div></template>

      <el-radio-group v-model="mode" class="mode-switch">
        <el-radio-button value="login">登录</el-radio-button>
        <el-radio-button value="register">注册</el-radio-button>
      </el-radio-group>

      <el-form ref="formRef" :model="form" :rules="rules" label-width="80px" @submit.prevent="onSubmit">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" autocomplete="username" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="form.password" type="password" show-password autocomplete="current-password" />
        </el-form-item>
        <el-form-item v-if="mode === 'register'" label="角色" prop="role">
          <el-select v-model="form.role" placeholder="选择角色">
            <el-option v-for="r in ROLE_OPTIONS" :key="r.value" :label="r.label" :value="r.value" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading" @click="onSubmit">
            {{ mode === 'login' ? '登录' : '注册' }}
          </el-button>
        </el-form-item>
      </el-form>

      <!-- 演示账号一键填充：5 个演示账号由 seed.py 灌入，便于 90 秒演示 -->
      <el-divider>演示账号（一键填充，统一口令 demo123456）</el-divider>
      <div class="demo-accounts">
        <el-button v-for="a in demoAccounts" :key="a.username" size="small" @click="fillDemo(a.username)">
          {{ a.label }}
        </el-button>
      </div>
      <p class="tip">5 个演示账号由 seed.py 灌入，统一口令 demo123456；本地复现环境，数据均为「本地复现用模拟数据」，与甲方真实数据无关。</p>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { api } from '@/api'
import { setAuth } from '@/stores/auth'
import { ROLE_OPTIONS } from '@/labels'

const router = useRouter()
const mode = ref<'login' | 'register'>('login')
const loading = ref(false)
const formRef = ref<FormInstance>()

const form = reactive({ username: '', password: '', role: 'ENGINEER' })

const demoAccounts = [
  { username: 'engineer1', label: '工艺员 engineer1' },
  { username: 'quality1', label: '质量 quality1' },
  { username: 'purchase1', label: '采购 purchase1' },
  { username: 'workshop1', label: '车间 workshop1' },
  { username: 'admin1', label: '管理员 admin1' },
]

const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

function fillDemo(username: string): void {
  form.username = username
  form.password = 'demo123456'
  mode.value = 'login'
  ElMessage.info(`已填充 ${username}，口令 demo123456`)
}

async function onSubmit(): Promise<void> {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    if (mode.value === 'login') {
      // 登录接口失败（401）只表示「用户名或密码错误」，不触发跳登录（见 http.ts）。
      const result = await api.login({ username: form.username, password: form.password })
      setAuth(result.access_token, result.user)
      ElMessage.success(`欢迎，${result.user.username}（${result.user.role}）`)
      void router.push('/ecn')
    } else {
      await api.register({ username: form.username, password: form.password, role: form.role })
      ElMessage.success('注册成功，请切换到登录')
      mode.value = 'login'
    }
  } catch {
    // 失败信息已由 http.ts 统一 ElMessage.error 展示
  } finally {
    loading.value = false
  }
}
</script>
