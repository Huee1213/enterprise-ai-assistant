<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue'
import { toast } from 'vue-sonner'
import {
  ArrowUp,
  Check,
  ChevronRight,
  Copy,
  Loader2,
  Paperclip,
  Pencil,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Trash2,
} from '@lucide/vue'
import type { Message } from '@/types'
import { useAuthStore } from '@/stores/auth'
import { handleMarkdownCopyClick, renderMarkdown, splitHighlightParts } from '@/utils/markdown'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface Props {
  message: Message
  isStreaming?: boolean
  msgIndex?: number
  searchQuery?: string
  isLastMsg?: boolean
  followed?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  isStreaming: false,
  msgIndex: 0,
  searchQuery: '',
  isLastMsg: false,
  followed: false,
})

const emit = defineEmits<{
  edit: [msgId: string, newContent: string]
  retry: [msgId: string]
  deleteMsg: [msgId: string]
  viewSteps: [msgId: string]
  approve: [msgId: string, approved: boolean]
}>()

const auth = useAuthStore()
const isAdmin = computed(() => auth.isAdmin)

const editing = ref(false)
const editText = ref('')
const copied = ref(false)
const reasoningOpen = ref(false)
const editTextareaRef = useTemplateRef<HTMLTextAreaElement>('editTextareaRef')

const isUser = computed(() => props.message.role === 'user')

const renderedAssistantHtml = computed(() =>
  isUser.value ? '' : renderMarkdown(props.message.content, props.searchQuery),
)

const userTextParts = computed(() =>
  isUser.value ? splitHighlightParts(props.message.content, props.searchQuery) : [],
)

const latestStep = computed(() => {
  const steps = props.message.steps
  if (!steps || steps.length === 0) return null
  return steps[steps.length - 1]
})

const agentStatusText = computed(() => {
  if (!props.isStreaming) return '处理完成'
  const step = latestStep.value
  if (!step) return '思考中...'
  if (step.action === 'llm_call') return '分析中...'
  if (step.action === 'tool_execution') {
    const toolName = (step.name || '').toLowerCase()
    const fallback = (step.output || '').toLowerCase()
    const target = toolName || fallback
    if (target.includes('get_current_time') || target.includes('current time')) {
      return '查询时间...'
    }
    if (target.includes('knowledge_search') || target.includes('knowledge')) {
      return '搜索知识库...'
    }
    if (target.includes('web_search') || target.includes('web')) {
      return '搜索网络...'
    }
    if (target.includes('summarize') || target.includes('summary')) {
      return '生成摘要...'
    }
    return '执行工具...'
  }
  return '处理中...'
})

async function onMarkdownClick(event: MouseEvent) {
  const ok = await handleMarkdownCopyClick(event)
  if (ok) toast.success('已复制到剪贴板')
}

async function copyContent() {
  if (!props.message.content) return
  try {
    await navigator.clipboard.writeText(props.message.content)
    copied.value = true
    window.setTimeout(() => {
      copied.value = false
    }, 2000)
  } catch {
    toast.error('复制失败')
  }
}

