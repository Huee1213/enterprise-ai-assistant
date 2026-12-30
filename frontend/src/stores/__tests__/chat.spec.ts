import { describe, it, expect, beforeEach, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { ConversationSummaryItem, SSEEvent } from '@/types'

type StreamCallbacks = {
  onEvent: (ev: SSEEvent) => void
  onError: (err: Error) => void
  onComplete: () => void
  onAbort?: () => void
}

let activeCallbacks: StreamCallbacks | null = null
let resumeCallbacks: StreamCallbacks | null = null
const mockCreateChatStream = vi.fn<(req: Record<string, unknown>) => void>()

const mockCreateConversationApi =
  vi.fn<
    (payload: {
      title?: string
      folder_id?: string | null
      agent_id?: string | null
      mode?: 'agent' | 'rag'
      kb_ids?: string[]
      create_artifact?: boolean
    }) => Promise<ConversationSummaryItem>
  >()
const mockUpdateConversationMeta =
  vi.fn<(convId: string, patch: Record<string, unknown>) => Promise<ConversationSummaryItem>>()
const mockBulkConversationAction =
  vi.fn<
    (payload: {
      conversation_ids: string[]
      action: string
      folder_id?: string | null
    }) => Promise<{ status: string; action: string; affected: number; folder_id: string | null }>
  >()
const mockFetchConversationListPayload =
  vi.fn<() => Promise<{ conversations: ConversationSummaryItem[]; archived_count: number }>>()
const mockRegenerateConversationTitle = vi.fn().mockResolvedValue('AI 新标题')

vi.mock('@/api/chat', () => ({
  createChatStream: (
    req: Record<string, unknown>,
    onEvent: (ev: SSEEvent) => void,
    onError: (err: Error) => void,
    onComplete: () => void,
    onAbort?: () => void,
  ) => {
    mockCreateChatStream(req)
    const controller = new AbortController()
    activeCallbacks = { onEvent, onError, onComplete, onAbort }
    controller.signal.addEventListener('abort', () => {
      onAbort?.()
    })
    return controller
  },
  resumeChatStream: (
    _convId: string,
    _payload: unknown,
    onEvent: (ev: SSEEvent) => void,
    onError: (err: Error) => void,
    onComplete: () => void,
    onAbort?: () => void,
  ) => {
    const controller = new AbortController()
    resumeCallbacks = { onEvent, onError, onComplete, onAbort }
    controller.signal.addEventListener('abort', () => {
      onAbort?.()
    })
    return controller
  },
  createConversationApi: (payload: {
    title?: string
    folder_id?: string | null
    mode?: 'agent' | 'rag'
    kb_ids?: string[]
    create_artifact?: boolean
  }) => mockCreateConversationApi(payload),
  generateTitle: vi.fn().mockResolvedValue('生成的标题'),
  fetchConversations: vi.fn().mockResolvedValue([]),
  fetchConversationListPayload: () => mockFetchConversationListPayload(),
  fetchConversationMessages: vi.fn().mockResolvedValue([]),
  deleteConversation: vi.fn().mockResolvedValue(undefined),
  saveConversationTitle: vi.fn().mockResolvedValue(undefined),
  updateConversationMeta: (convId: string, patch: Record<string, unknown>) =>
    mockUpdateConversationMeta(convId, patch),
  bulkConversationAction: (payload: {
    conversation_ids: string[]
    action: string
    folder_id?: string | null
  }) => mockBulkConversationAction(payload),
  regenerateConversationTitle: () => mockRegenerateConversationTitle(),
  bulkDeleteMessages: vi.fn().mockResolvedValue(undefined),
  deleteMessagesFrom: vi.fn().mockResolvedValue(undefined),
  resolveMessageHitl: vi.fn().mockResolvedValue({ hitl: null }),
}))

import { useChatStore } from '../chat'

describe('chat store streaming isolation & folder lifecycle', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    activeCallbacks = null
    resumeCallbacks = null
    vi.clearAllMocks()
    mockFetchConversationListPayload.mockResolvedValue({ conversations: [], archived_count: 0 })
  })

  it('keeps streaming tokens isolated to the originating conversation after switching', async () => {
    const chat = useChatStore()
    const convA = chat.createConversation(true)
    const convB = chat.createConversation(true)

    chat.activeConversationId = convA
    const streamPromise = chat.sendMessage('问题A', true)

    // Switch active conversation while A is still streaming
    chat.activeConversationId = convB
    chat.addMessage({ role: 'assistant', content: '会话B已有回复' })

    activeCallbacks?.onEvent({ event: 'token', data: '来自A的流式内容' })
    activeCallbacks?.onEvent({ event: 'done', data: '' })
    await streamPromise

    const targetA = chat.conversations.find((c) => c.id === convA)!
    const targetB = chat.conversations.find((c) => c.id === convB)!
    expect(targetA.messages[targetA.messages.length - 1].content).toBe('来自A的流式内容')
    expect(targetB.messages[targetB.messages.length - 1].content).toBe('会话B已有回复')
  })

  it('handles SSE error events cleanly and clears streaming state', async () => {
    const chat = useChatStore()
    const convId = chat.createConversation(true)
    const streamPromise = chat.sendMessage('触发错误', true)

    activeCallbacks?.onEvent({ event: 'error', data: '模型超时' })
    await streamPromise

    const conv = chat.conversations.find((c) => c.id === convId)!
    expect(chat.isStreaming).toBe(false)
    expect(conv.messages[conv.messages.length - 1].content).toContain('模型超时')
    expect(conv.messages[conv.messages.length - 1].status).toBe('error')
  })

  it('resolves pending promise cleanly when stopStreaming is called', async () => {
    const chat = useChatStore()
    const convId = chat.createConversation(true)
    const streamPromise = chat.sendMessage('会被停止的问题', true)

    expect(chat.isStreaming).toBe(true)
    chat.stopStreaming()
    await streamPromise

    const conv = chat.conversations.find((c) => c.id === convId)!
    expect(chat.isStreaming).toBe(false)
    expect(conv.messages[conv.messages.length - 1].status).toBe('stopped')
    expect(conv.messages[conv.messages.length - 1].content).toBe('已停止生成')
  })

  it('captures HITL approval_required, resumes execution, and records usage', async () => {
    const chat = useChatStore()
    const convId = chat.createConversation(true)
    const streamPromise = chat.sendMessage('执行敏感操作', true)

    activeCallbacks?.onEvent({
      event: 'approval_required',
      data: {
        interrupt_id: 'intr-1',
        tools: [{ id: 'tc-1', name: 'delete_record', args: { id: 42 }, server_name: 'erp' }],
      },
    })
    activeCallbacks?.onEvent({ event: 'done', data: convId })
    await streamPromise

    const conv = chat.conversations.find((c) => c.id === convId)!
    const assistantMsg = conv.messages[conv.messages.length - 1]
    expect(assistantMsg.pendingApproval?.interrupt_id).toBe('intr-1')

    const resumePromise = chat.resumeApproval(assistantMsg.id, true)
    resumeCallbacks?.onEvent({ event: 'token', data: '已批准并完成执行' })
    resumeCallbacks?.onEvent({
      event: 'usage',
      data: { prompt_tokens: 10, completion_tokens: 20, total_tokens: 30, latency_ms: 500 },
    })
    resumeCallbacks?.onEvent({ event: 'done', data: convId })
    await resumePromise

    const updated = conv.messages[conv.messages.length - 1]
    expect(updated.pendingApproval).toBeNull()
    expect(updated.content).toBe('已批准并完成执行')
    expect(updated.usage?.total_tokens).toBe(30)
    expect(updated.status).toBe('done')
  })

  it('inherits folder default mode and kb_ids when creating conversation in folder', async () => {
    const chat = useChatStore()
    chat.useAgentMode = true
    chat.selectedKbIds = ['kb-old']

    mockCreateConversationApi.mockResolvedValue({
      conversation_id: 'conv-inherited',
      folder_id: 'f-1',
      title: '新对话',
      mode: 'rag',
      kb_ids: ['kb-finance'],
      is_pinned: false,
      is_archived: false,
      message_count: 0,
      latest: '2026-12-29T10:00:00Z',
    })

    const createdId = await chat.createNewConversation({
      folder_id: 'f-1',
      inheritFolderDefaults: true,
    })

    expect(createdId).toBe('conv-inherited')
    // Must omit mode/kb_ids so backend inherits folder defaults
    expect(mockCreateConversationApi).toHaveBeenCalledWith({
      title: '新对话',
      folder_id: 'f-1',
      create_artifact: true,
    })
    expect(chat.useAgentMode).toBe(false)
    expect(chat.selectedKbIds).toEqual(['kb-finance'])
  })

  it('supports pin, move, archive, unarchive, bulkAction, and local folder deletion sync', async () => {
    const chat = useChatStore()
    chat.conversations = [
      {
        id: 'c1',
        title: '对话一',
        folder_id: 'f-src',
        messages: [],
        is_pinned: false,
        createdAt: new Date('2026-12-28T10:00:00Z'),
        updatedAt: new Date('2026-12-28T10:00:00Z'),
      },
      {
        id: 'c2',
        title: '对话二',
        folder_id: 'f-src',
        messages: [],
        is_pinned: false,
        createdAt: new Date('2026-12-29T10:00:00Z'),
        updatedAt: new Date('2026-12-29T10:00:00Z'),
      },
    ]
    chat.activeConversationId = 'c1'

    mockUpdateConversationMeta.mockResolvedValueOnce({
      conversation_id: 'c1',
      folder_id: 'f-src',
      title: '对话一',
      is_pinned: true,
      latest: '2026-12-28T10:00:00Z',
    })
    await chat.togglePinConversation('c1')
    expect(chat.conversations[0].id).toBe('c1')
    expect(chat.conversations[0].is_pinned).toBe(true)

    mockUpdateConversationMeta.mockResolvedValueOnce({
      conversation_id: 'c1',
      folder_id: 'f-dst',
      title: '对话一',
      is_pinned: true,
      latest: '2026-12-29T11:00:00Z',
    })
    await chat.moveConversation('c1', 'f-dst')
    expect(chat.conversations.find((c) => c.id === 'c1')?.folder_id).toBe('f-dst')

    mockUpdateConversationMeta.mockResolvedValueOnce({
      conversation_id: 'c1',
      folder_id: 'f-dst',
      title: '对话一',
      is_archived: true,
      latest: '2026-12-29T11:00:00Z',
    })
    await chat.archiveConversation('c1')
    expect(chat.conversations.some((c) => c.id === 'c1')).toBe(false)
    expect(chat.archivedCount).toBe(1)

    mockUpdateConversationMeta.mockResolvedValueOnce({
      conversation_id: 'c1',
      folder_id: 'f-dst',
      title: '对话一',
      is_archived: false,
      latest: '2026-12-29T11:05:00Z',
    })
    await chat.unarchiveConversation('c1')
    expect(chat.conversations.some((c) => c.id === 'c1')).toBe(true)
    expect(chat.archivedCount).toBe(0)

    mockBulkConversationAction.mockResolvedValueOnce({
      status: 'ok',
      action: 'move',
      affected: 1,
      folder_id: 'f-dst',
    })
    await chat.bulkActionConversations(['c2'], 'move', 'f-dst')
    expect(chat.conversations.find((c) => c.id === 'c2')?.folder_id).toBe('f-dst')

    chat.applyFolderDeletionLocally('f-dst', 'uncategorize')
    expect(chat.conversations.every((c) => c.folder_id === null)).toBe(true)

    chat.conversations[0].folder_id = 'f-del'
    chat.applyFolderDeletionLocally('f-del', 'delete_conversations')
    expect(chat.conversations).toHaveLength(1)
  })

  it('propagates agent_id in sendMessage, createNewConversation, and switchConversationAgent', async () => {
    const chat = useChatStore()
    chat.setSelectedAgent('ag-hr')

    mockCreateConversationApi.mockResolvedValueOnce({
      conversation_id: 'conv-ag',
      folder_id: null,
      agent_id: 'ag-hr',
      title: '新对话',
      mode: 'agent',
      kb_ids: [],
      is_pinned: false,
      is_archived: false,
      message_count: 0,
      latest: '2026-12-30T08:00:00Z',
    })

    const createdId = await chat.createNewConversation({ title: '新对话' })
    expect(mockCreateConversationApi).toHaveBeenCalledWith({
      title: '新对话',
      folder_id: null,
      agent_id: 'ag-hr',
      mode: 'agent',
      kb_ids: [],
      create_artifact: true,
    })
    expect(createdId).toBe('conv-ag')

    const p = chat.sendMessage('年假怎么算？', true)
    expect(mockCreateChatStream).toHaveBeenCalledWith(
      expect.objectContaining({ agent_id: 'ag-hr' }),
    )
    activeCallbacks?.onEvent({ event: 'done', data: createdId })
    await p

    mockUpdateConversationMeta.mockResolvedValueOnce({
      conversation_id: 'conv-ag',
      folder_id: null,
      agent_id: 'ag-legal',
      title: '新对话',
      latest: '2026-12-30T08:01:00Z',
    })
    await chat.switchConversationAgent('conv-ag', 'ag-legal')
    expect(mockUpdateConversationMeta).toHaveBeenCalledWith('conv-ag', { agent_id: 'ag-legal' })
    expect(chat.selectedAgentId).toBe('ag-legal')
    expect(chat.conversations.find((c) => c.id === 'conv-ag')?.agent_id).toBe('ag-legal')
  })
})
