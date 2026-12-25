import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listAgentProfiles } from '@/api/agents'

export const AGENTS_QUERY_KEY = ['agent-profiles'] as const

export function useAgentProfilesQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: AGENTS_QUERY_KEY,
    query: listAgentProfiles,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useInvalidateAgentProfiles() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: AGENTS_QUERY_KEY })
}
