import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useQuery, useQueryCache } from '@pinia/colada'
import {
  fetchApiKeyDetail,
  fetchApiKeyScopes,
  fetchMyApiKeyDetail,
  listApiKeys,
  listApiKeysPage,
  listMyApiKeysPage,
  type ListApiKeysParams,
} from '@/api/apiKeys'

export const API_KEYS_QUERY_KEY = ['api-keys'] as const
export const API_KEY_SCOPES_QUERY_KEY = ['api-keys', 'scopes'] as const
export const MY_API_KEYS_QUERY_KEY = ['api-keys', 'my'] as const
export const API_KEY_DETAIL_QUERY_KEY = ['api-keys', 'detail'] as const

export function useApiKeyScopesQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: API_KEY_SCOPES_QUERY_KEY,
    query: fetchApiKeyScopes,
    enabled: computed(() => toValue(enabled)),
    staleTime: 60_000,
  })
}

export function useApiKeysQuery(enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    key: API_KEYS_QUERY_KEY,
    query: listApiKeys,
    enabled: computed(() => toValue(enabled)),
    staleTime: 10_000,
  })
}

export function useApiKeysPageQuery(
  params: MaybeRefOrGetter<ListApiKeysParams>,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => {
      const p = toValue(params)
      return [
        ...API_KEYS_QUERY_KEY,
        'page',
        p.q || '',
        p.status || '',
        p.owner_type || '',
        p.scope || '',
        p.page ?? 1,
        p.page_size ?? 20,
      ]
    },
    query: () => listApiKeysPage(toValue(params)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 8_000,
  })
}

export function useMyApiKeysQuery(
  params: MaybeRefOrGetter<ListApiKeysParams> = {},
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => {
      const p = toValue(params)
      return [
        ...MY_API_KEYS_QUERY_KEY,
        p.q || '',
        p.status || '',
        p.scope || '',
        p.page ?? 1,
        p.page_size ?? 20,
      ]
    },
    query: () => listMyApiKeysPage(toValue(params)),
    enabled: computed(() => toValue(enabled)),
    staleTime: 8_000,
  })
}

export function useApiKeyDetailQuery(
  keyId: MaybeRefOrGetter<string | null>,
  days: MaybeRefOrGetter<number> = 14,
  personalMode: MaybeRefOrGetter<boolean> = false,
  enabled: MaybeRefOrGetter<boolean> = true,
) {
  return useQuery({
    key: () => [
      ...API_KEY_DETAIL_QUERY_KEY,
      toValue(personalMode) ? 'my' : 'admin',
      toValue(keyId) || '',
      toValue(days),
    ],
    query: () => {
      const id = toValue(keyId)
      if (!id) throw new Error('Missing keyId')
      return toValue(personalMode)
        ? fetchMyApiKeyDetail(id, toValue(days))
        : fetchApiKeyDetail(id, toValue(days))
    },
    enabled: computed(() => Boolean(toValue(enabled) && toValue(keyId))),
    staleTime: 5_000,
  })
}

export function useInvalidateApiKeys() {
  const queryCache = useQueryCache()
  return () => queryCache.invalidateQueries({ key: API_KEYS_QUERY_KEY })
}
