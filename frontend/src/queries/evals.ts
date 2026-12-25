import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listEvalDatasets, listEvalRuns } from '@/api/evals'

export const EVAL_DATASETS_QUERY_KEY = ['eval-datasets'] as const
export const EVAL_RUNS_QUERY_KEY = ['eval-runs'] as const

export function useEvalDatasetsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: EVAL_DATASETS_QUERY_KEY,
    query: listEvalDatasets,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useEvalRunsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: EVAL_RUNS_QUERY_KEY,
    query: listEvalRuns,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useInvalidateEvals() {
  const queryCache = useQueryCache()
  return () =>
    Promise.all([
      queryCache.invalidateQueries({ key: EVAL_DATASETS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: EVAL_RUNS_QUERY_KEY }),
    ])
}
