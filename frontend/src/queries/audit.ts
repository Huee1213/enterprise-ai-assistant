import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchAuditLogs, fetchDashboardOverview, fetchTraces, fetchUsageStats } from '@/api/audit'

export const DASHBOARD_OVERVIEW_QUERY_KEY = ['dashboard-overview'] as const
export const USAGE_STATS_QUERY_KEY = ['usage-stats'] as const
export const TRACES_QUERY_KEY = ['audit-traces'] as const
export const AUDIT_LOGS_QUERY_KEY = ['audit-logs'] as const

export function useDashboardOverviewQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: DASHBOARD_OVERVIEW_QUERY_KEY,
    query: fetchDashboardOverview,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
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

export interface TraceQueryParams {
  page: number
  page_size: number
  q: string
  status: string
  model: string
}

export function useTracesQuery(
  params: MaybeRefOrGetter<TraceQueryParams>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => {
      const p = toValue(params)
      return [...TRACES_QUERY_KEY, p.page, p.page_size, p.q, p.status, p.model]
    },
    query: () => fetchTraces(toValue(params)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export interface AuditLogQueryParams {
  page: number
  page_size: number
  action: string
  username: string
  resource_type: string
}

export function useAuditLogsQuery(
  params: MaybeRefOrGetter<AuditLogQueryParams>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => {
      const p = toValue(params)
      return [...AUDIT_LOGS_QUERY_KEY, p.page, p.page_size, p.action, p.username, p.resource_type]
    },
    query: () => fetchAuditLogs(toValue(params)),
    enabled: computed(() => toValue(enabled)),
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
    ])
}
