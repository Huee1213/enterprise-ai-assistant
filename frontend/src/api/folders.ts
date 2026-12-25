import apiClient from './client'
import type { ConversationFolder } from '@/types'

export async function listFolders(): Promise<ConversationFolder[]> {
  const { data } = await apiClient.get<{ items: ConversationFolder[] }>('/folders')
  return data.items || []
}

export async function createFolder(name: string, sortOrder = 0): Promise<ConversationFolder> {
  const { data } = await apiClient.post<ConversationFolder>('/folders', {
    name,
    sort_order: sortOrder,
  })
  return data
}

export async function updateFolder(
  folderId: string,
  updates: { name?: string; sort_order?: number },
): Promise<ConversationFolder> {
  const { data } = await apiClient.put<ConversationFolder>(`/folders/${folderId}`, updates)
  return data
}

export async function deleteFolder(folderId: string): Promise<void> {
  await apiClient.delete(`/folders/${folderId}`)
}
