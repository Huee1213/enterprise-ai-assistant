<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  Activity,
  ArrowDownToLine,
  Check,
  ChevronRight,
  Copy,
  MessageSquare,
  Wrench,
  X,
  Zap,
} from '@lucide/vue'
import { useChatStore } from '@/stores/chat'
import type { AgentStep, Message } from '@/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const FOLLOW_LATEST = '__latest__'

interface Props {
  followMsgId?: string
}

const props = withDefaults(defineProps<Props>(), {
  followMsgId: FOLLOW_LATEST,
})

const emit = defineEmits<{
  followChange: [msgId: string]
  close: []
}>()

const chat = useChatStore()

type FilterMode = 'all' | 'llm' | 'tool'
interface TimelineItem {
  key: string
  step: AgentStep
  userText: string
  isLive: boolean
  gapS: string | null
  timeStr: string
}

const filterMode = ref<FilterMode>('all')
const bodyRef = useTemplateRef<HTMLDivElement>('bodyRef')
const detail = ref<TimelineItem | null>(null)
const copied = ref<'input' | 'output' | null>(null)
let copyTimer: ReturnType<typeof setTimeout> | null = null

const stepMessages = computed<Message[]>(() =>
  chat.messages.filter((m) => m.role === 'assistant' && m.steps && m.steps.length > 0),
)

const effectiveMsg = computed<Message | null>(() => {
  const pinned =
    props.followMsgId !== FOLLOW_LATEST
      ? stepMessages.value.find((m) => m.id === props.followMsgId)
      : undefined
  return pinned || stepMessages.value[stepMessages.value.length - 1] || null
})

const isFollowingLatest = computed(
  () =>
    effectiveMsg.value !== null &&
    (props.followMsgId === FOLLOW_LATEST ||
      !stepMessages.value.some((m) => m.id === props.followMsgId)),
)

const selectValue = computed(() =>
  stepMessages.value.some((m) => m.id === props.followMsgId) ? props.followMsgId : FOLLOW_LATEST,
)

const isLiveTurn = computed(
  () =>
    chat.isStreaming &&
    effectiveMsg.value !== null &&
    effectiveMsg.value.id === chat.streamingMessageId,
)

function precedingUserText(m: Message): string {
  const idx = chat.messages.indexOf(m)
  for (let i = idx - 1; i >= 0; i--) {
    if (chat.messages[i].role === 'user') {
      return (chat.messages[i].content || '').replace(/\s+/g, ' ').trim()
    }
  }
  return ''
}

function msgIndexLabel(m: Message): string {
  const idx = stepMessages.value.findIndex((x) => x.id === m.id)
  return idx >= 0 ? `消息 ${idx + 1}` : ''
}

const msgOptions = computed(() => {
  const opts = [{ value: FOLLOW_LATEST, label: '跟随最新（自动）' }]
  const reversed = [...stepMessages.value].reverse()
  reversed.forEach((m, i) => {
    const q = precedingUserText(m)
    const qShort = q.length > 14 ? `${q.slice(0, 14)}…` : q || '(无提问)'
    opts.push({ value: m.id, label: `消息 ${stepMessages.value.length - i} · ${qShort}` })
  })
  return opts
})

const timeline = computed<TimelineItem[]>(() => {
  const m = effectiveMsg.value
  if (!m?.steps) return []
  const userText = precedingUserText(m)
  let lastTs: number | null = null
  return m.steps.map((st, si) => {
    const prevTs = lastTs
    lastTs = typeof st.ts === 'number' ? st.ts : (lastTs ?? null)
    const gapS =
      prevTs !== null && lastTs !== null && lastTs > prevTs
        ? `${(lastTs - prevTs).toFixed(1)}s`
        : null
    return {
      key: `${m.id}-${si}`,
      step: st,
      userText,
      isLive: isLiveTurn.value && si === (m.steps?.length || 0) - 1,
      gapS,
      timeStr:
        typeof st.ts === 'number'
          ? new Date(st.ts * 1000).toLocaleTimeString('zh-CN', { hour12: false })
          : '',
    }
  })
})

