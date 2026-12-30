import apiClient from './client'
import type {
  CostRecalculatePayload,
  CostRecalculateResponse,
  ModelPricingResponse,
  QuotaGovernanceResponse,
  UsageAnalyticsParams,
  UsageStatsResponse,
  WorkspaceItem,
} from '@/types'

export type UsageExportScope =
  'summary' | 'daily' | 'models' | 'departments' | 'members' | 'api_keys'

export interface WorkspaceQuotaUpdatePayload {
  workspace_id?: string
  monthly_token_quota?: number
  monthly_budget_usd?: number | null
  clear_monthly_budget_usd?: boolean
  quota_enforce?: boolean
  quota_alert_threshold?: number
}

export interface DepartmentQuotaUpsertPayload {
  department: string
  monthly_token_quota?: number | null
  clear_monthly_token_quota?: boolean
  monthly_budget_usd?: number | null
  clear_monthly_budget_usd?: boolean
  quota_enforce?: boolean
  alert_threshold?: number
  note?: string
}

export interface ModelPricingUpsertPayload {
  model_pattern: string
  display_name?: string
  provider?: string
  input_price_per_m: number
  output_price_per_m: number
  enabled?: boolean
}

export async function fetchUsageAnalytics(
  params: UsageAnalyticsParams = {},
): Promise<UsageStatsResponse> {
  const clean: Record<string, string | number> = {}
  if (params.days !== undefined) clean.days = params.days
  if (params.start_date) clean.start_date = params.start_date
  if (params.end_date) clean.end_date = params.end_date
  if (params.model) clean.model = params.model
  if (params.mode) clean.mode = params.mode
  if (params.source) clean.source = params.source
  if (params.department) clean.department = params.department
  if (params.username) clean.username = params.username
  const { data } = await apiClient.get<UsageStatsResponse>('/usage/analytics', { params: clean })
  return data
}

export async function fetchQuotaGovernance(): Promise<QuotaGovernanceResponse> {
  const { data } = await apiClient.get<QuotaGovernanceResponse>('/usage/quotas')
  return data
}

export async function updateWorkspaceQuota(
  payload: WorkspaceQuotaUpdatePayload,
): Promise<WorkspaceItem> {
  const { data } = await apiClient.put<WorkspaceItem>('/usage/quotas/workspace', payload)
  return data
}

export async function upsertDepartmentQuota(
  payload: DepartmentQuotaUpsertPayload,
): Promise<Record<string, unknown>> {
  const { data } = await apiClient.put<Record<string, unknown>>(
    '/usage/quotas/departments',
    payload,
  )
  return data
}

export async function deleteDepartmentQuota(department: string): Promise<void> {
  await apiClient.delete(`/usage/quotas/departments/${encodeURIComponent(department)}`)
}

export async function fetchModelPricing(): Promise<ModelPricingResponse> {
  const { data } = await apiClient.get<ModelPricingResponse>('/usage/pricing')
  return data
}

export async function upsertModelPricing(
  payload: ModelPricingUpsertPayload,
): Promise<Record<string, unknown>> {
  const { data } = await apiClient.put<Record<string, unknown>>('/usage/pricing', payload)
  return data
}

export async function deleteModelPricing(ruleId: string): Promise<void> {
  await apiClient.delete(`/usage/pricing/${encodeURIComponent(ruleId)}`)
}

export async function recalculateHistoricalCosts(
  payload: CostRecalculatePayload,
): Promise<CostRecalculateResponse> {
  const { data } = await apiClient.post<CostRecalculateResponse>(
    '/usage/pricing/recalculate',
    payload,
  )
  return data
}

export async function exportUsageReportFile(
  params: UsageAnalyticsParams & { scope: UsageExportScope; fmt: 'csv' | 'json' },
): Promise<{ blob: Blob; filename: string }> {
  const clean: Record<string, string | number> = {
    scope: params.scope,
    fmt: params.fmt,
  }
  if (params.days !== undefined) clean.days = params.days
  if (params.start_date) clean.start_date = params.start_date
  if (params.end_date) clean.end_date = params.end_date
  if (params.model) clean.model = params.model
  if (params.mode) clean.mode = params.mode
  if (params.source) clean.source = params.source
  if (params.department) clean.department = params.department
  if (params.username) clean.username = params.username

  const resp = await apiClient.get<Blob>('/usage/export', {
    params: clean,
    responseType: 'blob',
  })
  const cd = String(resp.headers['content-disposition'] || '')
  const match = cd.match(/filename="?([^"]+)"?/)
  const filename = match?.[1] || `usage_${params.scope}.${params.fmt}`
  return { blob: resp.data, filename }
}
