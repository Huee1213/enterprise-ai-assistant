import apiClient from './client'
import type { BulkUploadResponse, DocumentDetail, DocumentInfo, UploadResponse } from '@/types'

export async function uploadDocument(
  file: File,
  onUploadProgress?: (percent: number) => void,
  kbId?: string,
): Promise<UploadResponse> {
  if (!kbId) {
    throw new Error('请先选择目标知识库')
  }
  const formData = new FormData()
  formData.append('file', file)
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
    status: data.status || 'accepted',
    message: data.error_message || '',
  }
}

export async function uploadDocumentsBulk(
  files: File[],
  onUploadProgress?: (percent: number) => void,
  kbId?: string,
): Promise<BulkUploadResponse> {
  if (!kbId) {
    throw new Error('请先选择目标知识库')
  }
  const formData = new FormData()
  for (const f of files) {
    formData.append('files', f, f.name)
  }
  const { data } = await apiClient.post<BulkUploadResponse>(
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

export async function listDocuments(kbId?: string): Promise<DocumentInfo[]> {
  const { data } = await apiClient.get<DocumentInfo[]>('/knowledge/documents', {
    params: kbId ? { kb_id: kbId } : undefined,
  })
  return data
}

export async function getDocumentDetail(id: string): Promise<DocumentDetail> {
  const { data } = await apiClient.get<DocumentDetail>(`/knowledge/documents/${id}`)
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
