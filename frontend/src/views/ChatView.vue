<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { SplitterGroup, SplitterPanel, SplitterResizeHandle } from 'reka-ui'
import {
  Archive,
  ArrowDown,
  ChevronDown,
  ChevronUp,
  Database,
  Download,
  Eraser,
  FileText,
  GitBranch,
  Inbox,
  Layers,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Search,
  Settings2,
  Sparkles,
  Trash2,
  X,
} from '@lucide/vue'
import { useChatStore } from '@/stores/chat'
import { usePreferencesStore } from '@/stores/preferences'
import { deleteChatAttachment, exportConversation, parseChatAttachments } from '@/api/chat'
import { listArtifacts } from '@/api/artifacts'
import { useAgentProfilesQuery } from '@/queries/agents'
import { useChatMetaQuery, useChatSuggestionsQuery } from '@/queries/chat'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import { useFoldersQuery, useInvalidateFolders } from '@/queries/folders'
import { usePromptsQuery } from '@/queries/prompts'
import { filterUploadFiles, SUPPORTED_FORMAT_HINT, UPLOAD_BATCH_SIZE } from '@/utils/upload'
import type {
  AgentProfile,
  CanvasArtifact,
  ChatAttachmentItem,
  ChatRuntimeConfig,
  ConversationFolder,
  Message,
  PromptTemplate,
  Source,
} from '@/types'
import { resolveAgentColorDot, resolveAgentIcon } from '@/components/agents/agentMeta'
import { resolveFolderColorDot, resolveFolderIcon } from '@/components/folders/folderMeta'
import FolderFormDialog from '@/components/folders/FolderFormDialog.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import ChatInput, { type UploadedItemSummary } from '@/components/chat/ChatInput.vue'
import ChatMessageItem from '@/components/chat/ChatMessageItem.vue'
import ChatCanvasPanel from '@/components/chat/ChatCanvasPanel.vue'
import ChatCitationSheet from '@/components/chat/ChatCitationSheet.vue'
import ChatContextDrawer from '@/components/chat/ChatContextDrawer.vue'
import ChatPromptPickerDialog from '@/components/chat/ChatPromptPickerDialog.vue'
import ChatToEvalDialog from '@/components/chat/ChatToEvalDialog.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

type CanvasMotion = 'idle' | 'opening' | 'closing' | 'closing-max' | 'expanding' | 'restoring'

const route = useRoute()
const router = useRouter()
const chat = useChatStore()
const preferences = usePreferencesStore()
const kbQuery = useKnowledgeBasesQuery(false)
const agentsQuery = useAgentProfilesQuery(true, 'available')
const foldersQuery = useFoldersQuery(true)
const promptsQuery = usePromptsQuery(true)
const metaQuery = useChatMetaQuery()
const suggestionsQuery = useChatSuggestionsQuery(computed(() => chat.selectedKbIds))
const invalidateFolders = useInvalidateFolders()

const scrollRef = useTemplateRef<HTMLDivElement>('scrollRef')
const chatPanelRef = useTemplateRef<{ getSize?: () => number }>('chatPanelRef')
const canvasPanelRef = useTemplateRef<{ getSize?: () => number }>('canvasPanelRef')
const canvasInnerRef = useTemplateRef<InstanceType<typeof ChatCanvasPanel>>('canvasInnerRef')
const chatInputRef = useTemplateRef<InstanceType<typeof ChatInput>>('chatInputRef')
const titleInputRef = useTemplateRef<HTMLInputElement>('titleInputRef')
const searchInputRef = useTemplateRef<{ $el?: HTMLInputElement; focus?: () => void }>(
  'searchInputRef',
)

// Canvas layout state
const canvasOpen = ref(false)
const canvasExpanded = ref(false)
const canvasMotion = ref<CanvasMotion>('idle')
const chatFlexFrom = ref(46)
const canvasFlexFrom = ref(54)
const hasCanvasArtifact = ref(false)
const activeArtifactSummary = ref<CanvasArtifact | null>(null)

// Drawers & Dialogs
const citationOpen = ref(false)
const citationSources = ref<Source[]>([])
const citationIndex = ref(0)
const contextDrawerOpen = ref(false)
const contextDrawerTab = ref<'params' | 'context' | 'memory'>('params')
const promptPickerOpen = ref(false)
const pendingPromptVars = ref<Record<string, string> | null>(null)
const evalDialogOpen = ref(false)
const evalTargetMsg = ref<Message | null>(null)
const evalPrevQuery = ref('')

// In-conversation Search
const searchBarOpen = ref(false)
const searchQuery = ref('')
const searchHitCursor = ref(0)
let searchComposing = false

// Smart sticky scroll
const showScrollBottom = ref(false)

// Misc UI states
const hitlBusyId = ref<string | null>(null)
const uploadingFiles = ref(false)
const uploadedItems = ref<UploadedItemSummary[]>([])
const pendingAttachments = ref<ChatAttachmentItem[]>([])
const editingTitle = ref(false)
const draftConvTitle = ref('')
const regeneratingTitle = ref(false)
const folderFormOpen = ref(false)
const editingFolderTarget = ref<ConversationFolder | null>(null)
const deleteConfirmOpen = ref(false)
const deletingConv = ref(false)
const clearConfirmOpen = ref(false)
const clearingMsgs = ref(false)
let titleComposing = false
let canvasMotionTimer: ReturnType<typeof setTimeout> | null = null

const conv = computed(() => chat.activeConversation)
const chatMeta = computed(() => metaQuery.data.value ?? null)
const knowledgeBases = computed(() => kbQuery.data.value ?? [])
const availableAgents = computed<AgentProfile[]>(() => agentsQuery.data.value ?? [])
const availablePrompts = computed<PromptTemplate[]>(() => promptsQuery.data.value ?? [])
const kbSuggestions = computed(() => suggestionsQuery.data.value ?? [])

const activeAgent = computed<AgentProfile | null>(() => {
  const list = availableAgents.value
  if (!list.length) return null
  const preferredId = conv.value?.agent_id ?? chat.selectedAgentId
  if (preferredId) {
    const matched = list.find((a) => a.id === preferredId)
    if (matched) return matched
  }
  return list.find((a) => a.is_default) ?? list[0] ?? null
})

const activePrompt = computed(() => {
  const pid = conv.value?.prompt_id
  if (!pid) return null
  return availablePrompts.value.find((p) => p.id === pid) ?? null
})

const folders = computed(() => foldersQuery.data.value ?? [])
const activeFolder = computed<ConversationFolder | null>(() => {
  const fid = conv.value?.folder_id
  if (!fid) return null
  return folders.value.find((f) => f.id === fid) ?? null
})

const activeFolderKbNames = computed(() => {
  const ids = activeFolder.value?.default_kb_ids ?? []
  if (!ids.length) return []
  const map = new Map(knowledgeBases.value.map((k) => [k.id, k.name]))
  return ids.map((id) => map.get(id)).filter((n): n is string => Boolean(n))
})

const effectiveWebSearch = computed(() => {
  const rc = conv.value?.runtime_config
  if (typeof rc?.enable_web_search === 'boolean') return rc.enable_web_search
  return Boolean(chatMeta.value?.enable_web_search ?? true)
})

const includeCanvasCtx = computed(() => Boolean(conv.value?.runtime_config?.include_canvas_context))

