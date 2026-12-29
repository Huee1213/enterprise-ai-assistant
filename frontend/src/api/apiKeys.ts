import apiClient from './client'
import type {
  ApiKeyCreatePayload,
  ApiKeyDetailResponse,
  ApiKeyItem,
  ApiKeyRotateResponse,
  ApiKeyScopesResponse,
  ApiKeysPageResponse,
  ApiKeyUpdatePayload,
  ApiKeyVerifyResponse,
} from '@/types'

export interface ListApiKeysParams {
  q?: string
  status?: string
  owner_type?: string
  scope?: string
  page?: number
  page_size?: number
}

// ── Scope Metadata ────────────────────────────────────────────────────────

export async function fetchApiKeyScopes(): Promise<ApiKeyScopesResponse> {
  const { data } = await apiClient.get<ApiKeyScopesResponse>('/api-keys/scopes')
  return data
}

// ── Admin Global Governance Endpoints ─────────────────────────────────────

export async function listApiKeysPage(
  params: ListApiKeysParams = {},
): Promise<ApiKeysPageResponse> {
  const { data } = await apiClient.get<ApiKeysPageResponse>('/api-keys', { params })
  return data
}

export async function listApiKeys(): Promise<ApiKeyItem[]> {
  const data = await listApiKeysPage({ page: 1, page_size: 100 })
  return data.items || []
}

export async function fetchApiKeyDetail(keyId: string, days = 14): Promise<ApiKeyDetailResponse> {
  const { data } = await apiClient.get<ApiKeyDetailResponse>(`/api-keys/${keyId}`, {
    params: { days },
  })
  return data
}

export async function createApiKey(payload: ApiKeyCreatePayload): Promise<ApiKeyItem> {
  const { data } = await apiClient.post<ApiKeyItem>('/api-keys', payload)
  return data
}

export async function updateApiKey(
  keyId: string,
  payload: ApiKeyUpdatePayload,
): Promise<ApiKeyItem> {
  const { data } = await apiClient.put<ApiKeyItem>(`/api-keys/${keyId}`, payload)
  return data
}

export async function toggleApiKey(keyId: string, enabled: boolean): Promise<ApiKeyItem> {
  const { data } = await apiClient.post<ApiKeyItem>(`/api-keys/${keyId}/toggle`, { enabled })
  return data
}

export async function rotateApiKey(
  keyId: string,
  payload: { grace_period_hours: number; new_name?: string },
): Promise<ApiKeyRotateResponse> {
  const { data } = await apiClient.post<ApiKeyRotateResponse>(`/api-keys/${keyId}/rotate`, payload)
  return data
}

export async function revokeApiKey(keyId: string): Promise<ApiKeyItem> {
  const { data } = await apiClient.post<ApiKeyItem>(`/api-keys/${keyId}/revoke`)
  return data
}

export async function batchRevokeApiKeys(
  ids: string[],
): Promise<{ revoked_count: number; ids: string[] }> {
  const { data } = await apiClient.post<{ revoked_count: number; ids: string[] }>(
    '/api-keys/batch-revoke',
    { ids },
  )
  return data
}

export async function deleteApiKey(keyId: string): Promise<void> {
  await apiClient.delete(`/api-keys/${keyId}`)
}

export async function batchDeleteApiKeys(
  ids: string[],
): Promise<{ deleted_count: number; ids: string[] }> {
  const { data } = await apiClient.post<{ deleted_count: number; ids: string[] }>(
    '/api-keys/batch-delete',
    { ids },
  )
  return data
}

export async function verifyApiKey(keyId: string, rawKey = ''): Promise<ApiKeyVerifyResponse> {
  const { data } = await apiClient.post<ApiKeyVerifyResponse>(`/api-keys/${keyId}/verify`, {
    raw_key: rawKey,
  })
  return data
}

// ── Personal Self-Service Endpoints ───────────────────────────────────────

export async function listMyApiKeysPage(
  params: ListApiKeysParams = {},
): Promise<ApiKeysPageResponse> {
  const { data } = await apiClient.get<ApiKeysPageResponse>('/api-keys/my', { params })
  return data
}

export async function fetchMyApiKeyDetail(keyId: string, days = 14): Promise<ApiKeyDetailResponse> {
  const { data } = await apiClient.get<ApiKeyDetailResponse>(`/api-keys/my/${keyId}`, {
    params: { days },
  })
  return data
}

export async function createMyApiKey(payload: ApiKeyCreatePayload): Promise<ApiKeyItem> {
  const { data } = await apiClient.post<ApiKeyItem>('/api-keys/my', payload)
  return data
}

export async function updateMyApiKey(
  keyId: string,
  payload: ApiKeyUpdatePayload,
): Promise<ApiKeyItem> {
  const { data } = await apiClient.put<ApiKeyItem>(`/api-keys/my/${keyId}`, payload)
  return data
}

export async function toggleMyApiKey(keyId: string, enabled: boolean): Promise<ApiKeyItem> {
  const { data } = await apiClient.post<ApiKeyItem>(`/api-keys/my/${keyId}/toggle`, { enabled })
  return data
}

export async function rotateMyApiKey(
  keyId: string,
  payload: { grace_period_hours: number; new_name?: string },
): Promise<ApiKeyRotateResponse> {
  const { data } = await apiClient.post<ApiKeyRotateResponse>(
    `/api-keys/my/${keyId}/rotate`,
    payload,
  )
  return data
}

export async function revokeMyApiKey(keyId: string): Promise<ApiKeyItem> {
  const { data } = await apiClient.post<ApiKeyItem>(`/api-keys/my/${keyId}/revoke`)
  return data
}

export async function deleteMyApiKey(keyId: string): Promise<void> {
  await apiClient.delete(`/api-keys/my/${keyId}`)
}

export async function verifyMyApiKey(keyId: string, rawKey = ''): Promise<ApiKeyVerifyResponse> {
  const { data } = await apiClient.post<ApiKeyVerifyResponse>(`/api-keys/my/${keyId}/verify`, {
    raw_key: rawKey,
  })
  return data
}
