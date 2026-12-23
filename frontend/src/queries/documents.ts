import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listDocuments } from '@/api/documents'
import { listKnowledgeBases } from '@/api/knowledge'
import { fetchEmbeddingStatus } from '@/api/agentConfig'

export const DOCUMENTS_QUERY_KEY = ['documents'] as const
export const KNOWLEDGE_BASES_QUERY_KEY = ['knowledge-bases'] as const
export const EMBEDDING_STATUS_QUERY_KEY = ['embedding-status'] as const

export function useDocumentsQuery(
  enabled: MaybeRefOrGetter<boolean> = true,
  kbId?: MaybeRefOrGetter<string | undefined>,
) {
  return useQuery({
    key: () =>
      kbId && toValue(kbId)
        ? [...DOCUMENTS_QUERY_KEY, toValue(kbId) as string]
        : DOCUMENTS_QUERY_KEY,
    query: () => listDocuments(kbId ? toValue(kbId) : undefined),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useKnowledgeBasesQuery(
  adminView: MaybeRefOrGetter<boolean> = false,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...KNOWLEDGE_BASES_QUERY_KEY, toValue(adminView) ? 'admin' : 'user'],
    query: () => listKnowledgeBases(toValue(adminView)),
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

export function useInvalidateKnowledgeBases() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: KNOWLEDGE_BASES_QUERY_KEY })
}