const runtimeOverrideCount = computed(() => {
  const rc = conv.value?.runtime_config
  if (!rc) return 0
  let cnt = 0
  if (rc.model) cnt += 1
  if (typeof rc.temperature === 'number') cnt += 1
  if (typeof rc.max_tokens === 'number') cnt += 1
  if (typeof rc.enable_web_search === 'boolean') cnt += 1
  if (rc.strict_citation) cnt += 1
  if (rc.enable_memory === false) cnt += 1
  if (rc.include_canvas_context) cnt += 1
  return cnt
})

const lastAssistantMsgId = computed<string | null>(() => {
  const list = conv.value?.messages ?? []
  for (let i = list.length - 1; i >= 0; i--) {
    if (list[i]!.role === 'assistant') return list[i]!.id
  }
  return null
})

const searchMatchedMsgIds = computed<string[]>(() => {
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return []
  return (conv.value?.messages ?? [])
    .filter((m) => (m.content || '').toLowerCase().includes(q))
    .map((m) => m.id)
})

const splitterMotionStyle = computed(() => ({
  '--chat-from': String(chatFlexFrom.value),
  '--canvas-from': String(canvasFlexFrom.value),
}))

watch(availableAgents, (list) => {
  if (list.length && !chat.selectedAgentId && !conv.value?.agent_id) {
    const def = list.find((a) => a.is_default) ?? list[0]
    if (def) chat.setSelectedAgent(def.id)
  }
})

const startingFromPrompt = ref(false)
watch(
  () => route.query.prompt_id,
  async (rawPid) => {
    const pid = typeof rawPid === 'string' ? rawPid.trim() : ''
    if (!pid || startingFromPrompt.value) return
    startingFromPrompt.value = true
    const nextQuery = { ...route.query }
    delete nextQuery.prompt_id
    void router.replace({ query: nextQuery })
    try {
      const matched = availablePrompts.value.find((p) => p.id === pid)
      await chat.createNewConversation({
        prompt_id: pid,
        title: matched ? `调试 · ${matched.name}` : '提示词对话',
      })
      toast.success(
        matched ? `已启用提示词「${matched.name}」进行对话` : '已启用提示词模板进行对话',
      )
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '绑定提示词创建对话失败')
    } finally {
      startingFromPrompt.value = false
    }
  },
  { immediate: true },
)

// Keyboard shortcut: Ctrl/Cmd+F opens in-conversation search when viewing chat
function handleGlobalKeydown(ev: KeyboardEvent) {
  if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'f' && conv.value?.messages.length) {
    const target = ev.target as HTMLElement | null
    if (target?.closest('.tiptap-canvas')) return
    ev.preventDefault()
    void openSearchBar()
  }
}

onMounted(async () => {
  window.addEventListener('keydown', handleGlobalKeydown)
  if (!chat.conversations.length) {
    await chat.loadConversations()
  }
  if (!chat.activeConversationId && chat.conversations[0]) {
    await chat.selectConversation(chat.conversations[0].id)
  } else if (chat.activeConversationId && !chat.messages.length) {
    await chat.selectConversation(chat.activeConversationId)
  }
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleGlobalKeydown)
  clearCanvasMotionTimer()
})

// ── Scroll management ────────────────────────────────────────────────────
function isNearBottom(): boolean {
  const el = scrollRef.value
  if (!el) return true
  return el.scrollHeight - el.scrollTop - el.clientHeight < 100
}

function handleMessagesScroll() {
  showScrollBottom.value = !isNearBottom()
}

function scrollToBottom(force = false) {
  void nextTick(() => {
    const el = scrollRef.value
    if (!el) return
    if (!force && !isNearBottom()) {
      showScrollBottom.value = true
      return
    }
    if (typeof el.scrollTo === 'function') {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
    } else {
      el.scrollTop = el.scrollHeight
    }
    showScrollBottom.value = false
  })
}

let artifactProbeSeq = 0
async function probeArtifactForConv(convId: string | null) {
  const seq = ++artifactProbeSeq
  if (!convId) {
    hasCanvasArtifact.value = false
    activeArtifactSummary.value = null
    closeCanvas(true)
    return
  }
  try {
    const items = await listArtifacts(convId)
    if (seq !== artifactProbeSeq) return
    const found = items[0] ?? null
    hasCanvasArtifact.value = Boolean(found)
    activeArtifactSummary.value = found
    if (found) {
      if (
        !canvasOpen.value ||
        canvasMotion.value === 'closing' ||
        canvasMotion.value === 'closing-max'
      ) {
        openCanvas(true)
      }
    } else if (canvasOpen.value) {
      closeCanvas(false)
    }
  } catch {
    if (seq !== artifactProbeSeq) return
    hasCanvasArtifact.value = false
    activeArtifactSummary.value = null
  }
}

watch(
  () => chat.activeConversationId,
  (id, prevId) => {
    editingTitle.value = false
    searchQuery.value = ''
    searchBarOpen.value = false
    pendingPromptVars.value = null
    if (prevId !== undefined && id !== prevId) {
      pendingAttachments.value = []
      uploadedItems.value = []
    }
    void probeArtifactForConv(id)
    scrollToBottom(true)
  },
  { immediate: true },
)

watch(
  () => chat.messages.length,
  () => {
    scrollToBottom(false)
  },
)

// ── Canvas layout & motion ───────────────────────────────────────────────
function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

function clearCanvasMotionTimer() {
  if (canvasMotionTimer) {
    clearTimeout(canvasMotionTimer)
    canvasMotionTimer = null
  }
}

function capturePanelSizes() {
  const chatSize = chatPanelRef.value?.getSize?.()
  const canvasSize = canvasPanelRef.value?.getSize?.()
  chatFlexFrom.value =
    typeof chatSize === 'number' && Number.isFinite(chatSize) && chatSize > 0 ? chatSize : 46
  canvasFlexFrom.value =
    typeof canvasSize === 'number' && Number.isFinite(canvasSize) && canvasSize > 0
      ? canvasSize
      : 54
}

function preserveChatScroll() {
  const el = scrollRef.value
  if (!el) return
  const nearBottom = isNearBottom()
  const savedTop = el.scrollTop
  void nextTick(() => {
    const nextEl = scrollRef.value
    if (!nextEl) return
    nextEl.scrollTop = nearBottom ? nextEl.scrollHeight : savedTop
  })
}

function openCanvas(animate = true) {
  clearCanvasMotionTimer()
  preserveChatScroll()
  canvasExpanded.value = false
  canvasOpen.value = true
  if (!animate || prefersReducedMotion()) {
    canvasMotion.value = 'idle'
    return
  }
  canvasMotion.value = 'opening'
  canvasMotionTimer = setTimeout(() => {
    canvasMotion.value = 'idle'
    canvasMotionTimer = null
  }, 300)
}

function closeCanvas(instant = false) {
  clearCanvasMotionTimer()
  if (!canvasOpen.value) {
    canvasExpanded.value = false
    canvasMotion.value = 'idle'
    return
  }
  if (instant || prefersReducedMotion()) {
    preserveChatScroll()
    canvasOpen.value = false
    canvasExpanded.value = false
    canvasMotion.value = 'idle'
    return
  }
  capturePanelSizes()
  canvasMotion.value = canvasExpanded.value ? 'closing-max' : 'closing'
  canvasMotionTimer = setTimeout(() => {
    preserveChatScroll()
    canvasOpen.value = false
    canvasExpanded.value = false
    canvasMotion.value = 'idle'
    canvasMotionTimer = null
  }, 230)
}

