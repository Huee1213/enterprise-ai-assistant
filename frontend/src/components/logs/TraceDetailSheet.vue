<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Database,
  ExternalLink,
  FlaskConical,
  KeyRound,
  Plug,
  Sparkles,
  Wrench,
} from '@lucide/vue'
import { useTraceDetailQuery } from '@/queries/audit'
import { formatDateTime } from '@/utils/format'
import type { TraceItem, TraceSpan } from '@/types'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

interface Props {
  open: boolean
  traceId: string | null
  canManageEvals?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  canManageEvals: false,
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  selectTrace: [traceId: string]
  filterByUser: [username: string]
  filterByApiKey: [apiKeyId: string]
  filterByAgent: [agentId: string]
  filterByRequestId: [requestId: string]
  openEvalDialog: [trace: TraceItem]
}>()

const router = useRouter()
const expandedSpanKeys = ref<string[]>([])
const copiedKey = ref<string | null>(null)

const detailQuery = useTraceDetailQuery(
  computed(() => props.traceId),
  computed(() => props.open),
)

const detail = computed(() => detailQuery.data.value ?? null)
const trace = computed(() => detail.value?.trace ?? null)

watch(
  () => [props.open, props.traceId],
  () => {
    expandedSpanKeys.value = []
    copiedKey.value = null
  },
)

const spans = computed<
  Array<{
    key: string
    step: number
    action: string
    name: string
    source: string
    serverName: string
    input: string
    output: string
    startMs: number
    durationMs: number
    meta: string
  }>
>(() => {
  const tr = trace.value
  if (!tr) return []
  const raw = tr.spans?.length ? tr.spans : tr.trace_detail?.spans
  if (Array.isArray(raw) && raw.length > 0) {
    return raw.map((sp: TraceSpan, idx: number) => ({
      key: `${idx}-${sp.name}`,
      step: Number(sp.step ?? idx + 1),
      action: sp.action || 'span',
      name: sp.name,
      source: sp.source || 'llm',
      serverName: sp.server_name || '',
      input: sp.input || '',
      output: sp.output || '',
      startMs: Number(sp.start_ms ?? sp.startMs ?? 0),
      durationMs: Number(sp.duration_ms ?? sp.durationMs ?? 0),
      meta: sp.meta || '',
    }))
  }
  return [
    {
      key: '0-fallback',
      step: 1,
      action: 'llm_response',
      name: `${tr.model || 'LLM'} 生成响应`,
      source: 'llm',
      serverName: '',
      input: tr.query_preview || '',
      output: tr.response_preview || tr.error_message || '',
      startMs: 0,
      durationMs: Math.max(1, tr.latency_ms),
      meta: `TTFT ${tr.ttft_ms}ms · ${tr.total_tokens} tok`,
    },
  ]
})

const totalDurationMs = computed(() => {
  const tr = trace.value
  const maxSpanEnd = Math.max(0, ...spans.value.map((s) => s.startMs + s.durationMs))
  return Math.max(1, tr?.latency_ms || 0, maxSpanEnd)
})

const prettyJson = computed(() => {
  if (!detail.value) return ''
  return JSON.stringify(detail.value.trace, null, 2)
})

