import { toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { fetchChatMeta, fetchSuggestions, fetchUserMemories } from '@/api/chat'

export const CHAT_SUGGESTIONS_QUERY_KEY = ['chat-suggestions'] as const
export const CHAT_META_QUERY_KEY = ['chat-meta'] as const
export const USER_MEMORIES_QUERY_KEY = ['user-memories'] as const

export function useChatSuggestionsQuery(kbIds?: MaybeRefOrGetter<string[] | undefined>) {
  return useQuery({
    key: () => {
      const ids = toValue(kbIds) ?? []
      return ids.length
        ? [...CHAT_SUGGESTIONS_QUERY_KEY, ids.join(',')]
        : [...CHAT_SUGGESTIONS_QUERY_KEY]
    },
    query: () => fetchSuggestions(toValue(kbIds)),
    staleTime: 60_000,
  })
}

export function useChatMetaQuery() {
  return useQuery({
    key: CHAT_META_QUERY_KEY,
    query: fetchChatMeta,
    staleTime: 60_000,
  })
}

export function useUserMemoriesQuery(
  q?: MaybeRefOrGetter<string>,
  enabled?: MaybeRefOrGetter<boolean>,
) {
  return useQuery({
    key: () => [...USER_MEMORIES_QUERY_KEY, (toValue(q) ?? '').trim()],
    query: () => fetchUserMemories(toValue(q) ?? ''),
    enabled: () => (enabled === undefined ? true : Boolean(toValue(enabled))),
    staleTime: 15_000,
  })
}

export function useInvalidateUserMemories() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: USER_MEMORIES_QUERY_KEY })
}
