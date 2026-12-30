<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Database,
  ExternalLink,
  Plug,
  ShieldAlert,
  Sparkles,
  Square,
  Trash2,
  Wrench,
  XCircle,
} from '@lucide/vue'
import { resumeAgentPlayground, streamAgentPlayground } from '@/api/agents'
import type {
  AgentProfile,
  ApprovalPayload,
  Source,
  SSEEvent,
  AgentStep,
  TokenUsage,
} from '@/types'
import { handleMarkdownCopyClick, renderMarkdown } from '@/utils/markdown'
import { resolveAgentColorDot, resolveAgentIcon } from './agentMeta'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    agent: AgentProfile | null
    draftOverride?: Record<string, unknown> | null
    isDirty?: boolean
  }>(),
  {
    draftOverride: null,
    isDirty: false,
  },
)

interface PlaygroundMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  reasoning: string
  steps: AgentStep[]
  sources: Source[]
  pendingApproval: ApprovalPayload | null
  usage: TokenUsage | null
  traceId: string
  status: 'streaming' | 'done' | 'error' | 'stopped'
}

const router = useRouter()
const scrollRef = useTemplateRef<HTMLDivElement>('scrollRef')
const textareaRef = useTemplateRef<HTMLTextAreaElement>('textareaRef')

const sessionId = ref('')
const messages = ref<PlaygroundMessage[]>([])
const input = ref('')
const mode = ref<'agent' | 'rag'>('agent')
const isStreaming = ref(false)
const expandedReasoning = ref<Record<string, boolean>>({})
const expandedAgentSteps = ref<Record<string, boolean>>({})
let abortController: AbortController | null = null
let msgSeq = 0

