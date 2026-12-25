import apiClient from './client'
import { consumeSSEStream } from './sse'
import type { KBMember, KnowledgeBase, RetrievalHit } from '@/types'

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

export async function listKnowledgeBases(adminView = false): Promise<KnowledgeBase[]> {
  const { data } = await apiClient.get<KnowledgeBase[]>('/knowledge/bases', {
    params: adminView ? { admin_view: true } : undefined,
  })
  return data
}

export async function createKnowledgeBase(payload: {
  name: string
  description?: string
  visibility: 'public' | 'department' | 'private' | 'restricted'
  chunk_size: number
  chunk_overlap: number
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
    chunk_size?: number
    chunk_overlap?: number
  },
): Promise<KnowledgeBase> {
  const { data } = await apiClient.put<KnowledgeBase>(`/knowledge/bases/${kbId}`, payload)
  return data
}

export async function deleteKnowledgeBase(kbId: string): Promise<void> {
  await apiClient.delete(`/knowledge/bases/${kbId}`)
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

export async function testRetrieval(payload: {
  query: string
  kb_ids?: string[]
  mode?: 'hybrid' | 'vector' | 'keyword'
  top_k?: number
  use_rerank?: boolean
}): Promise<RetrievalHit[]> {
  const { data } = await apiClient.post<RetrievalHit[]>('/knowledge/retrieve-test', payload)
  return data
}
