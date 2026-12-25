import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchWorkspaces } from '@/api/workspaces'

export const WORKSPACES_QUERY_KEY = ['workspaces'] as const

export function useWorkspacesQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: WORKSPACES_QUERY_KEY,
    query: fetchWorkspaces,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useInvalidateWorkspaces() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: WORKSPACES_QUERY_KEY })
}
