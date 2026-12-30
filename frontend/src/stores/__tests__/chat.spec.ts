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

const mockResumeChatStream = vi.fn<(convId: string, payload: Record<string, unknown>) => void>()
const mockForkConversationApi = vi.fn().mockResolvedValue({
  conversation_id: 'conv-fork',
  title: '分支对话',
  forked_from_conversation_id: 'conv-1',
  message_count: 2,
  latest: '2026-12-30T08:05:00Z',
})
const mockSwitchMessageVariantApi = vi.fn().mockResolvedValue({
  id: 101,
  role: 'assistant',
  content: '版本一',
  variants: [{ content: '版本一' }, { content: '版本二' }],
  active_variant_index: 0,
  timestamp: '2026-12-30T08:00:00Z',
})
const mockUpdateMessageFeedbackApi = vi.fn().mockResolvedValue({
  id: 101,
  feedback: { rating: 'up', reasons: [], comment: '' },
})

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
    convId: string,
    payload: Record<string, unknown>,
    onEvent: (ev: SSEEvent) => void,
    onError: (err: Error) => void,
    onComplete: () => void,
    onAbort?: () => void,
  ) => {
    mockResumeChatStream(convId, payload)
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
  clearConversationMessages: vi.fn().mockResolvedValue(undefined),
  deleteMessagesFrom: vi.fn().mockResolvedValue(undefined),
  resolveMessageHitl: vi.fn().mockResolvedValue({ hitl: null }),
  forkConversationApi: (...args: unknown[]) => mockForkConversationApi(...args),
  switchMessageVariantApi: (...args: unknown[]) => mockSwitchMessageVariantApi(...args),
  updateMessageFeedbackApi: (...args: unknown[]) => mockUpdateMessageFeedbackApi(...args),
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

  it('tracks streamingPhase on status events and captures followups', async () => {
    const chat = useChatStore()
    const convId = chat.createConversation(true)
    const p = chat.sendMessage('测试阶段与追问', true)

    activeCallbacks?.onEvent({
      event: 'status',
      data: { phase: 'retrieving', label: '正在检索知识库...' },
    })
    expect(chat.streamingPhase).toEqual({ phase: 'retrieving', label: '正在检索知识库...' })

    activeCallbacks?.onEvent({ event: 'token', data: '这是回答正文。' })
    activeCallbacks?.onEvent({
      event: 'followups',
      data: ['能给出具体步骤吗？', '是否有例外情况？'],
    })
    activeCallbacks?.onEvent({ event: 'done', data: convId })
    await p

    expect(chat.streamingPhase).toBeNull()
    const msg = chat.conversations.find((c) => c.id === convId)!.messages[1]
    expect(msg.followups).toEqual(['能给出具体步骤吗？', '是否有例外情况？'])
  })

  it('archives previous answer as variant 0 and appends variant 1 on regenerateMessage', async () => {
    const chat = useChatStore()
    const convId = chat.createConversation(true)
    chat.conversations[0].messages = [
      {
        id: 'u1',
        backendId: 10,
        role: 'user',
        content: '什么是 RAG？',
        timestamp: new Date('2026-12-30T08:00:00Z'),
      },
      {
        id: 'a1',
        backendId: 11,
        role: 'assistant',
        content: '第一版回答',
        model: 'gpt-4.1',
        status: 'done',
        timestamp: new Date('2026-12-30T08:00:05Z'),
      },
    ]

    const p = chat.regenerateMessage('a1', { mode: 'rag' })
    expect(mockCreateChatStream).toHaveBeenCalledWith(
      expect.objectContaining({
        conversation_id: convId,
        mode: 'rag',
        regenerate_message_id: 11,
      }),
    )
    activeCallbacks?.onEvent({ event: 'meta', data: { model: 'gpt-4.1-mini' } })
    activeCallbacks?.onEvent({ event: 'token', data: '第二版回答' })
    activeCallbacks?.onEvent({
      event: 'saved_msg_ids',
      data: { assistant_msg_id: 11, trace_id: 'tr-regen' },
    })
    activeCallbacks?.onEvent({ event: 'done', data: convId })
    await p

    const msg = chat.conversations[0].messages[1]
    expect(msg.content).toBe('第二版回答')
    expect(msg.variants).toHaveLength(2)
    expect(msg.variants![0].content).toBe('第一版回答')
    expect(msg.variants![1].content).toBe('第二版回答')
    expect(msg.active_variant_index).toBe(1)
  })

  it('supports switchMessageVariant, submitMessageFeedback, forkConversation, and updateRuntimeConfig', async () => {
    const chat = useChatStore()
    const convId = chat.createConversation(true)
    chat.conversations[0].messages = [
      {
        id: 'a-101',
        backendId: 101,
        role: 'assistant',
        content: '版本二',
        variants: [{ content: '版本一' }, { content: '版本二' }],
        active_variant_index: 1,
        timestamp: new Date('2026-12-30T08:00:00Z'),
      },
    ]

    await chat.switchMessageVariant(convId, 'a-101', 0)
    expect(mockSwitchMessageVariantApi).toHaveBeenCalledWith(convId, 101, 0)
    expect(chat.conversations[0].messages[0].content).toBe('版本一')
    expect(chat.conversations[0].messages[0].active_variant_index).toBe(0)

    await chat.submitMessageFeedback(convId, 'a-101', { rating: 'up' })
    expect(mockUpdateMessageFeedbackApi).toHaveBeenCalledWith(101, { rating: 'up' })
    expect(chat.conversations[0].messages[0].feedback?.rating).toBe('up')

    mockUpdateConversationMeta.mockResolvedValueOnce({
      conversation_id: convId,
      title: '新对话',
      runtime_config: { temperature: 0.2, strict_citation: true },
      latest: '2026-12-30T08:02:00Z',
    })
    await chat.updateRuntimeConfig(convId, { temperature: 0.2, strict_citation: true })
    expect(mockUpdateConversationMeta).toHaveBeenCalledWith(convId, {
      runtime_config: { temperature: 0.2, strict_citation: true },
    })
    expect(chat.conversations[0].runtime_config).toEqual({
      temperature: 0.2,
      strict_citation: true,
    })

    const forkedId = await chat.forkConversation(convId, 101, '分支对话', false)
    expect(mockForkConversationApi).toHaveBeenCalledWith(convId, {
      up_to_message_id: 101,
      title: '分支对话',
      copy_artifact: false,
    })
    expect(forkedId).toBe('conv-fork')
    expect(chat.activeConversationId).toBe('conv-fork')
  })

  it('sends message_id and reason on resumeApproval and solidifies hitl record', async () => {
    const chat = useChatStore()
    const convId = chat.createConversation(true)
    chat.conversations[0].messages = [
      {
        id: 'a-hitl',
        backendId: 202,
        role: 'assistant',
        content: '',
        status: 'waiting_approval',
        pendingApproval: {
          interrupt_id: 'intr-2',
          tools: [{ id: 'tc-2', name: 'export_db', args: { table: 'users' }, server_name: 'db' }],
        },
        timestamp: new Date('2026-12-30T08:10:00Z'),
      },
    ]

    const p = chat.resumeApproval('a-hitl', false, '存在敏感字段')
    expect(mockResumeChatStream).toHaveBeenCalledWith(convId, {
      approved: false,
      reason: '存在敏感字段',
      message_id: 202,
    })
    resumeCallbacks?.onEvent({ event: 'token', data: '已按拒绝意见终止导出。' })
    resumeCallbacks?.onEvent({ event: 'done', data: convId })
    await p

    const msg = chat.conversations[0].messages[0]
    expect(msg.pendingApproval).toBeNull()
    expect(msg.status).toBe('done')
    expect(msg.hitl?.status).toBe('rejected')
    expect(msg.hitl?.reason).toBe('存在敏感字段')
  })
})
