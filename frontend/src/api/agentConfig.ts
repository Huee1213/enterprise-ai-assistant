import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  AgentConfigMap,
  AgentConfigResponse,
  EmbeddingStatus,
  EmbeddingStreamEvent,
  ModelItem,
} from '@/types'

export async function fetchAgentConfig(): Promise<AgentConfigResponse> {
  const { data } = await apiClient.get<AgentConfigResponse>('/agent/config')
  return { config: data.config || {}, defaults: data.defaults || {}, sections: data.sections }
}

export async function updateAgentConfig(config: AgentConfigMap): Promise<void> {
  await apiClient.put('/agent/config', { config })
}

export async function resetAgentConfig(section?: string): Promise<AgentConfigResponse> {
  const { data } = await apiClient.post<AgentConfigResponse>(
    '/agent/config/reset',
    section ? { section } : {},
  )
  return { config: data.config || {}, defaults: data.defaults || {}, sections: data.sections }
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
