<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import { toast } from 'vue-sonner'
import { SplitterGroup, SplitterPanel, SplitterResizeHandle } from 'reka-ui'
import {
  CheckCircle2,
  ChevronRight,
  Database,
  Download,
  FileText,
  History,
  Image as ImageIcon,
  Maximize2,
  Minimize2,
  Save,
  ShieldAlert,
  Sparkles,
  X,
  XCircle,
} from '@lucide/vue'
import { useChatStore } from '@/stores/chat'
import { usePreferencesStore } from '@/stores/preferences'
import {
  createArtifact,
  exportArtifact,
  listArtifacts,
  restoreArtifactVersion,
  saveArtifactToKb,
  saveArtifactVersion,
  updateArtifact,
} from '@/api/artifacts'
import { deleteChatAttachment, parseChatAttachments } from '@/api/chat'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import { handleMarkdownCopyClick, renderMarkdown } from '@/utils/markdown'
import { filterUploadFiles, SUPPORTED_FORMAT_HINT, UPLOAD_BATCH_SIZE } from '@/utils/upload'
import type { CanvasArtifact, ChatAttachmentItem, Source } from '@/types'
import ChatInput, { type UploadedItemSummary } from '@/components/chat/ChatInput.vue'
import CanvasTiptapEditor from '@/components/editors/CanvasTiptapEditor.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

type CanvasMotion = 'idle' | 'opening' | 'closing' | 'closing-max' | 'expanding' | 'restoring'

const chat = useChatStore()
const preferences = usePreferencesStore()
const kbQuery = useKnowledgeBasesQuery(false)
const scrollRef = useTemplateRef<HTMLDivElement>('scrollRef')
const chatPanelRef = useTemplateRef<{ getSize?: () => number }>('chatPanelRef')
const canvasPanelRef = useTemplateRef<{ getSize?: () => number }>('canvasPanelRef')

const canvasOpen = ref(false)
const canvasExpanded = ref(false)
const canvasMotion = ref<CanvasMotion>('idle')
const chatFlexFrom = ref(46)
const canvasFlexFrom = ref(54)
const paperPulsing = ref(false)
const activeArtifact = ref<CanvasArtifact | null>(null)
const draftTitle = ref('')
const draftHtml = ref('')
const savingVersion = ref(false)
const citationOpen = ref(false)
const activeCitation = ref<Source | null>(null)
const hitlBusyId = ref<string | null>(null)
const uploadingFiles = ref(false)
const uploadedItems = ref<UploadedItemSummary[]>([])
const pendingAttachments = ref<ChatAttachmentItem[]>([])
const expandedReasoning = ref<Record<string, boolean>>({})
const expandedSteps = ref<Record<string, boolean>>({})
let artifactLoadSeq = 0
let canvasMotionTimer: ReturnType<typeof setTimeout> | null = null
let paperPulseTimer: ReturnType<typeof setTimeout> | null = null

const conv = computed(() => chat.activeConversation)
const knowledgeBases = computed(() => kbQuery.data.value ?? [])
const splitterMotionStyle = computed(() => ({
  '--chat-from': String(chatFlexFrom.value),
  '--canvas-from': String(canvasFlexFrom.value),
}))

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

