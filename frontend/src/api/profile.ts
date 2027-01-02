import apiClient from './client'
import type {
  PersonalSecurityLogItem,
  ProfileOverview,
  ProfileUsageAnalytics,
  UserInfo,
} from '@/types'

export async function fetchProfileOverview(): Promise<ProfileOverview> {
  const { data } = await apiClient.get<ProfileOverview>('/auth/profile/overview')
  return data
}

export async function fetchProfileUsage(days = 30): Promise<ProfileUsageAnalytics> {
  const { data } = await apiClient.get<ProfileUsageAnalytics>('/auth/profile/usage', {
    params: { days },
  })
  return data
}

export async function fetchProfileSecurityLogs(params?: {
  limit?: number
  action?: string
}): Promise<PersonalSecurityLogItem[]> {
  const { data } = await apiClient.get<PersonalSecurityLogItem[]>('/auth/profile/security-logs', {
    params: {
      limit: params?.limit ?? 30,
      action: params?.action ?? '',
    },
  })
  return Array.isArray(data) ? data : []
}

export async function changePasswordApi(payload: {
  current_password: string
  new_password: string
  revoke_other_sessions?: boolean
}): Promise<{
  status: string
  password_updated_at: string
  revoked_other_sessions: number
}> {
  const { data } = await apiClient.post<{
    status: string
    password_updated_at: string
    revoked_other_sessions: number
  }>('/auth/password', payload)
  return data
}

export async function deleteAvatarApi(): Promise<UserInfo> {
  const { data } = await apiClient.delete<UserInfo>('/auth/avatar')
  return data
}

export async function exportPersonalDataApi(): Promise<Blob> {
  const { data } = await apiClient.post<Blob>('/auth/profile/export', null, {
    responseType: 'blob',
  })
  return data
}

export async function clearAllUserMemoriesApi(): Promise<{
  status: string
  deleted_count: number
}> {
  const { data } = await apiClient.delete<{ status: string; deleted_count: number }>(
    '/chat/memories',
  )
  return data
}
