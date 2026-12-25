import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listApiKeys } from '@/api/apiKeys'

export const API_KEYS_QUERY_KEY = ['api-keys'] as const

export function useApiKeysQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: API_KEYS_QUERY_KEY,
    query: listApiKeys,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useInvalidateApiKeys() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: API_KEYS_QUERY_KEY })
}
