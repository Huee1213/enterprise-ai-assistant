import apiClient from './client'
import type {
  McpBatchTestResponse,
  McpDraftTestPayload,
  McpServer,
  McpServerDetailResponse,
  McpServerPayload,
  McpSummaryResponse,
  McpTestResult,
  McpToolInvokeResponse,
} from '@/types'

export async function listMcpServers(): Promise<McpServer[]> {
  const { data } = await apiClient.get<McpServer[]>('/mcp/servers')
  return data
}

export async function fetchMcpSummary(): Promise<McpSummaryResponse> {
  const { data } = await apiClient.get<McpSummaryResponse>('/mcp/summary')
  return data
}

export async function fetchMcpServerDetail(serverId: string): Promise<McpServerDetailResponse> {
  const { data } = await apiClient.get<McpServerDetailResponse>(`/mcp/servers/${serverId}/detail`)
  return data
}

export async function createMcpServer(payload: McpServerPayload): Promise<McpServer> {
  const { data } = await apiClient.post<McpServer>('/mcp/servers', payload)
  return data
}

export async function updateMcpServer(
  serverId: string,
  payload: Partial<McpServerPayload>,
): Promise<McpServer> {
  const { data } = await apiClient.put<McpServer>(`/mcp/servers/${serverId}`, payload)
  return data
}

export async function deleteMcpServer(serverId: string): Promise<void> {
  await apiClient.delete(`/mcp/servers/${serverId}`)
}

export async function testMcpServer(serverId: string): Promise<McpTestResult> {
  const { data } = await apiClient.post<McpTestResult>(`/mcp/servers/${serverId}/test`)
  return data
}

export async function testMcpDraft(payload: McpDraftTestPayload): Promise<McpTestResult> {
  const { data } = await apiClient.post<McpTestResult>('/mcp/servers/test-draft', payload)
  return data
}

export async function testAllMcpServers(enabledOnly = false): Promise<McpBatchTestResponse> {
  const { data } = await apiClient.post<McpBatchTestResponse>('/mcp/servers/test-all', {
    enabled_only: enabledOnly,
  })
  return data
}

export async function invokeMcpTool(
  serverId: string,
  toolName: string,
  args: Record<string, unknown>,
): Promise<McpToolInvokeResponse> {
  const { data } = await apiClient.post<McpToolInvokeResponse>(
    `/mcp/servers/${encodeURIComponent(serverId)}/tools/${encodeURIComponent(toolName)}/invoke`,
    { arguments: args },
  )
  return data
}
