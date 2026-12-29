import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type {
  ApprovalPayload,
  ChatAttachmentItem,
  Conversation,
  ConversationSummaryItem,
  Message,
  SSEEvent,
  TokenUsage,
} from '@/types'
import {
  createChatStream,
  createConversationApi,
  resumeChatStream,
  generateTitle,
  fetchConversations,
  fetchConversationMessages,
  deleteConversation as apiDeleteConv,
  saveConversationTitle,
  bulkDeleteMessages as apiBulkDeleteMsgs,
  deleteMessagesFrom,
  resolveMessageHitl as apiResolveMessageHitl,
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
  const selectedKbIds = ref<string[]>([])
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
      mode: useAgentMode.value ? 'agent' : 'rag',
      kb_ids: [...selectedKbIds.value],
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
        if (sc.mode) existing.mode = sc.mode
        if (Array.isArray(sc.kb_ids)) existing.kb_ids = sc.kb_ids
        if (sc.folder_id !== undefined) existing.folder_id = sc.folder_id
        if (sc.prompt_id !== undefined) existing.prompt_id = sc.prompt_id
      } else {
        conversations.value.push({
          id: sc.conversation_id,
          folder_id: sc.folder_id ?? null,
          prompt_id: sc.prompt_id ?? null,
          title: sc.title || '新对话',
          messages: [],
          mode: sc.mode,
          kb_ids: Array.isArray(sc.kb_ids) ? sc.kb_ids : [],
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
    selectedKbIds.value = []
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
          model: m.model || '',
          timestamp: new Date(m.timestamp),
          backendId: m.id,
          status: 'done',
        }
        // v2.0 top-level structured fields
        if (typeof m.reasoning === 'string' && m.reasoning) msg.reasoning = m.reasoning
        if (Array.isArray(m.sources) && m.sources.length > 0) msg.sources = m.sources
        if (Array.isArray(m.attachments) && m.attachments.length > 0) {
          msg.attachments = m.attachments
        }
        if (Array.isArray(m.steps) && m.steps.length > 0) msg.steps = m.steps
        if (m.hitl && typeof m.hitl === 'object') msg.hitl = m.hitl
        if (m.usage && typeof m.usage === 'object' && Object.keys(m.usage).length > 0) {
          msg.usage = m.usage
        }
        // Legacy metadata JSON fallback
        if (m.metadata && m.metadata !== '{}') {
          try {
            const meta = JSON.parse(m.metadata)
            if (!msg.steps && Array.isArray(meta.steps)) msg.steps = meta.steps
            if (!msg.reasoning && typeof meta.reasoning === 'string') msg.reasoning = meta.reasoning
            if (!msg.sources && Array.isArray(meta.sources)) msg.sources = meta.sources
            if (!msg.usage && meta.usage && typeof meta.usage === 'object') {
              msg.usage = meta.usage as TokenUsage
            }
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

  function setAgentMode(enabled: boolean) {
    useAgentMode.value = enabled
  }

  function toggleKbSelection(kbId: string) {
    if (selectedKbIds.value.includes(kbId)) {
      selectedKbIds.value = selectedKbIds.value.filter((id) => id !== kbId)
    } else {
      selectedKbIds.value = [...selectedKbIds.value, kbId]
    }
  }

  function clearSelectedKbs() {
    selectedKbIds.value = []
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

  function bindStreamHandlers(
    convId: string,
    userMsgId: string | null,
    assistantMsgId: string,
    initialContent: string,
    onDone?: (finalContent: string) => void,
  ) {
    let accumulatedContent = initialContent
    let lastUserBackendId: number | null = null
    let lastAssistantBackendId: number | null = null
    let finished = false
    let waitingApproval = false

    const applySavedIds = () => {
      if (userMsgId && lastUserBackendId) {
        updateMessageById(convId, userMsgId, () => ({ backendId: lastUserBackendId! }))
      }
      if (lastAssistantBackendId) {
        updateMessageById(convId, assistantMsgId, () => ({ backendId: lastAssistantBackendId! }))
      }
    }

    const onEvent = (ev: SSEEvent) => {
      if (finished) return
      if (ev.event === 'meta') {
        if (ev.data?.model) {
          updateMessageById(convId, assistantMsgId, () => ({ model: String(ev.data.model) }))
        }
      } else if (ev.event === 'token') {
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
      } else if (ev.event === 'usage') {
        if (ev.data && typeof ev.data === 'object') {
          updateMessageById(convId, assistantMsgId, () => ({
            usage: ev.data as TokenUsage,
          }))
        }
      } else if (ev.event === 'approval_required') {
        waitingApproval = true
        updateMessageById(convId, assistantMsgId, () => ({
          pendingApproval: ev.data as ApprovalPayload,
          status: 'done',
        }))
      } else if (ev.event === 'saved_msg_ids') {
        lastUserBackendId = ev.data?.user_msg_id ?? null
        lastAssistantBackendId = ev.data?.assistant_msg_id ?? null
        applySavedIds()
      } else if (ev.event === 'error') {
        finished = true
        const errText = typeof ev.data === 'string' ? ev.data : ev.data?.message || '流式生成失败'
        updateMessageById(convId, assistantMsgId, () => ({
          content: accumulatedContent
            ? `${accumulatedContent}\n\n错误：${errText}`
            : `错误：${errText}`,
          status: 'error',
          pendingApproval: null,
        }))
        applySavedIds()
        finalizeStream(convId, assistantMsgId, false)
      } else if (ev.event === 'done') {
        finished = true
        applySavedIds()
        updateMessageById(convId, assistantMsgId, (prev) => ({
          status: 'done',
          pendingApproval: waitingApproval ? prev.pendingApproval : null,
        }))
        if (!waitingApproval) {
          onDone?.(accumulatedContent)
        }
        finalizeStream(convId, assistantMsgId, false)
      }
    }

    const onError = (err: Error) => {
      if (finished) return
      finished = true
      updateMessageById(convId, assistantMsgId, () => ({
        content: accumulatedContent
          ? `${accumulatedContent}\n\n错误：${err.message}`
          : `错误：${err.message}`,
        status: 'error',
        pendingApproval: null,
      }))
      finalizeStream(convId, assistantMsgId, false)
    }

    const onComplete = () => {
      if (finished) return
      finished = true
      applySavedIds()
      updateMessageById(convId, assistantMsgId, (prev) => ({
        status: prev.status === 'streaming' ? 'done' : prev.status,
      }))
      if (!waitingApproval) {
        onDone?.(accumulatedContent)
      }
      finalizeStream(convId, assistantMsgId, false)
    }

    const onAbort = () => {
      if (finished) return
      finished = true
      finalizeStream(convId, assistantMsgId, true)
    }

    return { onEvent, onError, onComplete, onAbort }
  }

  function sendMessage(
    content: string,
    skipTitle = false,
    attachments?: ChatAttachmentItem[],
  ): Promise<void> {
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
      const userMsg = addMessageToConversation(convId, {
        role: 'user',
        content,
        status: 'done',
        ...(attachments?.length ? { attachments: [...attachments] } : {}),
      })
      const assistantMsg = addMessageToConversation(convId, {
        role: 'assistant',
        content: '',
        status: 'streaming',
      })
      if (!userMsg || !assistantMsg) {
        resolve()
        return
      }

      isStreaming.value = true
      streamingConversationId.value = convId
      streamingMessageId.value = assistantMsg.id
      pendingStreamResolve = resolve

      let titled = false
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

      const handlers = bindStreamHandlers(convId, userMsg.id, assistantMsg.id, '', (finalText) => {
        if (isFirst && finalText) {
          doTitle(`用户说: ${content}\nAI回复: ${finalText}`)
        }
      })

      currentAbortController = createChatStream(
        {
          message: content,
          conversation_id: convId,
          mode: useAgentMode.value ? 'agent' : 'rag',
          kb_ids: [...selectedKbIds.value],
          ...(attachments?.length ? { attachment_ids: attachments.map((a) => a.id) } : {}),
          ...(conv.folder_id ? { folder_id: conv.folder_id } : {}),
          ...(conv.prompt_id ? { prompt_id: conv.prompt_id } : {}),
        },
        handlers.onEvent,
        handlers.onError,
        handlers.onComplete,
        handlers.onAbort,
      )
    })
  }

  function resumeApproval(msgId: string, approved: boolean, reason = ''): Promise<void> {
    return new Promise((resolve) => {
      if (isStreaming.value) {
        resolve()
        return
      }
      const conv = activeConversation.value
      if (!conv) {
        resolve()
        return
      }
      const msg = conv.messages.find((m) => m.id === msgId)
      if (!msg) {
        resolve()
        return
      }

      const convId = conv.id
      const existingContent = msg.content || ''
      updateMessageById(convId, msgId, () => ({
        pendingApproval: null,
        status: 'streaming',
      }))

      isStreaming.value = true
      streamingConversationId.value = convId
      streamingMessageId.value = msgId
      pendingStreamResolve = resolve

      const handlers = bindStreamHandlers(convId, null, msgId, existingContent)
      currentAbortController = resumeChatStream(
        convId,
        { approved, reason },
        handlers.onEvent,
        handlers.onError,
        handlers.onComplete,
        handlers.onAbort,
      )
    })
  }

  async function createNewConversation(opts?: {
    title?: string
    folder_id?: string | null
    create_artifact?: boolean
  }): Promise<string> {
    const created = await createConversationApi({
      title: opts?.title ?? '新对话',
      folder_id: opts?.folder_id ?? undefined,
      mode: useAgentMode.value ? 'agent' : 'rag',
      kb_ids: [...selectedKbIds.value],
      create_artifact: opts?.create_artifact ?? true,
    })
    const conv: Conversation = {
      id: created.conversation_id,
      folder_id: created.folder_id ?? null,
      prompt_id: created.prompt_id ?? null,
      title: created.title || '新对话',
      messages: [],
      mode: created.mode ?? (useAgentMode.value ? 'agent' : 'rag'),
      kb_ids: Array.isArray(created.kb_ids) ? created.kb_ids : [...selectedKbIds.value],
      createdAt: created.latest ? new Date(created.latest) : new Date(),
      updatedAt: created.latest ? new Date(created.latest) : new Date(),
    }
    conversations.value.unshift(conv)
    activeConversationId.value = conv.id
    return conv.id
  }

  async function resolveMessageHitl(msgId: string, decision: 'approved' | 'rejected') {
    const conv = activeConversation.value
    if (!conv) return null
    const msg = conv.messages.find((m) => m.id === msgId)
    if (!msg?.backendId || !msg.hitl) return null
    const res = await apiResolveMessageHitl(msg.backendId, decision)
    updateMessageById(conv.id, msgId, () => ({ hitl: res.hitl }))
    return res.hitl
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
    selectedKbIds,
    loadingHistory,
    createConversation,
    createNewConversation,
    selectConversation,
    deleteConversation,
    loadConversations,
    resetConversations,
    addMessage,
    sendMessage,
    resumeApproval,
    resolveMessageHitl,
    stopStreaming,
    resendEdit,
    toggleAgentMode,
    setAgentMode,
    toggleKbSelection,
    clearSelectedKbs,
    deleteMessages,
  }
})
