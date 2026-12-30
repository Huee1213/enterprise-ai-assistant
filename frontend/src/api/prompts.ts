import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  PromptDetailResponse,
  PromptDiffResult,
  PromptModelConfig,
  PromptOptimizeResult,
  PromptRenderPreview,
  PromptsMeta,
  PromptsSummary,
  PromptTemplate,
  PromptTestCase,
  PromptToEvalResult,
  PromptToolBinding,
  PromptVariableSpec,
  PromptVersionItem,
} from '@/types'

export interface PromptSSEEvent {
  event: string
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: any
}

export interface PromptListParams {
  scope?: string
  status?: string
  category?: string
  visibility?: string
  tag?: string
  q?: string
  sort_by?: string
}

export interface PromptListResponse {
  items: PromptTemplate[]
  summary: PromptsSummary
}

export interface PromptMutationPayload {
  name?: string
  category?: string
  description?: string
  visibility?: string
  allowed_departments?: string[]
  tags?: string[]
  is_pinned?: boolean
  system_message?: string
  user_template?: string
  variables?: string[]
  variable_schema?: PromptVariableSpec[]
  variable_values?: Record<string, string>
  model_config?: Partial<PromptModelConfig>
  default_kb_ids?: string[]
  test_cases?: PromptTestCase[]
  tools?: PromptToolBinding[]
}

export async function getPromptsMeta(): Promise<PromptsMeta> {
  const { data } = await apiClient.get<PromptsMeta>('/prompts/meta')
  return data
}

export async function listPromptsWithSummary(
  params?: PromptListParams,
): Promise<PromptListResponse> {
  const { data } = await apiClient.get<PromptListResponse>('/prompts', { params })
  return {
    items: data.items || [],
    summary: data.summary ?? {
      total: (data.items || []).length,
      published: 0,
      draft: 0,
      archived: 0,
      private_count: 0,
      shared_count: 0,
      calls_7d: 0,
      tokens_7d: 0,
      bound_agents_total: 0,
    },
  }
}

export async function listPrompts(): Promise<PromptTemplate[]> {
  const { data } = await apiClient.get<{ items: PromptTemplate[] }>('/prompts')
  return data.items || []
}

export async function getPrompt(promptId: string): Promise<PromptTemplate> {
  const { data } = await apiClient.get<PromptTemplate>(`/prompts/${promptId}`)
  return data
}

export async function getPromptDetail(promptId: string): Promise<PromptDetailResponse> {
  const { data } = await apiClient.get<PromptDetailResponse>(`/prompts/${promptId}/detail`)
  return data
}

export async function createPrompt(payload: PromptMutationPayload): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>('/prompts', payload)
  return data
}

export async function updatePrompt(
  promptId: string,
  payload: PromptMutationPayload,
): Promise<PromptTemplate> {
  const { data } = await apiClient.put<PromptTemplate>(`/prompts/${promptId}`, payload)
  return data
}

export async function deletePrompt(
  promptId: string,
  force = false,
): Promise<{ status: string; unbound_agents?: number }> {
  const { data } = await apiClient.delete<{ status: string; unbound_agents?: number }>(
    `/prompts/${promptId}`,
    { params: force ? { force: true } : undefined },
  )
  return data
}

export async function publishPrompt(
  promptId: string,
  note = '',
  versionTag = '',
  updates?: PromptMutationPayload,
): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>(`/prompts/${promptId}/publish`, {
    note,
    version_tag: versionTag,
    ...(updates ? { updates } : {}),
  })
  return data
}

export async function updatePromptStatus(
  promptId: string,
  status: 'draft' | 'published' | 'archived',
): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>(`/prompts/${promptId}/status`, { status })
  return data
}

export async function clonePrompt(
  promptId: string,
  payload?: { name?: string; visibility?: string },
): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>(`/prompts/${promptId}/clone`, payload ?? {})
  return data
}

export async function exportPrompt(promptId: string): Promise<Record<string, unknown>> {
  const { data } = await apiClient.get<Record<string, unknown>>(`/prompts/${promptId}/export`)
  return data
}

export async function importPrompt(payload: Record<string, unknown>): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>('/prompts/import', { payload })
  return data
}

