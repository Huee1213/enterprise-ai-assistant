import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

export const useThemeStore = defineStore('theme', () => {
  const isDark = ref(false)

  function applyTheme() {
    if (typeof document !== 'undefined') {
      document.documentElement.classList.toggle('dark', isDark.value)
    }
    try {
      localStorage.setItem('theme', isDark.value ? 'dark' : 'light')
    } catch {
      // ignore storage errors
    }
  }

  function init() {
    try {
      const stored = localStorage.getItem('theme')
      const prefersDark =
        typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-color-scheme: dark)').matches
      isDark.value = stored === 'dark' || (!stored && prefersDark)
    } catch {
      isDark.value = false
    }
    applyTheme()
  }

  function toggle() {
    isDark.value = !isDark.value
  }

  watch(isDark, applyTheme)

  return { isDark, init, toggle }
})
