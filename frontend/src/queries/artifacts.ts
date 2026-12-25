import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listArtifacts } from '@/api/artifacts'

export const ARTIFACTS_QUERY_KEY = ['artifacts'] as const

export function useArtifactsQuery(
  conversationId: MaybeRefOrGetter<string | null | undefined>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...ARTIFACTS_QUERY_KEY, toValue(conversationId) || 'all'],
    query: () => listArtifacts(toValue(conversationId) || undefined),
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useInvalidateArtifacts() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: ARTIFACTS_QUERY_KEY })
}
