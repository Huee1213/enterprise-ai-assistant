import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  AgentConfigMap,
  AgentConfigResponse,
  ConfigAuditItem,
  EmbeddingStatus,
  EmbeddingStreamEvent,
  LlmTestResult,
  ModelItem,
} from '@/types'

function normalizeConfigResponse(data: AgentConfigResponse): AgentConfigResponse {
  return {
    config: data.config || {},
    defaults: data.defaults || {},
    sections: data.sections,
    overridden_keys: data.overridden_keys || [],
    updated_at: data.updated_at ?? null,
    updated_by: data.updated_by ?? null,
    runtime_info: data.runtime_info,
  }
}

export async function fetchAgentConfig(): Promise<AgentConfigResponse> {
  const { data } = await apiClient.get<AgentConfigResponse>('/agent/config')
  return normalizeConfigResponse(data)
}

export async function updateAgentConfig(config: AgentConfigMap): Promise<AgentConfigResponse> {
  const { data } = await apiClient.put<AgentConfigResponse>('/agent/config', { config })
  return normalizeConfigResponse(data)
}

export async function resetAgentConfig(section?: string): Promise<AgentConfigResponse> {
  const { data } = await apiClient.post<AgentConfigResponse>(
    '/agent/config/reset',
    section ? { section } : {},
  )
  return normalizeConfigResponse(data)
}

export async function testLlmConnection(payload: {
  provider?: string
  model?: string
  api_key?: string
  api_base?: string
  temperature?: number
  max_tokens?: number
}): Promise<LlmTestResult> {
  const { data } = await apiClient.post<LlmTestResult>('/agent/config/test-llm', payload)
  return data
}

export async function fetchConfigAudit(limit = 15): Promise<ConfigAuditItem[]> {
  const { data } = await apiClient.get<{ items?: ConfigAuditItem[] }>('/agent/config/audit', {
    params: { limit },
  })
  return Array.isArray(data.items) ? data.items : []
}

export async function fetchRemoteModels(payload: {
  provider: string
  api_key: string
  api_base: string
  type?: 'text' | 'embedding'
}): Promise<ModelItem[]> {
  const { data } = await apiClient.post<{ models?: ModelItem[] }>(
    '/agent/config/fetch-models',
    payload,
  )
  return data.models || []
}

export async function fetchLocalEmbeddingModels(): Promise<ModelItem[]> {
  const { data } = await apiClient.get<{ models?: ModelItem[] }>('/agent/config/embedding/models')
  return data.models || []
}

export async function fetchEmbeddingStatus(): Promise<EmbeddingStatus> {
  const { data } = await apiClient.get<EmbeddingStatus>('/agent/config/embedding/status')
  return data
}

export async function deleteLocalEmbeddingModel(
  model: string,
): Promise<{ removed?: boolean; still_ready?: boolean }> {
  const { data } = await apiClient.post<{ removed?: boolean; still_ready?: boolean }>(
    '/agent/config/embedding/delete',
    { model },
  )
  return data
}

export function prepareLocalEmbeddingStream(
  payload: { model: string; provider?: string; download_provider?: string },
  onEvent: (ev: EmbeddingStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return consumeSSEStream<EmbeddingStreamEvent>(
    '/api/v1/agent/config/embedding/prepare',
    {
      model: payload.model,
      download_provider: payload.download_provider ?? payload.provider,
    },
    { signal, onEvent },
  )
}

export function applyLocalEmbeddingStream(
  onEvent: (ev: EmbeddingStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return consumeSSEStream<EmbeddingStreamEvent>(
    '/api/v1/agent/config/embedding/apply',
    {},
    { signal, onEvent },
  )
}