function triggerPaperPulse() {
  if (paperPulseTimer) {
    clearTimeout(paperPulseTimer)
    paperPulseTimer = null
  }
  paperPulsing.value = false
  void nextTick(() => {
    paperPulsing.value = true
    paperPulseTimer = setTimeout(() => {
      paperPulsing.value = false
      paperPulseTimer = null
    }, 260)
  })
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
  const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 64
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

function toggleReasoning(msgId: string) {
  expandedReasoning.value = {
    ...expandedReasoning.value,
    [msgId]: !expandedReasoning.value[msgId],
  }
}

function toggleSteps(msgId: string) {
  expandedSteps.value = {
    ...expandedSteps.value,
    [msgId]: !expandedSteps.value[msgId],
  }
}

function scrollToBottom() {
  void nextTick(() => {
    const el = scrollRef.value
    if (!el) return
    if (typeof el.scrollTo === 'function') {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
    } else {
      el.scrollTop = el.scrollHeight
    }
  })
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

async function loadArtifactForConv(convId: string | null) {
  const reqSeq = ++artifactLoadSeq
  if (!convId) {
    activeArtifact.value = null
    draftTitle.value = ''
    draftHtml.value = ''
    closeCanvas(true)
    return
  }
  try {
    const items = await listArtifacts(convId)
    if (reqSeq !== artifactLoadSeq) return
    const found = items[0] ?? null
    activeArtifact.value = found
    if (found) {
      draftTitle.value = found.title
      draftHtml.value = found.content_html
      if (
        !canvasOpen.value ||
        canvasMotion.value === 'closing' ||
        canvasMotion.value === 'closing-max'
      ) {
        openCanvas(true)
      } else {
        clearCanvasMotionTimer()
        canvasMotion.value = 'idle'
      }
    } else {
      draftTitle.value = ''
      draftHtml.value = ''
      if (canvasOpen.value) closeCanvas(false)
    }
  } catch {
    if (reqSeq !== artifactLoadSeq) return
    activeArtifact.value = null
    if (canvasOpen.value) closeCanvas(false)
  }
}

onUnmounted(() => {
  clearCanvasMotionTimer()
  if (paperPulseTimer) {
    clearTimeout(paperPulseTimer)
    paperPulseTimer = null
  }
})

watch(
  () => chat.activeConversationId,
  (id, prevId) => {
    if (prevId !== undefined && id !== prevId) {
      pendingAttachments.value = []
      uploadedItems.value = []
    }
    void loadArtifactForConv(id)
    scrollToBottom()
  },
  { immediate: true },
)

watch(
  () => chat.messages.length,
  () => {
    scrollToBottom()
  },
)

onMounted(async () => {
  if (!chat.conversations.length) {
    await chat.loadConversations()
  }
  if (!chat.activeConversationId && chat.conversations[0]) {
    await chat.selectConversation(chat.conversations[0].id)
  } else if (chat.activeConversationId && !chat.messages.length) {
    await chat.selectConversation(chat.activeConversationId)
  }
})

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
  await chat.sendMessage(effectiveText, false, attachments)
  scrollToBottom()
}

function handleStop() {
  chat.stopStreaming()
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
  const summary: UploadedItemSummary = {
    id: itemId,
    label,
    kind: isFolder ? 'folder' : isSingleImage ? 'image' : 'file',
    fileCount: filtered.accepted.length,
    attachmentIds: [],
    status: 'uploading',
    progress: 0,
  }
  uploadedItems.value = [summary, ...uploadedItems.value].slice(0, 6)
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
        if (item.status === 'ready' && item.id) {
          readyItems.push(item)
        }
      }
      totalFailed += res.failed
    }

    const skippedCount =
      filtered.skippedUnsupported.length +
      filtered.skippedOversized.length +
      filtered.skippedIgnored

    if (readyItems.length === 0) {
      updateUploadItem(itemId, { status: 'error', progress: 100, detail: '解析失败' })
      toast.error(`解析失败（共 ${totalFailed} 个文件无法读取）`)
      return
    }

    pendingAttachments.value = [...pendingAttachments.value, ...readyItems]

    let detail = '已解析'
    if (totalFailed > 0) {
      detail = `已解析 ${readyItems.length}，失败 ${totalFailed}`
    } else if (readyItems.length === 1) {
      detail =
        readyItems[0].kind === 'image' ? '图片' : formatCharCount(readyItems[0].char_count || 0)
    } else {
      detail = `已解析 ${readyItems.length} 个`
    }

    updateUploadItem(itemId, {
      status: 'done',
      progress: 100,
      detail,
      attachmentIds: readyItems.map((i) => i.id),
    })

    const parts = [`已解析 ${readyItems.length} 个文件，发送消息即可让 AI 解读`]
    if (skippedCount > 0) parts.push(`已跳过 ${skippedCount} 个非支持或忽略项`)
    if (totalFailed > 0) parts.push(`${totalFailed} 个失败`)
    toast.success(parts.join('；'))
  } catch (err) {
    const msg = err instanceof Error ? err.message : '解析文件失败'
    updateUploadItem(itemId, { status: 'error', detail: '解析失败' })
    toast.error(msg)
  } finally {
    uploadingFiles.value = false
  }
}