const filteredTimeline = computed(() =>
  timeline.value.filter((item) => {
    if (filterMode.value === 'llm') return item.step.action === 'llm_call'
    if (filterMode.value === 'tool') return item.step.action === 'tool_execution'
    return true
  }),
)

const llmCount = computed(() => timeline.value.filter((i) => i.step.action === 'llm_call').length)
const toolCount = computed(
  () => timeline.value.filter((i) => i.step.action === 'tool_execution').length,
)

function isLlm(item: TimelineItem): boolean {
  return item.step.action === 'llm_call'
}

function pretty(text: string): string {
  const t = (text || '').trim()
  if (!t) return '—'
  try {
    return JSON.stringify(JSON.parse(t), null, 2)
  } catch {
    return t
  }
}

function oneLine(text: string, n = 90): string {
  return pretty(text).replace(/\s+/g, ' ').trim().slice(0, n) || '—'
}

async function copyText(which: 'input' | 'output', text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copied.value = which
    toast.success('已复制到剪贴板')
    if (copyTimer) clearTimeout(copyTimer)
    copyTimer = setTimeout(() => {
      copied.value = null
    }, 1600)
  } catch {
    toast.error('复制失败')
  }
}

watch(
  () => [chat.isStreaming, effectiveMsg.value?.id, timeline.value.length],
  () => {
    if (chat.isStreaming && isLiveTurn.value) {
      void nextTick(() => {
        const el = bodyRef.value
        if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
      })
    }
  },
)
</script>

