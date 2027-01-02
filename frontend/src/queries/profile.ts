import { toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchProfileOverview, fetchProfileSecurityLogs, fetchProfileUsage } from '@/api/profile'

export const PROFILE_OVERVIEW_KEY = ['profile', 'overview'] as const

export function useProfileOverviewQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: PROFILE_OVERVIEW_KEY,
    query: fetchProfileOverview,
    enabled: () => Boolean(toValue(enabled)),
    staleTime: 15_000,
  })
}

export function useProfileUsageQuery(
  days: MaybeRefOrGetter<number>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => ['profile', 'usage', Number(toValue(days)) || 30],
    query: () => fetchProfileUsage(Number(toValue(days)) || 30),
    enabled: () => Boolean(toValue(enabled)),
    staleTime: 15_000,
  })
}

export function useProfileSecurityLogsQuery(
  action: MaybeRefOrGetter<string> = '',
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => ['profile', 'security-logs', toValue(action) || ''],
    query: () => fetchProfileSecurityLogs({ limit: 40, action: toValue(action) || '' }),
    enabled: () => Boolean(toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useInvalidateProfile() {
  const cache = useQueryCache()
  return async () => {
    await cache.invalidateQueries({ key: ['profile'] })
  }
}