function inspectCitation(cit: Source) {
  activeCitation.value = cit
  citationOpen.value = true
}

function formatHitScore(cit: Source): string {
  const val = cit.rerank_score ?? cit.score ?? cit.rrf_score ?? 0
  return Number(val).toFixed(2)
}

async function handleHitl(msgId: string, decision: 'approved' | 'rejected') {
  hitlBusyId.value = msgId
  try {
    await chat.resolveMessageHitl(msgId, decision)
    if (decision === 'approved') {
      toast.success('已批准执行高危工具调用')
    } else {
      toast.info('已拒绝高危工具调用')
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '审批操作失败')
  } finally {
    hitlBusyId.value = null
  }
}

async function handlePendingApproval(msgId: string, approved: boolean) {
  await chat.resumeApproval(msgId, approved)
  toast.success(approved ? '已批准继续执行' : '已拒绝并中止工具调用')
}

async function sendToCanvas(text: string) {
  const convId = chat.activeConversationId
  if (!convId) return
  const safeHtml = renderMarkdown(text)
  try {
    if (activeArtifact.value) {
      const merged = `${draftHtml.value || ''}<hr />${safeHtml}`
      const updated = await updateArtifact(activeArtifact.value.id, {
        title: draftTitle.value || activeArtifact.value.title,
        content_html: merged,
      })
      activeArtifact.value = updated
      draftTitle.value = updated.title
      draftHtml.value = updated.content_html
    } else {
      const created = await createArtifact({
        conversation_id: convId,
        title: conv.value?.title || '协作文档',
        content_html: safeHtml,
        label: 'v1 · 由对话转入',
      })
      activeArtifact.value = created
      draftTitle.value = created.title
      draftHtml.value = created.content_html
    }
    openCanvas(true)
    triggerPaperPulse()
    toast.success('已转入右侧协作文档画布')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '转入画布失败')
  }
}

async function handleSaveVersion() {
  if (!chat.activeConversationId || savingVersion.value) return
  savingVersion.value = true
  try {
    if (!activeArtifact.value) {
      const created = await createArtifact({
        conversation_id: chat.activeConversationId,
        title: draftTitle.value.trim() || conv.value?.title || '协作文档',
        content_html: draftHtml.value,
        label: 'v1 · 初稿',
      })
      activeArtifact.value = created
      draftTitle.value = created.title
      toast.success('已保存快照 v1')
      return
    }
    await updateArtifact(activeArtifact.value.id, {
      title: draftTitle.value.trim() || activeArtifact.value.title,
      content_html: draftHtml.value,
    })
    const nextVer = (activeArtifact.value.versions?.length ?? 0) + 1
    const updated = await saveArtifactVersion(activeArtifact.value.id, {
      label: `v${nextVer} · 手动快照`,
      content_html: draftHtml.value,
    })
    activeArtifact.value = updated
    toast.success(`已保存快照 v${updated.active_version}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存版本失败')
  } finally {
    savingVersion.value = false
  }
}

async function handleRestoreVersion(ver: number) {
  if (!activeArtifact.value) return
  try {
    const updated = await restoreArtifactVersion(activeArtifact.value.id, ver)
    activeArtifact.value = updated
    draftTitle.value = updated.title
    draftHtml.value = updated.content_html
    triggerPaperPulse()
    toast.success(`已恢复至版本 v${ver}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '恢复版本失败')
  }
}

