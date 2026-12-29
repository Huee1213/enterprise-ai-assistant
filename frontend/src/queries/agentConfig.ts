import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchAgentConfig, fetchConfigAudit, fetchLocalEmbeddingModels } from '@/api/agentConfig'
import { EMBEDDING_STATUS_QUERY_KEY } from './documents'

export const AGENT_CONFIG_QUERY_KEY = ['agent-config'] as const
export const LOCAL_EMBED_MODELS_QUERY_KEY = ['local-embedding-models'] as const
export const CONFIG_AUDIT_QUERY_KEY = ['agent-config-audit'] as const

export function useAgentConfigQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: AGENT_CONFIG_QUERY_KEY,
    query: fetchAgentConfig,
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useLocalEmbeddingModelsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: LOCAL_EMBED_MODELS_QUERY_KEY,
    query: fetchLocalEmbeddingModels,
    enabled: computed(() => toValue(enabled)),
    staleTime: 30_000,
  })
}

export function useConfigAuditQuery(enabled: MaybeRefOrGetter<boolean> = true, limit = 15) {
  return useQuery({
    key: CONFIG_AUDIT_QUERY_KEY,
    query: () => fetchConfigAudit(limit),
    enabled: computed(() => toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useInvalidateAgentConfig() {
  const queryCache = useQueryCache()
  return () =>
    Promise.all([
      queryCache.invalidateQueries({ key: AGENT_CONFIG_QUERY_KEY }),
      queryCache.invalidateQueries({ key: EMBEDDING_STATUS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: LOCAL_EMBED_MODELS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: CONFIG_AUDIT_QUERY_KEY }),
    ])
}
