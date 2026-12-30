import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { getAgentsMeta, listAgentProfiles, listAgentProfilesPayload } from '@/api/agents'

export const AGENTS_QUERY_KEY = ['agent-profiles'] as const
export const AGENTS_META_QUERY_KEY = ['agent-profiles-meta'] as const

export function useAgentProfilesQuery(
  enabled: MaybeRefOrGetter<boolean> = true,
  scope: MaybeRefOrGetter<'auto' | 'manage' | 'available'> = 'auto',
) {
  return useQuery({
    key: computed(() => [...AGENTS_QUERY_KEY, toValue(scope)] as const),
    query: () => listAgentProfiles({ scope: toValue(scope) }),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useAgentManageQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: [...AGENTS_QUERY_KEY, 'manage-payload'] as const,
    query: () => listAgentProfilesPayload({ scope: 'manage' }),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useAgentsMetaQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: AGENTS_META_QUERY_KEY,
    query: getAgentsMeta,
    enabled: computed(() => toValue(enabled)),
    staleTime: 30_000,
  })
}

export function useInvalidateAgentProfiles() {
  const queryCache = useQueryCache()
  return async () => {
    await queryCache.invalidateQueries({ key: AGENTS_QUERY_KEY })
    await queryCache.invalidateQueries({ key: AGENTS_META_QUERY_KEY })
  }
}