function toggleCanvasExpand() {
  if (!canvasOpen.value) return
  clearCanvasMotionTimer()
  if (!canvasExpanded.value) {
    if (prefersReducedMotion()) {
      canvasExpanded.value = true
      canvasMotion.value = 'idle'
      return
    }
    capturePanelSizes()
    canvasMotion.value = 'expanding'
    canvasMotionTimer = setTimeout(() => {
      canvasExpanded.value = true
      canvasMotion.value = 'idle'
      canvasMotionTimer = null
    }, 250)
  } else {
    preserveChatScroll()
    canvasExpanded.value = false
    if (prefersReducedMotion()) {
      canvasMotion.value = 'idle'
      return
    }
    canvasMotion.value = 'restoring'
    canvasMotionTimer = setTimeout(() => {
      canvasMotion.value = 'idle'
      canvasMotionTimer = null
    }, 300)
  }
}

function handleToggleCanvas() {
  if (
    canvasOpen.value &&
    canvasMotion.value !== 'closing' &&
    canvasMotion.value !== 'closing-max'
  ) {
    closeCanvas()
  } else {
    openCanvas(true)
  }
}

function handleArtifactStateChange(has: boolean, active: CanvasArtifact | null) {
  hasCanvasArtifact.value = has
  activeArtifactSummary.value = active
  if (has && (!canvasOpen.value || canvasMotion.value === 'closing')) {
    openCanvas(true)
  }
}

async function handleSendToCanvas(text: string) {
  if (!chat.activeConversationId) return
  if (!canvasOpen.value) openCanvas(true)
  await nextTick()
  await canvasInnerRef.value?.appendFromChat(text)
}

// ── Send / Prompts / Agent / Context ─────────────────────────────────────
function formatCharCount(count: number): string {
  if (count >= 1000) return `${(count / 1000).toFixed(1)}k 字`
  return `${count} 字`
}

async function handleSend(text: string) {
  const attachments = [...pendingAttachments.value]
  const hasFolder = uploadedItems.value.some((i) => i.kind === 'folder' && i.status === 'done')
  const effectiveText =
    text.trim() ||
    (attachments.length
      ? hasFolder
        ? '请解析并解读我上传的文件夹内容，梳理目录结构与核心要点。'
        : '请解析并解读我上传的文件内容，提炼核心要点。'
      : '')
  if (!effectiveText) return
  pendingAttachments.value = []
  uploadedItems.value = []
  const extraOpts = {
    ...(pendingPromptVars.value ? { prompt_variables: pendingPromptVars.value } : {}),
    ...(includeCanvasCtx.value && activeArtifactSummary.value
      ? { canvas_artifact_id: activeArtifactSummary.value.id }
      : {}),
  }
  pendingPromptVars.value = null
  await chat.sendMessage(effectiveText, false, attachments, extraOpts)
  scrollToBottom(true)
}

function handleStop() {
  chat.stopStreaming()
}

function handleStarterPrompt(prompt: string) {
  void handleSend(prompt)
}

function handleFollowup(question: string) {
  void handleSend(question)
}

async function handleSelectAgent(agentId: string) {
  const target = availableAgents.value.find((a) => a.id === agentId)
  chat.setSelectedAgent(agentId)
  if (conv.value) {
    try {
      await chat.switchConversationAgent(conv.value.id, agentId)
      if (!conv.value.messages.length && target && Array.isArray(target.kb_ids)) {
        chat.selectedKbIds = [...target.kb_ids]
      }
      if (target) toast.success(`已切换为「${target.name}」`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '切换智能体失败')
    }
  } else if (target) {
    if (Array.isArray(target.kb_ids)) {
      chat.selectedKbIds = [...target.kb_ids]
    }
    toast.success(`已切换为「${target.name}」`)
  }
}

async function handleClearPrompt() {
  if (!conv.value) return
  try {
    await chat.setConversationPrompt(conv.value.id, null)
    toast.success('已解除提示词绑定')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '解除绑定失败')
  }
}

function openPromptPicker() {
  promptPickerOpen.value = true
}

async function handleApplyPrompt(payload: {
  prompt: PromptTemplate
  text: string
  variables: Record<string, string>
  bindToConversation: boolean
}) {
  if (payload.bindToConversation) {
    pendingPromptVars.value = payload.variables
    try {
      if (conv.value) {
        await chat.setConversationPrompt(conv.value.id, payload.prompt.id)
      } else {
        await chat.createNewConversation({
          prompt_id: payload.prompt.id,
          title: `调试 · ${payload.prompt.name}`,
          create_artifact: preferences.autoCreateCanvas,
        })
      }
      toast.success(`已绑定提示词「${payload.prompt.name}」`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '绑定提示词失败')
    }
  }
  chatInputRef.value?.insertText(payload.text)
}

function openContextDrawer(tab: 'params' | 'context' | 'memory' = 'params') {
  contextDrawerTab.value = tab
  contextDrawerOpen.value = true
}

function openContextParams() {
  openContextDrawer('params')
}

async function handleUpdateRuntimeConfig(patch: ChatRuntimeConfig | null) {
  if (!conv.value) return
  try {
    await chat.updateRuntimeConfig(conv.value.id, patch)
    toast.success(patch === null ? '已重置为默认参数' : '已更新会话运行参数')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新参数失败')
  }
}

function handleToggleWebSearch() {
  void handleUpdateRuntimeConfig({ enable_web_search: !effectiveWebSearch.value })
}

function handleToggleCanvasContext() {
  void handleUpdateRuntimeConfig({ include_canvas_context: !includeCanvasCtx.value })
}

// ── Message interactions ─────────────────────────────────────────────────
function handleInspectCitation(sources: Source[], index: number) {
  citationSources.value = sources
  citationIndex.value = index
  citationOpen.value = true
}

async function handleResendEdit(msgId: string, newContent: string) {
  await chat.resendEdit(msgId, newContent)
  scrollToBottom(true)
}

async function handleRegenerate(msgId: string, mode?: 'agent' | 'rag') {
  await chat.regenerateMessage(msgId, {
    ...(mode ? { mode } : {}),
    ...(includeCanvasCtx.value && activeArtifactSummary.value
      ? { canvas_artifact_id: activeArtifactSummary.value.id }
      : {}),
  })
}

async function handleSwitchVariant(msgId: string, variantIndex: number) {
  if (!conv.value) return
  try {
    await chat.switchMessageVariant(conv.value.id, msgId, variantIndex)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '切换候选版本失败')
  }
}

async function handleFeedback(
  msgId: string,
  payload: { rating: 'up' | 'down' | null; reasons?: string[]; comment?: string },
) {
  if (!conv.value) return
  try {
    await chat.submitMessageFeedback(conv.value.id, msgId, payload)
    if (payload.rating === 'up') toast.success('感谢你的正向反馈')
    else if (payload.rating === 'down') toast.info('已记录问题反馈，可点击烧杯图标沉淀评测集')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '提交反馈失败')
  }
}

