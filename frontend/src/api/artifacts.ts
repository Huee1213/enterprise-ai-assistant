import apiClient from './client'
import type { CanvasArtifact } from '@/types'

export async function listArtifacts(conversationId?: string): Promise<CanvasArtifact[]> {
  const params = conversationId ? { conversation_id: conversationId } : undefined
  const { data } = await apiClient.get<{ items: CanvasArtifact[] }>('/artifacts', { params })
  return data.items || []
}

export async function getArtifact(artifactId: string): Promise<CanvasArtifact> {
  const { data } = await apiClient.get<CanvasArtifact>(`/artifacts/${artifactId}`)
  return data
}

export async function createArtifact(payload: {
  title: string
  conversation_id?: string | null
  content_html?: string
  content_markdown?: string
  label?: string
}): Promise<CanvasArtifact> {
  const { data } = await apiClient.post<CanvasArtifact>('/artifacts', payload)
  return data
}

export async function updateArtifact(
  artifactId: string,
  updates: { title?: string; content_html?: string; content_markdown?: string },
): Promise<CanvasArtifact> {
  const { data } = await apiClient.put<CanvasArtifact>(`/artifacts/${artifactId}`, updates)
  return data
}

export async function deleteArtifact(artifactId: string): Promise<void> {
  await apiClient.delete(`/artifacts/${artifactId}`)
}

export async function saveArtifactVersion(
  artifactId: string,
  payload: { label?: string; content_html?: string; content_markdown?: string },
): Promise<CanvasArtifact> {
  const { data } = await apiClient.post<CanvasArtifact>(
    `/artifacts/${artifactId}/versions`,
    payload,
  )
  return data
}

export async function restoreArtifactVersion(
  artifactId: string,
  version: number,
): Promise<CanvasArtifact> {
  const { data } = await apiClient.post<CanvasArtifact>(
    `/artifacts/${artifactId}/versions/${version}/restore`,
  )
  return data
}

export async function exportArtifact(
  artifactId: string,
  fmt: 'md' | 'html' | 'docx',
  fallbackTitle: string,
): Promise<void> {
  const res = await apiClient.post<Blob>(`/artifacts/${artifactId}/export`, null, {
    params: { fmt },
    responseType: 'blob',
  })
  const ext = fmt === 'md' ? 'md' : fmt === 'html' ? 'html' : 'docx'
  const url = URL.createObjectURL(res.data)
  const a = document.createElement('a')
  a.href = url
  a.download = `${fallbackTitle || 'artifact'}.${ext}`
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export async function saveArtifactToKb(
  artifactId: string,
  kbId: string,
): Promise<{ document_id: string; kb_id: string; filename: string; status: string }> {
  const { data } = await apiClient.post<{
    document_id: string
    kb_id: string
    filename: string
    status: string
  }>(`/artifacts/${artifactId}/save-to-kb`, { kb_id: kbId })
  return data
}
