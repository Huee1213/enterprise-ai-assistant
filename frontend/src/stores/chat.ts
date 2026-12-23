import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Conversation, Message, ConversationSummaryItem } from '@/types'
import {
  createChatStream,
  generateTitle,
  fetchConversations,
  fetchConversationMessages,
  deleteConversation as apiDeleteConv,
  saveConversationTitle,
  bulkDeleteMessages as apiBulkDeleteMsgs,
  deleteMessagesFrom,
} from '@/api/chat'

let msgCounter = 0
function generateId(): string {
  return `msg_${Date.now()}_${++msgCounter}`
}

export const useChatStore = defineStore('chat', () => {
  const conversations = ref<Conversation[]>([])
  const activeConversationId = ref<string | null>(null)
  const isStreaming = ref(false)
  const streamingConversationId = ref<string | null>(null)
  const streamingMessageId = ref<string | null>(null)
  const useAgentMode = ref(true)
  const loadingHistory = ref(false)

  let currentAbortController: AbortController | null = null
  let pendingStreamResolve: (() => void) | null = null
  let loadingLock = false
  let selectSeq = 0

  const activeConversation = computed(
    () => conversations.value.find((c) => c.id === activeConversationId.value) || null,
  )

  const messages = computed(() => activeConversation.value?.messages || [])

  function findConversation(convId: string): Conversation | undefined {
    return conversations.value.find((c) => c.id === convId)
  }

  function updateMessageById(
    convId: string,
    msgId: string,
    updater: (msg: Message) => Partial<Message>,
  ) {
    const conv = findConversation(convId)
    if (!conv) return
    const idx = conv.messages.findIndex((m) => m.id === msgId)
    if (idx === -1) return
    const next = [...conv.messages]
    next[idx] = { ...next[idx], ...updater(next[idx]) }
    conv.messages = next
  }

  function createConversation(addToSidebar = true): string {
    if (!addToSidebar) {
      // Entering empty draft mode: the conversation is created when the first message is sent.
      activeConversationId.value = null
      return ''
    }
    const id = `conv_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`
    conversations.value.unshift({
      id,
      title: '新对话',
      messages: [],
      createdAt: new Date(),
      updatedAt: new Date(),
    })
    activeConversationId.value = id
    return id
  }

  function mergeServerConvs(serverConvs: ConversationSummaryItem[]) {
    for (const sc of serverConvs) {
      const existing = findConversation(sc.conversation_id)
      if (existing) {
        existing.updatedAt = new Date(sc.latest)
        if (sc.title && sc.title !== '新对话') {
          existing.title = sc.title
        }
      } else {
        conversations.value.push({
          id: sc.conversation_id,
          title: sc.title || '新对话',
          messages: [],
          createdAt: new Date(sc.latest),
          updatedAt: new Date(sc.latest),
        })
      }
    }
  }

  async function loadConversations() {
    if (loadingLock) return
    loadingLock = true
    try {
      const convs = await fetchConversations()
      mergeServerConvs(convs)
      conversations.value.sort((a, b) => b.updatedAt.getTime() - a.updatedAt.getTime())
    } catch (err) {
      console.error('Failed to load conversations:', err)
    } finally {
      loadingLock = false
    }
  }

  function resetConversations() {
    stopStreaming()
    conversations.value = []
    activeConversationId.value = null
    loadingHistory.value = false
  }

  async function selectConversation(id: string) {
    const reqSeq = ++selectSeq
    const conv = findConversation(id)
    if (conv && conv.messages.length > 0) {
      activeConversationId.value = id
      loadingHistory.value = false
      return
    }

    loadingHistory.value = true
    try {
      const msgs = await fetchConversationMessages(id)
      // Drop stale response if user switched to another conversation meanwhile
      if (reqSeq !== selectSeq) return

      const mapped: Message[] = msgs.map((m) => {
        const msg: Message = {
          id: generateId(),
          role: (m.role === 'user' || m.role === 'assistant' ? m.role : 'system') as
            'user' | 'assistant' | 'system',
          content: m.content,
          timestamp: new Date(m.timestamp),
          backendId: m.id,
          status: 'done',
        }
        if (m.metadata && m.metadata !== '{}') {
          try {
            const meta = JSON.parse(m.metadata)
            if (Array.isArray(meta.steps)) msg.steps = meta.steps
            if (typeof meta.reasoning === 'string') msg.reasoning = meta.reasoning
            if (Array.isArray(meta.sources)) msg.sources = meta.sources
          } catch {
            // ignore malformed metadata
          }
        }
        return msg
      })

      const target = findConversation(id)
      if (target) {
        target.messages = mapped
      } else if (mapped.length > 0) {
        conversations.value.unshift({
          id,
          title: '对话',
          messages: mapped,
          createdAt: new Date(),
          updatedAt: new Date(),
        })
      }
      activeConversationId.value = id
    } catch (err) {
      console.error('Failed to load conversation history:', err)
    } finally {
      if (reqSeq === selectSeq) {
        loadingHistory.value = false
      }
    }
  }

  async function deleteConversation(id: string) {
    if (streamingConversationId.value === id) {
      stopStreaming()
    }
    try {
      await apiDeleteConv(id)
    } catch {
      // ignore backend delete error if already absent
    }
    const idx = conversations.value.findIndex((c) => c.id === id)
    if (idx === -1) return
    conversations.value.splice(idx, 1)
    if (activeConversationId.value !== id) return
    const nextId = conversations.value[0]?.id || null
    activeConversationId.value = nextId
    if (nextId) {
      await selectConversation(nextId)
    }
  }

  function addMessageToConversation(
    convId: string,
    msg: Omit<Message, 'id' | 'timestamp'>,
  ): Message | null {
    const conv = findConversation(convId)
    if (!conv) return null
    const created: Message = { ...msg, id: generateId(), timestamp: new Date() }
    conv.messages = [...conv.messages, created]
    conv.updatedAt = new Date()
    return created
  }

  function addMessage(msg: Omit<Message, 'id' | 'timestamp'>) {
    const conv = activeConversation.value
    if (!conv) return
    addMessageToConversation(conv.id, msg)
  }

  async function deleteMessages(msgIds: string[]) {
    const conv = activeConversation.value
    if (!conv || msgIds.length === 0) return
    const backendIds: number[] = []
    for (const mId of msgIds) {
      const msg = conv.messages.find((m) => m.id === mId)
      if (msg?.backendId) backendIds.push(msg.backendId)
    }
    if (backendIds.length > 0) {
      try {
        await apiBulkDeleteMsgs(conv.id, backendIds)
      } catch {
        // ignore
      }
    }
    conv.messages = conv.messages.filter((m) => !msgIds.includes(m.id))
  }

  function toggleAgentMode() {
    useAgentMode.value = !useAgentMode.value
  }

  function finalizeStream(convId?: string, assistantMsgId?: string, stopped = false) {
    isStreaming.value = false
    streamingConversationId.value = null
    streamingMessageId.value = null
    currentAbortController = null

    if (stopped && convId && assistantMsgId) {
      updateMessageById(convId, assistantMsgId, (prev) => ({
        content: prev.content || '已停止生成',
        status: 'stopped',
      }))
    }

    const resolveFn = pendingStreamResolve
    pendingStreamResolve = null
    resolveFn?.()
  }

  function stopStreaming() {
    const convId = streamingConversationId.value || undefined
    const msgId = streamingMessageId.value || undefined
    if (currentAbortController) {
      const controller = currentAbortController
      currentAbortController = null
      controller.abort()
    }
    if (isStreaming.value || pendingStreamResolve) {
      finalizeStream(convId, msgId, true)
    }
  }

  async function resendEdit(msgId: string, newContent: string) {
    const conv = activeConversation.value
    if (!conv || isStreaming.value) return
    const idx = conv.messages.findIndex((m) => m.id === msgId)
    if (idx === -1) return
    const msgToDelete = conv.messages[idx]
    if (msgToDelete.backendId) {
      try {
        await deleteMessagesFrom(conv.id, msgToDelete.backendId)
      } catch (err) {
        console.error('deleteMessagesFrom failed:', err)
      }
    }
    conv.messages = conv.messages.slice(0, idx)
    conv.updatedAt = new Date()
    await sendMessage(newContent, true)
  }

  function sendMessage(content: string, skipTitle = false): Promise<void> {
    return new Promise((resolve) => {
      if (isStreaming.value) {
        resolve()
        return
      }

      let conv = activeConversation.value
      if (!conv) {
        createConversation(true)
        conv = activeConversation.value
      }
      if (!conv) {
        resolve()
        return
      }

      const convId = conv.id
      const isFirst = conv.messages.length === 0 && !skipTitle
      const userMsg = addMessageToConversation(convId, { role: 'user', content, status: 'done' })
      const assistantMsg = addMessageToConversation(convId, {
        role: 'assistant',
        content: '',
        status: 'streaming',
      })
      if (!userMsg || !assistantMsg) {
        resolve()
        return
      }

      const userMsgId = userMsg.id
      const assistantMsgId = assistantMsg.id

      isStreaming.value = true
      streamingConversationId.value = convId
      streamingMessageId.value = assistantMsgId
      pendingStreamResolve = resolve

      let accumulatedContent = ''
      let titled = false
      let lastUserBackendId: number | null = null
      let lastAssistantBackendId: number | null = null
      let finished = false

      const doTitle = (full: string) => {
        if (titled) return
        titled = true
        generateTitle(full)
          .then((title) => {
            const target = findConversation(convId)
            if (target) target.title = title
            saveConversationTitle(convId, title).catch(() => {})
          })
          .catch(() => {})
      }

      const applySavedIds = () => {
        if (lastUserBackendId) {
          updateMessageById(convId, userMsgId, () => ({ backendId: lastUserBackendId! }))
        }
        if (lastAssistantBackendId) {
          updateMessageById(convId, assistantMsgId, () => ({ backendId: lastAssistantBackendId! }))
        }
      }

      currentAbortController = createChatStream(
        { message: content, conversation_id: convId, use_agent: useAgentMode.value },
        (ev) => {
          if (finished) return
          if (ev.event === 'token') {
            accumulatedContent += String(ev.data ?? '')
            updateMessageById(convId, assistantMsgId, () => ({ content: accumulatedContent }))
          } else if (ev.event === 'sources') {
            updateMessageById(convId, assistantMsgId, () => ({ sources: ev.data }))
          } else if (ev.event === 'reasoning') {
            updateMessageById(convId, assistantMsgId, (prev) => ({
              reasoning: (prev.reasoning || '') + String(ev.data ?? ''),
            }))
          } else if (ev.event === 'step' || ev.event === 'steps') {
            const list = Array.isArray(ev.data) ? ev.data : [ev.data]
            updateMessageById(convId, assistantMsgId, (prev) => ({
              steps: [
                ...(prev.steps || []),
                ...list.map((s) => ({ ...s, duration_ms: s?.duration_ms || 0 })),
              ],
            }))
          } else if (ev.event === 'saved_msg_ids') {
            lastUserBackendId = ev.data?.user_msg_id ?? null
            lastAssistantBackendId = ev.data?.assistant_msg_id ?? null
            applySavedIds()
          } else if (ev.event === 'error') {
            finished = true
            const errText =
              typeof ev.data === 'string' ? ev.data : ev.data?.message || '流式生成失败'
            updateMessageById(convId, assistantMsgId, () => ({
              content: accumulatedContent
                ? `${accumulatedContent}\n\n错误：${errText}`
                : `错误：${errText}`,
              status: 'error',
            }))
            applySavedIds()
            finalizeStream(convId, assistantMsgId, false)
          } else if (ev.event === 'done') {
            finished = true
            applySavedIds()
            updateMessageById(convId, assistantMsgId, () => ({ status: 'done' }))
            if (isFirst && accumulatedContent) {
              doTitle(`用户说: ${content}\nAI回复: ${accumulatedContent}`)
            }
            finalizeStream(convId, assistantMsgId, false)
          }
        },
        (err) => {
          if (finished) return
          finished = true
          updateMessageById(convId, assistantMsgId, () => ({
            content: accumulatedContent
              ? `${accumulatedContent}\n\n错误：${err.message}`
              : `错误：${err.message}`,
            status: 'error',
          }))
          finalizeStream(convId, assistantMsgId, false)
        },
        () => {
          if (finished) return
          finished = true
          applySavedIds()
          updateMessageById(convId, assistantMsgId, (prev) => ({
            status: prev.status === 'streaming' ? 'done' : prev.status,
          }))
          if (isFirst && accumulatedContent) {
            doTitle(`用户说: ${content}\nAI回复: ${accumulatedContent}`)
          }
          finalizeStream(convId, assistantMsgId, false)
        },
        () => {
          if (finished) return
          finished = true
          finalizeStream(convId, assistantMsgId, true)
        },
      )
    })
  }

  return {
    conversations,
    activeConversationId,
    activeConversation,
    messages,
    isStreaming,
    streamingConversationId,
    streamingMessageId,
    useAgentMode,
    loadingHistory,
    createConversation,
    selectConversation,
    deleteConversation,
    loadConversations,
    resetConversations,
    addMessage,
    sendMessage,
    stopStreaming,
    resendEdit,
    toggleAgentMode,
    deleteMessages,
  }
})
