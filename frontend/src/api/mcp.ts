import apiClient from './client'
import type { McpServer, McpServerPayload, McpTestResult } from '@/types'

export async function listMcpServers(): Promise<McpServer[]> {
  const { data } = await apiClient.get<McpServer[]>('/mcp/servers')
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
