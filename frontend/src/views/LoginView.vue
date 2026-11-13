<template>
  <div class="login-page">
    <!-- 左屏：深蓝 hero 渐变（网格 + 光晕） -->
    <div class="login-hero">
      <div class="brand-line">
        <div class="logo">E</div>
        <div>
          <div class="logo-name">ECN 影响雷达</div>
          <div class="logo-sub">ECN IMPACT RADAR</div>
        </div>
      </div>
      <h1>汽车零部件 Tier1<br />工艺变更影响范围核对</h1>
      <p class="lead">
        一份 ECN，能否把「会停线的零件」全列出来？这里用召回优先的口径，
        把影响清单、依据回链与四方会签串成一条可追溯的闭环。
      </p>

      <div class="values">
        <div class="value-item"><el-icon><Aim /></el-icon><div><b>召回优先</b><span>漏列不可接受，误列可接受</span></div></div>
        <div class="value-item"><el-icon><Link /></el-icon><div><b>依据可回链</b><span>文件 + 页码即有效依据</span></div></div>
        <div class="value-item"><el-icon><Stamp /></el-icon><div><b>四方会签</b><span>留痕可溯，质量须本人签</span></div></div>
      </div>

      <div class="flow">
        <div class="flow-node">ECN 录入<small>工艺建单</small></div>
        <el-icon><Right /></el-icon>
        <div class="flow-node">影响项核对<small>清单 + 依据</small></div>
        <el-icon><Right /></el-icon>
        <div class="flow-node">四方会签<small>工 / 质 / 采 / 车</small></div>
        <el-icon><Right /></el-icon>
        <div class="flow-node">变更台账<small>换版 + 发布</small></div>
      </div>

      <div class="hero-foot">工程变更影响核对系统 · 工厂内网部署（本地复现环境）</div>
    </div>

    <!-- 右屏：白底表单卡 -->
    <div class="login-panel">
      <div class="form-card">
        <h2>登录平台</h2>
        <p class="form-sub">使用账号登录，按角色开放菜单与操作权限。</p>

        <el-radio-group v-model="mode" class="mode-switch">
          <el-radio-button value="login">登录</el-radio-button>
          <el-radio-button value="register">注册</el-radio-button>
        </el-radio-group>

        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="onSubmit">
          <el-form-item label="用户名" prop="username">
            <el-input v-model="form.username" size="large" placeholder="请输入用户名" autocomplete="username">
              <template #prefix><el-icon><User /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-form-item label="密码" prop="password">
            <el-input
              v-model="form.password" size="large" type="password" show-password
              placeholder="请输入密码" autocomplete="current-password" @keyup.enter="onSubmit"
            >
              <template #prefix><el-icon><Lock /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-form-item v-if="mode === 'register'" label="角色" prop="role">
            <el-select v-model="form.role" placeholder="选择角色" style="width: 100%">
              <el-option v-for="r in ROLE_OPTIONS" :key="r.value" :label="r.label" :value="r.value" />
            </el-select>
          </el-form-item>
          <div v-if="error" class="login-error">{{ error }}</div>
          <el-button type="primary" size="large" class="login-btn" :loading="loading" @click="onSubmit">
            {{ mode === 'login' ? '进入平台' : '注册并登录' }}
          </el-button>
        </el-form>

        <el-divider content-position="left">演示账号（点击一键填充）</el-divider>
        <div class="demo-grid">
          <button v-for="a in demoAccounts" :key="a.username" class="demo-item" type="button" @click="fillDemo(a.username)">
            <span class="demo-role">{{ a.roleLabel }}</span>
            <span class="demo-user mono">{{ a.username }}</span>
            <span class="demo-pass">口令 {{ a.password }}</span>
          </button>
        </div>
        <p class="tip">统一口令 <b class="mono">{{ demoPassword }}</b>；点击账号卡片自动填充。本地复现环境，数据均为「本地复现用模拟数据」，与甲方真实数据无关。</p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { User, Lock, Aim, Link, Stamp, Right } from '@element-plus/icons-vue'
import { api } from '@/api'
import { setAuth } from '@/stores/auth'
import { ROLE_OPTIONS, homeRouteForRole } from '@/labels'

const router = useRouter()
const mode = ref<'login' | 'register'>('login')
const loading = ref(false)
const error = ref('')
const formRef = ref<FormInstance>()

const demoPassword = 'demo123456'
const form = reactive({ username: '', password: '', role: 'ENGINEER' })

const demoAccounts = [
  { username: 'engineer1', roleLabel: '工艺员', password: demoPassword },
  { username: 'quality1', roleLabel: '质量', password: demoPassword },
  { username: 'purchase1', roleLabel: '采购', password: demoPassword },
  { username: 'workshop1', roleLabel: '车间', password: demoPassword },
  { username: 'admin1', roleLabel: '管理员', password: demoPassword },
]

const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

function fillDemo(username: string): void {
  form.username = username
  form.password = demoPassword
  mode.value = 'login'
  error.value = ''
  ElMessage.info(`已填充 ${username}`)
}

