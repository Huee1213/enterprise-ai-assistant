import apiClient from './client'
import type { WorkspaceItem, WorkspacesPayload } from '@/types'

export async function fetchWorkspaces(): Promise<WorkspacesPayload> {
  const { data } = await apiClient.get<WorkspacesPayload>('/workspaces')
  return data
}

export async function createWorkspace(payload: {
  name: string
  slug?: string
  monthly_token_quota?: number
  sso_conflict_enabled?: boolean
  hitl_enforced?: boolean
}): Promise<WorkspaceItem> {
  const { data } = await apiClient.post<WorkspaceItem>('/workspaces', payload)
  return data
}

export async function setActiveWorkspace(
  workspaceId: string,
): Promise<{ active_workspace_id: string; workspace: WorkspaceItem }> {
  const { data } = await apiClient.post<{
    active_workspace_id: string
    workspace: WorkspaceItem
  }>('/workspaces/active', { workspace_id: workspaceId })
  return data
}

export async function updateWorkspaceSettings(
  workspaceId: string,
  payload: Partial<
    Pick<
      WorkspaceItem,
      | 'name'
      | 'is_default'
      | 'monthly_token_quota'
      | 'sso_conflict_enabled'
      | 'fernet_mask_enabled'
      | 'hitl_enforced'
    >
  >,
): Promise<WorkspaceItem> {
  const { data } = await apiClient.put<WorkspaceItem>(
    `/workspaces/${workspaceId}/settings`,
    payload,
  )
  return data
}

export async function deleteWorkspace(workspaceId: string): Promise<void> {
  await apiClient.delete(`/workspaces/${workspaceId}`)
}
