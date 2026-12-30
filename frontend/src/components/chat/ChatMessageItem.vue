<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Copy,
  FileText,
  FlaskConical,
  GitBranch,
  Globe,
  Image as ImageIcon,
  Paperclip,
  Pencil,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  XCircle,
} from '@lucide/vue'
import type { AgentProfile, ChatMetaOption, Message, Source } from '@/types'
import { formatRelativeTime } from '@/utils/format'
import {
  extractCitationIndexFromClick,
  handleMarkdownCopyClick,
  renderMarkdown,
} from '@/utils/markdown'
import { resolveAgentColorDot, resolveAgentIcon } from '@/components/agents/agentMeta'
import {
  DEFAULT_FEEDBACK_REASONS,
  formatSourceScore,
  resolveSourceType,
} from '@/components/chat/chatMeta'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  msg: Message
  isLastAssistant?: boolean
  isStreamingMsg?: boolean
  streamingPhase?: { phase: string; label: string } | null
  highlightQuery?: string
  agents?: AgentProfile[]
  feedbackReasons?: ChatMetaOption[]
  hitlBusy?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  isLastAssistant: false,
  isStreamingMsg: false,
  streamingPhase: null,
  highlightQuery: '',
  agents: () => [],
  feedbackReasons: () => [],
  hitlBusy: false,
})

const emit = defineEmits<{
  inspectCitation: [sources: Source[], index: number]
  sendToCanvas: [content: string]
  copy: [content: string]
  resendEdit: [msgId: string, newContent: string]
  regenerate: [msgId: string, mode?: 'agent' | 'rag']
  switchVariant: [msgId: string, variantIndex: number]
  feedback: [
    msgId: string,
    payload: { rating: 'up' | 'down' | null; reasons?: string[]; comment?: string },
  ]
  forkFrom: [msg: Message]
  toEval: [msg: Message]
  deleteMsg: [msgId: string]
  resolveHitl: [msgId: string, decision: 'approved' | 'rejected']
  resumeApproval: [msgId: string, approved: boolean, reason: string]
  followup: [question: string]
}>()

const router = useRouter()
const reasoningOpen = ref(false)
const stepsOpen = ref(false)
const editing = ref(false)
const editDraft = ref('')
const editRef = useTemplateRef<HTMLTextAreaElement>('editRef')
const copied = ref(false)
const approvalReason = ref('')
const dislikeOpen = ref(false)
const selectedReasons = ref<string[]>([])
const dislikeComment = ref('')

const resolvedReasons = computed(() =>
  props.feedbackReasons.length ? props.feedbackReasons : DEFAULT_FEEDBACK_REASONS,
)

const matchedAgent = computed<AgentProfile | null>(() => {
  if (!props.msg.agent_id) return null
  return props.agents.find((a) => a.id === props.msg.agent_id) ?? null
})

const assistantDisplayName = computed(
  () => props.msg.agent_name || matchedAgent.value?.name || '企业知识助手',
)

const variantCount = computed(() => props.msg.variants?.length ?? 0)
const activeVariantIdx = computed(() => props.msg.active_variant_index ?? 0)

const renderedHtml = computed(() => {
  const text = props.msg.content || (props.msg.status === 'streaming' ? '正在思考...' : '')
  return renderMarkdown(text, props.highlightQuery, {
    citationCount: props.msg.sources?.length ?? 0,
  })
})

const statusBadge = computed<{ label: string; cls: string } | null>(() => {
  if (props.msg.status === 'stopped') {
    return { label: '已停止', cls: 'bg-muted text-muted-foreground' }
  }
  if (props.msg.status === 'waiting_approval') {
    return {
      label: '待审批',
      cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
    }
  }
  if (props.msg.status === 'error') {
    return { label: '异常', cls: 'bg-destructive/10 text-destructive' }
  }
  return null
})

function toggleReasoning() {
  reasoningOpen.value = !reasoningOpen.value
}

