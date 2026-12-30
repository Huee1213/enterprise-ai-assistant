import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type {
  ApprovalPayload,
  ChatAttachmentItem,
  ChatRuntimeConfig,
  Conversation,
  ConversationBulkAction,
  ConversationMessageDTO,
  ConversationSummaryItem,
  FolderDeleteMode,
  Message,
  MessageVariant,
  SSEEvent,
  TokenUsage,
} from '@/types'
import {
  createChatStream,
  createConversationApi,
  resumeChatStream,
  generateTitle,
  fetchConversations,
  fetchConversationListPayload,
  fetchConversationMessages,
  deleteConversation as apiDeleteConv,
  saveConversationTitle,
  updateConversationMeta,
  bulkConversationAction,
  regenerateConversationTitle,
  bulkDeleteMessages as apiBulkDeleteMsgs,
  clearConversationMessages as apiClearConvMsgs,
  deleteMessagesFrom,
  resolveMessageHitl as apiResolveMessageHitl,
  forkConversationApi,
  switchMessageVariantApi,
  updateMessageFeedbackApi,
} from '@/api/chat'

let msgCounter = 0
function generateId(): string {
  return `msg_${Date.now()}_${++msgCounter}`
}

function mapDtoToMessage(m: ConversationMessageDTO, existingId?: string): Message {
  const msg: Message = {
    id: existingId || generateId(),
    role: (m.role === 'user' || m.role === 'assistant' ? m.role : 'system') as
      'user' | 'assistant' | 'system',
    agent_id: m.agent_id ?? null,
    agent_name: m.agent_name || '',
    content: m.content,
    model: m.model || '',
    trace_id: m.trace_id ?? null,
    timestamp: new Date(m.timestamp),
    backendId: m.id,
    status: m.status || 'done',
    edited_at: m.edited_at ?? null,
  }
  if (typeof m.reasoning === 'string' && m.reasoning) msg.reasoning = m.reasoning
  if (Array.isArray(m.sources) && m.sources.length > 0) msg.sources = m.sources
  if (Array.isArray(m.attachments) && m.attachments.length > 0) {
    msg.attachments = m.attachments
  }
  if (Array.isArray(m.steps) && m.steps.length > 0) msg.steps = m.steps
  if (m.hitl && typeof m.hitl === 'object') msg.hitl = m.hitl
  if (m.pending_approval && typeof m.pending_approval === 'object') {
    msg.pendingApproval = m.pending_approval
  }
  if (m.feedback && typeof m.feedback === 'object') msg.feedback = m.feedback
  if (Array.isArray(m.variants) && m.variants.length > 0) {
    msg.variants = m.variants
    msg.active_variant_index = Number(m.active_variant_index ?? 0)
  }
  if (Array.isArray(m.followups) && m.followups.length > 0) msg.followups = m.followups
  if (m.usage && typeof m.usage === 'object' && Object.keys(m.usage).length > 0) {
    msg.usage = m.usage
  }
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
}

