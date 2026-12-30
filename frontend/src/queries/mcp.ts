import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchMcpServerDetail, fetchMcpSummary, listMcpServers } from '@/api/mcp'

export const MCP_SERVERS_QUERY_KEY = ['mcp-servers'] as const
export const MCP_SUMMARY_QUERY_KEY = ['mcp-summary'] as const
export const MCP_DETAIL_QUERY_KEY = ['mcp-server-detail'] as const

export function useMcpServersQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: MCP_SERVERS_QUERY_KEY,
    query: listMcpServers,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useMcpSummaryQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: MCP_SUMMARY_QUERY_KEY,
    query: fetchMcpSummary,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useMcpServerDetailQuery(
  serverId: MaybeRefOrGetter<string | null>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...MCP_DETAIL_QUERY_KEY, toValue(serverId) ?? ''],
    query: () => {
      const id = toValue(serverId)
      if (!id) throw new Error('Missing server id')
      return fetchMcpServerDetail(id)
    },
    enabled: computed(() => Boolean(toValue(serverId)) && toValue(enabled)),
    staleTime: 5_000,
  })
}

export function useInvalidateMcpServers() {
  const queryCache = useQueryCache()
  return async () => {
    await Promise.all([
      queryCache.invalidateQueries({ key: MCP_SERVERS_QUERY_KEY }),
      queryCache.invalidateQueries({ key: MCP_SUMMARY_QUERY_KEY }),
      queryCache.invalidateQueries({ key: MCP_DETAIL_QUERY_KEY }),
    ])
  }
}
