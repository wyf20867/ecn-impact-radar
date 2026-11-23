import { createApp, type Component } from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import './style.css'
import './theme.css'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import App from './App.vue'
import router from './router'

const app = createApp(App)

async function bootstrap(): Promise<void> {
  // 演示构建（VITE_DEMO=1）：静态托管时没有后端，用内置本地数据层接管接口。
  if (import.meta.env.VITE_DEMO === '1') {
    const { installMockApi } = await import('./mock')
    installMockApi()
  }

  // Element Plus 全局注册并使用中文语言包，分页 / 确认框等内置文案保持中文。
  app.use(ElementPlus, { locale: zhCn })
  for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
    app.component(key, component as Component)
  }
  app.use(router)
  app.mount('#app')
}

void bootstrap()
