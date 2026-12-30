import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  AgentDetailResponse,
  AgentImportResponse,
  AgentListParams,
  AgentListResponse,
  AgentMetaResponse,
  AgentPlaygroundRequest,
  AgentPlaygroundResumeRequest,
  AgentProfile,
  AgentPublishResponse,
  AgentVersionItem,
  SSEEvent,
} from '@/types'

export type AgentProfilePayload = Partial<
  Omit<
    AgentProfile,
    | 'id'
    | 'created_at'
    | 'updated_at'
    | 'kb_names'
    | 'mcp_names'
    | 'visibility_label'
    | 'status_label'
    | 'version_count'
    | 'calls_7d'
    | 'tokens_7d'
    | 'avg_latency_ms_7d'
  >
>

export async function listAgentProfilesPayload(
  params?: AgentListParams,
): Promise<AgentListResponse> {
  const { data } = await apiClient.get<AgentListResponse>('/agents', { params })
  return {
    items: data.items || [],
    summary: data.summary,
  }
}

export async function listAgentProfiles(params?: AgentListParams): Promise<AgentProfile[]> {
  const payload = await listAgentProfilesPayload(params)
  return payload.items
}

export async function getAgentsMeta(): Promise<AgentMetaResponse> {
  const { data } = await apiClient.get<AgentMetaResponse>('/agents/meta')
  return data
}

export async function getAgentDetail(agentId: string): Promise<AgentDetailResponse> {
  const { data } = await apiClient.get<AgentDetailResponse>(`/agents/${agentId}`)
  return data
}

export async function createAgentProfile(
  payload: AgentProfilePayload & { name: string },
): Promise<AgentProfile> {
  const { data } = await apiClient.post<AgentProfile>('/agents', payload)
  return data
}

export async function updateAgentProfile(
  agentId: string,
  payload: AgentProfilePayload,
): Promise<AgentProfile> {
  const { data } = await apiClient.put<AgentProfile>(`/agents/${agentId}`, payload)
  return data
}

export async function publishAgentProfile(
  agentId: string,
  payload: { note?: string; updates?: AgentProfilePayload },
): Promise<AgentPublishResponse> {
  const { data } = await apiClient.post<AgentPublishResponse>(`/agents/${agentId}/publish`, payload)
  return data
}

export async function setAgentStatus(
  agentId: string,
  status: 'active' | 'disabled',
): Promise<AgentProfile> {
  const { data } = await apiClient.post<AgentProfile>(`/agents/${agentId}/status`, { status })
  return data
}

export async function setDefaultAgent(agentId: string): Promise<AgentProfile> {
  const { data } = await apiClient.post<AgentProfile>(`/agents/${agentId}/set-default`)
  return data
}

export async function cloneAgentProfile(agentId: string): Promise<AgentProfile> {
  const { data } = await apiClient.post<AgentProfile>(`/agents/${agentId}/clone`)
  return data
}

export async function listAgentVersions(agentId: string): Promise<AgentVersionItem[]> {
  const { data } = await apiClient.get<{ items: AgentVersionItem[] }>(`/agents/${agentId}/versions`)
  return data.items || []
}

export async function rollbackAgentVersion(
  agentId: string,
  version: number,
): Promise<AgentPublishResponse> {
  const { data } = await apiClient.post<AgentPublishResponse>(
    `/agents/${agentId}/versions/${version}/rollback`,
  )
  return data
}

export async function exportAgentProfile(agentId: string): Promise<Record<string, unknown>> {
  const { data } = await apiClient.get<Record<string, unknown>>(`/agents/${agentId}/export`)
  return data
}

export async function importAgentProfile(
  payload: Record<string, unknown>,
): Promise<AgentImportResponse> {
  const { data } = await apiClient.post<AgentImportResponse>('/agents/import', { payload })
  return data
}

export async function deleteAgentProfile(agentId: string): Promise<void> {
  await apiClient.delete(`/agents/${agentId}`)
}

function wirePlaygroundSSE(
  url: string,
  body: unknown,
  onEvent: (event: SSEEvent) => void,
  onError: (error: Error) => void,
  onComplete: () => void,
  onAbort?: () => void,
): AbortController {
  const controller = new AbortController()
  consumeSSEStream<SSEEvent>(url, body, {
    signal: controller.signal,
    onEvent: (parsed) => onEvent({ event: parsed.event, data: parsed.data }),
  })
    .then(() => onComplete())
    .catch((err: unknown) => {
      if (
        (err instanceof DOMException && err.name === 'AbortError') ||
        (err instanceof Error && err.name === 'AbortError')
      ) {
        onAbort?.()
        return
      }
      onError(err instanceof Error ? err : new Error(String(err)))
    })
  return controller
}

export function streamAgentPlayground(
  agentId: string,
  request: AgentPlaygroundRequest,
  onEvent: (event: SSEEvent) => void,
  onError: (error: Error) => void,
  onComplete: () => void,
  onAbort?: () => void,
): AbortController {
  return wirePlaygroundSSE(
    `/api/v1/agents/${agentId}/playground/stream`,
    request,
    onEvent,
    onError,
    onComplete,
    onAbort,
  )
}

export function resumeAgentPlayground(
  agentId: string,
  request: AgentPlaygroundResumeRequest,
  onEvent: (event: SSEEvent) => void,
  onError: (error: Error) => void,
  onComplete: () => void,
  onAbort?: () => void,
): AbortController {
  return wirePlaygroundSSE(
    `/api/v1/agents/${agentId}/playground/resume`,
    request,
    onEvent,
    onError,
    onComplete,
    onAbort,
  )
}