function toggleSteps() {
  stepsOpen.value = !stepsOpen.value
}

async function copyMessage() {
  try {
    await navigator.clipboard.writeText(props.msg.content || '')
    copied.value = true
    toast.success('已复制内容')
    emit('copy', props.msg.content || '')
    window.setTimeout(() => {
      copied.value = false
    }, 1600)
  } catch {
    toast.error('复制失败')
  }
}

async function startEdit() {
  editDraft.value = props.msg.content
  editing.value = true
  await nextTick()
  editRef.value?.focus()
}

function cancelEdit() {
  editing.value = false
}

function submitEdit() {
  const clean = editDraft.value.trim()
  if (!clean) return
  editing.value = false
  emit('resendEdit', props.msg.id, clean)
}

function handleEditKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    submitEdit()
  } else if (event.key === 'Escape') {
    event.preventDefault()
    cancelEdit()
  }
}

function handleMarkdownClick(event: MouseEvent) {
  const citIdx = extractCitationIndexFromClick(event)
  if (citIdx !== null && props.msg.sources?.length) {
    event.preventDefault()
    emit('inspectCitation', props.msg.sources, citIdx - 1)
    return
  }
  void handleMarkdownCopyClick(event)
}

function handlePrevVariant() {
  if (activeVariantIdx.value > 0) {
    emit('switchVariant', props.msg.id, activeVariantIdx.value - 1)
  }
}

function handleNextVariant() {
  if (activeVariantIdx.value < variantCount.value - 1) {
    emit('switchVariant', props.msg.id, activeVariantIdx.value + 1)
  }
}

function handleThumbsUp() {
  const current = props.msg.feedback?.rating
  emit('feedback', props.msg.id, { rating: current === 'up' ? null : 'up' })
}

function openDislikePopover() {
  if (props.msg.feedback?.rating === 'down') {
    selectedReasons.value = [...(props.msg.feedback.reasons ?? [])]
    dislikeComment.value = props.msg.feedback.comment ?? ''
  } else {
    selectedReasons.value = []
    dislikeComment.value = ''
  }
  dislikeOpen.value = true
}

function toggleReason(label: string) {
  if (selectedReasons.value.includes(label)) {
    selectedReasons.value = selectedReasons.value.filter((r) => r !== label)
  } else {
    selectedReasons.value = [...selectedReasons.value, label]
  }
}

function submitDislike() {
  emit('feedback', props.msg.id, {
    rating: 'down',
    reasons: [...selectedReasons.value],
    comment: dislikeComment.value.trim(),
  })
  dislikeOpen.value = false
}

function clearDislike() {
  emit('feedback', props.msg.id, { rating: null })
  dislikeOpen.value = false
}

function approvePending() {
  emit('resumeApproval', props.msg.id, true, approvalReason.value.trim())
  approvalReason.value = ''
}

function rejectPending() {
  emit('resumeApproval', props.msg.id, false, approvalReason.value.trim())
  approvalReason.value = ''
}

function handleTraceClick() {
  if (!props.msg.trace_id) return
  void router.push({ path: '/logs', query: { search: props.msg.trace_id } })
}

function handleRegenDefault() {
  emit('regenerate', props.msg.id)
}

function handleRegenRag() {
  emit('regenerate', props.msg.id, 'rag')
}

function handleRegenAgent() {
  emit('regenerate', props.msg.id, 'agent')
}

function handleFork() {
  emit('forkFrom', props.msg)
}

function handleToEval() {
  emit('toEval', props.msg)
}

function handleDelete() {
  emit('deleteMsg', props.msg.id)
}

function handleSendCanvas() {
  emit('sendToCanvas', props.msg.content)
}

function handleInspectSource(idx: number) {
  if (props.msg.sources?.length) {
    emit('inspectCitation', props.msg.sources, idx)
  }
}

function handleFollowupClick(q: string) {
  emit('followup', q)
}
</script>

