import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  ChatAttachmentItem,
  ChatRequest,
  ChatResponse,
  ChatSuggestion,
  ConversationMessageDTO,
  ConversationSummaryItem,
  SSEEvent,
} from '@/types'

function normalizeChatRequest(request: ChatRequest) {
  return {
    message: request.message,
    conversation_id: request.conversation_id,
    mode: request.mode ?? (request.use_agent === false ? 'rag' : 'agent'),
    kb_ids: request.kb_ids ?? [],
    ...(request.attachment_ids?.length ? { attachment_ids: request.attachment_ids } : {}),
    ...(request.folder_id !== undefined ? { folder_id: request.folder_id } : {}),
    ...(request.agent_id !== undefined ? { agent_id: request.agent_id } : {}),
    ...(request.prompt_id !== undefined ? { prompt_id: request.prompt_id } : {}),
  }
}

export async function sendChatMessage(request: ChatRequest): Promise<ChatResponse> {
  const { data } = await apiClient.post<ChatResponse>('/chat/simple', normalizeChatRequest(request))
  return data
}

function wireSSEStream(
  url: string,
  body: unknown,
  onEvent: (event: SSEEvent) => void,
  onError: (error: Error) => void,
  onComplete: () => void,
  onAbort?: () => void,
): AbortController {
  const controller = new AbortController()

  consumeSSEStream<SSEEvent>(url, body, {
    signal: controller.signal,
    onEvent: (parsed) => {
      onEvent({
        event: parsed.event,
        data: parsed.data,
      })
    },
  })
    .then(() => {
      onComplete()
    })
    .catch((err: unknown) => {
      if (err instanceof DOMException && err.name === 'AbortError') {
        onAbort?.()
        return
      }
      if (err instanceof Error && err.name === 'AbortError') {
        onAbort?.()
        return
      }
      onError(err instanceof Error ? err : new Error(String(err)))
    })

  return controller
}

export function createChatStream(
  request: ChatRequest,
  onEvent: (event: SSEEvent) => void,
  onError: (error: Error) => void,
  onComplete: () => void,
  onAbort?: () => void,
): AbortController {
  return wireSSEStream(
    '/api/v1/chat/stream',
    normalizeChatRequest(request),
    onEvent,
    onError,
    onComplete,
    onAbort,
  )
}

export function resumeChatStream(
  convId: string,
  payload: { approved: boolean; reason?: string },
  onEvent: (event: SSEEvent) => void,
  onError: (error: Error) => void,
  onComplete: () => void,
  onAbort?: () => void,
): AbortController {
  return wireSSEStream(
    `/api/v1/chat/conversations/${convId}/resume`,
    { approved: payload.approved, reason: payload.reason ?? '' },
    onEvent,
    onError,
    onComplete,
    onAbort,
  )
}

export async function generateTitle(message: string): Promise<string> {
  const { data } = await apiClient.post<{ title: string }>('/chat/title', { message })
  return data.title
}

export interface ConversationListParams {
  folder_id?: string
  archived?: 'active' | 'archived' | 'all'
  q?: string
}

export interface ConversationListPayload {
  conversations: ConversationSummaryItem[]
  archived_count: number
}

export async function fetchConversationListPayload(
  params?: ConversationListParams,
): Promise<ConversationListPayload> {
  const { data } = await apiClient.get<{
    conversations?: ConversationSummaryItem[]
    archived_count?: number
  }>('/chat/conversations', { params })
  return {
    conversations: data.conversations || [],
    archived_count: Number(data.archived_count || 0),
  }
}

export async function fetchConversations(
  params?: ConversationListParams,
): Promise<ConversationSummaryItem[]> {
  const payload = await fetchConversationListPayload(params)
  return payload.conversations
}

export async function fetchConversationMessages(convId: string): Promise<ConversationMessageDTO[]> {
  const { data } = await apiClient.get<{ messages?: ConversationMessageDTO[] }>(
    `/chat/conversations/${convId}`,
  )
  return data.messages || []
}

export async function deleteConversation(convId: string): Promise<void> {
  await apiClient.delete(`/chat/conversations/${convId}`)
}

export async function saveConversationTitle(convId: string, title: string): Promise<void> {
  await apiClient.put(`/chat/conversations/${convId}/title`, { title })
}

export async function updateConversationMeta(
  convId: string,
  patch: {
    title?: string
    folder_id?: string | null
    agent_id?: string | null
    prompt_id?: string | null
    is_pinned?: boolean
    is_archived?: boolean
    mode?: 'agent' | 'rag'
    kb_ids?: string[]
  },
): Promise<ConversationSummaryItem> {
  const { data } = await apiClient.patch<ConversationSummaryItem>(
    `/chat/conversations/${convId}`,
    patch,
  )
  return data
}

