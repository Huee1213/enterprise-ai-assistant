import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import apiClient, { clearStoredTokens, getStoredToken, setStoredTokens } from '@/api/client'
import router from '@/router'
import type { UserInfo } from '@/types'

export type User = UserInfo

const PERMISSION_ALIASES: Record<string, string[]> = {
  'documents.view': ['knowledge.view'],
  'knowledge.view': ['documents.view'],
  'documents.upload': ['knowledge.upload'],
  'knowledge.upload': ['documents.upload'],
  'documents.delete': ['knowledge.delete'],
  'knowledge.delete': ['documents.delete'],
  'documents.download': ['knowledge.download'],
  'knowledge.download': ['documents.download'],
}

const GROUP_ALIASES: Record<string, string[]> = {
  documents: ['knowledge'],
  knowledge: ['documents'],
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref(getStoredToken())
  const user = ref<UserInfo | null>(null)
  const showLogoutOverlay = ref(false)
  const previewMemberMode = ref(false)

  const isLoggedIn = computed(() => !!token.value && !!user.value)
  const isAdmin = computed(() => user.value?.role === 'admin' || user.value?.role === 'super_admin')
  const isSuperAdmin = computed(() => user.value?.role === 'super_admin')
  const effectiveIsAdmin = computed(() => isAdmin.value && !previewMemberMode.value)
  const permissions = computed(() => user.value?.permissions ?? [])

  function togglePerspective() {
    previewMemberMode.value = !previewMemberMode.value
  }

  function hasPermission(perm: string) {
    if (isSuperAdmin.value) return true
    if (permissions.value.includes(perm)) return true
    const aliases = PERMISSION_ALIASES[perm] || []
    return aliases.some((alias) => permissions.value.includes(alias))
  }

  function hasAnyPermission(perms: string[]) {
    if (isSuperAdmin.value) return true
    return perms.some((p) => hasPermission(p))
  }

  function hasGroupPermission(group: string) {
    if (isSuperAdmin.value) return true
    const groups = [group, ...(GROUP_ALIASES[group] || [])]
    return permissions.value.some((p) => groups.some((g) => p.startsWith(`${g}.`)))
  }

  const hasAnyAdminAccess = computed(
    () =>
      isSuperAdmin.value ||
      hasPermission('dashboard.view') ||
      hasPermission('agent.config') ||
      hasPermission('mcp.manage') ||
      hasPermission('audit.view') ||
      hasPermission('prompts.manage') ||
      hasPermission('apikeys.manage') ||
      hasPermission('batches.view') ||
      hasPermission('evals.manage') ||
      hasGroupPermission('knowledge') ||
      hasGroupPermission('documents') ||
      hasGroupPermission('users') ||
      hasGroupPermission('system.admins'),
  )

  function setAuth(t: string, u: UserInfo, refreshToken?: string) {
    token.value = t
    user.value = u
    previewMemberMode.value = false
    setStoredTokens(t, refreshToken)
  }

  function syncPreferencesAsync() {
    void import('@/stores/preferences').then(({ usePreferencesStore }) => {
      void usePreferencesStore().loadFromServer()
    })
  }

  function clearAuth() {
    token.value = ''
    user.value = null
    previewMemberMode.value = false
    clearStoredTokens()
    void import('@/stores/preferences').then(({ usePreferencesStore }) => {
      usePreferencesStore().reset()
    })
  }

  async function login(username: string, password: string) {
    const { data } = await apiClient.post('/auth/login', { username, password })
    setAuth(data.access_token, data.user, data.refresh_token)
    syncPreferencesAsync()
    return data
  }

  async function forceLogin(username: string, password: string) {
    const { data } = await apiClient.post('/auth/force-login', { username, password })
    setAuth(data.access_token, data.user, data.refresh_token)
    syncPreferencesAsync()
    return data
  }

  async function register(username: string, password: string, display_name?: string) {
    const { data } = await apiClient.post('/auth/register', { username, password, display_name })
    setAuth(data.access_token, data.user, data.refresh_token)
    syncPreferencesAsync()
    return data
  }

  let fetchPromise: Promise<void> | null = null

  async function fetchMe() {
    if (!token.value) return
    if (fetchPromise) return fetchPromise
    fetchPromise = (async () => {
      try {
        const { data } = await apiClient.get<UserInfo>('/auth/me')
        user.value = data
      } catch {
        clearAuth()
      } finally {
        fetchPromise = null
      }
    })()
    return fetchPromise
  }

  async function updateSelfProfile(updates: {
    display_name?: string
    email?: string
    title?: string
    bio?: string
    phone?: string
    avatar_url?: string
    current_password?: string
    password?: string
    revoke_other_sessions?: boolean
  }) {
    const { data } = await apiClient.put<UserInfo>('/auth/profile', updates)
    user.value = data
    return data
  }

  async function changePassword(payload: {
    current_password: string
    new_password: string
    revoke_other_sessions?: boolean
  }) {
    const { changePasswordApi } = await import('@/api/profile')
    const res = await changePasswordApi(payload)
    if (user.value) {
      user.value = { ...user.value, password_updated_at: res.password_updated_at }
    }
    return res
  }

  async function uploadAvatar(file: File) {
    const form = new FormData()
    form.append('file', file)
    const { data } = await apiClient.post<{ url: string; user?: UserInfo; status?: string }>(
      '/auth/avatar',
      form,
      {
        headers: { 'Content-Type': 'multipart/form-data' },
      },
    )
    if (data.user) {
      user.value = data.user
    } else if (data.url && user.value) {
      user.value = { ...user.value, avatar_url: data.url }
    }
    return data
  }

  async function deleteAvatar() {
    const { deleteAvatarApi } = await import('@/api/profile')
    const data = await deleteAvatarApi()
    user.value = data
    return data
  }

  async function logout() {
    showLogoutOverlay.value = true
    try {
      const { useChatStore } = await import('@/stores/chat')
      const chatStore = useChatStore()
      chatStore.stopStreaming()
      try {
        await apiClient.post('/auth/logout')
      } catch {
        // ignore logout API failure
      }
      chatStore.resetConversations()
    } finally {
      clearAuth()
      await router.replace('/login')
      showLogoutOverlay.value = false
    }
  }

  async function init() {
    if (token.value) {
      apiClient.defaults.headers.common.Authorization = `Bearer ${token.value}`
      await fetchMe()
      if (user.value) {
        syncPreferencesAsync()
      }
    }
  }

  return {
    token,
    user,
    isLoggedIn,
    isAdmin,
    isSuperAdmin,
    previewMemberMode,
    effectiveIsAdmin,
    togglePerspective,
    permissions,
    hasAnyAdminAccess,
    hasPermission,
    hasAnyPermission,
    hasGroupPermission,
    showLogoutOverlay,
    login,
    forceLogin,
    register,
    logout,
    fetchMe,
    init,
    clearAuth,
    updateSelfProfile,
    changePassword,
    uploadAvatar,
    deleteAvatar,
  }
})
