import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listDocuments } from '@/api/documents'
import { fetchEmbeddingStatus } from '@/api/agentConfig'

export const DOCUMENTS_QUERY_KEY = ['documents'] as const
export const EMBEDDING_STATUS_QUERY_KEY = ['embedding-status'] as const

export function useDocumentsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: DOCUMENTS_QUERY_KEY,
    query: listDocuments,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useEmbeddingStatusQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: EMBEDDING_STATUS_QUERY_KEY,
    query: fetchEmbeddingStatus,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useInvalidateDocuments() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: DOCUMENTS_QUERY_KEY })
}
