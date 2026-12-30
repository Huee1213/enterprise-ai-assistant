import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listDocuments, type ListDocumentsParams } from '@/api/documents'
import {
  fetchKnowledgeSummary,
  fetchStorageDiagnostics,
  listKbDepartments,
  listKbMemberCandidates,
  listKnowledgeBases,
} from '@/api/knowledge'
import { fetchEmbeddingStatus } from '@/api/agentConfig'

export const DOCUMENTS_QUERY_KEY = ['documents'] as const
export const KNOWLEDGE_BASES_QUERY_KEY = ['knowledge-bases'] as const
export const KNOWLEDGE_SUMMARY_QUERY_KEY = ['knowledge-summary'] as const
export const STORAGE_DIAGNOSTICS_QUERY_KEY = ['storage-diagnostics'] as const
export const KB_DEPARTMENTS_QUERY_KEY = ['kb-departments'] as const
export const KB_MEMBER_CANDIDATES_QUERY_KEY = ['kb-member-candidates'] as const
export const EMBEDDING_STATUS_QUERY_KEY = ['embedding-status'] as const

export function useDocumentsQuery(
  enabled: MaybeRefOrGetter<boolean> = true,
  kbIdOrParams?: MaybeRefOrGetter<string | ListDocumentsParams | undefined>,
) {
  return useQuery({
    key: () => {
      const val = kbIdOrParams ? toValue(kbIdOrParams) : undefined
      if (!val) return DOCUMENTS_QUERY_KEY
      if (typeof val === 'string') return [...DOCUMENTS_QUERY_KEY, val]
      return [
        ...DOCUMENTS_QUERY_KEY,
        val.kb_id || '__all__',
        val.q || '',
        val.status || '',
        val.content_type || '',
        val.enabled === undefined ? 'all' : String(val.enabled),
        val.tag || '',
        val.sort_by || 'created_at',
        val.sort_order || 'desc',
      ]
    },
    query: () => listDocuments(kbIdOrParams ? toValue(kbIdOrParams) : undefined),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useKnowledgeBasesQuery(
  adminView: MaybeRefOrGetter<boolean> = false,
  enabled: MaybeRefOrGetter<boolean> = true,
  includeArchived?: MaybeRefOrGetter<boolean | undefined>,
) {
  return useQuery({
    key: () => [
      ...KNOWLEDGE_BASES_QUERY_KEY,
      toValue(adminView) ? 'admin' : 'user',
      includeArchived !== undefined ? String(toValue(includeArchived)) : 'default',
    ],
    query: () =>
      listKnowledgeBases(
        toValue(adminView),
        includeArchived !== undefined ? toValue(includeArchived) : undefined,
      ),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useKnowledgeSummaryQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: KNOWLEDGE_SUMMARY_QUERY_KEY,
    query: fetchKnowledgeSummary,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useStorageDiagnosticsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: STORAGE_DIAGNOSTICS_QUERY_KEY,
    query: fetchStorageDiagnostics,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useKbDepartmentsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: KB_DEPARTMENTS_QUERY_KEY,
    query: listKbDepartments,
    enabled: computed(() => toValue(enabled)),
    staleTime: 30_000,
  })
}

export function useKbMemberCandidatesQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: KB_MEMBER_CANDIDATES_QUERY_KEY,
    query: () => listKbMemberCandidates(''),
    enabled: computed(() => toValue(enabled)),
    staleTime: 30_000,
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

export function useInvalidateKnowledgeSummary() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: KNOWLEDGE_SUMMARY_QUERY_KEY })
}

export function useInvalidateStorageDiagnostics() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: STORAGE_DIAGNOSTICS_QUERY_KEY })
}
