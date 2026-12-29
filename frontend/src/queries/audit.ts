import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import {
  fetchAuditLogDetail,
  fetchAuditLogs,
  fetchDashboardOverview,
  fetchTelemetryMeta,
  fetchTraceDetail,
  fetchTraces,
  fetchUsageStats,
  type AuditLogListParams,
  type TraceListParams,
} from '@/api/audit'

export const DASHBOARD_OVERVIEW_QUERY_KEY = ['dashboard-overview'] as const
export const USAGE_STATS_QUERY_KEY = ['usage-stats'] as const
export const TELEMETRY_META_QUERY_KEY = ['telemetry-meta'] as const
export const TRACES_QUERY_KEY = ['audit-traces'] as const
export const TRACE_DETAIL_QUERY_KEY = ['audit-trace-detail'] as const
export const AUDIT_LOGS_QUERY_KEY = ['audit-logs'] as const
export const AUDIT_LOG_DETAIL_QUERY_KEY = ['audit-log-detail'] as const

export function useDashboardOverviewQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: DASHBOARD_OVERVIEW_QUERY_KEY,
    query: fetchDashboardOverview,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useTelemetryMetaQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: TELEMETRY_META_QUERY_KEY,
    query: fetchTelemetryMeta,
    enabled: computed(() => toValue(enabled)),
    staleTime: 30_000,
  })
}

export function useUsageStatsQuery(
  days: MaybeRefOrGetter<number> = 14,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...USAGE_STATS_QUERY_KEY, toValue(days)],
    query: () => fetchUsageStats(toValue(days)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export type TraceQueryParams = TraceListParams

export function useTracesQuery(
  params: MaybeRefOrGetter<TraceQueryParams>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => {
      const p = toValue(params)
      return [
        ...TRACES_QUERY_KEY,
        p.page ?? 1,
        p.page_size ?? 20,
        p.q || '',
        p.status || '',
        p.mode || '',
        p.model || '',
        p.username || '',
        p.api_key_id || '',
        p.source || '',
        p.conversation_id || '',
        p.request_id || '',
        p.days ?? 0,
        p.min_latency_ms ?? 0,
        p.has_tools === undefined ? '' : String(p.has_tools),
        p.sort_by || 'created_at',
        p.sort_order || 'desc',
      ]
    },
    query: () => fetchTraces(toValue(params)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useTraceDetailQuery(
  traceId: MaybeRefOrGetter<string | null>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...TRACE_DETAIL_QUERY_KEY, toValue(traceId) || ''],
    query: () => {
      const id = toValue(traceId)
      if (!id) throw new Error('Missing traceId')
      return fetchTraceDetail(id)
    },
    enabled: computed(() => Boolean(toValue(enabled) && toValue(traceId))),
    staleTime: 5_000,
  })
}

export type AuditLogQueryParams = AuditLogListParams

export function useAuditLogsQuery(
  params: MaybeRefOrGetter<AuditLogQueryParams>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => {
      const p = toValue(params)
      return [
        ...AUDIT_LOGS_QUERY_KEY,
        p.page ?? 1,
        p.page_size ?? 20,
        p.q || '',
        p.action || '',
        p.username || '',
        p.resource_type || '',
        p.category || '',
        p.risk || '',
        p.ip_address || '',
        p.request_id || '',
        p.days ?? 0,
      ]
    },
    query: () => fetchAuditLogs(toValue(params)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useAuditLogDetailQuery(
  logId: MaybeRefOrGetter<number | null>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...AUDIT_LOG_DETAIL_QUERY_KEY, toValue(logId) ?? 0],
    query: () => {
      const id = toValue(logId)
      if (!id) throw new Error('Missing logId')
      return fetchAuditLogDetail(id)
    },
    enabled: computed(() => Boolean(toValue(enabled) && toValue(logId))),
    staleTime: 5_000,
  })
}

export function useInvalidateTelemetry() {
  const queryCache = useQueryCache()
  return () =>
    Promise.all([
      queryCache.invalidateQueries({ key: USAGE_STATS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: TRACES_QUERY_KEY }),
      queryCache.invalidateQueries({ key: AUDIT_LOGS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: TELEMETRY_META_QUERY_KEY }),
    ])
}
