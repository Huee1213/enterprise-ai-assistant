import apiClient from './client'
import type {
  EmployeeIdCheckItem,
  ImportResultItem,
  ImportRow,
  PermissionCatalog,
  PermissionGroup,
  UserDataStats,
  UserFactItem,
  UserInfo,
  UserMessageItem,
  UserSummaryItem,
} from '@/types'

export async function listUsers(): Promise<UserInfo[]> {
  const { data } = await apiClient.get<UserInfo[]>('/users')
  return data
}

export async function createEmployee(payload: {
  username: string
  password: string
  display_name: string
  employee_id: string
  department?: string
  role?: 'employee' | 'admin'
}) {
  const { data } = await apiClient.post('/users', {
    ...payload,
    role: payload.role ?? 'employee',
  })
  return data
}

export async function createAdmin(payload: {
  username: string
  password: string
  display_name: string
  employee_id: string
  permissions: string[]
}) {
  const { data } = await apiClient.post('/auth/admins', payload)
  return data
}

export async function updateUser(
  userId: string,
  payload: {
    display_name?: string
    employee_id?: string
    department?: string
    role?: string
    avatar_url?: string
    phone?: string
    password?: string
    is_active?: boolean
  },
) {
  const { data } = await apiClient.put(`/users/${userId}`, payload)
  return data
}

export async function deleteUser(userId: string): Promise<void> {
  await apiClient.delete(`/users/${userId}`)
}

export async function batchDeleteUsers(userIds: string[]): Promise<void> {
  await apiClient.post('/users/batch-delete', { user_ids: userIds })
}

export async function batchImportUsers(
  users: ImportRow[],
  defaultPassword: string,
): Promise<{ results: ImportResultItem[] }> {
  const { data } = await apiClient.post<{
    results?: ImportResultItem[]
    errors?: { username?: string; error?: string }[]
  }>('/users/batch-import', {
    users,
    default_password: defaultPassword,
  })
  if (Array.isArray(data.results)) {
    return { results: data.results }
  }
  const fallback: ImportResultItem[] = (data.errors || []).map((e) => ({
    employee_id: e.username || '',
    username: e.username,
    status: 'failed',
    reason: e.error,
  }))
  return { results: fallback }
}

export async function checkEmployeeIds(employeeIds: string[]): Promise<EmployeeIdCheckItem[]> {
  const { data } = await apiClient.post<EmployeeIdCheckItem[]>('/users/check-employee-ids', {
    employee_ids: employeeIds,
  })
  return data
}

export async function fetchPermissionsCatalog(): Promise<PermissionCatalog> {
  const { data } = await apiClient.get<PermissionCatalog | PermissionGroup[]>('/auth/permissions')
  if (Array.isArray(data)) {
    return { groups: data }
  }
  return { groups: data?.groups || [] }
}

export async function updateAdminPermissions(adminId: string, permissions: string[]) {
  const { data } = await apiClient.put(`/auth/admins/${adminId}/permissions`, { permissions })
  return data
}

export async function fetchUserMessages(
  userId: string,
  search = '',
  limit = 200,
): Promise<{ items: UserMessageItem[]; total: number }> {
  const { data } = await apiClient.get<{
    items?: UserMessageItem[]
    messages?: UserMessageItem[]
    total?: number
  }>(`/users/${userId}/messages`, {
    params: { search, limit },
  })
  const items = data.messages ?? data.items ?? []
  return { items, total: data.total ?? items.length }
}

export async function fetchUserFacts(
  userId: string,
  search = '',
  limit = 50,
): Promise<{ items: UserFactItem[]; total: number }> {
  const { data } = await apiClient.get<{
    items?: UserFactItem[]
    facts?: (UserFactItem & { updated_at?: string })[]
    total?: number
  }>(`/users/${userId}/facts`, {
    params: { search, limit },
  })
  const items: UserFactItem[] = data.facts
    ? data.facts.map((f) => ({
        id: f.id,
        content: f.content,
        created_at: f.updated_at || f.created_at,
      }))
    : (data.items ?? [])
  return { items, total: data.total ?? items.length }
}

export async function fetchUserSummaries(
  userId: string,
  search = '',
  limit = 200,
): Promise<{ items: UserSummaryItem[]; total: number }> {
  const { data } = await apiClient.get<{
    items?: UserSummaryItem[]
    summaries?: (Partial<UserSummaryItem> & {
      id: number
      summary: string
      conversation_id?: string
      updated_at?: string
    })[]
    total?: number
  }>(`/users/${userId}/summaries`, {
    params: { search, limit },
  })
  const items: UserSummaryItem[] = data.summaries
    ? data.summaries.map((s) => ({
        id: s.id,
        conv_id: s.conversation_id || s.conv_id || '',
        summary: s.summary,
        title: s.title,
        created_at: s.updated_at || s.created_at,
      }))
    : (data.items ?? [])
  return { items, total: data.total ?? items.length }
}

export async function fetchUserStats(userId: string): Promise<UserDataStats> {
  const { data } = await apiClient.get<{
    conversations?: number
    conversation_count?: number
    messages?: number
    message_count?: number
    facts?: number
    fact_count?: number
    summaries?: number
    summary_count?: number
  }>(`/users/${userId}/stats`)
  return {
    conversations: data.conversation_count ?? data.conversations ?? 0,
    messages: data.message_count ?? data.messages ?? 0,
    facts: data.fact_count ?? data.facts ?? 0,
    summaries: data.summary_count ?? data.summaries ?? 0,
  }
}

export async function updateUserFact(userId: string, factId: number, content: string) {
  await apiClient.put(`/users/${userId}/facts/${factId}`, { content })
}

export async function updateUserSummary(userId: string, summaryId: number, summary: string) {
  await apiClient.put(`/users/${userId}/summaries/${summaryId}`, { summary })
}

export async function deleteUserDataItem(endpoint: string): Promise<void> {
  const normalized = endpoint.replace(/^\/auth\/users\//, '/users/')
  if (normalized.includes('bulk-delete')) {
    await apiClient.post(normalized, { ids: [] })
  } else {
    await apiClient.delete(normalized)
  }
}

export async function bulkDeleteUserConversations(
  userId: string,
  conversationIds: string[],
): Promise<void> {
  await apiClient.post(`/users/${userId}/conversations/bulk-delete`, {
    conversation_ids: conversationIds,
  })
}

export async function bulkDeleteUserMessages(userId: string, messageIds: number[]): Promise<void> {
  await apiClient.post(`/users/${userId}/messages/bulk-delete`, {
    message_ids: messageIds,
  })
}

export async function clearAllUserData(userId: string): Promise<void> {
  await apiClient.post(`/users/${userId}/clear-data`)
}
