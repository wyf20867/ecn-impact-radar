import { onMounted, onUnmounted, ref } from 'vue'

/**
 * 窄屏判定：视口宽度小于 max 时视为紧凑模式。
 * 表格用它隐藏次要列，避免固定操作列把相邻列压住、出现横向滚动。
 */
export function useCompact(max = 1400) {
  const compact = ref(window.innerWidth < max)
  const update = (): void => { compact.value = window.innerWidth < max }
  onMounted(() => window.addEventListener('resize', update))
  onUnmounted(() => window.removeEventListener('resize', update))
  return { compact }
}