function makeSessionId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `pg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

const activeDraft = computed<Record<string, unknown> | null>(() => {
  if (!props.isDirty || !props.draftOverride) return null
  return props.draftOverride
})

const displayName = computed(() => {
  const overrideName = activeDraft.value?.name
  if (typeof overrideName === 'string' && overrideName.trim()) return overrideName.trim()
  return props.agent?.name || '智能体调试沙盒'
})

const displayWelcome = computed(() => {
  const overrideWelcome = activeDraft.value?.welcome_message
  if (typeof overrideWelcome === 'string' && overrideWelcome.trim()) return overrideWelcome.trim()
  return props.agent?.welcome_message || ''
})

const displayStarters = computed<string[]>(() => {
  const overrideStarters = activeDraft.value?.starter_prompts
  if (Array.isArray(overrideStarters)) {
    return overrideStarters.filter((s): s is string => typeof s === 'string' && Boolean(s.trim()))
  }
  return (props.agent?.starter_prompts ?? []).filter((s) => Boolean(s.trim()))
})

const displayIcon = computed(() => {
  const raw = activeDraft.value?.icon
  return resolveAgentIcon(typeof raw === 'string' ? raw : props.agent?.icon)
})

const displayColorDot = computed(() => {
  const raw = activeDraft.value?.color
  return resolveAgentColorDot(typeof raw === 'string' ? raw : props.agent?.color)
})

function abortActiveStream() {
  if (abortController) {
    abortController.abort()
    abortController = null
  }
  isStreaming.value = false
}

function clearSession() {
  abortActiveStream()
  messages.value = []
  sessionId.value = makeSessionId()
  expandedReasoning.value = {}
  expandedAgentSteps.value = {}
}

watch(
  () => props.agent?.id,
  () => {
    clearSession()
  },
)

watch(open, (isOpen) => {
  if (isOpen && !sessionId.value) {
    sessionId.value = makeSessionId()
  }
  if (!isOpen) {
    abortActiveStream()
  }
})

onUnmounted(() => {
  abortActiveStream()
})

function scrollToBottom() {
  void nextTick(() => {
    const el = scrollRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

function updateMsg(id: string, updater: (msg: PlaygroundMessage) => Partial<PlaygroundMessage>) {
  const idx = messages.value.findIndex((m) => m.id === id)
  if (idx === -1) return
  const next = [...messages.value]
  next[idx] = { ...next[idx], ...updater(next[idx]) }
  messages.value = next
}

function appendEvent(targetId: string, ev: SSEEvent) {
  const target = messages.value.find((m) => m.id === targetId)
  if (!target) return

  if (ev.event === 'meta' && ev.data && typeof ev.data === 'object') {
    const meta = ev.data as { session_id?: string }
    if (meta.session_id) sessionId.value = meta.session_id
    return
  }

  if (ev.event === 'token') {
    const chunk = typeof ev.data === 'string' ? ev.data : ''
    if (chunk) {
      updateMsg(targetId, (m) => ({ content: m.content + chunk }))
      scrollToBottom()
    }
    return
  }

  if (ev.event === 'reasoning') {
    const chunk = typeof ev.data === 'string' ? ev.data : ''
    if (chunk) {
      updateMsg(targetId, (m) => ({ reasoning: m.reasoning + chunk }))
      scrollToBottom()
    }
    return
  }

  if (ev.event === 'step' && ev.data && typeof ev.data === 'object') {
    const st = ev.data as AgentStep
    updateMsg(targetId, (m) => ({ steps: [...m.steps, st] }))
    scrollToBottom()
    return
  }

  if (ev.event === 'sources' && Array.isArray(ev.data)) {
    updateMsg(targetId, () => ({ sources: ev.data as Source[] }))
    return
  }

  if (ev.event === 'approval_required' && ev.data && typeof ev.data === 'object') {
    updateMsg(targetId, () => ({ pendingApproval: ev.data as ApprovalPayload }))
    scrollToBottom()
    return
  }

  if (ev.event === 'usage' && ev.data && typeof ev.data === 'object') {
    updateMsg(targetId, () => ({ usage: ev.data as TokenUsage }))
    return
  }

  if (ev.event === 'trace_id') {
    const tid = typeof ev.data === 'string' ? ev.data : ''
    if (tid) updateMsg(targetId, () => ({ traceId: tid }))
    return
  }

  if (ev.event === 'error') {
    const msg =
      typeof ev.data === 'string'
        ? ev.data
        : ev.data && typeof ev.data === 'object' && 'message' in ev.data
          ? String((ev.data as { message?: unknown }).message || '试跑异常')
          : '试跑异常'
    updateMsg(targetId, (m) => ({
      content: m.content ? `${m.content}\n\n> 错误：${msg}` : `试跑出错：${msg}`,
      status: 'error',
    }))
    scrollToBottom()
    return
  }

  if (ev.event === 'done') {
    updateMsg(targetId, (m) => ({ status: m.status === 'error' ? 'error' : 'done' }))
  }
}

function sendPrompt(text?: string) {
  const prompt = (text ?? input.value).trim()
  if (!prompt || !props.agent || isStreaming.value) return
  if (!sessionId.value) sessionId.value = makeSessionId()

  const history = messages.value
    .filter((m) => m.status === 'done' && m.content.trim())
    .slice(-8)
    .map((m) => ({ role: m.role, content: m.content }))

  const userMsg: PlaygroundMessage = {
    id: `pg-u-${++msgSeq}`,
    role: 'user',
    content: prompt,
    reasoning: '',
    steps: [],
    sources: [],
    pendingApproval: null,
    usage: null,
    traceId: '',
    status: 'done',
  }
  const assistantId = `pg-a-${++msgSeq}`
  const assistantMsg: PlaygroundMessage = {
    id: assistantId,
    role: 'assistant',
    content: '',
    reasoning: '',
    steps: [],
    sources: [],
    pendingApproval: null,
    usage: null,
    traceId: '',
    status: 'streaming',
  }
  messages.value = [...messages.value, userMsg, assistantMsg]
  if (text === undefined) input.value = ''
  scrollToBottom()

  isStreaming.value = true
  const override = activeDraft.value
  const overrideKbIds = Array.isArray(override?.kb_ids)
    ? override.kb_ids.filter((id): id is string => typeof id === 'string')
    : undefined

  abortController = streamAgentPlayground(
    props.agent.id,
    {
      message: prompt,
      session_id: sessionId.value,
      mode: mode.value,
      kb_ids: overrideKbIds ?? props.agent.kb_ids,
      draft_override: override,
      history,
    },
    (ev) => appendEvent(assistantId, ev),
    (err) => {
      updateMsg(assistantId, (m) => ({
        content: m.content || `试跑失败：${err.message}`,
        status: 'error',
      }))
      isStreaming.value = false
      abortController = null
    },
    () => {
      updateMsg(assistantId, (m) => ({
        status: m.status === 'streaming' ? 'done' : m.status,
      }))
      isStreaming.value = false
      abortController = null
    },
    () => {
      updateMsg(assistantId, (m) => ({
        status: 'stopped',
        content: m.content || '已停止生成',
      }))
      isStreaming.value = false
      abortController = null
    },
  )
}

function handleResume(msgId: string, approved: boolean) {
  if (!props.agent || isStreaming.value || !sessionId.value) return
  updateMsg(msgId, () => ({ pendingApproval: null, status: 'streaming' }))
  isStreaming.value = true

  const override = activeDraft.value
  const overrideKbIds = Array.isArray(override?.kb_ids)
    ? override.kb_ids.filter((id): id is string => typeof id === 'string')
    : undefined

  abortController = resumeAgentPlayground(
    props.agent.id,
    {
      session_id: sessionId.value,
      approved,
      reason: approved ? '' : '调试沙盒中人工拒绝执行',
      kb_ids: overrideKbIds ?? props.agent.kb_ids,
      draft_override: override,
    },
    (ev) => appendEvent(msgId, ev),
    (err) => {
      updateMsg(msgId, (m) => ({
        content: m.content ? `${m.content}\n\n> 恢复执行失败：${err.message}` : err.message,
        status: 'error',
      }))
      isStreaming.value = false
      abortController = null
    },
    () => {
      updateMsg(msgId, (m) => ({ status: m.status === 'streaming' ? 'done' : m.status }))
      isStreaming.value = false
      abortController = null
    },
    () => {
      updateMsg(msgId, () => ({ status: 'stopped' }))
      isStreaming.value = false
      abortController = null
    },
  )
}

function handleKeydown(ev: KeyboardEvent) {
  if (ev.isComposing || ev.keyCode === 229) return
  if (ev.key === 'Enter' && !ev.shiftKey) {
    ev.preventDefault()
    sendPrompt()
  }
}

function setMode(next: 'agent' | 'rag') {
  mode.value = next
}

function toggleReasoning(id: string) {
  expandedReasoning.value = { ...expandedReasoning.value, [id]: !expandedReasoning.value[id] }
}

function toggleAgentSteps(id: string) {
  expandedAgentSteps.value = { ...expandedAgentSteps.value, [id]: !expandedAgentSteps.value[id] }
}

function openLogs() {
  if (!props.agent?.id) return
  open.value = false
  void router.push({ path: '/logs', query: { agent_id: props.agent.id } })
}

function handleContentClick(ev: MouseEvent) {
  handleMarkdownCopyClick(ev)
}

function stepIcon(step: AgentStep) {
  if (step.source === 'retrieval' || step.action === 'retrieval') return Database
  if (step.source === 'mcp') return Plug
  return Wrench
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent class="flex w-[92vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-xl">
      <!-- Header -->
      <SheetHeader class="border-b border-border px-5 py-4">
        <div class="flex items-start justify-between gap-3 pr-6">
          <div class="min-w-0">
            <SheetTitle class="flex items-center gap-2 text-sm font-semibold">
              <span
                class="flex size-6 shrink-0 items-center justify-center rounded-lg border border-border bg-surface-subtle"
              >
                <component :is="displayIcon" class="size-3.5 text-foreground" />
              </span>
              <span class="size-1.5 shrink-0 rounded-full" :class="displayColorDot" />
              <span class="truncate">{{ displayName }}</span>
              <span
                v-if="agent"
                class="shrink-0 rounded-full bg-surface-pill px-1.5 py-0 font-mono text-[10px] text-muted-foreground"
              >
                v{{ agent.current_version }}
              </span>
            </SheetTitle>
            <SheetDescription class="mt-1 text-xs">
              实时 SSE 调试沙盒，支持工具执行瀑布、引用核查与 HITL 审批流演练。
            </SheetDescription>
          </div>
        </div>

        <div class="mt-2.5 flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-1 rounded-full bg-muted p-0.5">
            <button
              type="button"
              class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
              :class="
                mode === 'agent'
                  ? 'bg-card font-medium text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              "
              @click="setMode('agent')"
            >
              Agent 模式
            </button>
            <button
              type="button"
              class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
              :class="
                mode === 'rag'
                  ? 'bg-card font-medium text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              "
              @click="setMode('rag')"
            >
              纯 RAG 检索
            </button>
          </div>

          <div class="flex items-center gap-1.5">
            <Button
              variant="ghost"
              size="xs"
              class="rounded-full text-[11px] text-muted-foreground"
              :disabled="!messages.length && !isStreaming"
              @click="clearSession"
            >
              <Trash2 class="size-3" />
              清空会话
            </Button>
            <Button
              variant="outline"
              size="xs"
              class="rounded-full text-[11px]"
              :disabled="!agent"
              @click="openLogs"
            >
              <ExternalLink class="size-3" />
              查看追踪
            </Button>
          </div>
        </div>
      </SheetHeader>

      <!-- Draft override notice -->
      <div
        v-if="activeDraft"
        class="flex items-center gap-2 border-b border-amber-500/25 bg-amber-500/8 px-5 py-2 text-[11.5px] text-amber-800 dark:text-amber-300"
      >
        <Sparkles class="size-3.5 shrink-0" />
        <span>当前使用未保存草稿配置试跑（不影响线上已发布版本）</span>
      </div>

      <!-- Messages stream -->
      <div ref="scrollRef" class="flex-1 space-y-4 overflow-y-auto px-5 py-4">
        <div
          v-if="!messages.length"
          class="flex h-full min-h-[260px] flex-col items-center justify-center text-center"
        >
          <div
            class="mb-3 flex size-10 items-center justify-center rounded-2xl border border-border bg-surface-subtle"
          >
            <component :is="displayIcon" class="size-5 text-foreground" />
          </div>
          <p class="text-sm font-semibold text-foreground">{{ displayName }}</p>
          <p class="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
            {{ displayWelcome || '输入问题验证系统指令、知识库检索召回与工具审批链路。' }}
          </p>

          <div
            v-if="displayStarters.length"
            class="mt-4 flex max-w-md flex-wrap justify-center gap-2"
          >
            <button
              v-for="(prompt, idx) in displayStarters"
              :key="idx"
              type="button"
              class="cursor-pointer rounded-full border border-border bg-card px-3 py-1.5 text-left text-[11.5px] text-foreground/90 transition-colors hover:bg-surface-subtle"
              @click="sendPrompt(prompt)"
            >
              {{ prompt }}
            </button>
          </div>
        </div>

        <template v-else>
          <div
            v-for="msg in messages"
            :key="msg.id"
            class="flex flex-col gap-2"
            :class="msg.role === 'user' ? 'items-end' : 'items-start'"
          >
            <div
              v-if="msg.role === 'user'"
              class="max-w-[85%] rounded-2xl bg-surface-pill px-3.5 py-2.5 text-[13px] leading-relaxed whitespace-pre-wrap text-foreground"
            >
              {{ msg.content }}
            </div>

            <div v-else class="w-full space-y-2">
              <!-- Collapsible Reasoning -->
              <div
                v-if="msg.reasoning"
                class="rounded-xl border border-border/80 bg-surface-subtle"
              >
                <button
                  type="button"
                  class="flex w-full cursor-pointer items-center gap-1.5 px-3 py-2 text-[11.5px] font-medium text-muted-foreground hover:text-foreground"
                  @click="toggleReasoning(msg.id)"
                >
                  <ChevronDown v-if="expandedReasoning[msg.id]" class="size-3.5" />
                  <ChevronRight v-else class="size-3.5" />
                  思考过程
                </button>
                <div
                  v-if="expandedReasoning[msg.id]"
                  class="border-t border-border/60 px-3 py-2 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-muted-foreground"
                >
                  {{ msg.reasoning }}
                </div>
              </div>

              <!-- Collapsible Tool Execution Waterfall -->
              <div
                v-if="msg.steps.length"
                class="rounded-xl border border-border/80 bg-surface-subtle"
              >
                <button
                  type="button"
                  class="flex w-full cursor-pointer items-center justify-between px-3 py-2 text-[11.5px] font-medium text-muted-foreground hover:text-foreground"
                  @click="toggleAgentSteps(msg.id)"
                >
                  <span class="flex items-center gap-1.5">
                    <ChevronDown v-if="expandedAgentSteps[msg.id]" class="size-3.5" />
                    <ChevronRight v-else class="size-3.5" />
                    执行轨迹（{{ msg.steps.length }} 步）
                  </span>
                  <span class="font-mono text-[10px] tabular-nums">
                    {{ msg.steps.reduce((acc, s) => acc + Number(s.duration_ms ?? 0), 0) }}ms
                  </span>
                </button>
                <div
                  v-if="expandedAgentSteps[msg.id]"
                  class="divide-y divide-border/60 border-t border-border/60"
                >
                  <div v-for="(step, sIdx) in msg.steps" :key="sIdx" class="px-3 py-2 text-[11px]">
                    <div class="flex items-center justify-between gap-2">
                      <span class="flex items-center gap-1.5 font-medium text-foreground">
                        <component :is="stepIcon(step)" class="size-3 text-muted-foreground" />
                        <span>{{ step.name || step.action }}</span>
                        <span
                          v-if="step.source"
                          class="rounded-full bg-surface-pill px-1.5 py-0 font-mono text-[9.5px] text-muted-foreground"
                        >
                          {{ step.source }}
                        </span>
                      </span>
                      <span class="font-mono text-[10px] text-muted-foreground tabular-nums">
                        {{ step.duration_ms ?? 0 }}ms
                      </span>
                    </div>
                    <p
                      v-if="step.input"
                      class="mt-1 line-clamp-2 font-mono text-[10.5px] text-muted-foreground"
                    >
                      入参：{{ step.input }}
                    </p>
                    <p
                      v-if="step.output"
                      class="mt-0.5 line-clamp-3 font-mono text-[10.5px] text-foreground/80"
                    >
                      结果：{{ step.output }}
                    </p>
                  </div>
                </div>
              </div>

              <!-- HITL Approval Card -->
              <div
                v-if="msg.pendingApproval"
                class="rounded-2xl border border-amber-500/35 bg-amber-500/5 p-4"
              >
                <div class="flex items-center justify-between gap-2">
                  <div class="flex items-center gap-2 text-xs font-semibold text-foreground">
                    <ShieldAlert class="size-4 text-amber-600 dark:text-amber-400" />
                    待人工审批（HITL）
                  </div>
                  <span
                    class="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300"
                  >
                    待审批
                  </span>
                </div>
                <p class="mt-1.5 text-[11.5px] text-muted-foreground">
                  以下工具调用触发审批策略，请核查参数后决定是否继续执行：
                </p>
                <dl class="mt-2.5 space-y-2">
                  <div
                    v-for="tool in msg.pendingApproval.tools"
                    :key="tool.id || tool.name"
                    class="rounded-xl border border-border/80 bg-background/80 p-2.5 text-[11px]"
                  >
                    <dt class="flex items-center gap-1.5 font-mono font-medium text-foreground">
                      <span>{{ tool.name }}</span>
                      <span
                        v-if="tool.server_name"
                        class="rounded-full bg-surface-pill px-1.5 font-sans text-[10px] text-muted-foreground"
                      >
                        {{ tool.server_name }}
                      </span>
                    </dt>
                    <dd class="mt-1 font-mono text-[10.5px] break-all text-muted-foreground">
                      {{ JSON.stringify(tool.args ?? {}) }}
                    </dd>
                  </div>
                </dl>
                <div class="mt-3 flex items-center justify-end gap-2">
                  <Button
                    variant="outline"
                    size="xs"
                    class="rounded-full text-xs"
                    :disabled="isStreaming"
                    @click="handleResume(msg.id, false)"
                  >
                    <XCircle class="size-3.5" />
                    拒绝
                  </Button>
                  <Button
                    size="xs"
                    class="rounded-full text-xs"
                    :disabled="isStreaming"
                    @click="handleResume(msg.id, true)"
                  >
                    <CheckCircle2 class="size-3.5" />
                    批准执行
                  </Button>
                </div>
              </div>

              <!-- Markdown Body -->
              <div
                v-if="msg.content"
                class="prose-markdown text-[13px] leading-7 text-foreground"
                @click="handleContentClick"
                v-html="renderMarkdown(msg.content)"
              />
              <div v-else-if="msg.status === 'streaming'" class="text-xs text-muted-foreground">
                正在思考与执行...
              </div>

              <!-- Citation Pills -->
              <div v-if="msg.sources.length" class="flex flex-wrap items-center gap-1.5 pt-0.5">
                <span
                  v-for="(src, idx) in msg.sources"
                  :key="idx"
                  class="inline-flex max-w-[220px] items-center gap-1 truncate rounded-full border border-border bg-surface-pill px-2 py-0.5 text-[10.5px] text-muted-foreground"
                  :title="`${src.source}${src.kb_name ? ' · ' + src.kb_name : ''}`"
                >
                  <span class="font-mono text-foreground/80">[{{ src.index ?? idx + 1 }}]</span>
                  <span class="truncate">{{ src.source }}</span>
                </span>
              </div>

              <!-- Usage & Trace Footer -->
              <div
                v-if="msg.usage || msg.traceId"
                class="flex flex-wrap items-center gap-2 pt-0.5 font-mono text-[10px] text-muted-foreground tabular-nums"
              >
                <span v-if="msg.usage?.total_tokens"> {{ msg.usage.total_tokens }} tok </span>
                <span v-if="msg.usage?.ttft_ms">TTFT {{ msg.usage.ttft_ms }}ms</span>
                <span v-if="msg.usage?.latency_ms">{{ msg.usage.latency_ms }}ms</span>
                <button
                  v-if="msg.traceId"
                  type="button"
                  class="cursor-pointer underline decoration-border underline-offset-2 hover:text-foreground"
                  @click="openLogs"
                >
                  {{ msg.traceId }}
                </button>
              </div>
            </div>
          </div>
        </template>
      </div>

      <!-- Bottom Input -->
      <div class="border-t border-border bg-background px-4 py-3">
        <div
          class="flex items-end gap-2 rounded-2xl border border-border bg-surface-pill px-3 py-2"
        >
          <textarea
            ref="textareaRef"
            v-model="input"
            rows="2"
            :disabled="!agent || isStreaming"
            placeholder="输入测试提问（Enter 发送，Shift+Enter 换行）..."
            class="max-h-28 flex-1 resize-none bg-transparent text-[13px] leading-relaxed text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-60"
            @keydown="handleKeydown"
          />
          <Button
            v-if="isStreaming"
            variant="destructive"
            size="icon-sm"
            class="shrink-0 rounded-full"
            aria-label="停止响应"
            @click="abortActiveStream"
          >
            <Square class="size-3.5 fill-current" />
          </Button>
          <Button
            v-else
            size="icon-sm"
            class="shrink-0 rounded-full"
            aria-label="发送试跑消息"
            :disabled="!agent || !input.trim()"
            @click="sendPrompt()"
          >
            <ArrowUp class="size-4" />
          </Button>
        </div>
      </div>
    </SheetContent>
  </Sheet>
</template>
