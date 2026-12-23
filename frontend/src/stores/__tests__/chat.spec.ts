import { describe, it, expect, beforeEach, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { SSEEvent } from '@/types'

type StreamCallbacks = {
  onEvent: (ev: SSEEvent) => void
  onError: (err: Error) => void
  onComplete: () => void
  onAbort?: () => void
}

let activeCallbacks: StreamCallbacks | null = null
let resumeCallbacks: StreamCallbacks | null = null

vi.mock('@/api/chat', () => ({
  createChatStream: (
    _req: unknown,
    onEvent: (ev: SSEEvent) => void,
    onError: (err: Error) => void,
    onComplete: () => void,
    onAbort?: () => void,
  ) => {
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
  generateTitle: vi.fn().mockResolvedValue('生成的标题'),
  fetchConversations: vi.fn().mockResolvedValue([]),
  fetchConversationMessages: vi.fn().mockResolvedValue([]),
  deleteConversation: vi.fn().mockResolvedValue(undefined),
  saveConversationTitle: vi.fn().mockResolvedValue(undefined),
  bulkDeleteMessages: vi.fn().mockResolvedValue(undefined),
  deleteMessagesFrom: vi.fn().mockResolvedValue(undefined),
}))

import { useChatStore } from '../chat'

describe('chat store streaming isolation', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    activeCallbacks = null
    resumeCallbacks = null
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
})
