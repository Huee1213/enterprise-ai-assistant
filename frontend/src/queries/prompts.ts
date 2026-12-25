import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import { getPrompt, listPrompts } from '@/api/prompts'

export const PROMPTS_QUERY_KEY = ['prompts'] as const

export function usePromptsQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: PROMPTS_QUERY_KEY,
    query: listPrompts,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function usePromptDetailQuery(
  promptId: MaybeRefOrGetter<string>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...PROMPTS_QUERY_KEY, toValue(promptId)],
    query: () => getPrompt(toValue(promptId)),
    enabled: computed(() => toValue(enabled) && Boolean(toValue(promptId))),
    staleTime: 5_000,
  })
}

export function useInvalidatePrompts() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: PROMPTS_QUERY_KEY })
}