async function handleExport(fmt: 'md' | 'html' | 'docx') {
  if (!activeArtifact.value) {
    toast.info('请先点击「存版本」保存文档后再导出')
    return
  }
  try {
    const updated = await updateArtifact(activeArtifact.value.id, {
      title: draftTitle.value.trim() || activeArtifact.value.title,
      content_html: draftHtml.value,
    })
    activeArtifact.value = updated
    await exportArtifact(updated.id, fmt, updated.title || 'document')
    toast.success(`已导出 .${fmt}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出失败')
  }
}

async function handleSaveToKb(kbId: string, kbName: string) {
  if (!activeArtifact.value) {
    toast.info('请先保存文档后再存入知识库')
    return
  }
  try {
    const updated = await updateArtifact(activeArtifact.value.id, {
      title: draftTitle.value.trim() || activeArtifact.value.title,
      content_html: draftHtml.value,
    })
    activeArtifact.value = updated
    const res = await saveArtifactToKb(updated.id, kbId)
    toast.success(`已存入「${kbName}」：${res.filename}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '存入知识库失败')
  }
}
</script>

<template>
  <div class="flex h-full flex-col bg-background">
    <!-- Sub-toolbar -->
    <div class="flex h-10 shrink-0 items-center justify-between border-b border-border/60 px-5">
      <div class="flex min-w-0 items-center gap-2">
        <span class="truncate text-xs font-medium text-muted-foreground">
          {{ conv?.title || '新对话' }}
        </span>
        <span
          v-if="conv?.messages.length"
          class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] tabular-nums text-muted-foreground"
        >
          {{ conv.messages.length }} 条消息
        </span>
      </div>
      <div class="flex items-center gap-1.5">
        <Button
          variant="ghost"
          size="xs"
          class="h-7 gap-1.5 rounded-full px-2.5 text-xs"
          :class="canvasOpen ? 'bg-secondary font-medium text-foreground' : 'text-muted-foreground'"
          @click="handleToggleCanvas"
        >
          <FileText class="size-3.5" />
          文档画布
          <Transition name="scale-fade" mode="out-in">
            <span
              v-if="activeArtifact?.versions.length"
              :key="activeArtifact.active_version"
              class="rounded-full bg-background px-1.5 text-[10px] tabular-nums"
            >
              v{{ activeArtifact.active_version }}
            </span>
          </Transition>
        </Button>
      </div>
    </div>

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
        <div class="canvas-chat-inner flex h-full min-w-0 flex-col">
          <!-- Messages -->
          <div ref="scrollRef" class="flex-1 overflow-y-auto px-5 py-6">
            <Transition name="panel-fade" mode="out-in">
              <div :key="chat.activeConversationId || 'empty'" class="mx-auto max-w-2xl space-y-6">
                <div
                  v-if="!conv?.messages.length && !chat.loadingHistory"
                  class="flex flex-col items-center justify-center py-20 text-center"
                  :class="canvasMotion === 'idle' ? 'animate-fade-in-up' : ''"
                >
                  <div
                    class="mb-4 flex size-12 items-center justify-center rounded-2xl bg-surface-pill"
                  >
                    <Sparkles class="size-5 text-foreground" />
                  </div>
                  <h2 class="text-lg font-semibold tracking-tight">企业 AI 知识助手</h2>
                  <p class="mt-1.5 max-w-sm text-xs text-muted-foreground">
                    输入问题体验混合检索引用、人工审批拦截与右侧协作文档画布。
                  </p>
                </div>

                <TransitionGroup
                  v-if="conv?.messages.length"
                  name="msg-in"
                  tag="div"
                  class="space-y-6"
                >
                  <div
                    v-for="msg in conv?.messages"
                    :key="msg.id"
                    :class="msg.role === 'user' ? 'flex justify-end' : 'space-y-3'"
                  >
                    <!-- User Bubble -->
                    <div
                      v-if="msg.role === 'user'"
                      class="flex max-w-[85%] flex-col items-end gap-1.5"
                    >
                      <div
                        v-if="msg.attachments?.length"
                        class="flex flex-wrap justify-end gap-1.5"
                      >
                        <span
                          v-for="att in msg.attachments"
                          :key="att.id"
                          class="inline-flex max-w-[240px] items-center gap-1 rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] text-foreground/85 transition-colors duration-150"
                          :title="att.relative_path || att.filename"
                        >
                          <ImageIcon
                            v-if="att.kind === 'image'"
                            class="size-3 shrink-0 text-muted-foreground"
                          />
                          <FileText v-else class="size-3 shrink-0 text-muted-foreground" />
                          <span class="truncate">{{ att.relative_path || att.filename }}</span>
                        </span>
                      </div>
                      <div
                        class="rounded-2xl bg-surface-pill px-4 py-2.5 text-[13.5px] leading-relaxed text-foreground transition-colors duration-200"
                      >
                        {{ msg.content }}
                      </div>
                    </div>

                    <!-- Assistant Turn -->
                    <div v-else class="space-y-3">
                      <div class="flex items-center gap-2 text-[11px] text-muted-foreground">
                        <span
                          class="flex size-5 items-center justify-center rounded-md bg-foreground text-[10px] font-bold text-background"
                        >
                          A
                        </span>
                        <span class="font-medium text-foreground">企业知识助手</span>
                        <span
                          v-if="msg.model"
                          class="rounded bg-surface-pill px-1.5 py-0.5 font-mono text-[10px]"
                        >
                          {{ msg.model }}
                        </span>
                        <span v-if="msg.usage?.total_tokens" class="tabular-nums">
                          {{ msg.usage.total_tokens }} tok
                        </span>
                        <span>· {{ formatRelativeTime(msg.timestamp) }}</span>
                      </div>

                      <!-- Collapsible Reasoning -->
                      <div
                        v-if="msg.reasoning"
                        class="rounded-xl border border-border/70 bg-surface-subtle px-3 py-2 text-xs text-muted-foreground transition-colors duration-150 hover:border-border"
                      >
                        <button
                          type="button"
                          class="flex w-full cursor-pointer items-center justify-between text-left font-medium text-foreground/80 transition-colors duration-150 hover:text-foreground"
                          @click="toggleReasoning(msg.id)"
                        >
                          <span>思考过程</span>
                          <ChevronRight
                            class="size-3.5 shrink-0 text-muted-foreground transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]"
                            :class="expandedReasoning[msg.id] ? 'rotate-90' : ''"
                          />
                        </button>
                        <div class="collapse-grid" :data-open="Boolean(expandedReasoning[msg.id])">
                          <div class="collapse-inner">
                            <p class="mt-2 whitespace-pre-wrap leading-relaxed">
                              {{ msg.reasoning }}
                            </p>
                          </div>
                        </div>
                      </div>

                      <!-- Collapsible Agent Tool Steps -->
                      <div
                        v-if="msg.steps?.length"
                        class="rounded-xl border border-border/70 bg-surface-subtle px-3 py-2 text-xs text-muted-foreground transition-colors duration-150 hover:border-border"
                      >
                        <button
                          type="button"
                          class="flex w-full cursor-pointer items-center justify-between text-left font-medium text-foreground/80 transition-colors duration-150 hover:text-foreground"
                          @click="toggleSteps(msg.id)"
                        >
                          <span>执行链路（{{ msg.steps.length }} 步）</span>
                          <ChevronRight
                            class="size-3.5 shrink-0 text-muted-foreground transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]"
                            :class="expandedSteps[msg.id] ? 'rotate-90' : ''"
                          />
                        </button>
                        <div class="collapse-grid" :data-open="Boolean(expandedSteps[msg.id])">
                          <div class="collapse-inner">
                            <div class="mt-2 space-y-2">
                              <div
                                v-for="(st, sIdx) in msg.steps"
                                :key="`${msg.id}-step-${sIdx}`"
                                class="rounded-lg border border-border/60 bg-background/80 p-2.5 transition-colors duration-150 hover:border-border"
                              >
                                <div class="flex items-center justify-between gap-2">
                                  <span class="font-mono font-medium text-foreground">
                                    {{ st.name || st.action }}
                                  </span>
                                  <span class="font-mono text-[10.5px] text-muted-foreground">
                                    {{ st.source || 'agent' }} · {{ st.duration_ms || 0 }}ms
                                  </span>
                                </div>
                                <p
                                  v-if="st.input"
                                  class="mt-1 line-clamp-2 font-mono text-[10.5px]"
                                >
                                  入参：{{ st.input }}
                                </p>
                                <p v-if="st.output" class="mt-0.5 line-clamp-2 text-[10.5px]">
                                  输出：{{ st.output }}
                                </p>
                              </div>
                            </div>
                          </div>
                        </div>
                      </div>

                      <div
                        class="markdown-content text-[13.5px] leading-7 text-foreground"
                        @click="handleMarkdownCopyClick"
                        v-html="
                          renderMarkdown(
                            msg.content || (msg.status === 'streaming' ? '正在思考...' : ''),
                          )
                        "
                      />

                      <!-- Citations -->
                      <div
                        v-if="msg.sources?.length"
                        class="flex flex-wrap items-center gap-1.5 pt-1"
                      >
                        <button
                          v-for="(cit, idx) in msg.sources"
                          :key="`${msg.id}-src-${idx}`"
                          class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-[11.5px] text-foreground/85 transition-all duration-150 hover:-translate-y-0.5 hover:bg-accent active:scale-[0.97]"
                          @click="inspectCitation(cit)"
                        >
                          <span
                            class="rounded-full bg-background px-1.5 font-mono text-[10px] font-semibold"
                          >
                            {{ idx + 1 }}
                          </span>
                          <span class="max-w-[200px] truncate">{{ cit.source }}</span>
                          <span class="font-mono text-[10px] text-muted-foreground">
                            {{ formatHitScore(cit) }}
                          </span>
                        </button>
                      </div>

                      <!-- Persistent HITL Approval Card -->
                      <div
                        v-if="msg.hitl"
                        class="animate-fade-in rounded-2xl border border-amber-500/35 bg-amber-500/5 p-4 transition-colors duration-200"
                      >
                        <div class="flex items-start justify-between gap-2">
                          <div class="flex items-center gap-2">
                            <ShieldAlert class="size-4 text-amber-600 dark:text-amber-400" />
                            <span class="text-[13px] font-semibold text-foreground">
                              {{ msg.hitl.title }}
                            </span>
                          </div>
                          <span
                            class="rounded-full px-2 py-0.5 text-[10.5px] font-medium transition-colors duration-200"
                            :class="
                              msg.hitl.status === 'pending'
                                ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                                : msg.hitl.status === 'approved'
                                  ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                                  : 'bg-muted text-muted-foreground'
                            "
                          >
                            {{
                              msg.hitl.status === 'pending'
                                ? '待审批'
                                : msg.hitl.status === 'approved'
                                  ? '已批准执行'
                                  : '已拒绝'
                            }}
                          </span>
                        </div>
                        <p class="mt-1.5 text-xs text-muted-foreground">{{ msg.hitl.summary }}</p>
                        <dl
                          class="mt-3 space-y-1 rounded-xl border border-border/70 bg-background/80 p-3 text-[11.5px]"
                        >
                          <div v-for="(val, key) in msg.hitl.payload" :key="key" class="flex gap-2">
                            <dt class="w-16 shrink-0 text-muted-foreground">{{ key }}</dt>
                            <dd class="font-mono text-foreground">{{ val }}</dd>
                          </div>
                        </dl>
                        <Transition name="fade">
                          <div
                            v-if="msg.hitl.status === 'pending'"
                            class="mt-3 flex items-center gap-2"
                          >
                            <Button
                              size="xs"
                              class="rounded-full px-3.5 text-xs"
                              :disabled="hitlBusyId === msg.id"
                              @click="handleHitl(msg.id, 'approved')"
                            >
                              <CheckCircle2 class="size-3.5" />
                              批准执行
                            </Button>
                            <Button
                              variant="outline"
                              size="xs"
                              class="rounded-full px-3.5 text-xs"
                              :disabled="hitlBusyId === msg.id"
                              @click="handleHitl(msg.id, 'rejected')"
                            >
                              <XCircle class="size-3.5" />
                              拒绝
                            </Button>
                          </div>
                        </Transition>
                      </div>

                      <!-- Live LangGraph Interrupt HITL Card -->
                      <div
                        v-if="msg.pendingApproval"
                        class="animate-fade-in rounded-2xl border border-amber-500/35 bg-amber-500/5 p-4 transition-colors duration-200"
                      >
                        <div class="flex items-center gap-2">
                          <ShieldAlert class="size-4 text-amber-600 dark:text-amber-400" />
                          <span class="text-[13px] font-semibold">工具调用待人工确认</span>
                        </div>
                        <div
                          v-for="tc in msg.pendingApproval.tools"
                          :key="tc.id"
                          class="mt-2 rounded-xl border border-border/70 bg-background/80 p-3 font-mono text-[11.5px]"
                        >
                          <p class="font-semibold text-foreground">{{ tc.name }}</p>
                          <pre class="mt-1 overflow-x-auto text-muted-foreground">{{
                            JSON.stringify(tc.args, null, 2)
                          }}</pre>
                        </div>
                        <div class="mt-3 flex items-center gap-2">
                          <Button
                            size="xs"
                            class="rounded-full px-3.5 text-xs"
                            @click="handlePendingApproval(msg.id, true)"
                          >
                            <CheckCircle2 class="size-3.5" />
                            批准执行
                          </Button>
                          <Button
                            variant="outline"
                            size="xs"
                            class="rounded-full px-3.5 text-xs"
                            @click="handlePendingApproval(msg.id, false)"
                          >
                            <XCircle class="size-3.5" />
                            拒绝
                          </Button>
                        </div>
                      </div>

                      <!-- Turn Actions -->
                      <div
                        v-if="msg.content && msg.status !== 'streaming'"
                        class="animate-fade-in flex items-center gap-2"
                      >
                        <Button
                          variant="ghost"
                          size="xs"
                          class="h-6 gap-1 rounded-full px-2 text-[11px] text-muted-foreground hover:text-foreground"
                          @click="sendToCanvas(msg.content)"
                        >
                          <FileText class="size-3" />
                          转入画布协作编辑
                        </Button>
                      </div>
                    </div>
                  </div>
                </TransitionGroup>
              </div>
            </Transition>
          </div>

          <ChatInput
            :is-streaming="chat.isStreaming"
            :agent-mode="chat.useAgentMode"
            :canvas-open="canvasOpen"
            :knowledge-bases="knowledgeBases"
            :selected-kb-ids="chat.selectedKbIds"
            :uploading="uploadingFiles"
            :uploaded-items="uploadedItems"
            :has-pending-attachments="pendingAttachments.length > 0"
            :send-shortcut="preferences.sendShortcut"
            @send="handleSend"
            @stop="handleStop"
            @toggle-agent-mode="chat.toggleAgentMode()"
            @toggle-canvas="handleToggleCanvas"
            @toggle-kb="chat.toggleKbSelection"
            @clear-kbs="chat.clearSelectedKbs()"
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

      <!-- Right Tiptap Canvas -->
      <SplitterPanel
        v-if="canvasOpen"
        ref="canvasPanelRef"
        :default-size="canvasExpanded ? 100 : 54"
        :min-size="35"
        class="canvas-doc-panel flex h-full min-w-0 flex-col bg-surface-canvas"
        :data-canvas-motion="canvasMotion"
      >
        <div class="canvas-inner flex h-full min-w-0 flex-col">
          <div
            class="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-border/70 bg-background/90 px-4"
          >
            <div class="flex min-w-0 items-center gap-2">
              <div class="flex items-center rounded-full border border-border bg-background p-0.5">
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="rounded-full"
                  aria-label="关闭画布"
                  @click="closeCanvas()"
                >
                  <X class="size-3.5" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="rounded-full"
                  :aria-label="canvasExpanded ? '还原分栏' : '展开画布'"
                  @click="toggleCanvasExpand"
                >
                  <Transition name="icon-swap" mode="out-in">
                    <Minimize2 v-if="canvasExpanded" key="min" class="size-3.5" />
                    <Maximize2 v-else key="max" class="size-3.5" />
                  </Transition>
                </Button>
              </div>
              <span class="truncate text-xs font-medium text-foreground">
                {{ draftTitle || '未命名文档' }}
              </span>
            </div>

            <div class="flex shrink-0 items-center gap-1">
              <DropdownMenu v-if="activeArtifact?.versions.length">
                <DropdownMenuTrigger as-child>
                  <Button variant="ghost" size="icon-xs" aria-label="版本历史">
                    <History class="size-3.5 text-muted-foreground" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" class="w-56">
                  <DropdownMenuItem
                    v-for="v in activeArtifact.versions"
                    :key="v.version"
                    class="cursor-pointer text-xs"
                    @click="handleRestoreVersion(v.version)"
                  >
                    <div class="min-w-0 flex-1">
                      <p class="truncate font-medium">{{ v.label }}</p>
                      <p class="text-[10.5px] text-muted-foreground">
                        {{ formatDateTime(v.created_at) }}
                      </p>
                    </div>
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>

              <DropdownMenu v-if="knowledgeBases.length">
                <DropdownMenuTrigger as-child>
                  <Button variant="ghost" size="icon-xs" aria-label="存入知识库" title="存入知识库">
                    <Database class="size-3.5 text-muted-foreground" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" class="w-48">
                  <DropdownMenuItem
                    v-for="kb in knowledgeBases"
                    :key="kb.id"
                    class="cursor-pointer text-xs"
                    @click="handleSaveToKb(kb.id, kb.name)"
                  >
                    存入「{{ kb.name }}」
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>

              <DropdownMenu>
                <DropdownMenuTrigger as-child>
                  <Button variant="ghost" size="icon-xs" aria-label="导出文档">
                    <Download class="size-3.5 text-muted-foreground" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" class="w-36">
                  <DropdownMenuItem class="cursor-pointer text-xs" @click="handleExport('md')">
                    导出 Markdown
                  </DropdownMenuItem>
                  <DropdownMenuItem class="cursor-pointer text-xs" @click="handleExport('html')">
                    导出 HTML
                  </DropdownMenuItem>
                  <DropdownMenuItem class="cursor-pointer text-xs" @click="handleExport('docx')">
                    导出 DOCX
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>

              <Button
                size="xs"
                class="h-7 gap-1 rounded-full px-3 text-xs"
                :disabled="savingVersion"
                @click="handleSaveVersion"
              >
                <Save class="size-3" />
                存版本
              </Button>
            </div>
          </div>

          <div class="flex-1 overflow-y-auto px-6 py-6">
            <div
              class="canvas-paper mx-auto min-h-[600px] max-w-[740px] rounded-2xl border border-border/80 bg-card px-8 py-8 shadow-sm transition-all duration-250 ease-[cubic-bezier(0.22,1,0.36,1)]"
              :class="{ 'animate-canvas-pulse': paperPulsing }"
            >
              <input
                v-model="draftTitle"
                type="text"
                placeholder="文档标题..."
                class="mb-4 w-full bg-transparent text-xl font-semibold tracking-tight text-foreground focus:outline-none"
              />
              <CanvasTiptapEditor v-model="draftHtml" />
            </div>
          </div>
        </div>
      </SplitterPanel>
    </SplitterGroup>

    <!-- Citation Sheet -->
    <Sheet v-model:open="citationOpen">
      <SheetContent side="right" class="w-[90vw] sm:max-w-md">
        <SheetHeader>
          <SheetTitle class="text-sm">{{ activeCitation?.source }}</SheetTitle>
          <SheetDescription class="text-xs">
            {{ activeCitation?.kb_name || activeCitation?.kb_id || '企业知识库' }}
          </SheetDescription>
        </SheetHeader>
        <div v-if="activeCitation" class="mt-5 space-y-4">
          <div
            class="flex items-center justify-between rounded-xl border border-border bg-surface-subtle px-3.5 py-2.5 text-xs"
          >
            <span class="text-muted-foreground">混合检索相关度</span>
            <span class="font-mono font-semibold">{{ formatHitScore(activeCitation) }}</span>
          </div>
          <div class="rounded-xl border border-border bg-card p-4 text-[13px] leading-relaxed">
            {{ activeCitation.content }}
          </div>
        </div>
      </SheetContent>
    </Sheet>
  </div>
</template>
