import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listFolders } from '@/api/folders'

export const FOLDERS_QUERY_KEY = ['folders'] as const

export function useFoldersQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: FOLDERS_QUERY_KEY,
    query: listFolders,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useInvalidateFolders() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: FOLDERS_QUERY_KEY })
}
