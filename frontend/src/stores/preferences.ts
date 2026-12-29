import { defineStore } from 'pinia'
import { ref } from 'vue'
import { fetchPreferences, updatePreferencesApi } from '@/api/auth'
import { useThemeStore } from '@/stores/theme'
import type { SendShortcut, ThemeMode, UserPreferences } from '@/types'

const STORAGE_KEY = 'user_preferences'

function readLocalCache(): UserPreferences {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    return parsed && typeof parsed === 'object' ? (parsed as UserPreferences) : {}
  } catch {
    return {}
  }
}

function writeLocalCache(prefs: UserPreferences) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs))
  } catch {
    // ignore storage errors
  }
}

export const usePreferencesStore = defineStore('preferences', () => {
  const defaultChatMode = ref<'agent' | 'rag'>('agent')
  const sendShortcut = ref<SendShortcut>('enter')
  const autoCreateCanvas = ref(true)
  const loaded = ref(false)
  const saving = ref(false)

  function applyPrefs(prefs: UserPreferences, syncChatMode = true) {
    const theme = useThemeStore()
    const tm = prefs.theme_mode
    if (tm === 'system' || tm === 'light' || tm === 'dark') {
      theme.setMode(tm as ThemeMode)
    }
    if (prefs.default_chat_mode === 'agent' || prefs.default_chat_mode === 'rag') {
      defaultChatMode.value = prefs.default_chat_mode
      if (syncChatMode) {
        void import('@/stores/chat').then(({ useChatStore }) => {
          const chat = useChatStore()
          if (!chat.activeConversation || chat.activeConversation.messages.length === 0) {
            chat.setAgentMode(prefs.default_chat_mode === 'agent')
          }
        })
      }
    }
    if (prefs.send_shortcut === 'enter' || prefs.send_shortcut === 'ctrl_enter') {
      sendShortcut.value = prefs.send_shortcut
    }
    if (typeof prefs.auto_create_canvas === 'boolean') {
      autoCreateCanvas.value = prefs.auto_create_canvas
    }
  }

  function hydrateLocal() {
    const cached = readLocalCache()
    if (Object.keys(cached).length > 0) {
      applyPrefs(cached, false)
    }
  }

  async function loadFromServer() {
    hydrateLocal()
    try {
      const serverPrefs = await fetchPreferences()
      applyPrefs(serverPrefs, true)
      writeLocalCache({
        ...readLocalCache(),
        ...serverPrefs,
      })
      loaded.value = true
    } catch {
      // Non-blocking on startup
    }
  }

  async function savePreferences(patch: Partial<UserPreferences>, syncServer = true) {
    const merged: UserPreferences = {
      ...readLocalCache(),
      theme_mode: useThemeStore().mode,
      default_chat_mode: defaultChatMode.value,
      send_shortcut: sendShortcut.value,
      auto_create_canvas: autoCreateCanvas.value,
      ...patch,
    }
    applyPrefs(patch, true)
    writeLocalCache(merged)
    if (!syncServer) return merged

    saving.value = true
    try {
      const serverPrefs = await updatePreferencesApi(patch)
      writeLocalCache({ ...merged, ...serverPrefs })
      return serverPrefs
    } finally {
      saving.value = false
    }
  }

  function reset() {
    loaded.value = false
  }

  return {
    defaultChatMode,
    sendShortcut,
    autoCreateCanvas,
    loaded,
    saving,
    hydrateLocal,
    loadFromServer,
    savePreferences,
    reset,
  }
})
