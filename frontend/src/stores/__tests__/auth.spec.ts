import { describe, it, expect, beforeEach } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from '../auth'

describe('auth store permissions', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('checks legacy and v2.0 aliased permissions accurately for regular admins', () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.user = {
      id: 'u1',
      username: 'admin1',
      role: 'admin',
      display_name: '管理员',
      created_at: '2026-01-01T00:00:00Z',
      permissions: ['documents.view', 'documents.upload'],
    }

    expect(auth.isLoggedIn).toBe(true)
    expect(auth.isAdmin).toBe(true)
    expect(auth.isSuperAdmin).toBe(false)
    expect(auth.hasPermission('documents.view')).toBe(true)
    expect(auth.hasPermission('knowledge.view')).toBe(true)
    expect(auth.hasPermission('knowledge.upload')).toBe(true)
    expect(auth.hasPermission('users.view')).toBe(false)
    expect(auth.hasAnyPermission(['users.view', 'knowledge.upload'])).toBe(true)
    expect(auth.hasGroupPermission('documents')).toBe(true)
    expect(auth.hasGroupPermission('knowledge')).toBe(true)
    expect(auth.hasGroupPermission('users')).toBe(false)
    expect(auth.hasAnyAdminAccess).toBe(true)
  })

  it('supports v2.0 knowledge, mcp.manage, and audit.view permissions', () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.user = {
      id: 'u2',
      username: 'opsadmin',
      role: 'admin',
      display_name: '运维员',
      created_at: '2026-01-01T00:00:00Z',
      permissions: ['knowledge.view', 'mcp.manage', 'audit.view'],
    }

    expect(auth.hasPermission('documents.view')).toBe(true)
    expect(auth.hasPermission('mcp.manage')).toBe(true)
    expect(auth.hasPermission('audit.view')).toBe(true)
    expect(auth.hasGroupPermission('documents')).toBe(true)
    expect(auth.hasAnyAdminAccess).toBe(true)
  })

  it('grants agent.config-only admin access to admin layout', () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.user = {
      id: 'u3',
      username: 'cfgadmin',
      role: 'admin',
      display_name: '配置员',
      created_at: '2026-01-01T00:00:00Z',
      permissions: ['agent.config'],
    }

    expect(auth.hasAnyAdminAccess).toBe(true)
  })

  it('grants super_admin every permission override', () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.user = {
      id: 'root',
      username: 'admin',
      role: 'super_admin',
      display_name: '超级管理员',
      created_at: '2026-01-01T00:00:00Z',
      permissions: [],
    }

    expect(auth.isSuperAdmin).toBe(true)
    expect(auth.hasPermission('anything.here')).toBe(true)
    expect(auth.hasGroupPermission('users')).toBe(true)
    expect(auth.hasGroupPermission('knowledge')).toBe(true)
  })
})

describe('dual-storage token persistence', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
    setActivePinia(createPinia())
  })

  it('stores tokens in localStorage when persist=true and clears sessionStorage', async () => {
    const { setStoredTokens, getStoredToken, getStoredRefreshToken, clearStoredTokens } =
      await import('@/api/client')

    sessionStorage.setItem('token', 'old-sess')
    setStoredTokens('acc-local', 'ref-local', true)

    expect(localStorage.getItem('token')).toBe('acc-local')
    expect(localStorage.getItem('refresh_token')).toBe('ref-local')
    expect(sessionStorage.getItem('token')).toBeNull()
    expect(getStoredToken()).toBe('acc-local')
    expect(getStoredRefreshToken()).toBe('ref-local')

    clearStoredTokens()
    expect(getStoredToken()).toBe('')
    expect(getStoredRefreshToken()).toBe('')
  })

  it('stores tokens in sessionStorage when persist=false and keeps active storage on refresh', async () => {
    const { setStoredTokens, getStoredToken, getStoredRefreshToken, clearStoredTokens } =
      await import('@/api/client')

    localStorage.setItem('token', 'old-local')
    setStoredTokens('acc-sess', 'ref-sess', false)

    expect(sessionStorage.getItem('token')).toBe('acc-sess')
    expect(sessionStorage.getItem('refresh_token')).toBe('ref-sess')
    expect(localStorage.getItem('token')).toBeNull()
    expect(getStoredToken()).toBe('acc-sess')
    expect(getStoredRefreshToken()).toBe('ref-sess')

    // Omitting persist preserves current active storage (sessionStorage) during refresh rotation
    setStoredTokens('acc-sess-rotated', 'ref-sess-rotated')
    expect(sessionStorage.getItem('token')).toBe('acc-sess-rotated')
    expect(sessionStorage.getItem('refresh_token')).toBe('ref-sess-rotated')
    expect(localStorage.getItem('token')).toBeNull()

    clearStoredTokens()
    expect(sessionStorage.getItem('token')).toBeNull()
    expect(localStorage.getItem('token')).toBeNull()
  })
})

