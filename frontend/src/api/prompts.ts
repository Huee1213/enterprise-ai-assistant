import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  PromptModelConfig,
  PromptOptimizeResult,
  PromptTemplate,
  PromptToolBinding,
} from '@/types'

export interface PromptSSEEvent {
  event: string
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: any
}

export async function listPrompts(): Promise<PromptTemplate[]> {
  const { data } = await apiClient.get<{ items: PromptTemplate[] }>('/prompts')
  return data.items || []
}

export async function getPrompt(promptId: string): Promise<PromptTemplate> {
  const { data } = await apiClient.get<PromptTemplate>(`/prompts/${promptId}`)
  return data
}

export async function createPrompt(payload: {
  name?: string
  category?: string
  description?: string
  visibility?: string
  system_message?: string
  variables?: string[]
  variable_values?: Record<string, string>
  model_config?: Partial<PromptModelConfig>
  tools?: PromptToolBinding[]
}): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>('/prompts', payload)
  return data
}

export async function updatePrompt(
  promptId: string,
  payload: {
    name?: string
    category?: string
    description?: string
    visibility?: string
    system_message?: string
    variables?: string[]
    variable_values?: Record<string, string>
    model_config?: Partial<PromptModelConfig>
    tools?: PromptToolBinding[]
  },
): Promise<PromptTemplate> {
  const { data } = await apiClient.put<PromptTemplate>(`/prompts/${promptId}`, payload)
  return data
}

export async function deletePrompt(promptId: string): Promise<void> {
  await apiClient.delete(`/prompts/${promptId}`)
}

export async function publishPrompt(promptId: string, note = ''): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>(`/prompts/${promptId}/publish`, { note })
  return data
}

export async function generatePrompt(idea: string): Promise<PromptTemplate> {
  const { data } = await apiClient.post<PromptTemplate>('/prompts/generate', { idea })
  return data
}

export async function optimizePrompt(promptId: string): Promise<PromptOptimizeResult> {
  const { data } = await apiClient.post<PromptOptimizeResult>(`/prompts/${promptId}/optimize`)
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
    model_override?: string
    kb_ids?: string[]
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
    model_a?: string
    model_b?: string
    kb_ids?: string[]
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