export const useChatStore = defineStore('chat', () => {
  const conversations = ref<Conversation[]>([])
  const activeConversationId = ref<string | null>(null)
  const archivedCount = ref(0)
  const isStreaming = ref(false)
  const streamingConversationId = ref<string | null>(null)
  const streamingMessageId = ref<string | null>(null)
  const streamingPhase = ref<{ phase: string; label: string } | null>(null)
  const useAgentMode = ref(true)
  const selectedKbIds = ref<string[]>([])
  const selectedAgentId = ref<string | null>(null)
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

  function sortConversations() {
    conversations.value.sort((a, b) => {
      const pinDiff = Number(Boolean(b.is_pinned)) - Number(Boolean(a.is_pinned))
      if (pinDiff !== 0) return pinDiff
      return b.updatedAt.getTime() - a.updatedAt.getTime()
    })
  }

  function syncComposerFromConversation(conv: Conversation | null | undefined) {
    if (!conv) return
    if (conv.mode === 'agent' || conv.mode === 'rag') {
      useAgentMode.value = conv.mode === 'agent'
    }
    if (Array.isArray(conv.kb_ids)) {
      selectedKbIds.value = [...conv.kb_ids]
    }
    if (conv.agent_id !== undefined) {
      selectedAgentId.value = conv.agent_id ?? null
    }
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
      agent_id: selectedAgentId.value,
      folder_id: null,
      runtime_config: {},
      checkpoint_epoch: 0,
      is_pinned: false,
      is_archived: false,
      message_count: 0,
      createdAt: new Date(),
      updatedAt: new Date(),
    })
    activeConversationId.value = id
    return id
  }

  function mergeServerConvs(serverConvs: ConversationSummaryItem[], reconcile = false) {
    const serverIds = new Set(serverConvs.map((sc) => sc.conversation_id))
    for (const sc of serverConvs) {
      const existing = findConversation(sc.conversation_id)
      if (existing) {
        existing.updatedAt = new Date(sc.latest)
        if (sc.created_at) existing.createdAt = new Date(sc.created_at)
        if (sc.title) existing.title = sc.title
        if (sc.mode) existing.mode = sc.mode
        if (Array.isArray(sc.kb_ids)) existing.kb_ids = sc.kb_ids
        if (sc.agent_id !== undefined) existing.agent_id = sc.agent_id
        if (sc.folder_id !== undefined) existing.folder_id = sc.folder_id
        if (sc.prompt_id !== undefined) existing.prompt_id = sc.prompt_id
        if (sc.runtime_config && typeof sc.runtime_config === 'object') {
          existing.runtime_config = sc.runtime_config
        }
        if (sc.forked_from_conversation_id !== undefined) {
          existing.forked_from_conversation_id = sc.forked_from_conversation_id
        }
        if (sc.forked_from_message_id !== undefined) {
          existing.forked_from_message_id = sc.forked_from_message_id
        }
        if (sc.checkpoint_epoch !== undefined) existing.checkpoint_epoch = sc.checkpoint_epoch
        if (sc.is_pinned !== undefined) existing.is_pinned = Boolean(sc.is_pinned)
        if (sc.is_archived !== undefined) existing.is_archived = Boolean(sc.is_archived)
        if (sc.archived_at !== undefined) existing.archived_at = sc.archived_at
        if (sc.message_count !== undefined) existing.message_count = sc.message_count
      } else {
        conversations.value.push({
          id: sc.conversation_id,
          folder_id: sc.folder_id ?? null,
          prompt_id: sc.prompt_id ?? null,
          agent_id: sc.agent_id ?? null,
          title: sc.title || '新对话',
          messages: [],
          mode: sc.mode,
          kb_ids: Array.isArray(sc.kb_ids) ? sc.kb_ids : [],
          runtime_config: sc.runtime_config ?? {},
          forked_from_conversation_id: sc.forked_from_conversation_id ?? null,
          forked_from_message_id: sc.forked_from_message_id ?? null,
          checkpoint_epoch: sc.checkpoint_epoch ?? 0,
          is_pinned: Boolean(sc.is_pinned),
          is_archived: Boolean(sc.is_archived),
          archived_at: sc.archived_at ?? null,
          message_count: sc.message_count ?? 0,
          createdAt: sc.created_at ? new Date(sc.created_at) : new Date(sc.latest),
          updatedAt: new Date(sc.latest),
        })
      }
    }
    if (reconcile) {
      const keepStreamingId = streamingConversationId.value
      conversations.value = conversations.value.filter(
        (c) => serverIds.has(c.id) || c.id === keepStreamingId,
      )
      if (
        activeConversationId.value &&
        !conversations.value.some((c) => c.id === activeConversationId.value)
      ) {
        activeConversationId.value = conversations.value[0]?.id || null
      }
    }
  }

  async function loadConversations() {
    if (loadingLock) return
    loadingLock = true
    try {
      let convs: ConversationSummaryItem[] = []
      if (typeof fetchConversationListPayload === 'function') {
        const payload = await fetchConversationListPayload({ archived: 'active' })
        convs = payload.conversations
        archivedCount.value = payload.archived_count
      } else {
        convs = await fetchConversations({ archived: 'active' })
      }
      mergeServerConvs(convs, true)
      sortConversations()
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
    archivedCount.value = 0
    selectedKbIds.value = []
    selectedAgentId.value = null
    loadingHistory.value = false
  }

  async function selectConversation(id: string) {
    const reqSeq = ++selectSeq
    const conv = findConversation(id)
    if (conv && conv.messages.length > 0) {
      activeConversationId.value = id
      syncComposerFromConversation(conv)
      loadingHistory.value = false
      return
    }

    loadingHistory.value = true
    try {
      const msgs = await fetchConversationMessages(id)
      if (reqSeq !== selectSeq) return

      const mapped: Message[] = msgs.map((m) => mapDtoToMessage(m))
      const target = findConversation(id)
      if (target) {
        target.messages = mapped
        target.message_count = mapped.length
        syncComposerFromConversation(target)
      } else if (mapped.length > 0) {
        conversations.value.unshift({
          id,
          title: '对话',
          messages: mapped,
          message_count: mapped.length,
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
    conv.message_count = conv.messages.length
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
    conv.message_count = conv.messages.length
  }

  async function clearMessages(convId: string) {
    if (streamingConversationId.value === convId) {
      stopStreaming()
    }
    await apiClearConvMsgs(convId)
    const target = findConversation(convId)
    if (target) {
      target.messages = []
      target.message_count = 0
      target.checkpoint_epoch = (target.checkpoint_epoch ?? 0) + 1
    }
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

  function setSelectedAgent(agentId: string | null) {
    selectedAgentId.value = agentId
  }

  function finalizeStream(convId?: string, assistantMsgId?: string, stopped = false) {
    isStreaming.value = false
    streamingConversationId.value = null
    streamingMessageId.value = null
    streamingPhase.value = null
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
    conv.message_count = conv.messages.length
    conv.updatedAt = new Date()
    await sendMessage(newContent, true)
  }

  function bindStreamHandlers(
    convId: string,
    userMsgId: string | null,
    assistantMsgId: string,
    initialContent: string,
    onDone?: (finalContent: string) => void,
    onFinalized?: (info: {
      content: string
      status: 'done' | 'error' | 'waiting_approval'
      traceId: string | null
    }) => void,
  ) {
    let accumulatedContent = initialContent
    let lastUserBackendId: number | null = null
    let lastAssistantBackendId: number | null = null
    let lastTraceId: string | null = null
    let finished = false
    let waitingApproval = false

    const applySavedIds = () => {
      if (userMsgId && lastUserBackendId) {
        updateMessageById(convId, userMsgId, () => ({ backendId: lastUserBackendId! }))
      }
      if (lastAssistantBackendId || lastTraceId) {
        updateMessageById(convId, assistantMsgId, (prev) => ({
          backendId: lastAssistantBackendId ?? prev.backendId,
          trace_id: lastTraceId ?? prev.trace_id,
        }))
      }
    }

    const onEvent = (ev: SSEEvent) => {
      if (finished) return
      if (ev.event === 'meta') {
        updateMessageById(convId, assistantMsgId, (prev) => ({
          model: ev.data?.model ? String(ev.data.model) : prev.model,
          agent_id:
            typeof ev.data?.agent_id === 'string' && ev.data.agent_id
              ? ev.data.agent_id
              : prev.agent_id,
          agent_name:
            typeof ev.data?.agent_name === 'string' && ev.data.agent_name
              ? ev.data.agent_name
              : prev.agent_name,
        }))
        if (typeof ev.data?.agent_id === 'string' && ev.data.agent_id) {
          const target = findConversation(convId)
          if (target) target.agent_id = ev.data.agent_id
          if (activeConversationId.value === convId) {
            selectedAgentId.value = ev.data.agent_id
          }
        }
      } else if (ev.event === 'status') {
        if (ev.data && typeof ev.data === 'object') {
          streamingPhase.value = {
            phase: String(ev.data.phase || 'working'),
            label: String(ev.data.label || '正在处理...'),
          }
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
      } else if (ev.event === 'followups') {
        if (Array.isArray(ev.data)) {
          updateMessageById(convId, assistantMsgId, () => ({
            followups: ev.data.map((q: unknown) => String(q)).filter(Boolean),
          }))
        }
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
          status: 'waiting_approval',
        }))
      } else if (ev.event === 'saved_msg_ids') {
        lastUserBackendId = ev.data?.user_msg_id ?? null
        lastAssistantBackendId = ev.data?.assistant_msg_id ?? null
        lastTraceId = ev.data?.trace_id ?? lastTraceId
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
        onFinalized?.({ content: accumulatedContent, status: 'error', traceId: lastTraceId })
        finalizeStream(convId, assistantMsgId, false)
      } else if (ev.event === 'done') {
        finished = true
        applySavedIds()
        const finalStatus = waitingApproval ? 'waiting_approval' : 'done'
        updateMessageById(convId, assistantMsgId, (prev) => ({
          status: finalStatus,
          pendingApproval: waitingApproval ? prev.pendingApproval : null,
        }))
        onFinalized?.({
          content: accumulatedContent,
          status: finalStatus,
          traceId: lastTraceId,
        })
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
      onFinalized?.({ content: accumulatedContent, status: 'error', traceId: lastTraceId })
      finalizeStream(convId, assistantMsgId, false)
    }

    const onComplete = () => {
      if (finished) return
      finished = true
      applySavedIds()
      const finalStatus = waitingApproval ? 'waiting_approval' : 'done'
      updateMessageById(convId, assistantMsgId, (prev) => ({
        status: prev.status === 'streaming' ? finalStatus : prev.status,
      }))
      onFinalized?.({ content: accumulatedContent, status: finalStatus, traceId: lastTraceId })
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
    extraOpts?: {
      runtime_overrides?: ChatRuntimeConfig
      prompt_variables?: Record<string, string>
      canvas_artifact_id?: string | null
    },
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
      const effectiveAgentId = conv.agent_id ?? selectedAgentId.value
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
      streamingPhase.value = { phase: 'connecting', label: '正在连接智能体...' }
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
          ...(effectiveAgentId ? { agent_id: effectiveAgentId } : {}),
          ...(attachments?.length ? { attachment_ids: attachments.map((a) => a.id) } : {}),
          ...(conv.folder_id ? { folder_id: conv.folder_id } : {}),
          ...(conv.prompt_id ? { prompt_id: conv.prompt_id } : {}),
          ...(extraOpts?.runtime_overrides
            ? { runtime_overrides: extraOpts.runtime_overrides }
            : {}),
          ...(extraOpts?.prompt_variables ? { prompt_variables: extraOpts.prompt_variables } : {}),
          ...(extraOpts?.canvas_artifact_id
            ? { canvas_artifact_id: extraOpts.canvas_artifact_id }
            : {}),
        },
        handlers.onEvent,
        handlers.onError,
        handlers.onComplete,
        handlers.onAbort,
      )
    })
  }

  function regenerateMessage(
    assistantMsgId: string,
    opts?: {
      mode?: 'agent' | 'rag'
      runtime_overrides?: ChatRuntimeConfig
      canvas_artifact_id?: string | null
    },
  ): Promise<void> {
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
      const idx = conv.messages.findIndex((m) => m.id === assistantMsgId)
      if (idx === -1) {
        resolve()
        return
      }
      const targetMsg = conv.messages[idx]
      if (targetMsg.role !== 'assistant' || !targetMsg.backendId) {
        resolve()
        return
      }

      const prevVariants: MessageVariant[] =
        Array.isArray(targetMsg.variants) && targetMsg.variants.length > 0
          ? [...targetMsg.variants]
          : [
              {
                content: targetMsg.content,
                model: targetMsg.model || '',
                agent_id: targetMsg.agent_id ?? null,
                agent_name: targetMsg.agent_name || '',
                reasoning: targetMsg.reasoning || '',
                sources: targetMsg.sources ? [...targetMsg.sources] : [],
                steps: targetMsg.steps ? [...targetMsg.steps] : [],
                usage: targetMsg.usage ? { ...targetMsg.usage } : {},
                trace_id: targetMsg.trace_id ?? null,
                status: targetMsg.status || 'done',
                created_at: targetMsg.timestamp.toISOString(),
              },
            ]

      const convId = conv.id
      const regenMode = opts?.mode ?? (useAgentMode.value ? 'agent' : 'rag')
      updateMessageById(convId, assistantMsgId, () => ({
        content: '',
        reasoning: '',
        sources: [],
        steps: [],
        followups: [],
        pendingApproval: null,
        variants: prevVariants,
        status: 'streaming',
      }))

      isStreaming.value = true
      streamingConversationId.value = convId
      streamingMessageId.value = assistantMsgId
      streamingPhase.value = { phase: 'connecting', label: '正在重新生成回复...' }
      pendingStreamResolve = resolve

      const handlers = bindStreamHandlers(
        convId,
        null,
        assistantMsgId,
        '',
        undefined,
        ({ status, traceId }) => {
          const curConv = findConversation(convId)
          const curMsg = curConv?.messages.find((m) => m.id === assistantMsgId)
          if (!curMsg) return
          const newVar: MessageVariant = {
            content: curMsg.content,
            model: curMsg.model || '',
            agent_id: curMsg.agent_id ?? null,
            agent_name: curMsg.agent_name || '',
            reasoning: curMsg.reasoning || '',
            sources: curMsg.sources ? [...curMsg.sources] : [],
            steps: curMsg.steps ? [...curMsg.steps] : [],
            usage: curMsg.usage ? { ...curMsg.usage } : {},
            trace_id: traceId ?? curMsg.trace_id ?? null,
            status,
            created_at: new Date().toISOString(),
          }
          const merged = [...prevVariants, newVar]
          updateMessageById(convId, assistantMsgId, () => ({
            variants: merged,
            active_variant_index: merged.length - 1,
          }))
        },
      )

      currentAbortController = createChatStream(
        {
          message: '',
          conversation_id: convId,
          mode: regenMode,
          kb_ids: [...selectedKbIds.value],
          regenerate_message_id: targetMsg.backendId,
          ...(conv.agent_id || selectedAgentId.value
            ? { agent_id: conv.agent_id ?? selectedAgentId.value }
            : {}),
          ...(conv.prompt_id ? { prompt_id: conv.prompt_id } : {}),
          ...(opts?.runtime_overrides ? { runtime_overrides: opts.runtime_overrides } : {}),
          ...(opts?.canvas_artifact_id ? { canvas_artifact_id: opts.canvas_artifact_id } : {}),
        },
        handlers.onEvent,
        handlers.onError,
        handlers.onComplete,
        handlers.onAbort,
      )
    })
  }

  async function switchMessageVariant(convId: string, msgId: string, variantIndex: number) {
    const conv = findConversation(convId)
    const msg = conv?.messages.find((m) => m.id === msgId)
    if (!conv || !msg?.backendId) return
    const updated = await switchMessageVariantApi(convId, msg.backendId, variantIndex)
    const mapped = mapDtoToMessage(updated, msg.id)
    updateMessageById(convId, msgId, () => mapped)
  }

  async function submitMessageFeedback(
    convId: string,
    msgId: string,
    payload: { rating: 'up' | 'down' | null; reasons?: string[]; comment?: string },
  ) {
    const conv = findConversation(convId)
    const msg = conv?.messages.find((m) => m.id === msgId)
    if (!conv || !msg?.backendId) return null
    const res = await updateMessageFeedbackApi(msg.backendId, payload)
    updateMessageById(convId, msgId, () => ({ feedback: res.feedback }))
    return res.feedback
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
      const pendingTools = msg.pendingApproval?.tools ?? []
      const toolNames = pendingTools.map((t) => t.name).join(', ') || '敏感工具调用'
      updateMessageById(convId, msgId, () => ({
        pendingApproval: null,
        status: 'streaming',
      }))

      isStreaming.value = true
      streamingConversationId.value = convId
      streamingMessageId.value = msgId
      streamingPhase.value = {
        phase: 'approval',
        label: approved ? '审批已通过，继续执行...' : '审批已拒绝，正在整理回复...',
      }
      pendingStreamResolve = resolve

      const handlers = bindStreamHandlers(
        convId,
        null,
        msgId,
        existingContent,
        undefined,
        ({ status }) => {
          if (status !== 'waiting_approval') {
            updateMessageById(convId, msgId, () => ({
              hitl: {
                tool: toolNames,
                title: '人工审批决议',
                summary: `工具调用：${toolNames}${reason.trim() ? `（理由：${reason.trim()}）` : ''}`,
                payload: Object.fromEntries(
                  pendingTools.map((t, i) => [
                    t.name || `tool_${i}`,
                    JSON.stringify(t.args ?? {}).slice(0, 180),
                  ]),
                ),
                status: approved ? 'approved' : 'rejected',
                reason: reason.trim(),
              },
            }))
          }
        },
      )
      currentAbortController = resumeChatStream(
        convId,
        { approved, reason, ...(msg.backendId ? { message_id: msg.backendId } : {}) },
        handlers.onEvent,
        handlers.onError,
        handlers.onComplete,
        handlers.onAbort,
      )
    })
  }

  function applyServerSummary(conv: Conversation, updated: ConversationSummaryItem) {
    conv.title = updated.title || conv.title
    conv.folder_id = updated.folder_id ?? null
    conv.prompt_id = updated.prompt_id ?? null
    if (updated.agent_id !== undefined) conv.agent_id = updated.agent_id
    if (updated.mode === 'agent' || updated.mode === 'rag') conv.mode = updated.mode
    if (Array.isArray(updated.kb_ids)) conv.kb_ids = updated.kb_ids
    if (updated.runtime_config && typeof updated.runtime_config === 'object') {
      conv.runtime_config = updated.runtime_config
    }
    if (updated.forked_from_conversation_id !== undefined) {
      conv.forked_from_conversation_id = updated.forked_from_conversation_id
    }
    if (updated.forked_from_message_id !== undefined) {
      conv.forked_from_message_id = updated.forked_from_message_id
    }
    if (updated.checkpoint_epoch !== undefined) {
      conv.checkpoint_epoch = updated.checkpoint_epoch
    }
    if (updated.is_pinned !== undefined) conv.is_pinned = Boolean(updated.is_pinned)
    if (updated.is_archived !== undefined) conv.is_archived = Boolean(updated.is_archived)
    if (updated.archived_at !== undefined) conv.archived_at = updated.archived_at
    if (updated.message_count !== undefined) conv.message_count = updated.message_count
    if (updated.latest) conv.updatedAt = new Date(updated.latest)
  }

  async function createNewConversation(opts?: {
    title?: string
    folder_id?: string | null
    agent_id?: string | null
    prompt_id?: string | null
    create_artifact?: boolean
    inheritFolderDefaults?: boolean
  }): Promise<string> {
    const inherit = Boolean(opts?.inheritFolderDefaults && opts?.folder_id)
    const explicitAgentId =
      opts?.agent_id !== undefined ? opts.agent_id : inherit ? undefined : selectedAgentId.value
    const created = await createConversationApi({
      title: opts?.title ?? '新对话',
      folder_id: opts?.folder_id ?? null,
      ...(explicitAgentId ? { agent_id: explicitAgentId } : {}),
      ...(opts?.prompt_id ? { prompt_id: opts.prompt_id } : {}),
      ...(inherit
        ? {}
        : {
            mode: useAgentMode.value ? 'agent' : 'rag',
            kb_ids: [...selectedKbIds.value],
          }),
      create_artifact: opts?.create_artifact ?? true,
    })
    const conv: Conversation = {
      id: created.conversation_id,
      folder_id: created.folder_id ?? null,
      prompt_id: created.prompt_id ?? opts?.prompt_id ?? null,
      agent_id: created.agent_id ?? explicitAgentId ?? null,
      title: created.title || '新对话',
      messages: [],
      mode: created.mode ?? (useAgentMode.value ? 'agent' : 'rag'),
      kb_ids: Array.isArray(created.kb_ids)
        ? created.kb_ids
        : inherit
          ? []
          : [...selectedKbIds.value],
      runtime_config: created.runtime_config ?? {},
      forked_from_conversation_id: created.forked_from_conversation_id ?? null,
      forked_from_message_id: created.forked_from_message_id ?? null,
      checkpoint_epoch: created.checkpoint_epoch ?? 0,
      is_pinned: Boolean(created.is_pinned),
      is_archived: Boolean(created.is_archived),
      archived_at: created.archived_at ?? null,
      message_count: created.message_count ?? 0,
      createdAt: created.created_at
        ? new Date(created.created_at)
        : created.latest
          ? new Date(created.latest)
          : new Date(),
      updatedAt: created.latest ? new Date(created.latest) : new Date(),
    }
    conversations.value.unshift(conv)
    sortConversations()
    activeConversationId.value = conv.id
    if (inherit) {
      syncComposerFromConversation(conv)
    }
    return conv.id
  }

  async function forkConversation(
    convId: string,
    upToMessageId?: number | null,
    title?: string,
    copyArtifact = false,
  ): Promise<string> {
    const created = await forkConversationApi(convId, {
      ...(upToMessageId ? { up_to_message_id: upToMessageId } : {}),
      ...(title ? { title } : {}),
      copy_artifact: copyArtifact,
    })
    mergeServerConvs([created], false)
    sortConversations()
    await selectConversation(created.conversation_id)
    return created.conversation_id
  }

  async function updateRuntimeConfig(convId: string, patch: ChatRuntimeConfig | null) {
    const updated = await updateConversationMeta(convId, { runtime_config: patch })
    const target = findConversation(convId)
    if (target) {
      applyServerSummary(target, updated)
    }
    return updated
  }

  async function switchConversationAgent(convId: string, agentId: string | null) {
    selectedAgentId.value = agentId
    const updated = await updateConversationMeta(convId, { agent_id: agentId })
    const target = findConversation(convId)
    if (target) {
      applyServerSummary(target, updated)
    }
  }

  async function renameConversation(id: string, title: string) {
    const clean = title.trim()
    if (!clean) return
    const updated = await updateConversationMeta(id, { title: clean })
    const target = findConversation(id)
    if (target) {
      applyServerSummary(target, updated)
      sortConversations()
    }
  }

  async function regenerateTitle(id: string): Promise<string> {
    const nextTitle = await regenerateConversationTitle(id)
    const target = findConversation(id)
    if (target && nextTitle) {
      target.title = nextTitle
    }
    return nextTitle
  }

  async function moveConversation(id: string, folderId: string | null) {
    const updated = await updateConversationMeta(id, { folder_id: folderId })
    const target = findConversation(id)
    if (target) {
      applyServerSummary(target, updated)
      sortConversations()
    }
  }

  async function togglePinConversation(id: string): Promise<boolean> {
    const target = findConversation(id)
    const nextPinned = !Boolean(target?.is_pinned)
    const updated = await updateConversationMeta(id, { is_pinned: nextPinned })
    if (target) {
      applyServerSummary(target, updated)
      sortConversations()
    }
    return nextPinned
  }

  async function archiveConversation(id: string) {
    if (streamingConversationId.value === id) {
      stopStreaming()
    }
    await updateConversationMeta(id, { is_archived: true })
    const idx = conversations.value.findIndex((c) => c.id === id)
    if (idx !== -1) {
      conversations.value.splice(idx, 1)
      archivedCount.value += 1
    }
    if (activeConversationId.value === id) {
      const nextId = conversations.value[0]?.id || null
      activeConversationId.value = nextId
      if (nextId) {
        await selectConversation(nextId)
      }
    }
  }

  async function unarchiveConversation(id: string) {
    const updated = await updateConversationMeta(id, { is_archived: false })
    archivedCount.value = Math.max(0, archivedCount.value - 1)
    mergeServerConvs([updated], false)
    sortConversations()
  }

  async function bulkActionConversations(
    ids: string[],
    action: ConversationBulkAction,
    folderId?: string | null,
  ) {
    if (!ids.length) return { affected: 0 }
    if ((action === 'delete' || action === 'archive') && streamingConversationId.value) {
      if (ids.includes(streamingConversationId.value)) {
        stopStreaming()
      }
    }
    const res = await bulkConversationAction({
      conversation_ids: ids,
      action,
      ...(action === 'move' ? { folder_id: folderId ?? null } : {}),
    })
    const idSet = new Set(ids)
    if (action === 'move') {
      for (const c of conversations.value) {
        if (idSet.has(c.id)) {
          c.folder_id = res.folder_id ?? folderId ?? null
          c.updatedAt = new Date()
        }
      }
      sortConversations()
    } else if (action === 'pin' || action === 'unpin') {
      const nextPin = action === 'pin'
      for (const c of conversations.value) {
        if (idSet.has(c.id)) c.is_pinned = nextPin
      }
      sortConversations()
    } else if (action === 'archive') {
      const removed = conversations.value.filter((c) => idSet.has(c.id)).length
      conversations.value = conversations.value.filter((c) => !idSet.has(c.id))
      archivedCount.value += removed
      if (activeConversationId.value && idSet.has(activeConversationId.value)) {
        activeConversationId.value = conversations.value[0]?.id || null
      }
    } else if (action === 'unarchive') {
      archivedCount.value = Math.max(0, archivedCount.value - res.affected)
      await loadConversations()
    } else if (action === 'delete') {
      conversations.value = conversations.value.filter((c) => !idSet.has(c.id))
      if (activeConversationId.value && idSet.has(activeConversationId.value)) {
        activeConversationId.value = conversations.value[0]?.id || null
      }
    }
    return { affected: res.affected }
  }

  function applyFolderDeletionLocally(
    folderId: string,
    mode: FolderDeleteMode,
    targetFolderId?: string | null,
  ) {
    if (mode === 'delete_conversations') {
      const removedActive = conversations.value.filter((c) => c.folder_id === folderId)
      if (
        streamingConversationId.value &&
        removedActive.some((c) => c.id === streamingConversationId.value)
      ) {
        stopStreaming()
      }
      conversations.value = conversations.value.filter((c) => c.folder_id !== folderId)
      if (
        activeConversationId.value &&
        removedActive.some((c) => c.id === activeConversationId.value)
      ) {
        activeConversationId.value = conversations.value[0]?.id || null
      }
      return
    }
    const nextFolderId = mode === 'move_to_folder' ? (targetFolderId ?? null) : null
    for (const c of conversations.value) {
      if (c.folder_id === folderId) {
        c.folder_id = nextFolderId
      }
    }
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

  async function setConversationPrompt(convId: string, promptId: string | null) {
    const updated = await updateConversationMeta(convId, { prompt_id: promptId })
    const target = conversations.value.find((c) => c.id === convId)
    if (target) {
      applyServerSummary(target, updated)
    }
    return updated
  }

  return {
    conversations,
    activeConversationId,
    activeConversation,
    archivedCount,
    messages,
    isStreaming,
    streamingConversationId,
    streamingMessageId,
    streamingPhase,
    useAgentMode,
    selectedKbIds,
    selectedAgentId,
    loadingHistory,
    createConversation,
    createNewConversation,
    selectConversation,
    deleteConversation,
    renameConversation,
    regenerateTitle,
    moveConversation,
    switchConversationAgent,
    setConversationPrompt,
    updateRuntimeConfig,
    forkConversation,
    togglePinConversation,
    archiveConversation,
    unarchiveConversation,
    bulkActionConversations,
    applyFolderDeletionLocally,
    loadConversations,
    resetConversations,
    addMessage,
    sendMessage,
    regenerateMessage,
    switchMessageVariant,
    submitMessageFeedback,
    resumeApproval,
    resolveMessageHitl,
    stopStreaming,
    resendEdit,
    toggleAgentMode,
    setAgentMode,
    setSelectedAgent,
    toggleKbSelection,
    clearSelectedKbs,
    deleteMessages,
    clearMessages,
  }
})
