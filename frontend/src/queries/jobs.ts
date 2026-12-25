import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listJobs } from '@/api/jobs'

export const JOBS_QUERY_KEY = ['background-jobs'] as const

export function useJobsQuery(
  status: MaybeRefOrGetter<string> = '',
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...JOBS_QUERY_KEY, toValue(status) || 'all'],
    query: () => listJobs(toValue(status) || ''),
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useInvalidateJobs() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: JOBS_QUERY_KEY })
}
