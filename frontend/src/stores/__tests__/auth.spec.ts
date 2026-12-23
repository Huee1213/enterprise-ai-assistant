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
