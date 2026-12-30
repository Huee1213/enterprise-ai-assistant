import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import {
  getPrompt,
  getPromptDetail,
  getPromptsMeta,
  listPrompts,
  listPromptsWithSummary,
  type PromptListParams,
} from '@/api/prompts'

export const PROMPTS_QUERY_KEY = ['prompts'] as const
export const PROMPTS_META_QUERY_KEY = ['prompts', 'meta'] as const

export function usePromptsMetaQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: PROMPTS_META_QUERY_KEY,
    query: getPromptsMeta,
    enabled: computed(() => toValue(enabled)),
    staleTime: 60_000,
  })
}

export function usePromptsListQuery(
  params?: MaybeRefOrGetter<PromptListParams>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...PROMPTS_QUERY_KEY, 'list', toValue(params) ?? {}],
    query: () => listPromptsWithSummary(toValue(params)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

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

export function usePromptDetailMetricsQuery(
  promptId: MaybeRefOrGetter<string>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [...PROMPTS_QUERY_KEY, 'detail', toValue(promptId)],
    query: () => getPromptDetail(toValue(promptId)),
    enabled: computed(() => toValue(enabled) && Boolean(toValue(promptId))),
    staleTime: 10_000,
  })
}

export function useInvalidatePrompts() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: PROMPTS_QUERY_KEY })
}
