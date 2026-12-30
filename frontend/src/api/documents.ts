import apiClient from './client'
import type {
  BulkUploadResponse,
  DocumentChunk,
  DocumentChunksPage,
  DocumentDetail,
  DocumentInfo,
  DuplicatePolicy,
  UploadResponse,
} from '@/types'

export interface ListDocumentsParams {
  kb_id?: string
  q?: string
  status?: string
  content_type?: string
  enabled?: boolean
  tag?: string
  sort_by?: string
  sort_order?: 'asc' | 'desc'
}

export async function uploadDocument(
  file: File,
  onUploadProgress?: (percent: number) => void,
  kbId?: string,
  duplicatePolicy: DuplicatePolicy = 'keep_both',
): Promise<UploadResponse> {
  if (!kbId) {
    throw new Error('请先选择目标知识库')
  }
  const formData = new FormData()
  formData.append('file', file)
  formData.append('duplicate_policy', duplicatePolicy)
  const { data } = await apiClient.post<DocumentInfo>(
    `/knowledge/bases/${kbId}/documents/upload`,
    formData,
    {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 300000,
      onUploadProgress: (ev) => {
        if (onUploadProgress && ev.total) {
          onUploadProgress(Math.min(100, Math.round((ev.loaded / ev.total) * 100)))
        }
      },
    },
  )
  return {
    id: data.id,
    filename: data.filename,
    status: data.duplicate_action || data.status || 'accepted',
    message: data.error_message || '',
  }
}

export async function uploadDocumentsBulk(
  files: File[],
  onUploadProgress?: (percent: number) => void,
  kbId?: string,
  duplicatePolicy: DuplicatePolicy = 'skip',
): Promise<BulkUploadResponse & { skipped?: number }> {
  if (!kbId) {
    throw new Error('请先选择目标知识库')
  }
  const formData = new FormData()
  for (const f of files) {
    formData.append('files', f, f.name)
  }
  formData.append('duplicate_policy', duplicatePolicy)
  const { data } = await apiClient.post<BulkUploadResponse & { skipped?: number }>(
    `/knowledge/bases/${kbId}/documents/upload-bulk`,
    formData,
    {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 300000,
      onUploadProgress: (ev) => {
        if (onUploadProgress && ev.total) {
          onUploadProgress(Math.min(100, Math.round((ev.loaded / ev.total) * 100)))
        }
      },
    },
  )
  return data
}

export async function createTextDocument(
  kbId: string,
  payload: { title: string; content: string; format: 'md' | 'txt'; tags?: string[] },
): Promise<DocumentInfo> {
  const { data } = await apiClient.post<DocumentInfo>(
    `/knowledge/bases/${kbId}/documents/text`,
    payload,
  )
  return data
}

export async function listDocuments(
  kbIdOrParams?: string | ListDocumentsParams,
): Promise<DocumentInfo[]> {
  let params: ListDocumentsParams | undefined
  if (typeof kbIdOrParams === 'string') {
    params = kbIdOrParams ? { kb_id: kbIdOrParams } : undefined
  } else if (kbIdOrParams) {
    params = { ...kbIdOrParams }
    if (!params.kb_id) delete params.kb_id
    if (!params.q) delete params.q
    if (!params.status) delete params.status
    if (!params.content_type) delete params.content_type
    if (!params.tag) delete params.tag
    if (params.enabled === undefined) delete params.enabled
  }
  const { data } = await apiClient.get<DocumentInfo[]>('/knowledge/documents', { params })
  return data
}

export async function getDocumentDetail(id: string): Promise<DocumentDetail> {
  const { data } = await apiClient.get<DocumentDetail>(`/knowledge/documents/${id}`)
  return data
}

export async function updateDocument(
  id: string,
  payload: { filename?: string; is_enabled?: boolean; tags?: string[] },
): Promise<DocumentInfo> {
  const { data } = await apiClient.patch<DocumentInfo>(`/knowledge/documents/${id}`, payload)
  return data
}

export async function replaceDocumentFile(id: string, file: File): Promise<DocumentInfo> {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await apiClient.post<DocumentInfo>(
    `/knowledge/documents/${id}/replace`,
    formData,
    {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 300000,
    },
  )
  return data
}

export async function fetchDocumentBlob(id: string): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(`/knowledge/documents/${id}/file`, {
    responseType: 'blob',
    timeout: 120000,
  })
  return data
}

export async function fetchDocumentArrayBuffer(id: string): Promise<ArrayBuffer> {
  const { data } = await apiClient.get<ArrayBuffer>(`/knowledge/documents/${id}/file`, {
    responseType: 'arraybuffer',
    timeout: 120000,
  })
  return data
}

export async function deleteDocument(id: string): Promise<void> {
  await apiClient.delete(`/knowledge/documents/${id}`)
}

export async function batchDeleteDocuments(ids: string[]): Promise<{ deleted: number }> {
  const { data } = await apiClient.post<{ status: string; deleted: number }>(
    '/knowledge/documents/batch-delete',
    { ids },
  )
  return data
}

export async function batchActionDocuments(payload: {
  ids: string[]
  action: 'enable' | 'disable' | 'retry' | 'delete' | 'move'
  target_kb_id?: string
}): Promise<{ status: string; action: string; affected: number; skipped: number }> {
  const { data } = await apiClient.post<{
    status: string
    action: string
    affected: number
    skipped: number
  }>('/knowledge/documents/batch-action', payload)
  return data
}

export async function listDocumentChunks(
  docId: string,
  params?: {
    q?: string
    enabled?: boolean
    edited?: boolean
    page?: number
    page_size?: number
  },
): Promise<DocumentChunksPage> {
  const { data } = await apiClient.get<DocumentChunksPage>(`/knowledge/documents/${docId}/chunks`, {
    params,
  })
  return data
}

export async function createDocumentChunk(
  docId: string,
  payload: { content: string; metadata?: Record<string, unknown>; is_enabled?: boolean },
): Promise<DocumentChunk> {
  const { data } = await apiClient.post<DocumentChunk>(
    `/knowledge/documents/${docId}/chunks`,
    payload,
  )
  return data
}

export async function updateDocumentChunk(
  docId: string,
  chunkId: string,
  payload: { content?: string; metadata?: Record<string, unknown>; is_enabled?: boolean },
): Promise<DocumentChunk> {
  const { data } = await apiClient.put<DocumentChunk>(
    `/knowledge/documents/${docId}/chunks/${chunkId}`,
    payload,
  )
  return data
}

export async function deleteDocumentChunk(docId: string, chunkId: string): Promise<void> {
  await apiClient.delete(`/knowledge/documents/${docId}/chunks/${chunkId}`)
}
