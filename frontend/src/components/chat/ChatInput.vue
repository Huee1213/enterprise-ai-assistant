<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue'
import {
  AlertCircle,
  ArrowUp,
  Check,
  CheckCircle2,
  ChevronDown,
  Cpu,
  FileText,
  FileUp,
  FolderOpen,
  FolderUp,
  Globe,
  Image as ImageIcon,
  Loader2,
  Paperclip,
  Plus,
  SlidersHorizontal,
  Sparkles,
  Square,
  X,
} from '@lucide/vue'
import type { AgentProfile, KnowledgeBase, SendShortcut } from '@/types'
import { extractFilesFromDataTransfer, UPLOAD_ACCEPT_ATTR } from '@/utils/upload'
import { resolveAgentColorDot, resolveAgentIcon } from '@/components/agents/agentMeta'
import { Checkbox } from '@/components/ui/checkbox'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

export interface UploadedItemSummary {
  id: string
  label: string
  kind: 'file' | 'folder' | 'image'
  fileCount: number
  kbName?: string
  attachmentIds?: string[]
  status: 'uploading' | 'done' | 'error'
  progress?: number
  detail?: string
}

interface Props {
  disabled?: boolean
  isStreaming?: boolean
  agentMode?: boolean
  canvasOpen?: boolean
  hasCanvasArtifact?: boolean
  includeCanvasContext?: boolean
  webSearchEnabled?: boolean
  runtimeOverrideCount?: number
  knowledgeBases?: KnowledgeBase[]
  selectedKbIds?: string[]
  agents?: AgentProfile[]
  selectedAgentId?: string | null
  uploading?: boolean
  uploadedItems?: UploadedItemSummary[]
  hasPendingAttachments?: boolean
  sendShortcut?: SendShortcut
}

const props = withDefaults(defineProps<Props>(), {
  disabled: false,
  isStreaming: false,
  agentMode: true,
  canvasOpen: false,
  hasCanvasArtifact: false,
  includeCanvasContext: false,
  webSearchEnabled: true,
  runtimeOverrideCount: 0,
  knowledgeBases: () => [],
  selectedKbIds: () => [],
  agents: () => [],
  selectedAgentId: null,
  uploading: false,
  uploadedItems: () => [],
  hasPendingAttachments: false,
  sendShortcut: 'enter',
})

const emit = defineEmits<{
  send: [message: string]
  stop: []
  toggleAgentMode: []
  toggleCanvas: []
  toggleWebSearch: []
  toggleCanvasContext: []
  openPromptPicker: []
  openContextDrawer: []
  toggleKb: [kbId: string]
  clearKbs: []
  selectAgent: [agentId: string]
  uploadFiles: [payload: { files: File[]; source: 'file' | 'folder' | 'drop' }]
  dismissUpload: [id: string]
}>()

const input = ref('')
const isMultiline = ref(false)
const isDragging = ref(false)
let dragDepth = 0

const textareaRef = useTemplateRef<HTMLTextAreaElement>('textareaRef')
const fileInputRef = useTemplateRef<HTMLInputElement>('fileInputRef')
const folderInputRef = useTemplateRef<HTMLInputElement>('folderInputRef')
const folderInputAttrs: Record<string, string> = { webkitdirectory: '', directory: '' }

const kbButtonLabel = computed(() => {
  if (!props.selectedKbIds.length) {
    return props.knowledgeBases.length > 0
      ? `全部知识库 (${props.knowledgeBases.length})`
      : '知识库'
  }
  return `已选知识库 (${props.selectedKbIds.length})`
})

const activeAgent = computed<AgentProfile | null>(() => {
  if (!props.agents.length) return null
  if (props.selectedAgentId) {
    const matched = props.agents.find((a) => a.id === props.selectedAgentId)
    if (matched) return matched
  }
  return props.agents.find((a) => a.is_default) ?? props.agents[0] ?? null
})

const modeButtonLabel = computed(() => (props.agentMode ? 'Agent 模式' : '纯 RAG 模式'))
const canSubmit = computed(() => Boolean(input.value.trim()) || props.hasPendingAttachments)

