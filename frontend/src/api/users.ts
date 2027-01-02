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
  UserKBMembership,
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
  employee_id?: string
  department?: string
  phone?: string
  email?: string
  title?: string
  bio?: string
  role?: 'employee' | 'admin'
  monthly_token_quota?: number | null
  quota_enforce?: boolean
}) {
  const { data } = await apiClient.post<UserInfo>('/users', {
    ...payload,
    role: payload.role ?? 'employee',
  })
  return data
}

export async function createAdmin(payload: {
  username: string
  password: string
  display_name: string
  employee_id?: string
  department?: string
  phone?: string
  email?: string
  title?: string
  bio?: string
  permissions: string[]
  monthly_token_quota?: number | null
  quota_enforce?: boolean
}) {
  const { data } = await apiClient.post<UserInfo>('/auth/admins', payload)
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
    email?: string
    title?: string
    bio?: string
    password?: string
    is_active?: boolean
    monthly_token_quota?: number | null
    clear_monthly_token_quota?: boolean
    quota_enforce?: boolean
  },
) {
  const { data } = await apiClient.put<UserInfo>(`/users/${userId}`, payload)
  return data
}

export async function deleteUser(userId: string): Promise<void> {
  await apiClient.delete(`/users/${userId}`)
}

export async function batchDeleteUsers(userIds: string[]): Promise<{ deleted: number }> {
  const { data } = await apiClient.post<{ deleted: number }>('/users/batch-delete', {
    user_ids: userIds,
  })
  return data
}

export async function batchUpdateUsers(payload: {
  user_ids: string[]
  is_active?: boolean
  department?: string
  monthly_token_quota?: number | null
  clear_monthly_token_quota?: boolean
  quota_enforce?: boolean
}): Promise<{ updated: number }> {
  const { data } = await apiClient.post<{ updated: number }>('/users/batch-update', payload)
  return data
}

export async function forceLogoutUser(userId: string): Promise<void> {
  await apiClient.post(`/users/${userId}/force-logout`)
}

export async function fetchUserKnowledgeBases(userId: string): Promise<UserKBMembership[]> {
  const { data } = await apiClient.get<UserKBMembership[]>(`/users/${userId}/knowledge-bases`)
  return data
}

export async function batchImportUsers(
  users: ImportRow[],
  defaultPassword: string,
): Promise<{ total: number; created: number; failed: number; results: ImportResultItem[] }> {
  const { data } = await apiClient.post<{
    total?: number
    created?: number
    failed?: number
    results?: ImportResultItem[]
    errors?: { username?: string; error?: string }[]
  }>('/users/batch-import', {
    users,
    default_password: defaultPassword,
  })
  if (Array.isArray(data.results)) {
    return {
      total: data.total ?? data.results.length,
      created: data.created ?? data.results.filter((r) => r.status === 'created').length,
      failed: data.failed ?? data.results.filter((r) => r.status !== 'created').length,
      results: data.results,
    }
  }
  const fallback: ImportResultItem[] = (data.errors || []).map((e) => ({
    employee_id: e.username || '',
    username: e.username,
    status: 'failed',
    reason: e.error,
  }))
  return {
    total: fallback.length,
    created: 0,
    failed: fallback.length,
    results: fallback,
  }
}

export async function batchImportUsersFile(
  file: File,
  defaultPassword: string,
): Promise<{ total: number; created: number; failed: number; results: ImportResultItem[] }> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await apiClient.post<{
    total?: number
    created?: number
    failed?: number
    results?: ImportResultItem[]
  }>('/users/batch-import-file', form, {
    params: { default_password: defaultPassword },
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  const results = data.results ?? []
  return {
    total: data.total ?? results.length,
    created: data.created ?? results.filter((r) => r.status === 'created').length,
    failed: data.failed ?? results.filter((r) => r.status !== 'created').length,
    results,
  }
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
    return { groups: data, templates: [] }
  }
  return { groups: data?.groups || [], templates: data?.templates || [] }
}

export async function updateAdminPermissions(adminId: string, permissions: string[]) {
  const { data } = await apiClient.put<UserInfo>(`/auth/admins/${adminId}/permissions`, {
    permissions,
  })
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

export async function deleteUserMessage(userId: string, messageId: number): Promise<void> {
  await apiClient.delete(`/users/${userId}/messages/${messageId}`)
}

export async function deleteUserFact(userId: string, factId: number): Promise<void> {
  await apiClient.delete(`/users/${userId}/facts/${factId}`)
}

export async function bulkDeleteUserFacts(userId: string, ids: number[]): Promise<void> {
  await apiClient.post(`/users/${userId}/facts/bulk-delete`, { ids })
}

export async function deleteUserSummary(userId: string, summaryId: number): Promise<void> {
  await apiClient.delete(`/users/${userId}/summaries/${summaryId}`)
}

export async function bulkDeleteUserSummaries(userId: string, ids: number[]): Promise<void> {
  await apiClient.post(`/users/${userId}/summaries/bulk-delete`, { ids })
}

export async function clearAllUserData(userId: string): Promise<void> {
  await apiClient.post(`/users/${userId}/clear-data`)
}