<template>
  <div class="flex h-full min-h-0 flex-col bg-card">
    <!-- Header -->
    <div class="shrink-0 border-b border-border px-3 py-3">
      <div class="flex items-center gap-2">
        <Activity class="size-4 shrink-0 text-primary" />
        <h2 class="text-sm font-semibold">Agent 调试</h2>
        <Badge v-if="effectiveMsg" variant="secondary" class="px-1.5 py-0 text-[10px]">
          {{ timeline.length }} 步
        </Badge>
        <Button
          variant="ghost"
          size="icon-xs"
          class="ml-auto"
          title="关闭调试面板"
          aria-label="关闭调试面板"
          @click="emit('close')"
        >
          <X class="size-4" />
        </Button>
      </div>

      <div v-if="stepMessages.length" class="mt-2.5 flex items-center gap-1.5">
        <Select
          :model-value="selectValue"
          @update:model-value="(v) => emit('followChange', String(v))"
        >
          <SelectTrigger class="h-8 flex-1 text-xs">
            <SelectValue placeholder="选择消息" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="o in msgOptions" :key="o.value" :value="o.value" class="text-xs">
              {{ o.label }}
            </SelectItem>
          </SelectContent>
        </Select>

        <Button
          v-if="!isFollowingLatest"
          variant="outline"
          size="xs"
          class="h-8 shrink-0"
          title="回到最新消息"
          @click="emit('followChange', FOLLOW_LATEST)"
        >
          <ArrowDownToLine class="size-3" />
          最新
        </Button>
      </div>

      <div v-if="timeline.length" class="mt-2 flex items-center gap-1">
        <Button
          :variant="filterMode === 'all' ? 'default' : 'secondary'"
          size="xs"
          @click="filterMode = 'all'"
        >
          全部 {{ timeline.length }}
        </Button>
        <Button
          :variant="filterMode === 'llm' ? 'default' : 'secondary'"
          size="xs"
          @click="filterMode = 'llm'"
        >
          LLM {{ llmCount }}
        </Button>
        <Button
          :variant="filterMode === 'tool' ? 'default' : 'secondary'"
          size="xs"
          @click="filterMode = 'tool'"
        >
          工具 {{ toolCount }}
        </Button>
      </div>
    </div>

    <!-- Timeline body -->
    <div ref="bodyRef" class="min-h-0 flex-1 overflow-y-auto p-3">
      <div
        v-if="stepMessages.length === 0"
        class="flex flex-col items-center justify-center py-12 text-center text-sm text-muted-foreground"
      >
        <Activity class="mb-2 size-7 opacity-50" />
        <p>暂无 Agent 活动</p>
        <p class="mt-1 px-6 text-[11px] text-muted-foreground/70">
          发送问题后，Agent 的每次 LLM 决策与工具执行会实时显示在这里
        </p>
      </div>

      <div
        v-else-if="filteredTimeline.length === 0"
        class="py-10 text-center text-xs text-muted-foreground"
      >
        当前筛选下没有步骤
      </div>

      <div v-else class="space-y-2">
        <div
          class="flex items-start gap-2 rounded-lg border border-primary/15 bg-primary/5 px-2.5 py-2"
        >
          <MessageSquare class="mt-0.5 size-3.5 shrink-0 text-primary" />
          <span class="min-w-0 flex-1 text-[11px] text-muted-foreground">
            {{
              filteredTimeline[0].userText ||
              (effectiveMsg ? `${msgIndexLabel(effectiveMsg)} · 无提问` : '')
            }}
          </span>
          <span v-if="effectiveMsg" class="shrink-0 text-[10px] text-muted-foreground/60">
            {{ msgIndexLabel(effectiveMsg) }}
          </span>
        </div>

        <button
          v-for="item in filteredTimeline"
          :key="item.key"
          type="button"
          class="relative w-full cursor-pointer overflow-hidden rounded-lg border p-2.5 text-left font-mono transition-all duration-200 hover:shadow-xs"
          :class="
            item.isLive
              ? 'border-primary/45 bg-primary/[0.04] ring-1 ring-primary/15'
              : 'border-border bg-card hover:border-muted-foreground/40'
          "
          @click="detail = item"
        >
          <div class="relative z-10 flex items-center gap-2 text-xs">
            <Badge
              :variant="isLlm(item) ? 'default' : 'secondary'"
              class="shrink-0 rounded px-1.5 py-0 text-[10px]"
            >
              <Zap v-if="isLlm(item)" class="size-2.5" />
              <Wrench v-else class="size-2.5" />
              {{ isLlm(item) ? 'LLM' : '工具' }}
            </Badge>
            <Badge
              v-if="item.step.source === 'mcp'"
              variant="outline"
              class="shrink-0 border-primary/30 px-1 py-0 text-[9px] text-primary"
            >
              MCP{{ item.step.server_name ? ` · ${item.step.server_name}` : '' }}
            </Badge>
            <span class="min-w-0 flex-1 truncate">
              <span class="font-medium text-foreground">
                {{ item.step.name || (isLlm(item) ? '模型决策' : '工具执行') }}
              </span>
              <span class="ml-1.5 text-muted-foreground/60">#{{ item.step.step }}</span>
            </span>
            <span
              v-if="item.isLive"
              class="inline-flex shrink-0 items-center gap-1 text-[10px] text-primary"
            >
              <span class="size-1.5 rounded-full bg-primary animate-pulse" />
              处理中
            </span>
            <Check v-else class="size-3.5 shrink-0 text-green-600 dark:text-green-400" />
            <span
              v-if="item.step.duration_ms > 0"
              class="shrink-0 text-[10px] tabular-nums text-muted-foreground/60"
            >
              {{ item.step.duration_ms }}ms
            </span>
            <span v-else-if="item.gapS" class="shrink-0 text-[10px] text-muted-foreground/60">
              {{ item.gapS }}
            </span>
          </div>

          <div
            class="relative z-10 mt-1.5 flex items-center gap-2 truncate text-[11px] text-muted-foreground"
          >
            <span class="shrink-0 opacity-60">
              {{ isLlm(item) || (item.step.input && item.step.input !== '{}') ? '参数' : '结果' }}
            </span>
            <span class="flex-1 truncate">
              {{
                oneLine(
                  item.step.input && item.step.input !== '{}' ? item.step.input : item.step.output,
                )
              }}
            </span>
            <ChevronRight class="size-3.5 shrink-0 opacity-50" />
          </div>
        </button>
      </div>
    </div>

    <!-- Footer -->
    <div
      class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5 text-xs"
    >
      <div class="flex items-center gap-2">
        <span class="text-muted-foreground">Agent 模式</span>
        <Badge :variant="chat.useAgentMode ? 'default' : 'secondary'">
          {{ chat.useAgentMode ? '开启' : '纯 RAG' }}
        </Badge>
      </div>
      <span
        v-if="effectiveMsg?.usage?.total_tokens"
        class="text-[11px] tabular-nums text-muted-foreground"
      >
        {{ effectiveMsg.usage.total_tokens.toLocaleString() }} tokens
        <template v-if="effectiveMsg.usage.ttft_ms">
          · TTFT {{ effectiveMsg.usage.ttft_ms }}ms
        </template>
      </span>
    </div>

    <!-- Step Detail Dialog -->
    <Dialog :open="Boolean(detail)" @update:open="(v) => !v && (detail = null)">
      <DialogContent v-if="detail" class="max-w-3xl max-h-[85vh] overflow-hidden flex flex-col">
        <DialogHeader>
          <div class="flex items-center gap-2.5 pr-6">
            <Badge :variant="isLlm(detail) ? 'default' : 'secondary'">
              <Zap v-if="isLlm(detail)" class="size-3" />
              <Wrench v-else class="size-3" />
              {{ isLlm(detail) ? 'LLM 决策' : '工具执行' }}
            </Badge>
            <Badge
              v-if="detail.step.source === 'mcp'"
              variant="outline"
              class="border-primary/30 text-[10px] text-primary"
            >
              MCP{{ detail.step.server_name ? ` · ${detail.step.server_name}` : '' }}
            </Badge>
            <DialogTitle class="truncate text-sm">
              {{ detail.step.name || '步骤' }} #{{ detail.step.step }}
            </DialogTitle>
            <span
              v-if="detail.step.duration_ms > 0"
              class="shrink-0 text-[11px] tabular-nums text-muted-foreground"
            >
              {{ detail.step.duration_ms }}ms
            </span>
            <span v-if="detail.timeStr" class="ml-auto shrink-0 text-[11px] text-muted-foreground">
              {{ detail.timeStr }}
            </span>
          </div>
          <DialogDescription v-if="detail.userText" class="truncate text-xs">
            问：{{ detail.userText }}
          </DialogDescription>
        </DialogHeader>

        <div class="min-h-0 flex-1 space-y-4 overflow-y-auto py-1">
          <div>
            <div class="mb-1.5 flex items-center justify-between">
              <span class="text-xs font-medium text-muted-foreground">
                {{ isLlm(detail) ? '参数 (输入)' : '调用参数' }}
              </span>
              <Button
                variant="outline"
                size="xs"
                @click="copyText('input', pretty(detail.step.input))"
              >
                <Check v-if="copied === 'input'" class="size-3 text-green-600" />
                <Copy v-else class="size-3" />
                {{ copied === 'input' ? '已复制' : '复制' }}
              </Button>
            </div>
            <pre
              class="max-h-56 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed"
              >{{ pretty(detail.step.input) }}</pre>
          </div>

          <div>
            <div class="mb-1.5 flex items-center justify-between">
              <span class="text-xs font-medium text-muted-foreground">
                {{ isLlm(detail) ? '动作' : '结果 (输出)' }}
              </span>
              <Button
                variant="outline"
                size="xs"
                @click="copyText('output', pretty(detail.step.output))"
              >
                <Check v-if="copied === 'output'" class="size-3 text-green-600" />
                <Copy v-else class="size-3" />
                {{ copied === 'output' ? '已复制' : '复制' }}
              </Button>
            </div>
            <pre
              class="max-h-64 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed"
              >{{ pretty(detail.step.output) }}</pre>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  </div>
</template>
