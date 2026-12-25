import apiClient from './client'
import type { AgentProfile } from '@/types'

export type AgentProfilePayload = Omit<AgentProfile, 'id' | 'created_at' | 'updated_at'>

export async function listAgentProfiles(): Promise<AgentProfile[]> {
  const { data } = await apiClient.get<{ items: AgentProfile[] }>('/agents')
  return data.items || []
}

export async function createAgentProfile(
  payload: Partial<AgentProfilePayload> & { name: string },
): Promise<AgentProfile> {
  const { data } = await apiClient.post<AgentProfile>('/agents', payload)
  return data
}

export async function updateAgentProfile(
  agentId: string,
  payload: Partial<AgentProfilePayload>,
): Promise<AgentProfile> {
  const { data } = await apiClient.put<AgentProfile>(`/agents/${agentId}`, payload)
  return data
}

export async function deleteAgentProfile(agentId: string): Promise<void> {
  await apiClient.delete(`/agents/${agentId}`)
}
