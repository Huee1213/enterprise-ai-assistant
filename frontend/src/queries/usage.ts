import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchModelPricing, fetchQuotaGovernance, fetchUsageAnalytics } from '@/api/usage'
import type { UsageAnalyticsParams } from '@/types'
import { USAGE_STATS_QUERY_KEY } from './audit'
import { WORKSPACES_QUERY_KEY } from './workspaces'

export const USAGE_ANALYTICS_QUERY_KEY = ['usage-analytics'] as const
export const USAGE_QUOTAS_QUERY_KEY = ['usage-quotas'] as const
export const USAGE_PRICING_QUERY_KEY = ['usage-pricing'] as const

export function useUsageAnalyticsQuery(
  params: MaybeRefOrGetter<UsageAnalyticsParams>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => {
      const p = toValue(params)
      return [
        ...USAGE_ANALYTICS_QUERY_KEY,
        p.days ?? 14,
        p.start_date || '',
        p.end_date || '',
        p.model || '',
        p.mode || '',
        p.source || '',
        p.department || '',
        p.username || '',
      ]
    },
    query: () => fetchUsageAnalytics(toValue(params)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useQuotaGovernanceQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: USAGE_QUOTAS_QUERY_KEY,
    query: fetchQuotaGovernance,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useModelPricingQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: USAGE_PRICING_QUERY_KEY,
    query: fetchModelPricing,
    enabled: computed(() => toValue(enabled)),
    staleTime: 15_000,
  })
}

export function useInvalidateUsage() {
  const queryCache = useQueryCache()
  return () =>
    Promise.all([
      queryCache.invalidateQueries({ key: USAGE_ANALYTICS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: USAGE_QUOTAS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: USAGE_PRICING_QUERY_KEY }),
      queryCache.invalidateQueries({ key: USAGE_STATS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: WORKSPACES_QUERY_KEY }),
    ])
}
