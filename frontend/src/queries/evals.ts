import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { getEvalRun, listEvalDatasets, listEvalRuns } from '@/api/evals'

export const EVAL_DATASETS_QUERY_KEY = ['eval-datasets'] as const
export const EVAL_RUNS_QUERY_KEY = ['eval-runs'] as const
export const EVAL_RUN_DETAIL_QUERY_KEY = ['eval-run-detail'] as const

export function useEvalDatasetsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: EVAL_DATASETS_QUERY_KEY,
    query: () => listEvalDatasets(),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useEvalRunsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: EVAL_RUNS_QUERY_KEY,
    query: () => listEvalRuns(),
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useEvalRunDetailQuery(
  runId: MaybeRefOrGetter<string>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...EVAL_RUN_DETAIL_QUERY_KEY, toValue(runId) || 'none'],
    query: () => getEvalRun(toValue(runId)),
    enabled: computed(() => toValue(enabled) && Boolean(toValue(runId))),
    staleTime: 3_000,
  })
}

export function useInvalidateEvals() {
  const queryCache = useQueryCache()
  return () =>
    Promise.all([
      queryCache.invalidateQueries({ key: EVAL_DATASETS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: EVAL_RUNS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: EVAL_RUN_DETAIL_QUERY_KEY }),
    ])
}
