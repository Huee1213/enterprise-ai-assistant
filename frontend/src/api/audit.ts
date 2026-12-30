import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  AuditCleanupPayload,
  AuditCleanupResponse,
  AuditLogDetailResponse,
  AuditLogsPageResponse,
  DashboardOverview,
  LlmUsageLogItem,
  PaginatedResponse,
  TelemetryMetaResponse,
  TelemetrySSEEvent,
  TraceDetailResponse,
  TracesPageResponse,
  TraceToEvalCasePayload,
  TraceToEvalCaseResponse,
  UsageStatsResponse,
} from '@/types'

export interface AuditLogListParams {
  page?: number
  page_size?: number
  q?: string
  action?: string
  username?: string
  resource_type?: string
  category?: string
  risk?: string
  ip_address?: string
  request_id?: string
  days?: number
  start_time?: string
  end_time?: string
}

export interface TraceListParams {
  page?: number
  page_size?: number
  q?: string
  status?: string
  mode?: string
  model?: string
  username?: string
  api_key_id?: string
  source?: string
  conversation_id?: string
  agent_id?: string
  prompt_id?: string
  request_id?: string
  days?: number
  start_time?: string
  end_time?: string
  min_latency_ms?: number
  has_tools?: boolean
  sort_by?: string
  sort_order?: string
}

export async function fetchDashboardOverview(): Promise<DashboardOverview> {
  const { data } = await apiClient.get<DashboardOverview>('/audit/overview')
  return data
}

export async function fetchTelemetryMeta(): Promise<TelemetryMetaResponse> {
  const { data } = await apiClient.get<TelemetryMetaResponse>('/audit/meta')
  return data
}

export async function fetchAuditLogs(params: AuditLogListParams): Promise<AuditLogsPageResponse> {
  const { data } = await apiClient.get<AuditLogsPageResponse>('/audit/logs', {
    params,
  })
  return data
}

export async function fetchAuditLogDetail(logId: number): Promise<AuditLogDetailResponse> {
  const { data } = await apiClient.get<AuditLogDetailResponse>(`/audit/logs/${logId}`)
  return data
}

export async function exportAuditLogsFile(
  params: Omit<AuditLogListParams, 'page' | 'page_size'> & { fmt: 'csv' | 'jsonl' },
): Promise<{ blob: Blob; filename: string }> {
  const resp = await apiClient.get<Blob>('/audit/logs/export', {
    params,
    responseType: 'blob',
  })
  const cd = String(resp.headers['content-disposition'] || '')
  const match = cd.match(/filename="?([^"]+)"?/)
  const filename = match?.[1] || `audit_logs.${params.fmt}`
  return { blob: resp.data, filename }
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

export async function fetchUsageStats(days = 14): Promise<UsageStatsResponse> {
  const { data } = await apiClient.get<UsageStatsResponse>('/audit/usage/stats', {
    params: { days },
  })
  return data
}

export async function fetchTraces(params: TraceListParams): Promise<TracesPageResponse> {
  const { data } = await apiClient.get<TracesPageResponse>('/audit/traces', {
    params,
  })
  return data
}

export async function fetchTraceDetail(traceId: string): Promise<TraceDetailResponse> {
  const { data } = await apiClient.get<TraceDetailResponse>(`/audit/traces/${traceId}`)
  return data
}

export async function exportTracesFile(
  params: Omit<TraceListParams, 'page' | 'page_size' | 'sort_by' | 'sort_order'> & {
    fmt: 'csv' | 'jsonl'
  },
): Promise<{ blob: Blob; filename: string }> {
  const resp = await apiClient.get<Blob>('/audit/traces/export', {
    params,
    responseType: 'blob',
  })
  const cd = String(resp.headers['content-disposition'] || '')
  const match = cd.match(/filename="?([^"]+)"?/)
  const filename = match?.[1] || `traces.${params.fmt}`
  return { blob: resp.data, filename }
}

export async function convertTraceToEvalCase(
  traceId: string,
  payload: TraceToEvalCasePayload,
): Promise<TraceToEvalCaseResponse> {
  const { data } = await apiClient.post<TraceToEvalCaseResponse>(
    `/audit/traces/${traceId}/to-eval-case`,
    payload,
  )
  return data
}

export async function cleanupTelemetryLogs(
  payload: AuditCleanupPayload,
): Promise<AuditCleanupResponse> {
  const { data } = await apiClient.post<AuditCleanupResponse>('/audit/cleanup', payload)
  return data
}

export function consumeTelemetryEvents(
  onEvent: (ev: TelemetrySSEEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return consumeSSEStream<TelemetrySSEEvent>('/api/v1/audit/events', undefined, {
    method: 'GET',
    signal,
    onEvent,
  })
}
