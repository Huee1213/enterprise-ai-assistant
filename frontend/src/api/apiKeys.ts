import apiClient from './client'
import type { ApiKeyItem } from '@/types'

export async function listApiKeys(): Promise<ApiKeyItem[]> {
  const { data } = await apiClient.get<{ items: ApiKeyItem[] }>('/api-keys')
  return data.items || []
}

export async function createApiKey(payload: {
  name: string
  scopes: string[]
  rate_limit_rpm?: number
  expires_at?: string | null
}): Promise<ApiKeyItem> {
  const { data } = await apiClient.post<ApiKeyItem>('/api-keys', payload)
  return data
}

export async function revokeApiKey(keyId: string): Promise<ApiKeyItem> {
  const { data } = await apiClient.post<ApiKeyItem>(`/api-keys/${keyId}/revoke`)
  return data
}

export async function deleteApiKey(keyId: string): Promise<void> {
  await apiClient.delete(`/api-keys/${keyId}`)
}
