<template>
  <div class="login-page">
    <!-- 左屏：深蓝底 + 网格 + 光晕 -->
    <div class="login-hero">
      <div class="hero-grid"></div>

      <div class="brand-line">
        <div class="logo">E</div>
        <div>
          <div class="logo-name">ECN 影响雷达</div>
          <div class="logo-sub">ECN IMPACT RADAR</div>
        </div>
      </div>

      <div class="hero-main">
        <div class="eyebrow">B1 · 汽车零部件 Tier1</div>
        <h1>汽车零部件 Tier1<br />工艺变更影响范围核对</h1>
        <p class="lead">
          一份 ECN，能否把「会停线的零件」全列出来？这里用召回优先的口径，
          把影响清单、依据回链与四方会签串成一条可追溯的闭环。
        </p>

        <div class="values">
          <div class="value-item">
            <span class="vi-icon"><el-icon><Aim /></el-icon></span>
            <div class="vi-text">
              <b>召回优先</b>
              <span>漏列不可接受，误列可以接受</span>
            </div>
          </div>
          <div class="value-item">
            <span class="vi-icon"><el-icon><Link /></el-icon></span>
            <div class="vi-text">
              <b>依据可回链</b>
              <span>文件 + 页码才算有效依据</span>
            </div>
          </div>
          <div class="value-item">
            <span class="vi-icon"><el-icon><Stamp /></el-icon></span>
            <div class="vi-text">
              <b>四方会签</b>
              <span>留痕可溯，安全件须本人签</span>
            </div>
          </div>
        </div>

        <div class="flow">
          <div class="flow-node"><i>01</i>ECN 录入<small>工艺建单</small></div>
          <span class="flow-arrow"><el-icon><Right /></el-icon></span>
          <div class="flow-node"><i>02</i>影响项核对<small>清单 + 依据</small></div>
          <span class="flow-arrow"><el-icon><Right /></el-icon></span>
          <div class="flow-node"><i>03</i>四方会签<small>工 / 质 / 采 / 车</small></div>
          <span class="flow-arrow"><el-icon><Right /></el-icon></span>
          <div class="flow-node"><i>04</i>变更台账<small>换版 + 发布</small></div>
        </div>
      </div>

      <div class="hero-foot">工程变更影响核对 · 工厂内网部署（本地复现环境）</div>
    </div>

    <!-- 右屏：白底表单卡 -->
    <div class="login-panel">
      <div class="form-card">
        <h2>账号登录</h2>
        <p class="form-sub">按角色开放菜单与操作权限：工艺员建单，质量 / 采购 / 车间会签，管理员维护账号。</p>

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
          <div v-if="error" class="login-error">{{ error }}</div>
          <el-button type="primary" size="large" class="login-btn" :loading="loading" @click="onSubmit">
            登录
          </el-button>
        </el-form>

        <div class="demo-title">
          <span>演示账号</span>
          <span class="demo-title-hint">点击一行即可填充</span>
        </div>
        <div class="demo-list">
          <button
            v-for="a in demoAccounts" :key="a.username" class="demo-row" type="button"
            @click="fillDemo(a.username)"
          >
            <span class="demo-role">{{ a.roleLabel }}</span>
            <span class="demo-user mono">{{ a.username }}</span>
            <span class="demo-fill">填充</span>
          </button>
        </div>
        <p class="tip">
          统一口令 <b class="mono">{{ demoPassword }}</b>。本地复现环境，数据均为「本地复现用模拟数据」，与甲方真实数据无关。
        </p>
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
import { homeRouteForRole } from '@/labels'

const router = useRouter()
const loading = ref(false)
const error = ref('')
const formRef = ref<FormInstance>()

const demoPassword = 'demo123456'
const form = reactive({ username: '', password: '' })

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
    // 登录接口失败（401）只表示「用户名或密码错误」，不触发跳登录（见 http.ts）。
    const result = await api.login({ username: form.username, password: form.password })
    setAuth(result.access_token, result.user)
    ElMessage.success(`欢迎，${result.user.username}（${result.user.role}）`)
    // 按角色落到最贴合其职责的工作台（管理员→用户管理；会签角色→会签；工艺员→ECN 录入）
    void router.push(homeRouteForRole(result.user.role))
  } catch {
    // 失败信息已由 http.ts 统一 ElMessage.error 展示
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(440px, 0.88fr);
  background: #f4f6fa;
}

/* ---------- 左屏 ---------- */
.login-hero {
  position: relative;
  overflow: hidden;
  color: #fff;
  padding: 46px 60px 34px;
  display: flex;
  flex-direction: column;
  background:
    radial-gradient(760px 340px at 88% -6%, rgba(45, 176, 196, 0.20), transparent 62%),
    radial-gradient(680px 420px at 4% 104%, rgba(22, 119, 255, 0.26), transparent 66%),
    linear-gradient(148deg, #071a2f 0%, #0b2949 46%, #0d4467 100%);
}
.hero-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(255, 255, 255, 0.032) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.032) 1px, transparent 1px);
  background-size: 52px 52px;
  mask-image: linear-gradient(178deg, #000 24%, transparent 88%);
  pointer-events: none;
}

