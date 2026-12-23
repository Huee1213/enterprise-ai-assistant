import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery } from '@pinia/colada'
import { fetchDashboardOverview } from '@/api/audit'

export const DASHBOARD_OVERVIEW_QUERY_KEY = ['dashboard-overview'] as const

export function useDashboardOverviewQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: DASHBOARD_OVERVIEW_QUERY_KEY,
    query: fetchDashboardOverview,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}