async function handleForkFrom(msg?: Message) {
  if (!conv.value) return
  try {
    await chat.forkConversation(conv.value.id, msg?.backendId ?? null)
    await invalidateFolders()
    toast.success('已创建分支新对话')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '分支对话失败')
  }
}

async function handleForkWholeConv() {
  await handleForkFrom(undefined)
}

async function handleJumpToSourceConv() {
  const srcId = conv.value?.forked_from_conversation_id
  if (!srcId) return
  await chat.selectConversation(srcId)
}

function handleOpenToEval(msg: Message) {
  evalTargetMsg.value = msg
  const list = conv.value?.messages ?? []
  const idx = list.findIndex((m) => m.id === msg.id)
  let prev = ''
  for (let i = idx - 1; i >= 0; i--) {
    if (list[i]!.role === 'user') {
      prev = list[i]!.content
      break
    }
  }
  evalPrevQuery.value = prev
  evalDialogOpen.value = true
}

async function handleDeleteMsg(msgId: string) {
  await chat.deleteMessages([msgId])
  toast.success('已删除消息')
}

async function handleHitl(msgId: string, decision: 'approved' | 'rejected') {
  hitlBusyId.value = msgId
  try {
    await chat.resolveMessageHitl(msgId, decision)
    if (decision === 'approved') toast.success('已批准执行高危工具调用')
    else toast.info('已拒绝高危工具调用')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '审批操作失败')
  } finally {
    hitlBusyId.value = null
  }
}

async function handlePendingApproval(msgId: string, approved: boolean, reason: string) {
  await chat.resumeApproval(msgId, approved, reason)
  toast.success(approved ? '已批准继续执行' : '已拒绝并中止工具调用')
}

// ── File Upload ──────────────────────────────────────────────────────────
function handleDismissUpload(id: string) {
  const target = uploadedItems.value.find((item) => item.id === id)
  if (target?.attachmentIds?.length) {
    const idSet = new Set(target.attachmentIds)
    pendingAttachments.value = pendingAttachments.value.filter((a) => !idSet.has(a.id))
    for (const attId of target.attachmentIds) {
      void deleteChatAttachment(attId).catch(() => {})
    }
  }
  uploadedItems.value = uploadedItems.value.filter((item) => item.id !== id)
}

function updateUploadItem(id: string, patch: Partial<UploadedItemSummary>) {
  uploadedItems.value = uploadedItems.value.map((item) =>
    item.id === id ? { ...item, ...patch } : item,
  )
}

async function handleUploadFiles(payload: { files: File[]; source: 'file' | 'folder' | 'drop' }) {
  if (uploadingFiles.value) return
  const filtered = filterUploadFiles(payload.files)
  if (!filtered.accepted.length) {
    if (filtered.skippedOversized.length > 0 && !filtered.skippedUnsupported.length) {
      toast.error('所选文件超过大小上限（文档 100MB，图片 8MB）')
    } else {
      toast.warning(`未找到支持的常用文件，支持：${SUPPORTED_FORMAT_HINT}`)
    }
    return
  }

  const isFolder = payload.source === 'folder' || Boolean(filtered.folderName)
  const isSingleImage =
    !isFolder &&
    filtered.accepted.length === 1 &&
    /\.(png|jpe?g|webp|gif)$/i.test(filtered.accepted[0].name)
  const label = isFolder
    ? filtered.folderName || '已选文件夹'
    : filtered.accepted.length === 1
      ? filtered.accepted[0].name
      : `${filtered.accepted[0].name} 等 ${filtered.accepted.length} 个文件`
  const itemId = `upload_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`
  const newItem: UploadedItemSummary = {
    id: itemId,
    label,
    kind: isFolder ? 'folder' : isSingleImage ? 'image' : 'file',
    fileCount: filtered.accepted.length,
    attachmentIds: [],
    status: 'uploading',
    progress: 0,
  }
  uploadedItems.value = [newItem, ...uploadedItems.value].slice(0, 6)
  uploadingFiles.value = true

  const readyItems: ChatAttachmentItem[] = []
  let totalFailed = 0
  const totalCount = filtered.accepted.length
  try {
    for (let offset = 0; offset < totalCount; offset += UPLOAD_BATCH_SIZE) {
      const chunk = filtered.accepted.slice(offset, offset + UPLOAD_BATCH_SIZE)
      const res = await parseChatAttachments(chunk, (chunkPct) => {
        const overall = Math.min(
          99,
          Math.round(((offset + (chunk.length * chunkPct) / 100) / totalCount) * 100),
        )
        updateUploadItem(itemId, { progress: overall })
      })
      for (const item of res.items) {
        if (item.status === 'ready' && item.id) readyItems.push(item)
      }
      totalFailed += res.failed
    }

    if (readyItems.length === 0) {
      updateUploadItem(itemId, { status: 'error', progress: 100, detail: '解析失败' })
      toast.error(`解析失败（共 ${totalFailed} 个文件无法读取）`)
      return
    }
    pendingAttachments.value = [...pendingAttachments.value, ...readyItems]
    const detail =
      totalFailed > 0
        ? `已解析 ${readyItems.length}，失败 ${totalFailed}`
        : readyItems.length === 1
          ? readyItems[0].kind === 'image'
            ? '图片'
            : formatCharCount(readyItems[0].char_count || 0)
          : `已解析 ${readyItems.length} 个`
    updateUploadItem(itemId, {
      status: 'done',
      progress: 100,
      detail,
      attachmentIds: readyItems.map((i) => i.id),
    })
    toast.success(`已解析 ${readyItems.length} 个文件，发送消息即可让 AI 解读`)
  } catch (err) {
    updateUploadItem(itemId, { status: 'error', detail: '解析失败' })
    toast.error(err instanceof Error ? err.message : '解析文件失败')
  } finally {
    uploadingFiles.value = false
  }
}

// ── In-conversation search ───────────────────────────────────────────────
async function openSearchBar() {
  searchBarOpen.value = true
  searchHitCursor.value = 0
  await nextTick()
  const el = searchInputRef.value
  if (typeof el?.focus === 'function') {
    el.focus()
  } else if (typeof el?.$el?.focus === 'function') {
    el.$el.focus()
  }
}

function closeSearchBar() {
  searchBarOpen.value = false
  searchQuery.value = ''
}

function handleSearchCompStart() {
  searchComposing = true
}

function handleSearchCompEnd() {
  searchComposing = false
}

function jumpToSearchHit(index: number) {
  const ids = searchMatchedMsgIds.value
  if (!ids.length) return
  const wrapped = ((index % ids.length) + ids.length) % ids.length
  searchHitCursor.value = wrapped
  const targetId = ids[wrapped]
  const el = scrollRef.value?.querySelector(`[data-msg-id="${targetId}"]`)
  if (el && typeof el.scrollIntoView === 'function') {
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
}

function handleSearchPrev() {
  jumpToSearchHit(searchHitCursor.value - 1)
}

function handleSearchNext() {
  jumpToSearchHit(searchHitCursor.value + 1)
}

function handleSearchKeydown(ev: KeyboardEvent) {
  if (ev.isComposing || ev.keyCode === 229 || searchComposing) return
  if (ev.key === 'Enter') {
    ev.preventDefault()
    if (ev.shiftKey) handleSearchPrev()
    else handleSearchNext()
  } else if (ev.key === 'Escape') {
    closeSearchBar()
  }
}

// ── Conversation meta actions ────────────────────────────────────────────
async function startTitleEdit() {
  if (!conv.value) return
  draftConvTitle.value = conv.value.title
  editingTitle.value = true
  await nextTick()
  titleInputRef.value?.focus()
  titleInputRef.value?.select()
}

function cancelTitleEdit() {
  editingTitle.value = false
}

function handleTitleCompositionStart() {
  titleComposing = true
}

function handleTitleCompositionEnd() {
  titleComposing = false
}

function handleTitleKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || titleComposing) return
  if (event.key === 'Enter') {
    event.preventDefault()
    void commitTitleEdit()
  } else if (event.key === 'Escape') {
    event.preventDefault()
    cancelTitleEdit()
  }
}