describe('auth transition state machine', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
    setActivePinia(createPinia())
  })

  it('completeLoginTransition drives login curtain and always hides even if navigation fails', async () => {
    const { vi } = await import('vitest')
    vi.useFakeTimers()
    try {
      const auth = useAuthStore()
      auth.user = {
        id: 'u1',
        username: 'alice',
        role: 'employee',
        display_name: 'Alice',
        created_at: '2026-01-01T00:00:00Z',
        permissions: [],
      }

      const navigate = vi.fn().mockResolvedValue(undefined)
      const promise = auth.completeLoginTransition(navigate, {
        workspaceName: '研发空间',
        targetPath: '/prompts',
      })

      expect(auth.authTransition.visible).toBe(true)
      expect(auth.authTransition.mode).toBe('login')
      expect(auth.authTransition.userName).toBe('Alice')
      expect(auth.authTransition.workspaceName).toBe('研发空间')
      expect(auth.authTransition.targetPath).toBe('/prompts')
      expect(navigate).not.toHaveBeenCalled()

      await vi.advanceTimersByTimeAsync(440)
      await Promise.resolve()
      expect(navigate).toHaveBeenCalledTimes(1)

      await vi.advanceTimersByTimeAsync(200)
      await promise
      expect(auth.authTransition.visible).toBe(false)

      // Error safety: hides curtain in finally if navigate rejects
      const failingNav = vi.fn().mockRejectedValue(new Error('nav failed'))
      const failPromise = auth.completeLoginTransition(failingNav).catch((e) => e)
      await vi.advanceTimersByTimeAsync(700)
      const err = await failPromise
      expect(err).toBeInstanceOf(Error)
      expect(auth.authTransition.visible).toBe(false)
    } finally {
      vi.useRealTimers()
    }
  })

  it('logout enforces minimum dwell, transitions verifying->done, clears tokens, and redirects', async () => {
    const { vi } = await import('vitest')
    const apiClient = (await import('@/api/client')).default
    const router = (await import('@/router')).default
    vi.useFakeTimers()
    try {
      const auth = useAuthStore()
      auth.token = 'tok-1'
      localStorage.setItem('token', 'tok-1')
      auth.user = {
        id: 'u1',
        username: 'alice',
        role: 'employee',
        display_name: 'Alice',
        created_at: '2026-01-01T00:00:00Z',
        permissions: [],
      }

      const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { status: 'ok' } })
      const replaceSpy = vi.spyOn(router, 'replace').mockResolvedValue(undefined)

      const logoutPromise = auth.logout()
      expect(auth.authTransition.visible).toBe(true)
      expect(auth.authTransition.mode).toBe('logout')
      expect(auth.authTransition.phase).toBe('verifying')
      expect(auth.showLogoutOverlay).toBe(true)

      await vi.advanceTimersByTimeAsync(350)
      expect(auth.authTransition.phase).toBe('done')

      await vi.advanceTimersByTimeAsync(450)
      await logoutPromise

      expect(postSpy).toHaveBeenCalledWith('/auth/logout')
      expect(replaceSpy).toHaveBeenCalledWith({ path: '/login', query: { reason: 'logout' } })
      expect(localStorage.getItem('token')).toBeNull()
      expect(auth.authTransition.visible).toBe(false)
      expect(auth.showLogoutOverlay).toBe(false)
    } finally {
      vi.useRealTimers()
    }
  })
})
