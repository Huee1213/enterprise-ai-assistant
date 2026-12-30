import apiClient from './client'
import type { ConversationFolder, FolderDeleteMode, FolderUpsertPayload } from '@/types'

export interface DeleteFolderResult {
  status: string
  mode: FolderDeleteMode
  affected_conversations: number
  target_folder_id: string | null
}

export async function listFolders(): Promise<ConversationFolder[]> {
  const { data } = await apiClient.get<{ items: ConversationFolder[] }>('/folders')
  return data.items || []
}

export async function createFolder(
  payload: FolderUpsertPayload | string,
  sortOrder?: number,
): Promise<ConversationFolder> {
  const body: FolderUpsertPayload =
    typeof payload === 'string'
      ? { name: payload, ...(sortOrder !== undefined ? { sort_order: sortOrder } : {}) }
      : payload
  const { data } = await apiClient.post<ConversationFolder>('/folders', body)
  return data
}

export async function updateFolder(
  folderId: string,
  updates: Partial<FolderUpsertPayload>,
): Promise<ConversationFolder> {
  const { data } = await apiClient.put<ConversationFolder>(`/folders/${folderId}`, updates)
  return data
}

export async function reorderFolders(folderIds: string[]): Promise<ConversationFolder[]> {
  const { data } = await apiClient.post<{ items: ConversationFolder[] }>('/folders/reorder', {
    folder_ids: folderIds,
  })
  return data.items || []
}

export async function deleteFolder(
  folderId: string,
  opts?: { mode?: FolderDeleteMode; target_folder_id?: string | null },
): Promise<DeleteFolderResult> {
  const params: Record<string, string> = {}
  if (opts?.mode) params.mode = opts.mode
  if (opts?.target_folder_id) params.target_folder_id = opts.target_folder_id
  const { data } = await apiClient.delete<DeleteFolderResult>(`/folders/${folderId}`, { params })
  return data
}
