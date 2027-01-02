import { defineStore } from 'pinia'
import { ref } from 'vue'
import { fetchPreferences, updatePreferencesApi } from '@/api/auth'
import { useThemeStore } from '@/stores/theme'
import type {
  AiReplyLanguage,
  AiReplyStyle,
  SendShortcut,
  ThemeMode,
  UserPreferences,
} from '@/types'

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
  const aiReplyStyle = ref<AiReplyStyle>('balanced')
  const aiReplyLanguage = ref<AiReplyLanguage>('auto')
  const aiCustomInstructions = ref('')
  const memoryAutoExtract = ref(true)
  const defaultAgentId = ref<string | null>(null)
  const defaultModel = ref<string | null>(null)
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
    if (
      prefs.ai_reply_style === 'balanced' ||
      prefs.ai_reply_style === 'concise' ||
      prefs.ai_reply_style === 'detailed' ||
      prefs.ai_reply_style === 'structured'
    ) {
      aiReplyStyle.value = prefs.ai_reply_style
    }
    if (
      prefs.ai_reply_language === 'auto' ||
      prefs.ai_reply_language === 'zh-CN' ||
      prefs.ai_reply_language === 'en'
    ) {
      aiReplyLanguage.value = prefs.ai_reply_language
    }
    if (typeof prefs.ai_custom_instructions === 'string') {
      aiCustomInstructions.value = prefs.ai_custom_instructions
    }
    if (typeof prefs.memory_auto_extract === 'boolean') {
      memoryAutoExtract.value = prefs.memory_auto_extract
    }
    if ('default_agent_id' in prefs) {
      defaultAgentId.value = prefs.default_agent_id ? String(prefs.default_agent_id) : null
    }
    if ('default_model' in prefs) {
      defaultModel.value = prefs.default_model ? String(prefs.default_model) : null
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
      ai_reply_style: aiReplyStyle.value,
      ai_reply_language: aiReplyLanguage.value,
      ai_custom_instructions: aiCustomInstructions.value,
      memory_auto_extract: memoryAutoExtract.value,
      default_agent_id: defaultAgentId.value,
      default_model: defaultModel.value,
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
    aiReplyStyle.value = 'balanced'
    aiReplyLanguage.value = 'auto'
    aiCustomInstructions.value = ''
    memoryAutoExtract.value = true
    defaultAgentId.value = null
    defaultModel.value = null
    loaded.value = false
  }

  return {
    defaultChatMode,
    sendShortcut,
    autoCreateCanvas,
    aiReplyStyle,
    aiReplyLanguage,
    aiCustomInstructions,
    memoryAutoExtract,
    defaultAgentId,
    defaultModel,
    loaded,
    saving,
    hydrateLocal,
    loadFromServer,
    savePreferences,
    reset,
  }
})