export async function listPromptVersions(promptId: string): Promise<PromptVersionItem[]> {
  const { data } = await apiClient.get<{ items: PromptVersionItem[] }>(
    `/prompts/${promptId}/versions`,
  )
  return data.items || []
}

export async function getPromptDiff(
  promptId: string,
  fromVersion: string | number,
  toVersion: string | number = 'draft',
): Promise<PromptDiffResult> {
  const { data } = await apiClient.get<PromptDiffResult>(`/prompts/${promptId}/diff`, {
    params: { from_version: String(fromVersion), to_version: String(toVersion) },
  })
  return data
}

export async function rollbackPromptVersion(
  promptId: string,
  version: number,
  payload?: { as_draft?: boolean; note?: string },
): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>(
    `/prompts/${promptId}/versions/${version}/rollback`,
    payload ?? {},
  )
  return data
}

export async function renderPromptPreview(
  promptId: string,
  payload: {
    system_message?: string
    user_template?: string
    message?: string
    variable_values?: Record<string, string>
    version?: number | null
  },
): Promise<PromptRenderPreview> {
  const { data } = await apiClient.post<PromptRenderPreview>(`/prompts/${promptId}/render`, payload)
  return data
}

export async function generatePrompt(
  idea: string,
  options?: {
    category?: string
    visibility?: string
    target_model?: string
    format?: 'text' | 'json_object' | 'json_schema'
  },
): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>('/prompts/generate', {
    idea,
    ...(options ?? {}),
  })
  return data
}

export async function optimizePrompt(
  promptId: string,
  payload?: {
    goal?: 'guardrails' | 'concise' | 'structured' | 'few_shot' | 'rag_citation' | 'custom'
    custom_instruction?: string
    system_message?: string
    user_template?: string
  },
): Promise<PromptOptimizeResult> {
  const { data } = await apiClient.post<PromptOptimizeResult>(
    `/prompts/${promptId}/optimize`,
    payload ?? {},
  )
  return data
}

export async function savePromptToEval(
  promptId: string,
  payload: {
    dataset_id?: string | null
    new_dataset_name?: string
    category?: string
    query: string
    expected?: string
    context_hint?: string
    kb_ids?: string[]
    tags?: string[]
  },
): Promise<PromptToEvalResult> {
  const { data } = await apiClient.post<PromptToEvalResult>(`/prompts/${promptId}/to-eval`, payload)
  return data
}

function wirePromptSSE(
  url: string,
  body: unknown,
  onEvent: (ev: PromptSSEEvent) => void,
  onError: (err: Error) => void,
  onComplete: () => void,
): AbortController {
  const controller = new AbortController()
  consumeSSEStream<PromptSSEEvent>(url, body, {
    signal: controller.signal,
    onEvent,
  })
    .then(() => {
      onComplete()
    })
    .catch((err: unknown) => {
      if (
        (err instanceof DOMException && err.name === 'AbortError') ||
        (err instanceof Error && err.name === 'AbortError')
      ) {
        return
      }
      onError(err instanceof Error ? err : new Error(String(err)))
    })
  return controller
}

export function streamPromptPlayground(
  promptId: string,
  payload: {
    message: string
    variable_values: Record<string, string>
    history?: { role: string; content: string }[]
    model_override?: string
    version?: number
    draft_override?: Record<string, unknown>
    kb_ids?: string[]
    top_k?: number
  },
  onEvent: (ev: PromptSSEEvent) => void,
  onError: (err: Error) => void,
  onComplete: () => void,
): AbortController {
  return wirePromptSSE(
    `/api/v1/prompts/${promptId}/playground/stream`,
    payload,
    onEvent,
    onError,
    onComplete,
  )
}

export function streamPromptCompare(
  promptId: string,
  payload: {
    message: string
    variable_values: Record<string, string>
    compare_mode?: 'models' | 'versions'
    model_a?: string
    model_b?: string
    side_a?: Record<string, unknown>
    side_b?: Record<string, unknown>
    kb_ids?: string[]
    top_k?: number
  },
  onEvent: (ev: PromptSSEEvent) => void,
  onError: (err: Error) => void,
  onComplete: () => void,
): AbortController {
  return wirePromptSSE(
    `/api/v1/prompts/${promptId}/compare/stream`,
    payload,
    onEvent,
    onError,
    onComplete,
  )
}
