import apiClient from './client'
import type { AuditLogItem, DashboardOverview, LlmUsageLogItem, PaginatedResponse } from '@/types'

export async function fetchDashboardOverview(): Promise<DashboardOverview> {
  const { data } = await apiClient.get<DashboardOverview>('/audit/overview')
  return data
}

export async function fetchAuditLogs(params: {
  page?: number
  page_size?: number
  action?: string
  username?: string
  resource_type?: string
}): Promise<PaginatedResponse<AuditLogItem>> {
  const { data } = await apiClient.get<PaginatedResponse<AuditLogItem>>('/audit/logs', {
    params,
  })
  return data
}

export async function fetchUsageLogs(params: {
  page?: number
  page_size?: number
  model?: string
  status?: string
  username?: string
}): Promise<PaginatedResponse<LlmUsageLogItem>> {
  const { data } = await apiClient.get<PaginatedResponse<LlmUsageLogItem>>('/audit/usage', {
    params,
  })
  return data
}