async function onSubmit(): Promise<void> {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  error.value = ''
  try {
    if (mode.value === 'login') {
      // 登录接口失败（401）只表示「用户名或密码错误」，不触发跳登录（见 http.ts）。
      const result = await api.login({ username: form.username, password: form.password })
      setAuth(result.access_token, result.user)
      ElMessage.success(`欢迎，${result.user.username}（${result.user.role}）`)
      // 按角色落到最贴合其职责的工作台（管理员→用户管理；会签角色→会签；工艺员→ECN 录入）
      void router.push(homeRouteForRole(result.user.role))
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

<style scoped>
.login-page { min-height: 100vh; display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(440px, 0.85fr); background: #f4f7fb; }
.login-hero {
  position: relative; overflow: hidden; color: #fff; padding: 52px 64px 40px;
  background:
    radial-gradient(700px 320px at 80% 0%, rgba(34, 211, 238, 0.22), transparent 60%),
    radial-gradient(600px 400px at 10% 100%, rgba(22, 119, 255, 0.30), transparent 65%),
    linear-gradient(140deg, #071a31 0%, #0b2b50 48%, #0d4b73 100%);
  display: flex; flex-direction: column;
}
.login-hero::before {
  content: ""; position: absolute; inset: 0;
  background-image:
    linear-gradient(rgba(255,255,255,0.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255,255,255,0.035) 1px, transparent 1px);
  background-size: 48px 48px; mask-image: linear-gradient(180deg, #000 30%, transparent 90%);
}
.brand-line { display: flex; align-items: center; gap: 14px; position: relative; z-index: 2; }
.logo {
  width: 48px; height: 48px; border-radius: 13px;
  background: linear-gradient(135deg, #3b9dff, #1fd1c5); color: #fff;
  display: flex; align-items: center; justify-content: center; font-size: 26px; font-weight: 700;
  box-shadow: 0 10px 26px rgba(45, 160, 255, 0.4);
}
.logo-name { font-size: 22px; font-weight: 700; letter-spacing: 2px; }
.logo-sub { font-size: 10px; color: #87b4d4; letter-spacing: 1.6px; margin-top: 2px; }
h1 { position: relative; z-index: 2; margin: 56px 0 18px; font-size: 40px; line-height: 1.3; letter-spacing: 1px; font-weight: 700; }
.lead { position: relative; z-index: 2; max-width: 560px; color: #a8c6dd; line-height: 1.9; font-size: 14px; margin: 0; }
.values { position: relative; z-index: 2; display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); gap: 12px; margin: 36px 0 0; }
.value-item { display: flex; align-items: flex-start; gap: 10px; padding: 12px 14px; border-radius: 10px; background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12); }
.value-item .el-icon { font-size: 20px; color: #7fd1ea; margin-top: 2px; }
.value-item b { display: block; font-size: 14px; color: #eaf4fb; }
.value-item span { font-size: 11px; color: #8fb6d3; }
.flow { position: relative; z-index: 2; display: flex; align-items: center; gap: 10px; margin-top: 44px; color: #7fa8c7; flex-wrap: wrap; }
.flow-node { background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.12); border-radius: 10px; padding: 10px 14px; backdrop-filter: blur(6px); }
.flow-node div { font-size: 13px; color: #e7f2fb; }
.flow-node small { display: block; margin-top: 3px; font-size: 11px; color: #8fb6d3; }
.flow .el-icon { color: #6f97b6; }
.hero-foot { position: relative; z-index: 2; margin-top: auto; padding-top: 36px; color: #6f97b6; font-size: 12px; letter-spacing: 0.5px; }
.login-panel { display: flex; align-items: center; justify-content: center; padding: 40px 56px; }
.form-card { width: 100%; max-width: 440px; background: #fff; border-radius: 18px; padding: 34px 36px 28px; box-shadow: 0 18px 50px rgba(15, 39, 68, 0.12); border: 1px solid #e8eef7; }
h2 { font-size: 24px; margin: 0 0 8px; font-weight: 650; }
.form-sub { color: #6b7a90; font-size: 13px; margin: 0 0 20px; line-height: 1.7; }
.mode-switch { margin-bottom: 18px; }
.login-btn { width: 100%; height: 46px; font-size: 15px; margin-top: 4px; letter-spacing: 2px; }
.login-error { background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; border-radius: 8px; padding: 9px 12px; font-size: 13px; margin-bottom: 12px; }
.demo-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.demo-item { text-align: left; border: 1px solid #e6ebf2; background: #f8fafc; border-radius: 9px; padding: 9px 12px; cursor: pointer; display: flex; flex-direction: column; gap: 3px; transition: all 0.15s; }
.demo-item:hover { border-color: #1677ff; background: #eff6ff; }
.demo-role { font-size: 12px; color: #334155; font-weight: 600; }
.demo-user { font-size: 11px; color: #1677ff; }
.demo-pass { font-size: 10px; color: #94a3b8; }
.tip { color: #94a3b8; font-size: 11px; margin: 10px 0 0; line-height: 1.7; }
.tip .mono { color: #64748b; }
@media (max-width: 1080px) {
  .login-page { grid-template-columns: 1fr; }
  .login-hero { display: none; }
  .login-panel { padding: 24px; }
}
</style>