function adjustEditHeight() {
  const el = editTextareaRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 240)}px`
}

function startEdit() {
  editText.value = props.message.content
  editing.value = true
  void nextTick(() => {
    const el = editTextareaRef.value
    if (!el) return
    adjustEditHeight()
    el.focus()
    el.setSelectionRange(el.value.length, el.value.length)
  })
}

function cancelEdit() {
  editing.value = false
  editText.value = ''
}

function submitEdit() {
  const text = editText.value.trim()
  if (!text || text === props.message.content) {
    cancelEdit()
    return
  }
  editing.value = false
  emit('edit', props.message.id, text)
}

function handleEditKeydown(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229) return
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    submitEdit()
  }
  if (e.key === 'Escape') {
    cancelEdit()
  }
}

const timeLabel = computed(() => {
  const d = new Date(props.message.timestamp)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString('zh-CN', { hour12: false })
})
</script>

<template>
  <div
    class="group flex w-full flex-col"
    :class="isUser ? 'items-end animate-slide-in-right' : 'items-start animate-fade-in-up'"
    :style="{ animationDelay: `${Math.min(props.msgIndex * 0.04, 0.2)}s` }"
  >
    <!-- User message -->
    <template v-if="isUser">
      <div
        class="relative max-w-full transition-all duration-150"
        :class="
          editing
            ? 'w-full max-w-2xl rounded-2xl rounded-tr-sm border border-primary/50 bg-card px-3.5 pt-2.5 pb-2 text-card-foreground shadow-sm ring-2 ring-primary/15'
            : 'max-w-[85%] rounded-[22px] rounded-tr-md bg-primary/10 px-4 py-2.5 text-[15px] leading-[1.65] text-foreground sm:max-w-[74%] dark:bg-primary/15'
        "
      >
        <div v-if="editing" class="w-full">
          <textarea
            ref="editTextareaRef"
            v-model="editText"
            rows="1"
            placeholder="编辑问题..."
            class="min-h-[48px] max-h-[240px] w-full resize-none bg-transparent px-1 py-1 text-sm leading-relaxed text-foreground placeholder:text-muted-foreground/70 focus:outline-none"
            @input="adjustEditHeight"
            @keydown="handleEditKeydown"
          />
          <div
            class="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2"
          >
            <span class="hidden text-[11px] text-muted-foreground/65 sm:inline">
              Enter 提交 · Shift+Enter 换行 · Esc 取消
            </span>
            <div class="ml-auto flex items-center gap-1.5">
              <Button
                type="button"
                variant="ghost"
                size="xs"
                class="h-7 px-2.5 text-xs text-muted-foreground hover:text-foreground"
                @click="cancelEdit"
              >
                取消
              </Button>
              <Button
                type="button"
                size="xs"
                class="h-7 rounded-lg px-3 text-xs"
                :disabled="!editText.trim()"
                @click="submitEdit"
              >
                <ArrowUp class="size-3.5" />
                重新提问
              </Button>
            </div>
          </div>
        </div>

        <div v-else class="whitespace-pre-wrap break-words">
          <template v-for="(part, i) in userTextParts" :key="i">
            <mark v-if="part.match" class="rounded-xs bg-primary/25 px-0.5 text-foreground">
              {{ part.text }}
            </mark>
            <template v-else>{{ part.text }}</template>
          </template>
        </div>
      </div>

      <!-- User footer actions (hover-revealed on desktop) -->
      <div
        v-if="!editing && !props.isStreaming && props.message.content"
        class="mt-1.5 flex items-center gap-1 opacity-100 transition-opacity sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100"
      >
        <span class="mr-1 text-[11px] tabular-nums text-muted-foreground/60">{{ timeLabel }}</span>

        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              class="size-7 rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label="编辑问题"
              @click="startEdit"
            >
              <Pencil class="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">编辑问题</TooltipContent>
        </Tooltip>

        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              class="size-7 rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label="复制"
              @click="copyContent"
            >
              <Check v-if="copied" class="size-3.5 text-green-600 dark:text-green-400" />
              <Copy v-else class="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">{{ copied ? '已复制' : '复制' }}</TooltipContent>
        </Tooltip>

        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              class="size-7 rounded-lg text-muted-foreground hover:bg-muted hover:text-destructive"
              aria-label="删除"
              @click="emit('deleteMsg', props.message.id)"
            >
              <Trash2 class="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">删除</TooltipContent>
        </Tooltip>
      </div>
    </template>

    <!-- Assistant message (borderless full-width editorial prose) -->
    <div v-else class="w-full text-foreground">
      <!-- Streaming initial indicator -->
      <div
        v-if="props.isStreaming && !props.message.content && !props.message.steps?.length"
        class="flex items-center gap-2 py-2 text-sm text-muted-foreground"
      >
        <div class="flex gap-1.5">
          <span class="size-2 rounded-full bg-muted-foreground/45 animate-pulse-dot" />
          <span
            class="size-2 rounded-full bg-muted-foreground/45 animate-pulse-dot"
            style="animation-delay: 0.2s"
          />
          <span
            class="size-2 rounded-full bg-muted-foreground/45 animate-pulse-dot"
            style="animation-delay: 0.4s"
          />
        </div>
      </div>

      <!-- Minimalist Agent status disclosure -->
      <template v-if="props.message.steps && props.message.steps.length > 0">
        <button
          v-if="isAdmin"
          type="button"
          class="mb-2 -ml-2 inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium transition-colors"
          :class="
            props.followed
              ? 'bg-primary/10 text-primary'
              : 'text-muted-foreground hover:bg-muted/60 hover:text-foreground'
          "
          title="在调试面板查看该消息的 Agent 步骤"
          @click="emit('viewSteps', props.message.id)"
        >
          <Loader2 v-if="props.isStreaming" class="size-3.5 shrink-0 animate-spin text-primary" />
          <Sparkles v-else class="size-3.5 shrink-0" />
          <span>{{ agentStatusText }}</span>
          <span class="tabular-nums text-muted-foreground/65">
            · {{ props.message.steps.length }} 步
          </span>
          <ChevronRight class="size-3.5 opacity-60" />
        </button>

        <div v-else class="mb-2 inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <Loader2 v-if="props.isStreaming" class="size-3.5 shrink-0 animate-spin text-primary" />
          <Sparkles v-else class="size-3.5 shrink-0" />
          <span>{{ agentStatusText }}</span>
          <span class="tabular-nums text-muted-foreground/65">
            · {{ props.message.steps.length }} 步
          </span>
        </div>
      </template>

      <!-- Minimalist reasoning disclosure -->
      <Collapsible v-if="props.message.reasoning" v-model:open="reasoningOpen" class="mb-2.5">
        <CollapsibleTrigger
          class="-ml-2 inline-flex cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground"
        >
          <span>模型思考过程</span>
          <ChevronRight
            class="size-3.5 transition-transform duration-200"
            :class="reasoningOpen ? 'rotate-90' : ''"
          />
        </CollapsibleTrigger>
        <CollapsibleContent
          class="mt-1.5 mb-2 border-l-2 border-border/80 pl-3.5 text-xs leading-relaxed text-muted-foreground whitespace-pre-wrap"
        >
          {{ props.message.reasoning }}
        </CollapsibleContent>
      </Collapsible>

      <!-- Sanitized highlighted markdown assistant message -->
      <div
        v-if="props.message.content"
        class="markdown-content break-words text-[15px] leading-[1.75] text-foreground/95"
        v-html="renderedAssistantHtml"
        @click="onMarkdownClick"
      />

      <!-- HITL Sensitive Tool Approval Card -->
      <div
        v-if="props.message.pendingApproval"
        class="mt-3 space-y-2.5 rounded-xl border border-amber-500/40 bg-amber-500/10 p-3.5"
      >
        <div
          class="flex items-center gap-2 text-xs font-semibold text-amber-700 dark:text-amber-300"
        >
          <ShieldAlert class="size-4 shrink-0" />
          <span>敏感工具需要审批</span>
        </div>
        <div
          v-for="tool in props.message.pendingApproval.tools"
          :key="tool.id || tool.name"
          class="space-y-1.5 rounded-lg border border-amber-500/25 bg-background/70 p-2.5"
        >
          <div class="flex flex-wrap items-center gap-1.5 text-xs">
            <span class="font-mono font-medium text-foreground">{{ tool.name }}</span>
            <Badge
              v-if="tool.server_name"
              variant="outline"
              class="border-amber-500/40 px-1.5 py-0 text-[10px] text-amber-700 dark:text-amber-300"
            >
              {{ tool.server_name }}
            </Badge>
          </div>
          <pre
            class="max-h-36 overflow-auto rounded bg-muted/60 p-2 font-mono text-[11px] leading-relaxed text-foreground/85"
            >{{ JSON.stringify(tool.args ?? {}, null, 2) }}</pre>
        </div>
        <div class="flex items-center gap-2 pt-0.5">
          <Button size="xs" @click="emit('approve', props.message.id, true)">批准执行</Button>
          <Button variant="outline" size="xs" @click="emit('approve', props.message.id, false)">
            拒绝
          </Button>
        </div>
      </div>

      <!-- Compact citation pills -->
      <div
        v-if="props.message.sources && props.message.sources.length > 0 && !props.isStreaming"
        class="mt-4 flex flex-wrap items-center gap-1.5"
      >
        <span class="inline-flex items-center gap-1 text-xs text-muted-foreground/75">
          <Paperclip class="size-3" />
          来源
        </span>
        <Tooltip v-for="(source, i) in props.message.sources" :key="i">
          <TooltipTrigger as-child>
            <span
              class="inline-flex items-center rounded-full bg-muted/75 px-2.5 py-0.5 text-xs text-muted-foreground dark:bg-muted/50"
            >
              {{ source.source }}
            </span>
          </TooltipTrigger>
          <TooltipContent side="top" class="max-w-xs text-xs">
            <p class="font-medium">{{ source.source }}</p>
            <p
              v-if="source.kb_name || source.score !== undefined"
              class="mt-0.5 text-[11px] opacity-80"
            >
              <span v-if="source.kb_name">知识库：{{ source.kb_name }}</span>
              <span v-if="source.kb_name && source.score !== undefined"> · </span>
              <span v-if="source.score !== undefined">相关度：{{ source.score.toFixed(3) }}</span>
            </p>
          </TooltipContent>
        </Tooltip>
      </div>

      <!-- Minimalist icon action bar below AI reply -->
      <div
        v-if="!props.isStreaming && (props.message.content || props.message.status === 'stopped')"
        class="mt-2.5 -ml-1.5 flex flex-wrap items-center gap-0.5 transition-opacity"
        :class="
          props.isLastMsg
            ? 'opacity-100'
            : 'opacity-100 sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100'
        "
      >
        <Tooltip v-if="props.message.content">
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              class="size-7 rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label="复制"
              @click="copyContent"
            >
              <Check v-if="copied" class="size-3.5 text-green-600 dark:text-green-400" />
              <Copy v-else class="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">{{ copied ? '已复制' : '复制' }}</TooltipContent>
        </Tooltip>

        <Tooltip v-if="props.isLastMsg">
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              class="size-7 rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label="重新生成"
              @click="emit('retry', props.message.id)"
            >
              <RotateCcw class="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">重新生成</TooltipContent>
        </Tooltip>

        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              class="size-7 rounded-lg text-muted-foreground hover:bg-muted hover:text-destructive"
              aria-label="删除"
              @click="emit('deleteMsg', props.message.id)"
            >
              <Trash2 class="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">删除</TooltipContent>
        </Tooltip>

        <span
          v-if="props.message.status === 'stopped'"
          class="ml-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-600 dark:text-amber-400"
        >
          已停止
        </span>

        <span
          class="ml-1.5 text-[11px] tabular-nums text-muted-foreground/55 opacity-0 transition-opacity group-hover:opacity-100"
        >
          {{ timeLabel }}
        </span>

        <span
          v-if="props.message.usage?.total_tokens"
          class="ml-1.5 text-[11px] tabular-nums text-muted-foreground/55"
        >
          {{ props.message.usage.total_tokens.toLocaleString() }} tokens
          <template v-if="props.message.usage.latency_ms">
            · {{ (props.message.usage.latency_ms / 1000).toFixed(1) }}s
          </template>
        </span>
      </div>
    </div>
  </div>
</template>
