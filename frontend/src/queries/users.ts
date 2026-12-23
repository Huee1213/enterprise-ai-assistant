import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listUsers, fetchPermissionsCatalog } from '@/api/users'

export const USERS_QUERY_KEY = ['users'] as const
export const PERMISSIONS_QUERY_KEY = ['permissions-catalog'] as const

export function useUsersQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: USERS_QUERY_KEY,
    query: listUsers,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function usePermissionsCatalogQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: PERMISSIONS_QUERY_KEY,
    query: fetchPermissionsCatalog,
    enabled: computed(() => toValue(enabled)),
    staleTime: 5 * 60_000,
  })
}

export function useInvalidateUsers() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: USERS_QUERY_KEY })
}
