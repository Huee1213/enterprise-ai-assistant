import apiClient from './client'
import type {
  EmployeeIdCheckItem,
  ImportResultItem,
  ImportRow,
  PermissionCatalog,
  UserDataStats,
  UserFactItem,
  UserInfo,
  UserMessageItem,
  UserSummaryItem,
} from '@/types'

export async function listUsers(): Promise<UserInfo[]> {
  const { data } = await apiClient.get<UserInfo[]>('/auth/users')
  return data
}

export async function createEmployee(payload: {
  username: string
  password: string
  display_name: string
  employee_id: string
}) {
  const { data } = await apiClient.post('/auth/register', payload)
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
    avatar_url?: string
    phone?: string
    password?: string
  },
) {
  const { data } = await apiClient.put(`/auth/users/${userId}`, payload)
  return data
}

export async function deleteUser(userId: string): Promise<void> {
  await apiClient.delete(`/auth/users/${userId}`)
}

export async function batchDeleteUsers(userIds: string[]): Promise<void> {
  await apiClient.post('/auth/batch-delete', { user_ids: userIds })
}

export async function batchImportUsers(
  users: ImportRow[],
  defaultPassword: string,
): Promise<{ results: ImportResultItem[] }> {
  const { data } = await apiClient.post<{ results: ImportResultItem[] }>('/auth/batch-import', {
    users,
    default_password: defaultPassword,
  })
  return data
}

export async function checkEmployeeIds(employeeIds: string[]): Promise<EmployeeIdCheckItem[]> {
  const { data } = await apiClient.post<EmployeeIdCheckItem[]>('/auth/check-employee-ids', {
    employee_ids: employeeIds,
  })
  return data
}

export async function fetchPermissionsCatalog(): Promise<PermissionCatalog> {
  const { data } = await apiClient.get<PermissionCatalog>('/auth/permissions')
  return data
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
  const { data } = await apiClient.get(`/auth/users/${userId}/messages`, {
    params: { search, limit },
  })
  return { items: data.items || [], total: data.total || 0 }
}

export async function fetchUserFacts(
  userId: string,
  search = '',
  limit = 50,
): Promise<{ items: UserFactItem[]; total: number }> {
  const { data } = await apiClient.get(`/auth/users/${userId}/facts`, {
    params: { search, limit },
  })
  return { items: data.items || [], total: data.total || 0 }
}

export async function fetchUserSummaries(
  userId: string,
  search = '',
  limit = 200,
): Promise<{ items: UserSummaryItem[]; total: number }> {
  const { data } = await apiClient.get(`/auth/users/${userId}/summaries`, {
    params: { search, limit },
  })
  return { items: data.items || [], total: data.total || 0 }
}

export async function fetchUserStats(userId: string): Promise<UserDataStats> {
  const { data } = await apiClient.get<UserDataStats>(`/auth/users/${userId}/stats`)
  return data
}

export async function updateUserFact(userId: string, factId: number, content: string) {
  await apiClient.put(`/auth/users/${userId}/facts/${factId}`, { content })
}

export async function updateUserSummary(userId: string, summaryId: number, summary: string) {
  await apiClient.put(`/auth/users/${userId}/summaries/${summaryId}`, { summary })
}

export async function deleteUserDataItem(endpoint: string): Promise<void> {
  if (endpoint.includes('bulk-delete')) {
    await apiClient.post(endpoint, { ids: [] })
  } else {
    await apiClient.delete(endpoint)
  }
}

export async function bulkDeleteUserConversations(
  userId: string,
  conversationIds: string[],
): Promise<void> {
  await apiClient.post(`/auth/users/${userId}/conversations/bulk-delete`, {
    conversation_ids: conversationIds,
  })
}

export async function bulkDeleteUserMessages(userId: string, messageIds: number[]): Promise<void> {
  await apiClient.post(`/auth/users/${userId}/messages/bulk-delete`, {
    message_ids: messageIds,
  })
}

export async function clearAllUserData(userId: string): Promise<void> {
  await apiClient.post(`/auth/users/${userId}/clear-data`)
}
