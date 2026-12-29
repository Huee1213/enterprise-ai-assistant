import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import type { ThemeMode } from '@/types'

function detectSystemDark(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-color-scheme: dark)').matches
  )
}

export const useThemeStore = defineStore('theme', () => {
  const mode = ref<ThemeMode>('system')
  const systemPrefersDark = ref(false)
  const isDark = computed(
    () => mode.value === 'dark' || (mode.value === 'system' && systemPrefersDark.value),
  )

  let mediaListenerAttached = false
  let transitionTimer: ReturnType<typeof setTimeout> | null = null

  function triggerTransition() {
    if (typeof document !== 'undefined') {
      const root = document.documentElement
      root.classList.add('theme-transitioning')
      if (transitionTimer) clearTimeout(transitionTimer)
      transitionTimer = setTimeout(() => {
        root.classList.remove('theme-transitioning')
        transitionTimer = null
      }, 260)
    }
  }

  function applyTheme() {
    if (typeof document !== 'undefined') {
      document.documentElement.classList.toggle('dark', isDark.value)
    }
    try {
      localStorage.setItem('theme', mode.value)
    } catch {
      // ignore storage errors
    }
  }

  function attachSystemListener() {
    if (mediaListenerAttached || typeof window === 'undefined') return
    if (typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    systemPrefersDark.value = mq.matches
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', (ev) => {
        systemPrefersDark.value = ev.matches
      })
      mediaListenerAttached = true
    }
  }

  function init() {
    attachSystemListener()
    try {
      const stored = localStorage.getItem('theme')
      if (stored === 'light' || stored === 'dark' || stored === 'system') {
        mode.value = stored
      } else {
        mode.value = 'system'
      }
    } catch {
      mode.value = 'system'
    }
    systemPrefersDark.value = detectSystemDark()
    applyTheme()
  }

  function setMode(next: ThemeMode) {
    if (mode.value === next) return
    triggerTransition()
    mode.value = next
  }

  function toggle() {
    triggerTransition()
    mode.value = isDark.value ? 'light' : 'dark'
  }

  watch([mode, systemPrefersDark], applyTheme)

  return { mode, isDark, init, setMode, toggle }
})
