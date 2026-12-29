import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchJobsPage, fetchWorkerDiagnostics, listJobs, type ListJobsParams } from '@/api/jobs'

export const JOBS_QUERY_KEY = ['background-jobs'] as const
export const JOBS_PAGE_QUERY_KEY = ['background-jobs-page'] as const
export const WORKER_DIAGNOSTICS_QUERY_KEY = ['worker-diagnostics'] as const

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

export function useJobsPageQuery(
  params: MaybeRefOrGetter<ListJobsParams>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => {
      const p = toValue(params)
      return [
        ...JOBS_PAGE_QUERY_KEY,
        p.status || 'all',
        p.job_type || 'all',
        p.q || '',
        p.page ?? 1,
        p.page_size ?? 20,
      ]
    },
    query: () => fetchJobsPage(toValue(params)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 3_000,
  })
}

export function useWorkerDiagnosticsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: WORKER_DIAGNOSTICS_QUERY_KEY,
    query: fetchWorkerDiagnostics,
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useInvalidateJobs() {
  const queryCache = useQueryCache()
  return () =>
    Promise.all([
      queryCache.invalidateQueries({ key: JOBS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: JOBS_PAGE_QUERY_KEY }),
      queryCache.invalidateQueries({ key: WORKER_DIAGNOSTICS_QUERY_KEY }),
    ])
}