function adjustHeight() {
  const el = textareaRef.value
  if (!el) return
  el.style.height = 'auto'
  if (el.scrollHeight > 0) {
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`
    isMultiline.value = el.scrollHeight > 44
  } else {
    el.style.height = ''
    isMultiline.value = false
  }
}

function focusTextarea() {
  if (props.disabled || props.isStreaming) return
  textareaRef.value?.focus()
}

function insertText(text: string) {
  input.value = text
  void nextTick(() => {
    adjustHeight()
    textareaRef.value?.focus()
  })
}

function openFilePicker() {
  if (props.disabled || props.uploading) return
  fileInputRef.value?.click()
}

function openFolderPicker() {
  if (props.disabled || props.uploading) return
  folderInputRef.value?.click()
}

function handleFileInputChange(ev: Event) {
  const target = ev.target as HTMLInputElement
  const files = Array.from(target.files ?? [])
  target.value = ''
  if (files.length) {
    emit('uploadFiles', { files, source: 'file' })
  }
}

function handleFolderInputChange(ev: Event) {
  const target = ev.target as HTMLInputElement
  const files = Array.from(target.files ?? [])
  target.value = ''
  if (files.length) {
    emit('uploadFiles', { files, source: 'folder' })
  }
}

function handlePaste(ev: ClipboardEvent) {
  if (props.disabled || props.uploading || !ev.clipboardData) return
  const files: File[] = []
  for (const item of Array.from(ev.clipboardData.items ?? [])) {
    if (item.kind === 'file') {
      const file = item.getAsFile()
      if (file) files.push(file)
    }
  }
  if (!files.length && ev.clipboardData.files?.length) {
    files.push(...Array.from(ev.clipboardData.files))
  }
  if (files.length) {
    ev.preventDefault()
    emit('uploadFiles', { files, source: 'drop' })
  }
}

function handleDragEnter() {
  dragDepth += 1
  if (!props.disabled && !props.uploading) {
    isDragging.value = true
  }
}

function handleDragLeave() {
  dragDepth = Math.max(0, dragDepth - 1)
  if (dragDepth === 0) {
    isDragging.value = false
  }
}

async function handleDrop(ev: DragEvent) {
  dragDepth = 0
  isDragging.value = false
  if (props.disabled || props.uploading || !ev.dataTransfer) return
  const files = await extractFilesFromDataTransfer(ev.dataTransfer)
  if (files.length) {
    emit('uploadFiles', { files, source: 'drop' })
  }
}

function handleInput() {
  adjustHeight()
  if (input.value === '/') {
    input.value = ''
    adjustHeight()
    emit('openPromptPicker')
  }
}

function itemStatusText(item: UploadedItemSummary): string {
  if (item.status === 'uploading') {
    return item.progress !== undefined ? `解析中 ${item.progress}%` : '解析中'
  }
  if (item.status === 'error') {
    return item.detail || '解析失败'
  }
  return item.detail || '已解析'
}

async function handleSubmit() {
  const text = input.value.trim()
  if (
    (!text && !props.hasPendingAttachments) ||
    props.disabled ||
    props.isStreaming ||
    props.uploading
  ) {
    return
  }
  emit('send', text)
  input.value = ''
  isMultiline.value = false
  await nextTick()
  adjustHeight()
}

function handleKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return
  if (props.sendShortcut === 'ctrl_enter') {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault()
      void handleSubmit()
    }
    return
  }
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    void handleSubmit()
  }
}

function handleToggleKb(kbId: string) {
  emit('toggleKb', kbId)
}

function selectMode(targetAgentMode: boolean) {
  if (props.agentMode !== targetAgentMode) {
    emit('toggleAgentMode')
  }
}

defineExpose({
  insertText,
  focus: focusTextarea,
})
</script>

<template>
  <div class="shrink-0 px-5 pt-2 pb-4">
    <div class="mx-auto w-full max-w-2xl">
      <!-- Uploaded Summary Chips -->
      <TransitionGroup
        name="chip"
        tag="div"
        :class="
          props.uploadedItems.length > 0
            ? 'mb-2 flex flex-wrap items-center gap-1.5 px-1'
            : 'flex flex-wrap items-center gap-1.5 px-1'
        "
      >
        <div
          v-for="item in props.uploadedItems"
          :key="item.id"
          class="inline-flex max-w-full items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-[11.5px] text-foreground transition-colors duration-150"
        >
          <Loader2
            v-if="item.status === 'uploading'"
            class="size-3.5 shrink-0 animate-spin text-muted-foreground"
          />
          <AlertCircle
            v-else-if="item.status === 'error'"
            class="size-3.5 shrink-0 text-destructive"
          />
          <ImageIcon
            v-else-if="item.kind === 'image'"
            class="size-3.5 shrink-0 text-muted-foreground"
          />
          <FolderOpen
            v-else-if="item.kind === 'folder'"
            class="size-3.5 shrink-0 text-foreground"
          />
          <CheckCircle2
            v-else-if="item.status === 'done' && item.kind === 'file'"
            class="size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400"
          />
          <FileText v-else class="size-3.5 shrink-0 text-muted-foreground" />

          <span class="max-w-[180px] truncate font-medium">{{ item.label }}</span>
          <span
            v-if="item.kind === 'folder' && item.fileCount > 0"
            class="shrink-0 text-[10.5px] tabular-nums text-muted-foreground"
          >
            {{ item.fileCount }} 个文件
          </span>
          <span
            class="shrink-0 text-[10.5px]"
            :class="item.status === 'error' ? 'text-destructive' : 'text-muted-foreground'"
          >
            · {{ itemStatusText(item) }}
          </span>
          <button
            type="button"
            class="ml-0.5 inline-flex size-4 shrink-0 cursor-pointer items-center justify-center rounded-full text-muted-foreground transition-all duration-150 hover:bg-accent hover:text-foreground active:scale-90"
            aria-label="移除提示"
            @click="emit('dismissUpload', item.id)"
          >
            <X class="size-3" />
          </button>
        </div>
      </TransitionGroup>

      <!-- Hidden File & Folder Inputs -->
      <input
        ref="fileInputRef"
        type="file"
        multiple
        :accept="UPLOAD_ACCEPT_ATTR"
        class="hidden"
        @change="handleFileInputChange"
      />
      <input
        ref="folderInputRef"
        type="file"
        multiple
        v-bind="folderInputAttrs"
        class="hidden"
        @change="handleFolderInputChange"
      />

      <!-- Row 1: Main Pill Input Bar -->
      <div
        class="flex gap-2.5 rounded-[28px] bg-surface-pill p-2 transition-all duration-200 ease-out focus-within:ring-1 focus-within:ring-border"
        :class="[
          isMultiline ? 'items-end' : 'items-center',
          isDragging ? 'bg-accent/60 ring-2 ring-foreground/30' : '',
        ]"
        @click="focusTextarea"
        @dragenter.prevent="handleDragEnter"
        @dragover.prevent
        @dragleave="handleDragLeave"
        @drop.prevent="handleDrop"
      >
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <button
              type="button"
              class="inline-flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-full text-foreground/80 transition-all duration-150 hover:bg-background/80 hover:text-foreground active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-45"
              :disabled="props.disabled || props.uploading"
              title="上传文件或文件夹供 AI 解析"
              aria-label="上传文件或文件夹"
              @click.stop
            >
              <Transition name="icon-swap" mode="out-in">
                <Loader2 v-if="props.uploading" key="loading" class="size-[18px] animate-spin" />
                <Paperclip v-else key="clip" class="size-[18px]" :stroke-width="1.9" />
              </Transition>
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" side="top" :side-offset="8" class="w-60">
            <DropdownMenuItem
              class="flex cursor-pointer items-start gap-2.5 py-2"
              @click="openFilePicker"
            >
              <FileUp class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <div class="min-w-0">
                <p class="text-xs font-medium text-foreground">上传文件</p>
                <p class="text-[11px] text-muted-foreground">
                  PDF、Word、Excel、PPT、图片、文本与代码等
                </p>
              </div>
            </DropdownMenuItem>
            <DropdownMenuItem
              class="flex cursor-pointer items-start gap-2.5 py-2"
              @click="openFolderPicker"
            >
              <FolderUp class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <div class="min-w-0">
                <p class="text-xs font-medium text-foreground">上传文件夹</p>
                <p class="text-[11px] text-muted-foreground">递归读取文件夹内常用文件供 AI 解读</p>
              </div>
            </DropdownMenuItem>
            <div
              class="mt-1 border-t border-border/60 px-2.5 py-1.5 text-[11px] text-muted-foreground"
            >
              支持 Ctrl/⌘+V 直接粘贴截图，仅用于当前对话
            </div>
          </DropdownMenuContent>
        </DropdownMenu>

        <textarea
          ref="textareaRef"
          v-model="input"
          rows="1"
          :placeholder="
            isDragging
              ? '松开鼠标即可解析文件或文件夹...'
              : '你想了解或起草什么企业内容？（输入 / 呼出提示词模板）'
          "
          :disabled="props.disabled || props.isStreaming"
          class="max-h-[180px] min-h-9 min-w-0 flex-1 resize-none bg-transparent py-1.5 text-[14.5px] leading-6 text-foreground placeholder:text-muted-foreground focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
          @click.stop
          @keydown="handleKeydown"
          @input="handleInput"
          @paste="handlePaste"
        />

        <Transition name="icon-swap" mode="out-in">
          <button
            v-if="props.isStreaming"
            key="stop"
            type="button"
            class="inline-flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-full bg-destructive text-white transition-all duration-150 hover:bg-destructive/90 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-destructive/40"
            title="停止响应"
            aria-label="停止响应"
            @click.stop="emit('stop')"
          >
            <Square class="size-3.5 fill-current" />
          </button>

          <button
            v-else
            key="send"
            type="button"
            class="inline-flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-full bg-primary text-primary-foreground transition-all duration-150 hover:bg-primary/90 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50 disabled:pointer-events-none disabled:bg-foreground/20 disabled:text-white dark:disabled:bg-foreground/20 dark:disabled:text-foreground/45"
            :disabled="props.disabled || props.uploading || !canSubmit"
            :title="
              props.sendShortcut === 'ctrl_enter' ? '发送（Ctrl/⌘ + Enter）' : '发送（Enter）'
            "
            aria-label="发送消息"
            @click.stop="handleSubmit"
          >
            <ArrowUp class="size-[18px]" :stroke-width="2" />
          </button>
        </Transition>
      </div>

      <!-- Row 2: Detached Minimalist Action Bar -->
      <div class="mt-2.5 flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-2.5">
        <div class="flex min-w-0 flex-wrap items-center gap-2 sm:gap-3">
          <button
            type="button"
            class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-1.5 py-1 text-[13px] font-medium text-foreground transition-all duration-150 hover:bg-accent/70 active:scale-[0.97]"
            :class="props.canvasOpen ? 'bg-accent/80' : ''"
            :aria-pressed="props.canvasOpen"
            title="打开或收起协作文档画布"
            @click="emit('toggleCanvas')"
          >
            <Sparkles
              class="size-[15px] shrink-0 transition-colors duration-150"
              :class="props.canvasOpen ? 'text-foreground' : 'text-muted-foreground'"
              :stroke-width="1.75"
            />
            <span>协作画布</span>
          </button>

          <Popover v-if="props.knowledgeBases.length > 0">
            <PopoverTrigger as-child>
              <button
                type="button"
                class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-1.5 py-1 text-[13px] font-medium text-foreground transition-all duration-150 hover:bg-accent/70 active:scale-[0.97]"
                :class="props.selectedKbIds.length > 0 ? 'bg-accent/80' : ''"
                title="选择检索知识库范围"
              >
                <Plus
                  class="size-[15px] shrink-0 transition-colors duration-150"
                  :class="
                    props.selectedKbIds.length > 0 ? 'text-foreground' : 'text-muted-foreground'
                  "
                  :stroke-width="1.9"
                />
                <span>{{ kbButtonLabel }}</span>
              </button>
            </PopoverTrigger>
            <PopoverContent align="start" class="w-64 space-y-1 p-2">
              <div class="flex items-center justify-between px-2 py-1">
                <span class="text-xs font-medium text-foreground">知识库范围</span>
                <button
                  v-if="props.selectedKbIds.length > 0"
                  type="button"
                  class="cursor-pointer text-[11px] text-foreground underline underline-offset-2 transition-opacity duration-150 hover:opacity-75"
                  @click="emit('clearKbs')"
                >
                  全部
                </button>
              </div>
              <div class="max-h-56 space-y-0.5 overflow-y-auto">
                <label
                  v-for="kb in props.knowledgeBases"
                  :key="kb.id"
                  class="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs transition-colors duration-150 hover:bg-accent"
                >
                  <Checkbox
                    :model-value="props.selectedKbIds.includes(kb.id)"
                    @update:model-value="handleToggleKb(kb.id)"
                  />
                  <span class="min-w-0 flex-1 truncate text-foreground">{{ kb.name }}</span>
                  <span class="shrink-0 text-[10px] tabular-nums text-muted-foreground">
                    {{ kb.doc_count }}
                  </span>
                </label>
              </div>
            </PopoverContent>
          </Popover>
          <span
            v-else
            class="inline-flex items-center gap-1.5 px-1.5 py-1 text-[13px] font-medium text-muted-foreground"
          >
            <Plus class="size-[15px] shrink-0" :stroke-width="1.9" />
            <span>{{ kbButtonLabel }}</span>
          </span>

          <button
            type="button"
            class="inline-flex cursor-pointer items-center gap-1 rounded-lg px-1.5 py-1 text-[12.5px] font-medium text-muted-foreground transition-colors hover:bg-accent/70 hover:text-foreground"
            title="呼出提示词模板（快捷键 /）"
            aria-label="选择提示词模板"
            @click="emit('openPromptPicker')"
          >
            <FileText class="size-[14px]" />
            <span class="hidden sm:inline">提示词</span>
          </button>

          <button
            v-if="props.agentMode"
            type="button"
            class="inline-flex cursor-pointer items-center gap-1 rounded-lg px-1.5 py-1 text-[12.5px] font-medium transition-colors hover:bg-accent/70"
            :class="
              props.webSearchEnabled ? 'bg-accent/70 text-foreground' : 'text-muted-foreground'
            "
            :aria-pressed="props.webSearchEnabled"
            title="切换本会话联网搜索"
            aria-label="联网搜索"
            @click="emit('toggleWebSearch')"
          >
            <Globe class="size-[14px]" />
            <span class="hidden md:inline">联网</span>
          </button>

          <button
            v-if="props.hasCanvasArtifact"
            type="button"
            class="inline-flex cursor-pointer items-center gap-1 rounded-lg px-1.5 py-1 text-[12.5px] font-medium transition-colors hover:bg-accent/70"
            :class="
              props.includeCanvasContext ? 'bg-accent/70 text-foreground' : 'text-muted-foreground'
            "
            :aria-pressed="props.includeCanvasContext"
            title="提问时附带右侧协作文档画布正文作为参考"
            aria-label="附带画布上下文"
            @click="emit('toggleCanvasContext')"
          >
            <FileText class="size-[14px]" />
            <span class="hidden md:inline">附带画布</span>
          </button>
        </div>

        <div class="flex items-center gap-1.5">
          <button
            type="button"
            class="inline-flex cursor-pointer items-center gap-1 rounded-lg px-1.5 py-1 text-[12px] font-medium text-muted-foreground transition-colors hover:bg-accent/70 hover:text-foreground"
            :class="props.runtimeOverrideCount > 0 ? 'bg-accent/70 text-foreground' : ''"
            title="会话参数覆盖与上下文检视"
            aria-label="会话参数设置"
            @click="emit('openContextDrawer')"
          >
            <SlidersHorizontal class="size-3.5" />
            <span
              v-if="props.runtimeOverrideCount > 0"
              class="rounded-full bg-foreground px-1.5 text-[9.5px] tabular-nums text-background"
            >
              {{ props.runtimeOverrideCount }}
            </span>
          </button>

          <DropdownMenu v-if="props.agents.length > 0 && activeAgent">
            <DropdownMenuTrigger as-child>
              <button
                type="button"
                class="inline-flex max-w-[156px] cursor-pointer items-center gap-1.5 rounded-lg px-1.5 py-1 text-[13px] font-medium text-foreground transition-all duration-150 hover:bg-accent/70 active:scale-[0.97]"
                title="切换当前对话智能体"
              >
                <span
                  class="size-1.5 shrink-0 rounded-full"
                  :class="resolveAgentColorDot(activeAgent.color)"
                />
                <component
                  :is="resolveAgentIcon(activeAgent.icon)"
                  class="size-[14px] shrink-0 text-muted-foreground"
                />
                <span class="truncate">{{ activeAgent.name }}</span>
                <ChevronDown class="size-3 shrink-0 text-muted-foreground" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" class="max-h-72 w-64 overflow-y-auto">
              <DropdownMenuItem
                v-for="ag in props.agents"
                :key="ag.id"
                class="flex cursor-pointer items-start justify-between gap-2 py-2"
                @click="emit('selectAgent', ag.id)"
              >
                <div class="flex min-w-0 items-start gap-2">
                  <span
                    class="mt-1 flex size-5 shrink-0 items-center justify-center rounded-md border border-border bg-surface-subtle"
                  >
                    <component :is="resolveAgentIcon(ag.icon)" class="size-3 text-foreground" />
                  </span>
                  <div class="min-w-0">
                    <div class="flex items-center gap-1.5">
                      <span
                        class="size-1.5 shrink-0 rounded-full"
                        :class="resolveAgentColorDot(ag.color)"
                      />
                      <span class="truncate text-xs font-medium text-foreground">
                        {{ ag.name }}
                      </span>
                      <span
                        v-if="ag.is_default"
                        class="rounded-full bg-surface-pill px-1.5 text-[9.5px] text-muted-foreground"
                      >
                        默认
                      </span>
                    </div>
                    <p class="mt-0.5 truncate text-[11px] text-muted-foreground">
                      {{ ag.role_label || ag.description || ag.model }}
                    </p>
                  </div>
                </div>
                <Check
                  v-if="activeAgent.id === ag.id"
                  class="mt-1 size-3.5 shrink-0 text-foreground"
                />
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <button
                type="button"
                class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-1.5 py-1 text-[13px] font-medium text-foreground transition-all duration-150 hover:bg-accent/70 active:scale-[0.97]"
                title="切换问答模式"
              >
                <Cpu class="size-[15px] shrink-0 text-muted-foreground" :stroke-width="1.75" />
                <span>{{ modeButtonLabel }}</span>
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" class="w-52">
              <DropdownMenuItem
                class="flex cursor-pointer items-start justify-between gap-2 py-2"
                @click="selectMode(true)"
              >
                <div class="min-w-0">
                  <p class="text-xs font-medium text-foreground">Agent 模式</p>
                  <p class="text-[11px] text-muted-foreground">工具调用、自主检索与审批拦截</p>
                </div>
                <Check v-if="props.agentMode" class="mt-0.5 size-3.5 shrink-0 text-foreground" />
              </DropdownMenuItem>
              <DropdownMenuItem
                class="flex cursor-pointer items-start justify-between gap-2 py-2"
                @click="selectMode(false)"
              >
                <div class="min-w-0">
                  <p class="text-xs font-medium text-foreground">纯 RAG 模式</p>
                  <p class="text-[11px] text-muted-foreground">仅基于企业知识库检索直接作答</p>
                </div>
                <Check v-if="!props.agentMode" class="mt-0.5 size-3.5 shrink-0 text-foreground" />
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      <!-- Row 3: Subtle Disclaimer -->
      <p class="mt-2.5 text-center text-[10.5px] text-muted-foreground/75">
        内容由 AI 生成，重要信息请核对企业原始文档引用
      </p>
    </div>
  </div>
</template>