<template>
  <div
    :data-msg-id="props.msg.id"
    :class="props.msg.role === 'user' ? 'group flex justify-end' : 'group space-y-3'"
  >
    <!-- User Message -->
    <div v-if="props.msg.role === 'user'" class="flex max-w-[85%] flex-col items-end gap-1.5">
      <div v-if="props.msg.attachments?.length" class="flex flex-wrap justify-end gap-1.5">
        <span
          v-for="att in props.msg.attachments"
          :key="att.id"
          class="inline-flex max-w-[240px] items-center gap-1 rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] text-foreground/85"
          :title="att.relative_path || att.filename"
        >
          <ImageIcon v-if="att.kind === 'image'" class="size-3 shrink-0 text-muted-foreground" />
          <FileText v-else class="size-3 shrink-0 text-muted-foreground" />
          <span class="truncate">{{ att.relative_path || att.filename }}</span>
        </span>
      </div>

      <div
        v-if="editing"
        class="w-full min-w-[280px] rounded-2xl border border-border bg-card p-3 shadow-xs sm:min-w-[380px]"
      >
        <Textarea
          ref="editRef"
          v-model="editDraft"
          rows="3"
          class="text-[13.5px] leading-relaxed"
          @keydown="handleEditKeydown"
        />
        <div class="mt-2 flex items-center justify-between gap-2">
          <span class="text-[10.5px] text-muted-foreground">Ctrl/⌘ + Enter 重发，Esc 取消</span>
          <div class="flex items-center gap-1.5">
            <Button variant="outline" size="xs" class="rounded-full text-xs" @click="cancelEdit">
              取消
            </Button>
            <Button
              size="xs"
              class="rounded-full text-xs"
              :disabled="!editDraft.trim()"
              @click="submitEdit"
            >
              保存并重发
            </Button>
          </div>
        </div>
      </div>

      <template v-else>
        <div
          class="rounded-2xl bg-surface-pill px-4 py-2.5 text-[13.5px] leading-relaxed text-foreground whitespace-pre-wrap"
        >
          {{ props.msg.content }}
        </div>
        <div
          class="flex items-center gap-1 opacity-100 transition-opacity duration-150 sm:opacity-0 sm:group-hover:opacity-100 sm:focus-within:opacity-100"
        >
          <span v-if="props.msg.edited_at" class="mr-1 text-[10px] text-muted-foreground">
            已编辑
          </span>
          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full text-muted-foreground hover:text-foreground"
            aria-label="复制消息"
            title="复制消息"
            @click="copyMessage"
          >
            <Check v-if="copied" class="size-3 text-emerald-600 dark:text-emerald-400" />
            <Copy v-else class="size-3" />
          </Button>
          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full text-muted-foreground hover:text-foreground"
            aria-label="编辑并重发"
            title="编辑并重发"
            @click="startEdit"
          >
            <Pencil class="size-3" />
          </Button>
          <Button
            v-if="props.msg.backendId"
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full text-muted-foreground hover:text-foreground"
            aria-label="从此分支新对话"
            title="从此分支新对话"
            @click="handleFork"
          >
            <GitBranch class="size-3" />
          </Button>
          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full text-muted-foreground hover:text-destructive"
            aria-label="删除消息"
            title="删除消息"
            @click="handleDelete"
          >
            <Trash2 class="size-3" />
          </Button>
        </div>
      </template>
    </div>

    <!-- Assistant Turn -->
    <div v-else class="space-y-3">
      <!-- Header -->
      <div class="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
        <span
          class="flex size-5 items-center justify-center rounded-md bg-foreground text-[10px] font-bold text-background"
        >
          <component :is="resolveAgentIcon(matchedAgent.icon)" v-if="matchedAgent" class="size-3" />
          <template v-else>A</template>
        </span>
        <span
          v-if="matchedAgent"
          class="size-1.5 shrink-0 rounded-full"
          :class="resolveAgentColorDot(matchedAgent.color)"
        />
        <span class="font-medium text-foreground">{{ assistantDisplayName }}</span>
        <span
          v-if="props.msg.model"
          class="rounded bg-surface-pill px-1.5 py-0.5 font-mono text-[10px]"
        >
          {{ props.msg.model }}
        </span>
        <span
          v-if="statusBadge"
          class="rounded-full px-2 py-0.5 text-[10px] font-medium"
          :class="statusBadge.cls"
        >
          {{ statusBadge.label }}
        </span>
        <span v-if="props.msg.usage?.total_tokens" class="tabular-nums">
          {{ props.msg.usage.total_tokens }} tok
        </span>
        <span v-if="props.msg.usage?.ttft_ms" class="hidden font-mono tabular-nums sm:inline">
          TTFT {{ props.msg.usage.ttft_ms }}ms
        </span>
        <span>· {{ formatRelativeTime(props.msg.timestamp) }}</span>
      </div>

      <!-- Streaming Live Phase Bar -->
      <div
        v-if="props.isStreamingMsg && props.streamingPhase"
        class="inline-flex items-center gap-2 rounded-full border border-border bg-surface-subtle px-3 py-1 text-[11.5px] text-muted-foreground"
      >
        <span class="size-1.5 animate-pulse rounded-full bg-foreground" />
        <span>{{ props.streamingPhase.label }}</span>
      </div>

      <!-- Collapsible Reasoning -->
      <div
        v-if="props.msg.reasoning"
        class="rounded-xl border border-border/70 bg-surface-subtle px-3 py-2 text-xs text-muted-foreground transition-colors duration-150 hover:border-border"
      >
        <button
          type="button"
          class="flex w-full cursor-pointer items-center justify-between text-left font-medium text-foreground/80 hover:text-foreground"
          @click="toggleReasoning"
        >
          <span class="inline-flex items-center gap-1.5">
            <Sparkles class="size-3 text-muted-foreground" />
            思考过程
          </span>
          <ChevronRight
            class="size-3.5 shrink-0 text-muted-foreground transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]"
            :class="reasoningOpen ? 'rotate-90' : ''"
          />
        </button>
        <div class="collapse-grid" :data-open="reasoningOpen">
          <div class="collapse-inner">
            <p class="mt-2 whitespace-pre-wrap leading-relaxed">
              {{ props.msg.reasoning }}
            </p>
          </div>
        </div>
      </div>

      <!-- Collapsible Steps -->
      <div
        v-if="props.msg.steps?.length"
        class="rounded-xl border border-border/70 bg-surface-subtle px-3 py-2 text-xs text-muted-foreground transition-colors duration-150 hover:border-border"
      >
        <button
          type="button"
          class="flex w-full cursor-pointer items-center justify-between text-left font-medium text-foreground/80 hover:text-foreground"
          @click="toggleSteps"
        >
          <span>执行链路（{{ props.msg.steps.length }} 步）</span>
          <ChevronRight
            class="size-3.5 shrink-0 text-muted-foreground transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]"
            :class="stepsOpen ? 'rotate-90' : ''"
          />
        </button>
        <div class="collapse-grid" :data-open="stepsOpen">
          <div class="collapse-inner">
            <div class="mt-2 space-y-2">
              <div
                v-for="(st, sIdx) in props.msg.steps"
                :key="`${props.msg.id}-step-${sIdx}`"
                class="rounded-lg border border-border/60 bg-background/80 p-2.5"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="font-mono font-medium text-foreground">
                    {{ st.name || st.action }}
                  </span>
                  <span class="font-mono text-[10.5px] tabular-nums text-muted-foreground">
                    {{ st.source || 'agent' }} · {{ st.duration_ms || 0 }}ms
                  </span>
                </div>
                <p v-if="st.input" class="mt-1 line-clamp-2 font-mono text-[10.5px]">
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

      <!-- Markdown Body with Inline [n] Citations & Search Highlight -->
      <div
        class="markdown-content text-[13.5px] leading-7 text-foreground"
        @click="handleMarkdownClick"
        v-html="renderedHtml"
      />

      <!-- Citations Chips -->
      <div v-if="props.msg.sources?.length" class="flex flex-wrap items-center gap-1.5 pt-1">
        <button
          v-for="(cit, idx) in props.msg.sources"
          :key="`${props.msg.id}-src-${idx}`"
          type="button"
          class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-[11.5px] text-foreground/85 transition-all duration-150 hover:-translate-y-0.5 hover:bg-accent active:scale-[0.97]"
          @click="handleInspectSource(idx)"
        >
          <span class="rounded-full bg-background px-1.5 font-mono text-[10px] font-semibold">
            {{ idx + 1 }}
          </span>
          <Globe v-if="resolveSourceType(cit) === 'web'" class="size-3 text-muted-foreground" />
          <Paperclip
            v-else-if="resolveSourceType(cit) === 'attachment'"
            class="size-3 text-muted-foreground"
          />
          <span class="max-w-[190px] truncate">{{ cit.title || cit.source }}</span>
          <span class="font-mono text-[10px] tabular-nums text-muted-foreground">
            {{ formatSourceScore(cit) }}
          </span>
        </button>
      </div>

      <!-- Persistent HITL Approval Card -->
      <div
        v-if="props.msg.hitl"
        class="animate-fade-in rounded-2xl border border-amber-500/35 bg-amber-500/5 p-4"
      >
        <div class="flex items-start justify-between gap-2">
          <div class="flex items-center gap-2">
            <ShieldAlert class="size-4 text-amber-600 dark:text-amber-400" />
            <span class="text-[13px] font-semibold text-foreground">
              {{ props.msg.hitl.title }}
            </span>
          </div>
          <span
            class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
            :class="
              props.msg.hitl.status === 'pending'
                ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                : props.msg.hitl.status === 'approved'
                  ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  : 'bg-muted text-muted-foreground'
            "
          >
            {{
              props.msg.hitl.status === 'pending'
                ? '待审批'
                : props.msg.hitl.status === 'approved'
                  ? '已批准执行'
                  : '已拒绝'
            }}
          </span>
        </div>
        <p class="mt-1.5 text-xs text-muted-foreground">{{ props.msg.hitl.summary }}</p>
        <dl
          v-if="Object.keys(props.msg.hitl.payload || {}).length"
          class="mt-3 space-y-1 rounded-xl border border-border/70 bg-background/80 p-3 text-[11.5px]"
        >
          <div v-for="(val, key) in props.msg.hitl.payload" :key="key" class="flex gap-2">
            <dt class="w-20 shrink-0 truncate text-muted-foreground">{{ key }}</dt>
            <dd class="min-w-0 flex-1 break-all font-mono text-foreground">{{ val }}</dd>
          </div>
        </dl>
        <div v-if="props.msg.hitl.status === 'pending'" class="mt-3 flex items-center gap-2">
          <Button
            size="xs"
            class="rounded-full px-3.5 text-xs"
            :disabled="props.hitlBusy"
            @click="emit('resolveHitl', props.msg.id, 'approved')"
          >
            <CheckCircle2 class="size-3.5" />
            批准执行
          </Button>
          <Button
            variant="outline"
            size="xs"
            class="rounded-full px-3.5 text-xs"
            :disabled="props.hitlBusy"
            @click="emit('resolveHitl', props.msg.id, 'rejected')"
          >
            <XCircle class="size-3.5" />
            拒绝
          </Button>
        </div>
      </div>

      <!-- Live / Persisted LangGraph Interrupt HITL Card -->
      <div
        v-if="props.msg.pendingApproval"
        class="animate-fade-in rounded-2xl border border-amber-500/35 bg-amber-500/5 p-4"
      >
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <ShieldAlert class="size-4 text-amber-600 dark:text-amber-400" />
            <span class="text-[13px] font-semibold">工具调用待人工确认</span>
          </div>
          <span
            class="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-medium text-amber-700 dark:text-amber-300"
          >
            已持久化 · 可刷新恢复
          </span>
        </div>
        <div
          v-for="tc in props.msg.pendingApproval.tools"
          :key="tc.id"
          class="mt-2 rounded-xl border border-border/70 bg-background/80 p-3 font-mono text-[11.5px]"
        >
          <p class="font-semibold text-foreground">{{ tc.name }}</p>
          <pre class="mt-1 overflow-x-auto text-muted-foreground">{{
            JSON.stringify(tc.args, null, 2)
          }}</pre>
        </div>
        <div class="mt-3 space-y-2.5">
          <Input
            v-model="approvalReason"
            placeholder="可选：填写审批备注或拒绝理由..."
            class="h-8 bg-background/90 text-xs"
          />
          <div class="flex items-center gap-2">
            <Button size="xs" class="rounded-full px-3.5 text-xs" @click="approvePending">
              <CheckCircle2 class="size-3.5" />
              批准执行
            </Button>
            <Button
              variant="outline"
              size="xs"
              class="rounded-full px-3.5 text-xs"
              @click="rejectPending"
            >
              <XCircle class="size-3.5" />
              拒绝
            </Button>
          </div>
        </div>
      </div>

      <!-- Turn Action Bar -->
      <div
        v-if="props.msg.content && props.msg.status !== 'streaming'"
        class="animate-fade-in flex flex-wrap items-center gap-1 pt-0.5"
      >
        <!-- Variant Switcher -->
        <div
          v-if="variantCount > 1"
          class="mr-1 inline-flex items-center gap-0.5 rounded-full border border-border bg-surface-subtle px-1 py-0.5 text-[11px] font-mono tabular-nums text-muted-foreground"
        >
          <button
            type="button"
            class="cursor-pointer rounded-full p-0.5 hover:bg-accent hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
            :disabled="activeVariantIdx <= 0"
            aria-label="上一个候选版本"
            @click="handlePrevVariant"
          >
            <ChevronLeft class="size-3" />
          </button>
          <span class="px-1">{{ activeVariantIdx + 1 }} / {{ variantCount }}</span>
          <button
            type="button"
            class="cursor-pointer rounded-full p-0.5 hover:bg-accent hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
            :disabled="activeVariantIdx >= variantCount - 1"
            aria-label="下一个候选版本"
            @click="handleNextVariant"
          >
            <ChevronRight class="size-3" />
          </button>
        </div>

        <Button
          variant="ghost"
          size="xs"
          class="h-6 gap-1 rounded-full px-2 text-[11px] text-muted-foreground hover:text-foreground"
          @click="copyMessage"
        >
          <Check v-if="copied" class="size-3 text-emerald-600 dark:text-emerald-400" />
          <Copy v-else class="size-3" />
          {{ copied ? '已复制' : '复制' }}
        </Button>

        <Button
          variant="ghost"
          size="xs"
          class="h-6 gap-1 rounded-full px-2 text-[11px] text-muted-foreground hover:text-foreground"
          @click="handleSendCanvas"
        >
          <FileText class="size-3" />
          转入画布
        </Button>

        <!-- Regenerate Split Dropdown -->
        <DropdownMenu v-if="props.msg.backendId">
          <DropdownMenuTrigger as-child>
            <Button
              variant="ghost"
              size="xs"
              class="h-6 gap-1 rounded-full px-2 text-[11px] text-muted-foreground hover:text-foreground"
            >
              <RefreshCw class="size-3" />
              重新生成
              <ChevronDown class="size-2.5" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" class="w-44">
            <DropdownMenuItem class="cursor-pointer text-xs" @click="handleRegenDefault">
              按当前配置重新生成
            </DropdownMenuItem>
            <DropdownMenuItem class="cursor-pointer text-xs" @click="handleRegenRag">
              切换纯 RAG 模式重试
            </DropdownMenuItem>
            <DropdownMenuItem class="cursor-pointer text-xs" @click="handleRegenAgent">
              切换 Agent 模式重试
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <!-- Feedback Up / Down -->
        <template v-if="props.msg.backendId">
          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full"
            :class="
              props.msg.feedback?.rating === 'up'
                ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                : 'text-muted-foreground hover:text-foreground'
            "
            aria-label="赞同回答"
            title="有帮助"
            @click="handleThumbsUp"
          >
            <ThumbsUp class="size-3" />
          </Button>

          <Popover v-model:open="dislikeOpen">
            <PopoverTrigger as-child>
              <Button
                variant="ghost"
                size="icon-xs"
                class="size-6 rounded-full"
                :class="
                  props.msg.feedback?.rating === 'down'
                    ? 'bg-destructive/10 text-destructive'
                    : 'text-muted-foreground hover:text-foreground'
                "
                aria-label="反馈问题"
                title="需要改进"
                @click="openDislikePopover"
              >
                <ThumbsDown class="size-3" />
              </Button>
            </PopoverTrigger>
            <PopoverContent align="start" class="w-72 space-y-3 p-3.5">
              <p class="text-xs font-semibold text-foreground">反馈回答问题</p>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="r in resolvedReasons"
                  :key="r.key"
                  type="button"
                  class="cursor-pointer rounded-full border px-2.5 py-0.5 text-[11px] transition-colors"
                  :class="
                    selectedReasons.includes(r.label)
                      ? 'border-foreground bg-foreground text-background'
                      : 'border-border bg-background text-muted-foreground hover:bg-accent hover:text-foreground'
                  "
                  @click="toggleReason(r.label)"
                >
                  {{ r.label }}
                </button>
              </div>
              <Textarea
                v-model="dislikeComment"
                rows="2"
                placeholder="可选：补充具体问题说明..."
                class="text-xs"
              />
              <div class="flex items-center justify-between gap-2">
                <Button
                  v-if="props.msg.feedback?.rating === 'down'"
                  variant="ghost"
                  size="xs"
                  class="text-[11px] text-muted-foreground"
                  @click="clearDislike"
                >
                  撤回反馈
                </Button>
                <span v-else />
                <Button size="xs" class="rounded-full text-xs" @click="submitDislike">
                  提交反馈
                </Button>
              </div>
            </PopoverContent>
          </Popover>

          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full text-muted-foreground hover:text-foreground"
            aria-label="从此分支新对话"
            title="从此分支新对话"
            @click="handleFork"
          >
            <GitBranch class="size-3" />
          </Button>

          <Button
            variant="ghost"
            size="icon-xs"
            class="size-6 rounded-full text-muted-foreground hover:text-foreground"
            aria-label="沉淀为评测用例"
            title="沉淀为评测用例"
            @click="handleToEval"
          >
            <FlaskConical class="size-3" />
          </Button>

          <Button
            v-if="props.msg.trace_id"
            variant="ghost"
            size="xs"
            class="h-6 gap-1 rounded-full px-2 font-mono text-[10.5px] text-muted-foreground hover:text-foreground"
            title="前往日志追踪查看调用链"
            @click="handleTraceClick"
          >
            <Activity class="size-3" />
            {{ props.msg.trace_id }}
          </Button>
        </template>
      </div>

      <!-- AI Followup Chips (last completed assistant turn only) -->
      <div
        v-if="
          props.isLastAssistant &&
          props.msg.status === 'done' &&
          props.msg.followups &&
          props.msg.followups.length
        "
        class="flex flex-wrap gap-1.5 pt-1"
      >
        <button
          v-for="(q, idx) in props.msg.followups"
          :key="`${props.msg.id}-fq-${idx}`"
          type="button"
          class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1 text-[11.5px] text-foreground/85 transition-colors hover:bg-surface-subtle active:scale-[0.98]"
          @click="handleFollowupClick(q)"
        >
          <Sparkles class="size-3 shrink-0 text-muted-foreground" />
          <span>{{ q }}</span>
        </button>
      </div>
    </div>
  </div>
</template>
