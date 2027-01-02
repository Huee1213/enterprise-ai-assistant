import apiClient from './client'
import type { PublicLoginConfig, UserPreferences, UserSessionItem } from '@/types'

export async function fetchPublicLoginConfig(): Promise<PublicLoginConfig> {
  const { data } = await apiClient.get<PublicLoginConfig>('/auth/public-config')
  return data
}

export async function fetchPreferences(): Promise<UserPreferences> {
  const { data } = await apiClient.get<{ preferences?: UserPreferences }>('/auth/preferences')
  return data.preferences || {}
}

export async function updatePreferencesApi(
  preferences: Partial<UserPreferences>,
): Promise<UserPreferences> {
  const { data } = await apiClient.put<{ preferences?: UserPreferences }>('/auth/preferences', {
    preferences,
  })
  return data.preferences || {}
}

export async function fetchUserSessions(): Promise<UserSessionItem[]> {
  const { data } = await apiClient.get<UserSessionItem[]>('/auth/sessions')
  return Array.isArray(data) ? data : []
}

export async function revokeUserSession(
  sessionId: string,
): Promise<{ status: string; session_id: string; revoked_active?: boolean }> {
  const { data } = await apiClient.delete<{
    status: string
    session_id: string
    revoked_active?: boolean
  }>(`/auth/sessions/${sessionId}`)
  return data
}

export async function revokeOtherSessions(): Promise<{ status: string; revoked_count: number }> {
  const { data } = await apiClient.post<{ status: string; revoked_count: number }>(
    '/auth/sessions/revoke-others',
  )
  return data
}
