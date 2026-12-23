import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { listMcpServers } from '@/api/mcp'

export const MCP_SERVERS_QUERY_KEY = ['mcp-servers'] as const

export function useMcpServersQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: MCP_SERVERS_QUERY_KEY,
    query: listMcpServers,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useInvalidateMcpServers() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: MCP_SERVERS_QUERY_KEY })
}
