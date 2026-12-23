import apiClient from './client'
import type { BulkUploadResponse, DocumentDetail, DocumentInfo, UploadResponse } from '@/types'

export async function uploadDocument(
  file: File,
  onUploadProgress?: (percent: number) => void,
): Promise<UploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await apiClient.post<UploadResponse>('/documents/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000,
    onUploadProgress: (ev) => {
      if (onUploadProgress && ev.total) {
        onUploadProgress(Math.min(100, Math.round((ev.loaded / ev.total) * 100)))
      }
    },
  })
  return data
}

export async function uploadDocumentsBulk(
  files: File[],
  onUploadProgress?: (percent: number) => void,
): Promise<BulkUploadResponse> {
  const formData = new FormData()
  for (const f of files) {
    formData.append('files', f)
  }
  const { data } = await apiClient.post<BulkUploadResponse>('/documents/upload-bulk', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
    onUploadProgress: (ev) => {
      if (onUploadProgress && ev.total) {
        onUploadProgress(Math.min(100, Math.round((ev.loaded / ev.total) * 100)))
      }
    },
  })
  return data
}

export async function listDocuments(): Promise<DocumentInfo[]> {
  const { data } = await apiClient.get<DocumentInfo[]>('/documents/list')
  return data
}

export async function getDocumentDetail(id: string): Promise<DocumentDetail> {
  const { data } = await apiClient.get<DocumentDetail>(`/documents/${id}`)
  return data
}

export async function fetchDocumentBlob(id: string): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(`/documents/${id}/file`, {
    responseType: 'blob',
    timeout: 120000,
  })
  return data
}

export async function fetchDocumentArrayBuffer(id: string): Promise<ArrayBuffer> {
  const { data } = await apiClient.get<ArrayBuffer>(`/documents/${id}/file`, {
    responseType: 'arraybuffer',
    timeout: 120000,
  })
  return data
}

export async function deleteDocument(id: string): Promise<void> {
  await apiClient.delete(`/documents/${id}`)
}

export async function batchDeleteDocuments(ids: string[]): Promise<{ deleted: number }> {
  const { data } = await apiClient.post<{ status: string; deleted: number }>(
    '/documents/batch-delete',
    { ids },
  )
  return data
}