.brand-line { display: flex; align-items: center; gap: 13px; position: relative; z-index: 2; }
.logo {
  width: 46px; height: 46px; border-radius: 12px;
  background: linear-gradient(140deg, #3d9bff, #1ec8bd);
  display: flex; align-items: center; justify-content: center;
  font-size: 24px; font-weight: 700; letter-spacing: -1px;
  box-shadow: 0 10px 28px -8px rgba(61, 155, 255, 0.62);
}
.logo-name { font-size: 20px; font-weight: 700; letter-spacing: 1.5px; }
.logo-sub { font-size: 9.5px; color: #7ea9c9; letter-spacing: 2px; margin-top: 3px; }

.hero-main {
  position: relative; z-index: 2;
  flex: 1 1 auto;
  display: flex; flex-direction: column; justify-content: center;
  padding: 24px 0 8px;
}
.eyebrow {
  align-self: flex-start;
  display: inline-block;
  font-size: 11px; letter-spacing: 1.6px; color: #8fc4dd;
  border: 1px solid rgba(143, 196, 221, 0.32);
  border-radius: 999px; padding: 3px 12px; margin-bottom: 20px;
}
h1 {
  margin: 0 0 18px;
  font-size: 38px; line-height: 1.28; letter-spacing: 0.4px; font-weight: 700;
}
.lead {
  max-width: 540px; margin: 0;
  color: #a3c0d6; line-height: 1.95; font-size: 13.5px;
}

.values { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-top: 34px; }
.value-item { display: flex; align-items: flex-start; gap: 10px; }
.vi-icon {
  width: 30px; height: 30px; border-radius: 9px; flex: none;
  display: inline-flex; align-items: center; justify-content: center;
  background: rgba(255, 255, 255, 0.07);
  border: 1px solid rgba(255, 255, 255, 0.1);
  color: #7fd1ea; font-size: 15px;
}
.vi-text b { display: block; font-size: 13.5px; color: #e8f2fa; font-weight: 600; }
.vi-text span { display: block; margin-top: 3px; font-size: 11.5px; color: #86aecb; line-height: 1.6; }

.flow {
  position: relative; z-index: 2;
  display: flex; align-items: center; gap: 8px;
  margin-top: 42px; flex-wrap: wrap;
}
.flow-node {
  position: relative;
  background: rgba(255, 255, 255, 0.055);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 9px;
  padding: 9px 13px 9px 12px;
  font-size: 12.5px; color: #e2eefa;
  display: flex; flex-direction: column; gap: 2px;
}
.flow-node i {
  font-style: normal; font-size: 9.5px; color: #6f9cbb;
  letter-spacing: 0.8px; font-variant-numeric: tabular-nums;
}
.flow-node small { font-size: 10.5px; color: #7fa8c5; }
.flow-arrow { display: inline-flex; color: #5d87a6; font-size: 13px; }
.hero-foot {
  position: relative; z-index: 2;
  margin-top: 30px;
  color: #6289a6; font-size: 11.5px; letter-spacing: 0.4px;
}

/* ---------- 右屏 ---------- */
.login-panel { display: flex; align-items: center; justify-content: center; padding: 40px 52px; }
.form-card {
  width: 100%; max-width: 420px;
  background: #fff; border-radius: 16px;
  padding: 32px 34px 26px;
  box-shadow: 0 1px 2px rgba(16, 32, 56, 0.04), 0 24px 60px -28px rgba(16, 32, 56, 0.34);
  border: 1px solid #eaeff7;
}
h2 { font-size: 22px; margin: 0 0 8px; font-weight: 650; letter-spacing: -0.2px; color: var(--text); }
.form-sub { color: var(--muted); font-size: 12.5px; margin: 0 0 22px; line-height: 1.75; }
.login-btn { width: 100%; height: 44px; font-size: 15px; margin-top: 6px; letter-spacing: 3px; }
.login-error {
  background: #fdf3f2; border: 1px solid #f3d3cf; color: #9b2c23;
  border-radius: 8px; padding: 8px 12px; font-size: 12.5px; margin-bottom: 12px;
}

.demo-title {
  display: flex; align-items: baseline; justify-content: space-between;
  margin: 24px 0 8px; padding-top: 18px; border-top: 1px solid var(--line);
}
.demo-title span:first-child { font-size: 12.5px; font-weight: 600; color: var(--text-2); }
.demo-title-hint { font-size: 11.5px; color: #a4b0c2; }

.demo-list { border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
.demo-row {
  width: 100%; display: flex; align-items: center; gap: 10px;
  padding: 8px 12px; background: #fff; border: 0; border-bottom: 1px solid var(--line);
  cursor: pointer; font: inherit; text-align: left;
  transition: background 0.14s ease;
}
.demo-row:last-child { border-bottom: 0; }
.demo-row:hover { background: #f6faff; }
.demo-role { font-size: 12.5px; color: var(--text); font-weight: 500; width: 42px; flex: none; }
.demo-user { flex: 1; font-size: 11.5px; color: var(--brand); }
.demo-fill { font-size: 11px; color: #a4b0c2; opacity: 0; transition: opacity 0.14s ease; }
.demo-row:hover .demo-fill { opacity: 1; color: var(--brand); }

.tip { color: #98a4b6; font-size: 11.5px; margin: 12px 0 0; line-height: 1.75; }
.tip .mono { color: #6b7a90; font-weight: 600; }

@media (max-width: 1120px) {
  .login-page { grid-template-columns: 1fr; }
  .login-hero { display: none; }
  .login-panel { padding: 28px 20px; }
}
</style>