function statusBadge(status: string) {
  if (status === 'ok') {
    return { label: '成功', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  }
  if (status === 'interrupted') {
    return { label: '待审批', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  return { label: '异常', cls: 'bg-destructive/10 text-destructive' }
}

function spanIcon(source: string, action: string) {
  if (source === 'retrieval' || action === 'retrieval') return Database
  if (source === 'mcp') return Plug
  if (source === 'builtin' || action === 'tool_execution') return Wrench
  return Sparkles
}

function toggleSpan(key: string) {
  const idx = expandedSpanKeys.value.indexOf(key)
  if (idx >= 0) {
    expandedSpanKeys.value.splice(idx, 1)
  } else {
    expandedSpanKeys.value.push(key)
  }
}

function isSpanExpanded(key: string): boolean {
  return expandedSpanKeys.value.includes(key)
}

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function handleSelectSibling(id: string) {
  emit('selectTrace', id)
}

function handleFilterUser() {
  if (!trace.value?.username) return
  emit('filterByUser', trace.value.username)
  emit('update:open', false)
}

function handleFilterApiKey() {
  if (!trace.value?.api_key_id) return
  emit('filterByApiKey', trace.value.api_key_id)
  emit('update:open', false)
}

function handleFilterAgent() {
  if (!trace.value?.agent_id) return
  emit('filterByAgent', trace.value.agent_id)
  emit('update:open', false)
}

function handleFilterReqId() {
  if (!trace.value?.request_id) return
  emit('filterByRequestId', trace.value.request_id)
  emit('update:open', false)
}

function handleGoApiKeys() {
  emit('update:open', false)
  void router.push('/api-keys')
}

function handleOpenEval() {
  if (trace.value) emit('openEvalDialog', trace.value)
}

function formatBlock(raw: string): string {
  const trimmed = raw.trim()
  if (!trimmed) return ''
  if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
    try {
      return JSON.stringify(JSON.parse(trimmed), null, 2)
    } catch {
      return trimmed
    }
  }
  return trimmed
}

function formatCost(cost: number | undefined): string {
  const v = Number(cost ?? 0)
  if (v <= 0) return '$0.0000'
  if (v < 0.0001) return '<$0.0001'
  return `$${v.toFixed(4)}`
}

async function copyText(id: string, text: string, label: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedKey.value = id
    toast.success(`已复制${label}`)
    window.setTimeout(() => {
      if (copiedKey.value === id) copiedKey.value = null
    }, 1500)
  } catch {
    toast.info('请手动选中复制')
  }
}
</script>

<template>
  <Sheet :open="open" @update:open="handleOpenChange">
    <SheetContent side="right" class="flex w-[92vw] flex-col gap-0 p-0 sm:max-w-2xl">
      <SheetHeader class="border-b border-border px-6 py-4">
        <div class="flex flex-wrap items-start justify-between gap-2 pr-6">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <SheetTitle class="font-mono text-sm">
                {{ trace?.id || traceId || '追踪详情' }}
              </SheetTitle>
              <span
                v-if="trace"
                class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                :class="statusBadge(trace.status).cls"
              >
                {{ statusBadge(trace.status).label }}
              </span>
              <span
                v-if="trace"
                class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
              >
                {{ trace.mode }}
              </span>
              <button
                v-if="trace?.agent_id"
                type="button"
                class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] text-foreground transition-colors hover:bg-accent"
                @click="handleFilterAgent"
              >
                <Bot class="size-3" />
                {{ trace.agent_name || `Agent ${trace.agent_id.slice(0, 8)}` }}
              </button>
              <span
                v-if="trace?.api_key_id"
                class="inline-flex items-center gap-1 rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-foreground"
              >
                <KeyRound class="size-3" />
                {{ trace.api_key_name || trace.api_key_prefix || 'API Key' }}
              </span>
            </div>
            <SheetDescription v-if="trace" class="mt-1 flex flex-wrap items-center gap-2 text-xs">
              <span>{{ trace.model }}</span>
              <span>· {{ formatDateTime(trace.timestamp) }}</span>
              <span class="font-mono tabular-nums">· {{ formatCost(trace.cost_usd) }}</span>
            </SheetDescription>
          </div>
          <div v-if="trace" class="flex items-center gap-1.5">
            <Button
              variant="outline"
              size="xs"
              class="rounded-full"
              @click="copyText('json-top', prettyJson, ' Trace JSON')"
            >
              <Check v-if="copiedKey === 'json-top'" class="size-3 text-emerald-600" />
              <Copy v-else class="size-3" />
              复制 JSON
            </Button>
            <Button v-if="canManageEvals" size="xs" class="rounded-full" @click="handleOpenEval">
              <FlaskConical class="size-3" />
              转入评测集
            </Button>
          </div>
        </div>
      </SheetHeader>

      <div class="flex-1 overflow-y-auto px-6 py-5">
        <div
          v-if="detailQuery.isLoading.value && !detail"
          class="py-12 text-center text-xs text-muted-foreground"
        >
          正在加载调用链详情...
        </div>

        <Tabs v-else-if="detail && trace" default-value="waterfall" class="space-y-4">
          <TabsList class="grid w-full grid-cols-4 bg-muted">
            <TabsTrigger value="waterfall" class="text-xs">调用链瀑布图</TabsTrigger>
            <TabsTrigger value="context" class="text-xs">
              引用与上下文 ({{ trace.sources?.length ?? 0 }})
            </TabsTrigger>
            <TabsTrigger value="audit" class="text-xs">
              关联审计 ({{ detail.correlated_audits.length }})
            </TabsTrigger>
            <TabsTrigger value="json" class="text-xs">原始 JSON</TabsTrigger>
          </TabsList>

          <!-- Tab 1: Interactive Waterfall -->
          <TabsContent value="waterfall" class="space-y-4">
            <div class="space-y-2">
              <div class="rounded-xl border border-border bg-surface-subtle p-3.5 text-xs">
                <p class="mb-1 text-[10.5px] font-medium text-muted-foreground">输入问题</p>
                <p class="whitespace-pre-wrap leading-relaxed text-foreground">
                  {{ trace.query_preview || `${trace.mode} 调用` }}
                </p>
              </div>
              <div
                v-if="trace.response_preview"
                class="rounded-xl border border-border bg-card p-3.5 text-xs"
              >
                <p class="mb-1 text-[10.5px] font-medium text-muted-foreground">回复预览</p>
                <p class="whitespace-pre-wrap leading-relaxed text-foreground/90">
                  {{ trace.response_preview }}
                </p>
              </div>
              <div
                v-if="trace.error_message"
                class="rounded-xl border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
              >
                {{ trace.error_message }}
              </div>
            </div>

            <div class="grid grid-cols-2 gap-2.5 text-center sm:grid-cols-4">
              <div class="rounded-xl border border-border bg-surface-subtle p-2.5">
                <p class="text-[10.5px] text-muted-foreground">输入 Token</p>
                <p class="mt-0.5 font-mono text-sm font-semibold tabular-nums">
                  {{ trace.prompt_tokens.toLocaleString() }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-2.5">
                <p class="text-[10.5px] text-muted-foreground">输出 Token</p>
                <p class="mt-0.5 font-mono text-sm font-semibold tabular-nums">
                  {{ trace.completion_tokens.toLocaleString() }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-2.5">
                <p class="text-[10.5px] text-muted-foreground">总耗时 / TTFT</p>
                <p class="mt-0.5 font-mono text-sm font-semibold tabular-nums">
                  {{ trace.latency_ms }}ms
                </p>
                <p class="font-mono text-[10px] text-muted-foreground tabular-nums">
                  TTFT {{ trace.ttft_ms }}ms
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-2.5">
                <p class="text-[10.5px] text-muted-foreground">估算费用</p>
                <p class="mt-0.5 font-mono text-sm font-semibold tabular-nums">
                  {{ formatCost(trace.cost_usd) }}
                </p>
              </div>
            </div>

            <div class="space-y-2">
              <div class="flex items-center justify-between text-xs">
                <p class="font-semibold text-foreground">执行阶段（点击展开入参 / 出参）</p>
                <span class="font-mono text-[11px] text-muted-foreground tabular-nums">
                  {{ spans.length }} 个阶段 · 总跨度 {{ totalDurationMs }}ms
                </span>
              </div>
              <div class="divide-y divide-border overflow-hidden rounded-xl border border-border">
                <div v-for="sp in spans" :key="sp.key" class="bg-card">
                  <button
                    type="button"
                    class="w-full space-y-1.5 px-3.5 py-2.5 text-left transition-colors hover:bg-surface-subtle"
                    @click="toggleSpan(sp.key)"
                  >
                    <div class="flex items-center justify-between gap-2 text-xs">
                      <div class="flex min-w-0 items-center gap-2">
                        <ChevronDown
                          v-if="isSpanExpanded(sp.key)"
                          class="size-3.5 shrink-0 text-muted-foreground"
                        />
                        <ChevronRight v-else class="size-3.5 shrink-0 text-muted-foreground" />
                        <component
                          :is="spanIcon(sp.source, sp.action)"
                          class="size-3.5 shrink-0 text-muted-foreground"
                        />
                        <span class="truncate font-medium text-foreground">{{ sp.name }}</span>
                        <span
                          v-if="sp.serverName"
                          class="shrink-0 rounded-full bg-surface-pill px-1.5 py-0 font-mono text-[10px] text-muted-foreground"
                        >
                          {{ sp.serverName }}
                        </span>
                      </div>
                      <span
                        class="shrink-0 font-mono text-[11px] text-muted-foreground tabular-nums"
                      >
                        {{ sp.durationMs }}ms
                      </span>
                    </div>
                    <div class="h-2 w-full overflow-hidden rounded-full bg-surface-pill">
                      <div
                        class="animate-bar-grow h-full rounded-full bg-foreground"
                        :style="{
                          marginLeft: `${Math.min(92, (sp.startMs / totalDurationMs) * 100)}%`,
                          width: `${Math.max(4, (Math.max(1, sp.durationMs) / totalDurationMs) * 100)}%`,
                        }"
                      />
                    </div>
                    <p v-if="sp.meta" class="text-[10.5px] text-muted-foreground">{{ sp.meta }}</p>
                  </button>

                  <div
                    v-if="isSpanExpanded(sp.key)"
                    class="space-y-2.5 border-t border-border/70 bg-surface-subtle px-4 py-3 text-xs"
                  >
                    <div v-if="sp.input" class="space-y-1">
                      <div class="flex items-center justify-between">
                        <span class="text-[11px] font-medium text-muted-foreground">输入参数</span>
                        <Button
                          variant="ghost"
                          size="xs"
                          @click="copyText(`in-${sp.key}`, sp.input, '输入')"
                        >
                          <Check
                            v-if="copiedKey === `in-${sp.key}`"
                            class="size-3 text-emerald-600"
                          />
                          <Copy v-else class="size-3" />
                          复制
                        </Button>
                      </div>
                      <pre
                        class="max-h-40 overflow-auto rounded-lg border border-border bg-card p-2.5 font-mono text-[11px] leading-relaxed"
                      ><code>{{ formatBlock(sp.input) }}</code></pre>
                    </div>
                    <div v-if="sp.output" class="space-y-1">
                      <div class="flex items-center justify-between">
                        <span class="text-[11px] font-medium text-muted-foreground">输出结果</span>
                        <Button
                          variant="ghost"
                          size="xs"
                          @click="copyText(`out-${sp.key}`, sp.output, '输出')"
                        >
                          <Check
                            v-if="copiedKey === `out-${sp.key}`"
                            class="size-3 text-emerald-600"
                          />
                          <Copy v-else class="size-3" />
                          复制
                        </Button>
                      </div>
                      <pre
                        class="max-h-48 overflow-auto rounded-lg border border-border bg-card p-2.5 font-mono text-[11px] leading-relaxed"
                      ><code>{{ formatBlock(sp.output) }}</code></pre>
                    </div>
                    <p v-if="!sp.input && !sp.output" class="text-[11px] text-muted-foreground">
                      该阶段未记录额外入参或输出载荷。
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </TabsContent>

          <!-- Tab 2: Sources & Context -->
          <TabsContent value="context" class="space-y-4">
            <dl class="grid grid-cols-2 gap-3 rounded-xl border border-border p-3.5 text-xs">
              <div>
                <dt class="text-muted-foreground">关联会话</dt>
                <dd class="mt-0.5 truncate font-medium">
                  {{ detail.conversation_title || trace.conversation_id || '—' }}
                </dd>
              </div>
              <div>
                <dt class="text-muted-foreground">关联提示词模板</dt>
                <dd class="mt-0.5 truncate font-medium">
                  {{ detail.prompt_name || trace.prompt_id || '—' }}
                </dd>
              </div>
              <div>
                <dt class="text-muted-foreground">供应商 / 模型</dt>
                <dd class="mt-0.5 font-mono">{{ trace.provider || '—' }} / {{ trace.model }}</dd>
              </div>
              <div>
                <dt class="text-muted-foreground">Request ID</dt>
                <dd class="mt-0.5 truncate font-mono">{{ trace.request_id || '—' }}</dd>
              </div>
            </dl>

            <div class="space-y-2">
              <p class="text-xs font-semibold text-foreground">命中知识库切片</p>
              <div
                v-if="trace.sources?.length"
                class="divide-y divide-border rounded-xl border border-border text-xs"
              >
                <div v-for="(src, idx) in trace.sources" :key="`${src.source}-${idx}`" class="p-3">
                  <div class="flex items-center justify-between gap-2">
                    <span class="font-medium text-foreground">{{ src.source || '未知来源' }}</span>
                    <span class="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                      <template v-if="src.kb_name">{{ src.kb_name }} · </template>
                      score {{ Number(src.score ?? 0).toFixed(3) }}
                    </span>
                  </div>
                  <p v-if="src.content" class="mt-1.5 leading-relaxed text-muted-foreground">
                    {{ src.content }}
                  </p>
                </div>
              </div>
              <p
                v-else
                class="rounded-xl border border-border py-6 text-center text-xs text-muted-foreground"
              >
                该次调用未引用知识库切片
              </p>
            </div>

            <div v-if="detail.related_traces.length" class="space-y-2">
              <p class="text-xs font-semibold text-foreground">同会话上下游调用</p>
              <div class="divide-y divide-border rounded-xl border border-border text-xs">
                <button
                  v-for="sib in detail.related_traces"
                  :key="sib.id"
                  type="button"
                  class="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left transition-colors hover:bg-surface-subtle"
                  @click="handleSelectSibling(sib.id)"
                >
                  <div class="min-w-0">
                    <p class="truncate font-medium">{{ sib.query_preview || sib.mode }}</p>
                    <p class="font-mono text-[10.5px] text-muted-foreground">
                      {{ sib.id }} · {{ formatDateTime(sib.timestamp) }}
                    </p>
                  </div>
                  <span class="shrink-0 font-mono text-[11px] text-muted-foreground tabular-nums">
                    {{ sib.total_tokens }} tok · {{ sib.latency_ms }}ms
                  </span>
                </button>
              </div>
            </div>
          </TabsContent>

          <!-- Tab 3: Correlated Audits -->
          <TabsContent value="audit" class="space-y-3">
            <div class="flex items-center justify-between text-xs">
              <p class="text-muted-foreground">
                按 Request ID
                <code class="font-mono text-foreground">{{ trace.request_id || '无' }}</code>
                自动关联同请求系统事件
              </p>
              <Button
                v-if="trace.request_id"
                variant="outline"
                size="xs"
                class="rounded-full"
                @click="handleFilterReqId"
              >
                在审计日志中筛选
              </Button>
            </div>
            <div
              v-if="detail.correlated_audits.length"
              class="divide-y divide-border rounded-xl border border-border text-xs"
            >
              <div
                v-for="a in detail.correlated_audits"
                :key="a.id"
                class="flex items-center justify-between gap-2 px-3.5 py-2.5"
              >
                <div>
                  <p class="font-medium text-foreground">
                    {{ a.action_label || a.action }}
                    <span class="ml-1.5 font-mono text-[10.5px] text-muted-foreground">
                      {{ a.action }}
                    </span>
                  </p>
                  <p class="text-[11px] text-muted-foreground">
                    {{ a.username }} · {{ a.resource_type }} {{ a.resource_id }}
                  </p>
                </div>
                <span class="shrink-0 font-mono text-[10.5px] text-muted-foreground">
                  {{ formatDateTime(a.created_at) }}
                </span>
              </div>
            </div>
            <p
              v-else
              class="rounded-xl border border-border py-8 text-center text-xs text-muted-foreground"
            >
              未检索到与该请求关联的系统审计日志
            </p>
          </TabsContent>

          <!-- Tab 4: Raw JSON -->
          <TabsContent value="json" class="space-y-2">
            <div class="flex justify-end">
              <Button
                variant="outline"
                size="xs"
                class="rounded-full"
                @click="copyText('raw-json', prettyJson, ' JSON')"
              >
                <Check v-if="copiedKey === 'raw-json'" class="size-3 text-emerald-600" />
                <Copy v-else class="size-3" />
                复制完整 JSON
              </Button>
            </div>
            <pre
              class="max-h-[480px] overflow-auto rounded-xl border border-border bg-surface-subtle p-4 font-mono text-[11px] leading-relaxed text-foreground"
            ><code>{{ prettyJson }}</code></pre>
          </TabsContent>
        </Tabs>
      </div>

      <div
        v-if="trace"
        class="flex flex-wrap items-center gap-2 border-t border-border bg-surface-subtle px-6 py-3"
      >
        <Button variant="outline" size="xs" class="rounded-full" @click="handleFilterUser">
          筛选成员：{{ trace.username }}
        </Button>
        <Button
          v-if="trace.api_key_id"
          variant="outline"
          size="xs"
          class="rounded-full"
          @click="handleFilterApiKey"
        >
          筛选该 API 密钥
        </Button>
        <Button
          v-if="trace.api_key_id"
          variant="ghost"
          size="xs"
          class="rounded-full"
          @click="handleGoApiKeys"
        >
          前往 API 密钥管理
          <ExternalLink class="size-3" />
        </Button>
      </div>
    </SheetContent>
  </Sheet>
</template>
