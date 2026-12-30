import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  ChunkPreviewResponse,
  ChunkStrategy,
  KbBindings,
  KBMember,
  KbMemberCandidate,
  KnowledgeBase,
  KnowledgeSummary,
  RetrievalHit,
  RetrievalTestResult,
  RetrieveToEvalResult,
  StorageDiagnostics,
} from '@/types'

export interface DocumentProgressEvent {
  event: 'progress' | 'done' | 'error'
  data: {
    doc_id: string
    status: string
    progress: number
    error_message?: string
    chunk_count?: number
  }
}

export interface RetrieveTestPayload {
  query: string
  kb_ids?: string[]
  doc_ids?: string[]
  mode?: 'hybrid' | 'vector' | 'keyword'
  top_k?: number
  use_rerank?: boolean
  score_threshold?: number
  rrf_vector_weight?: number
  rrf_keyword_weight?: number
}

export async function fetchKnowledgeSummary(): Promise<KnowledgeSummary> {
  const { data } = await apiClient.get<KnowledgeSummary>('/knowledge/summary')
  return data
}

export async function listKbDepartments(): Promise<string[]> {
  const { data } = await apiClient.get<{ items: string[] }>('/knowledge/departments')
  return data.items ?? []
}

export async function listKbMemberCandidates(q = ''): Promise<KbMemberCandidate[]> {
  const { data } = await apiClient.get<{ items: KbMemberCandidate[] }>(
    '/knowledge/member-candidates',
    { params: q ? { q } : undefined },
  )
  return data.items ?? []
}

export async function fetchStorageDiagnostics(): Promise<StorageDiagnostics> {
  const { data } = await apiClient.get<StorageDiagnostics>('/knowledge/storage/diagnostics')
  return data
}

export async function cleanupOrphanFiles(): Promise<{
  deleted_count: number
  freed_bytes: number
  deleted_keys: string[]
}> {
  const { data } = await apiClient.post<{
    deleted_count: number
    freed_bytes: number
    deleted_keys: string[]
  }>('/knowledge/storage/cleanup-orphans')
  return data
}

export async function previewChunks(payload: {
  content: string
  strategy: ChunkStrategy
  chunk_size: number
  chunk_overlap: number
  custom_separator?: string
  is_markdown?: boolean
}): Promise<ChunkPreviewResponse> {
  const { data } = await apiClient.post<ChunkPreviewResponse>('/knowledge/chunk-preview', payload)
  return data
}

export async function listKnowledgeBases(
  adminView = false,
  includeArchived?: boolean,
): Promise<KnowledgeBase[]> {
  const params: Record<string, boolean> = {}
  if (adminView) params.admin_view = true
  if (includeArchived !== undefined) params.include_archived = includeArchived
  const { data } = await apiClient.get<KnowledgeBase[]>('/knowledge/bases', {
    params: Object.keys(params).length ? params : undefined,
  })
  return data
}

export async function createKnowledgeBase(payload: {
  name: string
  description?: string
  visibility: 'public' | 'department' | 'private' | 'restricted'
  allowed_departments?: string[]
  chunk_size: number
  chunk_overlap: number
  chunk_strategy?: ChunkStrategy
  custom_separator?: string
  storage_quota_mb?: number | null
  tags?: string[]
}): Promise<KnowledgeBase> {
  const { data } = await apiClient.post<KnowledgeBase>('/knowledge/bases', payload)
  return data
}

export async function updateKnowledgeBase(
  kbId: string,
  payload: {
    name?: string
    description?: string
    visibility?: 'public' | 'department' | 'private' | 'restricted'
    allowed_departments?: string[]
    chunk_size?: number
    chunk_overlap?: number
    chunk_strategy?: ChunkStrategy
    custom_separator?: string
    storage_quota_mb?: number | null
    tags?: string[]
    is_archived?: boolean
  },
): Promise<KnowledgeBase> {
  const { data } = await apiClient.put<KnowledgeBase>(`/knowledge/bases/${kbId}`, payload)
  return data
}

export async function getKbBindings(kbId: string): Promise<KbBindings> {
  const { data } = await apiClient.get<KbBindings>(`/knowledge/bases/${kbId}/bindings`)
  return data
}

export async function deleteKnowledgeBase(
  kbId: string,
  force = false,
): Promise<{ status: string; detached_bindings?: number }> {
  const { data } = await apiClient.delete<{ status: string; detached_bindings?: number }>(
    `/knowledge/bases/${kbId}`,
    { params: force ? { force: true } : undefined },
  )
  return data
}

export async function reindexKnowledgeBase(
  kbId: string,
  payload: { mode: 'reembed' | 'rechunk'; preserve_manual_chunks?: boolean },
): Promise<{ status: string; job_id: string; kb_id: string; mode: string }> {
  const { data } = await apiClient.post<{
    status: string
    job_id: string
    kb_id: string
    mode: string
  }>(`/knowledge/bases/${kbId}/reindex`, payload)
  return data
}

export async function listKbMembers(kbId: string): Promise<KBMember[]> {
  const { data } = await apiClient.get<KBMember[]>(`/knowledge/bases/${kbId}/members`)
  return data
}

export async function updateKbMembers(
  kbId: string,
  members: { user_id: string; role: 'viewer' | 'editor' | 'owner' }[],
): Promise<KBMember[]> {
  const { data } = await apiClient.put<KBMember[]>(`/knowledge/bases/${kbId}/members`, {
    members,
  })
  return data
}

export async function retryDocument(docId: string): Promise<void> {
  await apiClient.post(`/knowledge/documents/${docId}/retry`)
}

export function subscribeDocumentEvents(
  docId: string,
  onEvent: (ev: DocumentProgressEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return consumeSSEStream<DocumentProgressEvent>(
    `/api/v1/knowledge/documents/${docId}/events`,
    undefined,
    { method: 'GET', onEvent, signal },
  )
}

export async function testRetrieval(payload: RetrieveTestPayload): Promise<RetrievalHit[]> {
  const { data } = await apiClient.post<RetrievalHit[]>('/knowledge/retrieve-test', payload)
  return data
}

export async function testRetrievalDetailed(
  payload: RetrieveTestPayload,
): Promise<RetrievalTestResult> {
  const t0 = performance.now()
  const resp = await apiClient.post<RetrievalHit[]>('/knowledge/retrieve-test', payload)
  const rawLatency = resp.headers?.['x-retrieval-latency-ms']
  const rawMode = resp.headers?.['x-retrieval-mode']
  const parsedLatency = Number(rawLatency)
  return {
    hits: Array.isArray(resp.data) ? resp.data : [],
    latencyMs:
      Number.isFinite(parsedLatency) && parsedLatency >= 0
        ? parsedLatency
        : Math.round(performance.now() - t0),
    mode: typeof rawMode === 'string' && rawMode ? rawMode : payload.mode || 'hybrid',
  }
}

export async function saveRetrievalToEval(payload: {
  dataset_id: string | null
  new_dataset_name: string
  category: string
  query: string
  expected: string
  context_hint: string
  kb_ids: string[]
  tags?: string[]
}): Promise<RetrieveToEvalResult> {
  const { data } = await apiClient.post<RetrieveToEvalResult>(
    '/knowledge/retrieve-to-eval',
    payload,
  )
  return data
}
