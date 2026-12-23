import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchAgentConfig, fetchLocalEmbeddingModels } from '@/api/agentConfig'
import { EMBEDDING_STATUS_QUERY_KEY } from './documents'

export const AGENT_CONFIG_QUERY_KEY = ['agent-config'] as const
export const LOCAL_EMBED_MODELS_QUERY_KEY = ['local-embedding-models'] as const

export function useAgentConfigQuery() {
  return useQuery({
    key: AGENT_CONFIG_QUERY_KEY,
    query: fetchAgentConfig,
    staleTime: 5_000,
  })
}

export function useLocalEmbeddingModelsQuery() {
  return useQuery({
    key: LOCAL_EMBED_MODELS_QUERY_KEY,
    query: fetchLocalEmbeddingModels,
    staleTime: 30_000,
  })
}

export function useInvalidateAgentConfig() {
  const queryCache = useQueryCache()
  return () =>
    Promise.all([
      queryCache.invalidateQueries({ key: AGENT_CONFIG_QUERY_KEY }),
      queryCache.invalidateQueries({ key: EMBEDDING_STATUS_QUERY_KEY }),
    ])
}
