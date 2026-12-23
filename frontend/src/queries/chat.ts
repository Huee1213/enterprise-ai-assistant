import { useQuery } from '@pinia/colada'
import { fetchSuggestions } from '@/api/chat'

export const CHAT_SUGGESTIONS_QUERY_KEY = ['chat-suggestions'] as const

export function useChatSuggestionsQuery() {
  return useQuery({
    key: CHAT_SUGGESTIONS_QUERY_KEY,
    query: fetchSuggestions,
    staleTime: 60_000,
  })
}