async function commitTitleEdit() {
  if (!editingTitle.value) return
  const target = conv.value
  const next = draftConvTitle.value.trim()
  editingTitle.value = false
  if (!target || !next || next === target.title) return
  try {
    await chat.renameConversation(target.id, next)
    toast.success('已更新对话标题')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重命名失败')
  }
}

async function handleMoveActiveConv(folderId: string | null) {
  if (!conv.value || conv.value.folder_id === folderId) return
  try {
    await chat.moveConversation(conv.value.id, folderId)
    await invalidateFolders()
    toast.success(folderId ? '已切换至目标文件夹' : '已移至未归类对话')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '移动对话失败')
  }
}

function openActiveFolderSettings() {
  if (!activeFolder.value) return
  editingFolderTarget.value = activeFolder.value
  folderFormOpen.value = true
}

async function handleToggleActivePin() {
  if (!conv.value) return
  try {
    const pinned = await chat.togglePinConversation(conv.value.id)
    toast.success(pinned ? '已置顶对话' : '已取消置顶')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '操作失败')
  }
}

async function handleRegenerateActiveTitle() {
  if (!conv.value || regeneratingTitle.value) return
  regeneratingTitle.value = true
  try {
    const next = await chat.regenerateTitle(conv.value.id)
    toast.success(`已更新标题：${next}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '生成标题失败')
  } finally {
    regeneratingTitle.value = false
  }
}

async function handleExportConv(fmt: 'md' | 'json') {
  if (!conv.value) return
  try {
    await exportConversation(conv.value.id, fmt, conv.value.title || 'conversation')
    toast.success(`已导出对话 (.${fmt})`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出对话失败')
  }
}

function requestClearMsgs() {
  if (!conv.value?.messages.length) return
  clearConfirmOpen.value = true
}

function cancelClearMsgs() {
  if (!clearingMsgs.value) clearConfirmOpen.value = false
}

async function confirmClearMsgs() {
  if (!conv.value || clearingMsgs.value) return
  clearingMsgs.value = true
  try {
    await chat.clearMessages(conv.value.id)
    clearConfirmOpen.value = false
    toast.success('已清空历史消息并重置上下文')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '清空失败')
  } finally {
    clearingMsgs.value = false
  }
}

async function handleArchiveActiveConv() {
  if (!conv.value) return
  try {
    await chat.archiveConversation(conv.value.id)
    await invalidateFolders()
    toast.success('已归档对话')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '归档失败')
  }
}

function requestDeleteActiveConv() {
  if (!conv.value) return
  deleteConfirmOpen.value = true
}

function cancelDeleteActiveConv() {
  if (!deletingConv.value) deleteConfirmOpen.value = false
}

async function confirmDeleteActiveConv() {
  if (!conv.value || deletingConv.value) return
  deletingConv.value = true
  try {
    await chat.deleteConversation(conv.value.id)
    await invalidateFolders()
    toast.success('已删除对话')
    deleteConfirmOpen.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deletingConv.value = false
  }
}

function handleExportMd() {
  void handleExportConv('md')
}

function handleExportJson() {
  void handleExportConv('json')
}

function handleScrollBottomClick() {
  scrollToBottom(true)
}
</script>

<template>
  <div class="flex h-full flex-col bg-background">
    <!-- Sub-toolbar -->
    <div
      class="flex h-10 shrink-0 items-center justify-between gap-3 border-b border-border/60 px-5"
    >
      <div class="flex min-w-0 items-center gap-2">
        <!-- Folder Switcher Pill -->
        <DropdownMenu v-if="conv">
          <DropdownMenuTrigger as-child>
            <button
              type="button"
              class="inline-flex h-6 max-w-[160px] shrink-0 cursor-pointer items-center gap-1.5 rounded-full border border-border/80 bg-surface-subtle px-2.5 text-[11.5px] text-foreground/85 transition-colors hover:bg-accent"
            >
              <template v-if="activeFolder">
                <span
                  class="size-1.5 shrink-0 rounded-full"
                  :class="resolveFolderColorDot(activeFolder.color)"
                />
                <component
                  :is="resolveFolderIcon(activeFolder.icon)"
                  class="size-3 shrink-0 text-muted-foreground"
                />
                <span class="truncate">{{ activeFolder.name }}</span>
              </template>
              <template v-else>
                <Inbox class="size-3 shrink-0 text-muted-foreground" />
                <span>未归类</span>
              </template>
              <ChevronDown class="size-3 shrink-0 text-muted-foreground" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" class="max-h-64 w-52 overflow-y-auto">
            <DropdownMenuItem
              class="cursor-pointer gap-2 text-xs"
              :disabled="!conv.folder_id"
              @click="handleMoveActiveConv(null)"
            >
              <Inbox class="size-3.5 text-muted-foreground" />
              未归类对话
            </DropdownMenuItem>
            <DropdownMenuSeparator v-if="folders.length" />
            <DropdownMenuItem
              v-for="f in folders"
              :key="f.id"
              class="cursor-pointer gap-2 text-xs"
              :disabled="conv.folder_id === f.id"
              @click="handleMoveActiveConv(f.id)"
            >
              <span
                class="size-1.5 shrink-0 rounded-full"
                :class="resolveFolderColorDot(f.color)"
              />
              <component
                :is="resolveFolderIcon(f.icon)"
                class="size-3.5 shrink-0 text-muted-foreground"
              />
              <span class="truncate">{{ f.name }}</span>
            </DropdownMenuItem>
            <template v-if="activeFolder">
              <DropdownMenuSeparator />
              <DropdownMenuItem
                class="cursor-pointer gap-2 text-xs"
                @click="openActiveFolderSettings"
              >
                <Settings2 class="size-3.5 text-muted-foreground" />
                编辑文件夹上下文
              </DropdownMenuItem>
            </template>
          </DropdownMenuContent>
        </DropdownMenu>

        <span v-if="conv" class="text-xs text-muted-foreground/50">/</span>

        <!-- Inline Editable Conversation Title -->
        <input
          v-if="editingTitle"
          ref="titleInputRef"
          v-model="draftConvTitle"
          type="text"
          maxlength="200"
          class="h-6 w-48 max-w-full rounded-md border border-foreground/40 bg-background px-2 text-xs font-medium text-foreground outline-none focus:ring-2 focus:ring-ring/20"
          @compositionstart="handleTitleCompositionStart"
          @compositionend="handleTitleCompositionEnd"
          @keydown="handleTitleKeydown"
          @blur="commitTitleEdit"
        />
        <button
          v-else
          type="button"
          class="inline-flex min-w-0 items-center gap-1.5 rounded px-1 py-0.5 text-xs font-medium text-muted-foreground transition-colors"
          :class="conv ? 'cursor-pointer hover:bg-accent/60 hover:text-foreground' : ''"
          :title="conv ? '点击重命名对话' : ''"
          @click="startTitleEdit"
        >
          <Pin v-if="conv?.is_pinned" class="size-3 shrink-0 text-muted-foreground" />
          <span class="truncate">{{ conv?.title || '新对话' }}</span>
        </button>

        <!-- Fork Source Pill -->
        <button
          v-if="conv?.forked_from_conversation_id"
          type="button"
          class="hidden shrink-0 cursor-pointer items-center gap-1 rounded-full border border-border/80 bg-surface-subtle px-2 py-0.5 text-[10.5px] text-muted-foreground hover:bg-accent hover:text-foreground md:inline-flex"
          title="点击返回源对话"
          @click="handleJumpToSourceConv"
        >
          <GitBranch class="size-2.5" />
          分支来源
        </button>

        <span
          v-if="conv?.messages.length"
          class="hidden shrink-0 rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] tabular-nums text-muted-foreground sm:inline-flex"
        >
          {{ conv.messages.length }} 条消息
        </span>

        <!-- Active Agent Pill -->
        <span
          v-if="activeAgent"
          class="hidden shrink-0 items-center gap-1 rounded-full border border-border/70 bg-surface-subtle px-2 py-0.5 text-[10.5px] text-muted-foreground lg:inline-flex"
        >
          <span
            class="size-1.5 shrink-0 rounded-full"
            :class="resolveAgentColorDot(activeAgent.color)"
          />
          <component :is="resolveAgentIcon(activeAgent.icon)" class="size-2.5 shrink-0" />
          <span class="max-w-[120px] truncate">{{ activeAgent.name }}</span>
        </span>

        <!-- Active Prompt Pill -->
        <span
          v-if="conv?.prompt_id"
          class="hidden shrink-0 items-center gap-1 rounded-full border border-border/70 bg-surface-pill px-2 py-0.5 text-[10.5px] text-foreground sm:inline-flex"
        >
          <FileText class="size-2.5 shrink-0 text-muted-foreground" />
          <span class="max-w-[120px] truncate">
            {{ activePrompt?.name || `提示词 ${conv.prompt_id.slice(0, 6)}` }}
          </span>
          <button
            type="button"
            class="ml-0.5 cursor-pointer rounded-full p-0.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
            aria-label="解除提示词绑定"
            title="解除提示词绑定"
            @click="handleClearPrompt"
          >
            <X class="size-2.5" />
          </button>
        </span>

        <!-- Active Folder Instructions Indicator -->
        <Tooltip v-if="activeFolder?.has_instructions">
          <TooltipTrigger as-child>
            <button
              type="button"
              class="hidden shrink-0 cursor-pointer items-center gap-1 rounded-full border border-border/80 bg-surface-subtle px-2 py-0.5 text-[10.5px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground xl:inline-flex"
              @click="openActiveFolderSettings"
            >
              <Sparkles class="size-2.5" />
              文件夹指令
            </button>
          </TooltipTrigger>
          <TooltipContent side="bottom" class="max-w-xs text-xs leading-relaxed">
            <p class="font-medium">「{{ activeFolder.name }}」专属指令生效中</p>
            <p class="mt-1 line-clamp-4 text-muted-foreground">
              {{ activeFolder.system_prompt }}
            </p>
          </TooltipContent>
        </Tooltip>
      </div>

      <div class="flex shrink-0 items-center gap-1">
        <Button
          v-if="conv?.messages.length"
          variant="ghost"
          size="icon-xs"
          aria-label="搜索对话内消息"
          title="搜索对话内消息（Ctrl/⌘+F）"
          class="text-muted-foreground"
          :class="searchBarOpen ? 'bg-secondary text-foreground' : ''"
          @click="openSearchBar"
        >
          <Search class="size-3.5" />
        </Button>

        <Button
          variant="ghost"
          size="xs"
          class="h-7 gap-1.5 rounded-full px-2.5 text-xs text-muted-foreground"
          title="查看生效上下文、会话参数与个人记忆"
          @click="openContextDrawer('context')"
        >
          <Layers class="size-3.5" />
          <span class="hidden sm:inline">上下文</span>
        </Button>

        <Button
          variant="ghost"
          size="xs"
          class="h-7 gap-1.5 rounded-full px-2.5 text-xs"
          :class="canvasOpen ? 'bg-secondary font-medium text-foreground' : 'text-muted-foreground'"
          @click="handleToggleCanvas"
        >
          <FileText class="size-3.5" />
          <span class="hidden sm:inline">文档画布</span>
          <span
            v-if="activeArtifactSummary?.versions.length"
            class="rounded-full bg-background px-1.5 text-[10px] tabular-nums"
          >
            v{{ activeArtifactSummary.active_version }}
          </span>
        </Button>

        <DropdownMenu v-if="conv">
          <DropdownMenuTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="当前对话操作"
              class="text-muted-foreground"
            >
              <MoreHorizontal class="size-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" class="w-48">
            <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleToggleActivePin">
              <PinOff v-if="conv.is_pinned" class="size-3.5" />
              <Pin v-else class="size-3.5" />
              {{ conv.is_pinned ? '取消置顶' : '置顶对话' }}
            </DropdownMenuItem>
            <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="startTitleEdit">
              <Pencil class="size-3.5" />
              重命名
            </DropdownMenuItem>
            <DropdownMenuItem
              class="cursor-pointer gap-2 text-xs"
              :disabled="regeneratingTitle"
              @click="handleRegenerateActiveTitle"
            >
              <Sparkles class="size-3.5" />
              AI 重新生成标题
            </DropdownMenuItem>
            <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleForkWholeConv">
              <GitBranch class="size-3.5" />
              分支当前对话
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleExportMd">
              <Download class="size-3.5" />
              导出 Markdown
            </DropdownMenuItem>
            <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleExportJson">
              <Download class="size-3.5" />
              导出 JSON
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              v-if="activeFolder"
              class="cursor-pointer gap-2 text-xs"
              @click="openActiveFolderSettings"
            >
              <Settings2 class="size-3.5" />
              编辑文件夹上下文
            </DropdownMenuItem>
            <DropdownMenuItem
              class="cursor-pointer gap-2 text-xs"
              :disabled="!conv.messages.length"
              @click="requestClearMsgs"
            >
              <Eraser class="size-3.5" />
              清空历史消息
            </DropdownMenuItem>
            <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleArchiveActiveConv">
              <Archive class="size-3.5" />
              归档对话
            </DropdownMenuItem>
            <DropdownMenuItem
              class="cursor-pointer gap-2 text-xs text-destructive focus:text-destructive"
              @click="requestDeleteActiveConv"
            >
              <Trash2 class="size-3.5" />
              删除对话
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>

    <!-- Collapsible In-conversation Search Bar -->
    <Transition name="slide-down">
      <div
        v-if="searchBarOpen"
        class="flex shrink-0 items-center justify-center border-b border-border/70 bg-surface-subtle px-5 py-2"
      >
        <div class="flex w-full max-w-2xl items-center gap-2">
          <Search class="size-3.5 shrink-0 text-muted-foreground" />
          <Input
            ref="searchInputRef"
            v-model="searchQuery"
            placeholder="在当前对话中查找关键词（Enter 下一条，Esc 关闭）..."
            class="h-7 flex-1 bg-background text-xs"
            @compositionstart="handleSearchCompStart"
            @compositionend="handleSearchCompEnd"
            @keydown="handleSearchKeydown"
          />
          <span
            v-if="searchQuery.trim()"
            class="min-w-[44px] text-center font-mono text-[11px] tabular-nums text-muted-foreground"
          >
            {{
              searchMatchedMsgIds.length
                ? `${searchHitCursor + 1}/${searchMatchedMsgIds.length}`
                : '0/0'
            }}
          </span>
          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full"
            :disabled="!searchMatchedMsgIds.length"
            aria-label="上一条匹配"
            @click="handleSearchPrev"
          >
            <ChevronUp class="size-3.5" />
          </Button>
          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full"
            :disabled="!searchMatchedMsgIds.length"
            aria-label="下一条匹配"
            @click="handleSearchNext"
          >
            <ChevronDown class="size-3.5" />
          </Button>
          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full"
            aria-label="关闭搜索栏"
            @click="closeSearchBar"
          >
            <X class="size-3.5" />
          </Button>
        </div>
      </div>
    </Transition>

    <!-- Split Workspace -->
    <SplitterGroup
      :key="canvasOpen ? (canvasExpanded ? 'max' : 'split') : 'chat'"
      direction="horizontal"
      class="min-h-0 flex-1"
      :style="splitterMotionStyle"
    >
      <SplitterPanel
        v-if="!canvasExpanded"
        ref="chatPanelRef"
        :default-size="canvasOpen ? 46 : 100"
        :min-size="30"
        class="canvas-chat-panel flex h-full min-w-0 flex-col bg-background"
        :data-canvas-motion="canvasMotion"
      >
        <div class="canvas-chat-inner relative flex h-full min-w-0 flex-col">
          <!-- Messages -->
          <div
            ref="scrollRef"
            class="flex-1 overflow-y-auto px-5 py-6"
            @scroll="handleMessagesScroll"
          >
            <Transition name="panel-fade" mode="out-in">
              <div :key="chat.activeConversationId || 'empty'" class="mx-auto max-w-2xl space-y-6">
                <!-- Empty State -->
                <div
                  v-if="!conv?.messages.length && !chat.loadingHistory"
                  class="flex flex-col items-center justify-center py-16 text-center"
                  :class="canvasMotion === 'idle' ? 'animate-fade-in-up' : ''"
                >
                  <template v-if="activeFolder">
                    <div
                      class="w-full max-w-md rounded-2xl border border-border bg-surface-subtle p-5 text-left"
                    >
                      <div class="flex items-start justify-between gap-3">
                        <div class="flex min-w-0 items-center gap-2.5">
                          <div
                            class="flex size-9 shrink-0 items-center justify-center rounded-xl border border-border bg-background"
                          >
                            <component
                              :is="resolveFolderIcon(activeFolder.icon)"
                              class="size-4 text-foreground"
                            />
                          </div>
                          <div class="min-w-0">
                            <div class="flex items-center gap-1.5">
                              <span
                                class="size-2 shrink-0 rounded-full"
                                :class="resolveFolderColorDot(activeFolder.color)"
                              />
                              <h2 class="truncate text-sm font-semibold text-foreground">
                                {{ activeFolder.name }}
                              </h2>
                            </div>
                            <p class="mt-0.5 truncate text-xs text-muted-foreground">
                              {{
                                activeFolder.description || '已按文件夹组织上下文，直接开始提问。'
                              }}
                            </p>
                          </div>
                        </div>
                        <Button
                          variant="ghost"
                          size="xs"
                          class="shrink-0 gap-1 rounded-full text-[11.5px] text-muted-foreground"
                          @click="openActiveFolderSettings"
                        >
                          <Settings2 class="size-3" />
                          配置
                        </Button>
                      </div>

                      <div class="mt-4 flex flex-wrap gap-1.5">
                        <span
                          class="rounded-full border border-border bg-background px-2.5 py-0.5 text-[11px] text-muted-foreground"
                        >
                          默认模式：{{
                            activeFolder.default_mode === 'rag'
                              ? 'RAG 检索'
                              : activeFolder.default_mode === 'agent'
                                ? 'Agent'
                                : '沿用全局'
                          }}
                        </span>
                        <span
                          v-if="activeFolder.default_agent_name"
                          class="inline-flex items-center gap-1 rounded-full border border-border bg-background px-2.5 py-0.5 text-[11px] text-foreground/85"
                        >
                          <Sparkles class="size-2.5" />
                          默认智能体：{{ activeFolder.default_agent_name }}
                        </span>
                        <span
                          v-if="activeFolderKbNames.length"
                          class="inline-flex items-center gap-1 rounded-full border border-border bg-background px-2.5 py-0.5 text-[11px] text-muted-foreground"
                        >
                          <Database class="size-2.5" />
                          {{ activeFolderKbNames.join('、') }}
                        </span>
                      </div>

                      <p
                        v-if="activeFolder.has_instructions"
                        class="mt-3 line-clamp-2 rounded-xl bg-background/80 px-3 py-2 text-[11.5px] leading-relaxed text-muted-foreground"
                      >
                        {{ activeFolder.system_prompt }}
                      </p>
                    </div>
                  </template>
                  <template v-else>
                    <div
                      class="mb-4 flex size-12 items-center justify-center rounded-2xl bg-surface-pill"
                    >
                      <component
                        :is="activeAgent ? resolveAgentIcon(activeAgent.icon) : Sparkles"
                        class="size-5 text-foreground"
                      />
                    </div>
                    <div class="flex items-center gap-1.5">
                      <span
                        v-if="activeAgent"
                        class="size-2 shrink-0 rounded-full"
                        :class="resolveAgentColorDot(activeAgent.color)"
                      />
                      <h2 class="text-lg font-semibold tracking-tight">
                        {{ activeAgent?.name || '企业 AI 知识助手' }}
                      </h2>
                    </div>
                    <p
                      v-if="activeAgent?.role_label"
                      class="mt-1 rounded-full bg-surface-pill px-2.5 py-0.5 text-[11px] text-muted-foreground"
                    >
                      {{ activeAgent.role_label }}
                    </p>
                    <p class="mt-2 max-w-sm text-xs leading-relaxed text-muted-foreground">
                      {{
                        activeAgent?.welcome_message ||
                        activeAgent?.description ||
                        '输入问题体验混合检索引用、人工审批拦截与右侧协作文档画布。'
                      }}
                    </p>
                  </template>

                  <!-- Agent Starter Prompts -->
                  <div
                    v-if="activeAgent?.starter_prompts?.length"
                    class="mt-5 flex max-w-lg flex-wrap justify-center gap-2"
                  >
                    <button
                      v-for="(prompt, pIdx) in activeAgent.starter_prompts"
                      :key="pIdx"
                      type="button"
                      class="cursor-pointer rounded-full border border-border bg-card px-3 py-1.5 text-[11.5px] text-foreground/90 transition-colors hover:bg-surface-subtle active:scale-[0.98]"
                      @click="handleStarterPrompt(prompt)"
                    >
                      {{ prompt }}
                    </button>
                  </div>

                  <!-- Dynamic KB Suggestions -->
                  <div v-if="kbSuggestions.length" class="mt-6 w-full max-w-lg space-y-2 text-left">
                    <p class="px-1 text-[11px] font-medium text-muted-foreground">
                      基于已就绪知识库的推荐提问
                    </p>
                    <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <button
                        v-for="sug in kbSuggestions"
                        :key="sug.id"
                        type="button"
                        class="flex cursor-pointer flex-col gap-1 rounded-xl border border-border bg-card p-3 text-left transition-colors hover:bg-surface-subtle"
                        @click="handleStarterPrompt(sug.question)"
                      >
                        <span class="line-clamp-2 text-xs font-medium text-foreground">
                          {{ sug.question }}
                        </span>
                        <span class="truncate text-[10.5px] text-muted-foreground">
                          {{ sug.source }} · {{ sug.title }}
                        </span>
                      </button>
                    </div>
                  </div>
                </div>

                <!-- Messages List -->
                <TransitionGroup
                  v-if="conv?.messages.length"
                  name="msg-in"
                  tag="div"
                  class="space-y-6"
                >
                  <ChatMessageItem
                    v-for="msg in conv.messages"
                    :key="msg.id"
                    :msg="msg"
                    :is-last-assistant="msg.id === lastAssistantMsgId"
                    :is-streaming-msg="chat.streamingMessageId === msg.id"
                    :streaming-phase="chat.streamingPhase"
                    :highlight-query="searchQuery"
                    :agents="availableAgents"
                    :feedback-reasons="chatMeta?.feedback_reasons"
                    :hitl-busy="hitlBusyId === msg.id"
                    @inspect-citation="handleInspectCitation"
                    @send-to-canvas="handleSendToCanvas"
                    @resend-edit="handleResendEdit"
                    @regenerate="handleRegenerate"
                    @switch-variant="handleSwitchVariant"
                    @feedback="handleFeedback"
                    @fork-from="handleForkFrom"
                    @to-eval="handleOpenToEval"
                    @delete-msg="handleDeleteMsg"
                    @resolve-hitl="handleHitl"
                    @resume-approval="handlePendingApproval"
                    @followup="handleFollowup"
                  />
                </TransitionGroup>
              </div>
            </Transition>
          </div>

          <!-- Floating Scroll to Bottom Button -->
          <Transition name="scale-fade">
            <Button
              v-if="showScrollBottom"
              variant="outline"
              size="icon-sm"
              class="absolute right-6 bottom-32 z-10 rounded-full border-border bg-background/95 shadow-sm backdrop-blur-xs"
              aria-label="回到底部"
              @click="handleScrollBottomClick"
            >
              <ArrowDown class="size-4" />
            </Button>
          </Transition>

          <ChatInput
            ref="chatInputRef"
            :is-streaming="chat.isStreaming"
            :agent-mode="chat.useAgentMode"
            :canvas-open="canvasOpen"
            :has-canvas-artifact="hasCanvasArtifact"
            :include-canvas-context="includeCanvasCtx"
            :web-search-enabled="effectiveWebSearch"
            :runtime-override-count="runtimeOverrideCount"
            :knowledge-bases="knowledgeBases"
            :selected-kb-ids="chat.selectedKbIds"
            :agents="availableAgents"
            :selected-agent-id="activeAgent?.id ?? null"
            :uploading="uploadingFiles"
            :uploaded-items="uploadedItems"
            :has-pending-attachments="pendingAttachments.length > 0"
            :send-shortcut="preferences.sendShortcut"
            @send="handleSend"
            @stop="handleStop"
            @toggle-agent-mode="chat.toggleAgentMode()"
            @toggle-canvas="handleToggleCanvas"
            @toggle-web-search="handleToggleWebSearch"
            @toggle-canvas-context="handleToggleCanvasContext"
            @open-prompt-picker="openPromptPicker"
            @open-context-drawer="openContextParams"
            @toggle-kb="chat.toggleKbSelection"
            @clear-kbs="chat.clearSelectedKbs()"
            @select-agent="handleSelectAgent"
            @upload-files="handleUploadFiles"
            @dismiss-upload="handleDismissUpload"
          />
        </div>
      </SplitterPanel>

      <SplitterResizeHandle
        v-if="canvasOpen && !canvasExpanded"
        class="w-px bg-border transition-all duration-150 hover:w-1 hover:bg-foreground/25"
        :class="
          canvasMotion === 'closing' || canvasMotion === 'expanding' ? 'opacity-0' : 'opacity-100'
        "
      />

      <!-- Right Canvas Panel (always mounts SplitterPanel when canvasOpen; keeps ref & key intact) -->
      <SplitterPanel
        v-if="canvasOpen"
        ref="canvasPanelRef"
        :default-size="canvasExpanded ? 100 : 54"
        :min-size="35"
        class="canvas-doc-panel flex h-full min-w-0 flex-col bg-surface-canvas"
        :data-canvas-motion="canvasMotion"
      >
        <ChatCanvasPanel
          ref="canvasInnerRef"
          :conversation-id="chat.activeConversationId"
          :conversation-title="conv?.title"
          :knowledge-bases="knowledgeBases"
          :canvas-expanded="canvasExpanded"
          :ai-actions="chatMeta?.canvas_ai_actions"
          @close="closeCanvas()"
          @toggle-expand="toggleCanvasExpand"
          @has-artifact-change="handleArtifactStateChange"
        />
      </SplitterPanel>
    </SplitterGroup>

    <!-- Drawers & Dialogs -->
    <ChatCitationSheet
      v-model:open="citationOpen"
      v-model:active-index="citationIndex"
      :sources="citationSources"
      :highlight-query="searchQuery"
    />

    <ChatContextDrawer
      v-model:open="contextDrawerOpen"
      :initial-tab="contextDrawerTab"
      :conversation="conv"
      :meta="chatMeta"
      @update-runtime-config="handleUpdateRuntimeConfig"
    />

    <ChatPromptPickerDialog
      v-model:open="promptPickerOpen"
      :prompts="availablePrompts"
      @apply="handleApplyPrompt"
    />

    <ChatToEvalDialog
      v-model:open="evalDialogOpen"
      :message="evalTargetMsg"
      :previous-query="evalPrevQuery"
      :kb-ids="chat.selectedKbIds"
    />

    <FolderFormDialog v-model:open="folderFormOpen" :folder="editingFolderTarget" />

    <ConfirmDialog
      :open="clearConfirmOpen"
      title="清空历史消息"
      :message="`确定清空对话「${conv?.title ?? ''}」的所有消息吗？系统同时会重置上下文检查点。`"
      confirm-text="确认清空"
      destructive
      :loading="clearingMsgs"
      @confirm="confirmClearMsgs"
      @cancel="cancelClearMsgs"
    />

    <ConfirmDialog
      :open="deleteConfirmOpen"
      title="删除对话"
      :message="`确定删除对话「${conv?.title ?? ''}」吗？相关历史消息将被清空且无法恢复。`"
      confirm-text="确认删除"
      destructive
      :loading="deletingConv"
      @confirm="confirmDeleteActiveConv"
      @cancel="cancelDeleteActiveConv"
    />
  </div>
</template>
