import { describe, it, expect, beforeEach } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from '../auth'

describe('auth store permissions', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('checks permissions accurately for regular admins', () => {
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
    expect(auth.hasPermission('users.view')).toBe(false)
    expect(auth.hasAnyPermission(['users.view', 'documents.upload'])).toBe(true)
    expect(auth.hasGroupPermission('documents')).toBe(true)
    expect(auth.hasGroupPermission('users')).toBe(false)
    expect(auth.hasAnyAdminAccess).toBe(true)
  })

  it('grants agent.config-only admin access to admin layout', () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.user = {
      id: 'u2',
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
  })
})