export async function bulkConversationAction(payload: {
  conversation_ids: string[]
  action: import('@/types').ConversationBulkAction
  folder_id?: string | null
}): Promise<{
  status: string
  action: import('@/types').ConversationBulkAction
  affected: number
  folder_id: string | null
}> {
  const { data } = await apiClient.post('/chat/conversations/bulk-action', payload)
  return data
}

export async function searchConversationsGlobal(params: {
  q: string
  folder_id?: string
  include_archived?: boolean
  limit?: number
}): Promise<import('@/types').ConversationSearchHit[]> {
  const { data } = await apiClient.get<{ items?: import('@/types').ConversationSearchHit[] }>(
    '/chat/search',
    { params },
  )
  return data.items || []
}

export async function regenerateConversationTitle(convId: string): Promise<string> {
  const { data } = await apiClient.post<{ title: string }>(
    `/chat/conversations/${convId}/regenerate-title`,
  )
  return data.title
}

export async function clearConversationMessages(convId: string): Promise<void> {
  await apiClient.delete(`/chat/conversations/${convId}/messages`)
}

export async function deleteMessagesFrom(convId: string, msgDbId: number): Promise<void> {
  await apiClient.delete(`/chat/conversations/${convId}/messages/from/${msgDbId}`)
}

export async function bulkDeleteConversations(convIds: string[]): Promise<void> {
  await apiClient.post('/chat/conversations/bulk-delete', { conversation_ids: convIds })
}

export async function deleteMessage(convId: string, msgDbId: number): Promise<void> {
  await apiClient.delete(`/chat/conversations/${convId}/messages/${msgDbId}`)
}

export async function bulkDeleteMessages(convId: string, msgDbIds: number[]): Promise<void> {
  await apiClient.post(`/chat/conversations/${convId}/messages/bulk-delete`, {
    message_ids: msgDbIds,
  })
}

export async function searchMessages(
  convId: string,
  q: string,
): Promise<{ id: number; role: string; timestamp: string; snippet: string }[]> {
  const { data } = await apiClient.get(`/chat/conversations/${convId}/search`, { params: { q } })
  return data.matches || []
}

export async function fetchSuggestions(): Promise<ChatSuggestion[]> {
  const { data } = await apiClient.get<{ suggestions?: ChatSuggestion[] }>('/chat/suggestions')
  return data.suggestions || []
}

export async function moveConversationFolder(
  convId: string,
  folderId: string | null,
): Promise<{ conversation_id: string; folder_id: string | null }> {
  const { data } = await apiClient.put<{ conversation_id: string; folder_id: string | null }>(
    `/chat/conversations/${convId}/folder`,
    { folder_id: folderId },
  )
  return data
}

export async function createConversationApi(payload: {
  title?: string
  folder_id?: string | null
  agent_id?: string | null
  prompt_id?: string | null
  mode?: 'agent' | 'rag'
  kb_ids?: string[]
  create_artifact?: boolean
}): Promise<ConversationSummaryItem> {
  const { data } = await apiClient.post<ConversationSummaryItem>('/chat/conversations', payload)
  return data
}

export async function resolveMessageHitl(
  msgId: number,
  decision: 'approved' | 'rejected',
): Promise<{ id: number; hitl: import('@/types').MessageHitl }> {
  const { data } = await apiClient.post<{ id: number; hitl: import('@/types').MessageHitl }>(
    `/chat/messages/${msgId}/hitl`,
    { decision },
  )
  return data
}

export interface ParseChatAttachmentsResponse {
  total: number
  ready: number
  failed: number
  items: ChatAttachmentItem[]
}

export async function parseChatAttachments(
  files: File[],
  onUploadProgress?: (percent: number) => void,
): Promise<ParseChatAttachmentsResponse> {
  const formData = new FormData()
  for (const f of files) {
    formData.append('files', f, f.name)
    formData.append('relative_paths', (f.webkitRelativePath || f.name).replace(/\\/g, '/'))
  }
  const { data } = await apiClient.post<ParseChatAttachmentsResponse>(
    '/chat/attachments/parse',
    formData,
    {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 300000,
      onUploadProgress: (ev) => {
        if (onUploadProgress && ev.total) {
          onUploadProgress(Math.min(100, Math.round((ev.loaded / ev.total) * 100)))
        }
      },
    },
  )
  return data
}

export async function deleteChatAttachment(attachmentId: string): Promise<void> {
  await apiClient.delete(`/chat/attachments/${attachmentId}`)
}
