<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  Bot,
  Check,
  Code2,
  Copy,
  ExternalLink,
  FlaskConical,
  GitCompare,
  History,
  Loader2,
  RotateCcw,
} from '@lucide/vue'
import type { EChartsCoreOption } from 'echarts/core'
import { getPromptDetail, getPromptDiff, rollbackPromptVersion } from '@/api/prompts'
import { useThemeStore } from '@/stores/theme'
import type {
  PromptDetailResponse,
  PromptDiffResult,
  PromptTemplate,
  PromptVersionItem,
} from '@/types'
import { formatDateTime } from '@/utils/format'
import { formatCostUsd } from './promptMeta'
import BaseEChart from '@/components/charts/BaseEChart.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  prompt: PromptTemplate | null
  initialTab?: 'versions' | 'metrics' | 'api'
}>()

const emit = defineEmits<{
  rolledBack: [prompt: PromptTemplate]
}>()

const router = useRouter()
const theme = useThemeStore()

const activeTab = ref<'versions' | 'metrics' | 'api'>('versions')
const loading = ref(false)
const detail = ref<PromptDetailResponse | null>(null)

// Diff viewer
const diffFrom = ref<string>('')
const diffTo = ref<string>('draft')
const diffLoading = ref(false)
const diffResult = ref<PromptDiffResult | null>(null)

// Rollback confirmation
const rollbackTarget = ref<{ ver: PromptVersionItem; asDraft: boolean } | null>(null)
const rollingBack = ref(false)

// Snippet copy state
const copiedKey = ref('')

const versions = computed(() => detail.value?.versions ?? props.prompt?.versions ?? [])
const canEdit = computed(() => Boolean(props.prompt?.can_edit ?? true))

async function loadDetail() {
  if (!props.prompt?.id) return
  loading.value = true
  try {
    const res = await getPromptDetail(props.prompt.id)
    detail.value = res
    if (res.versions.length > 0 && !diffFrom.value) {
      diffFrom.value = String(res.versions[0]!.version)
      diffTo.value = 'draft'
      void loadDiff()
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载提示词详情失败')
  } finally {
    loading.value = false
  }
}

async function loadDiff() {
  if (!props.prompt?.id || !diffFrom.value || !diffTo.value) return
  diffLoading.value = true
  try {
    diffResult.value = await getPromptDiff(props.prompt.id, diffFrom.value, diffTo.value)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载版本差异失败')
  } finally {
    diffLoading.value = false
  }
}

watch(open, (val) => {
  if (val) {
    activeTab.value = props.initialTab ?? 'versions'
    diffFrom.value = ''
    diffTo.value = 'draft'
    diffResult.value = null
    void loadDetail()
  }
})

watch(
  () => props.prompt?.id,
  () => {
    if (open.value) {
      diffFrom.value = ''
      void loadDetail()
    }
  },
)

function setTab(val: string | number) {
  if (val === 'versions' || val === 'metrics' || val === 'api') {
    activeTab.value = val
  }
}

function handleDiffFromChange(val: unknown) {
  if (typeof val === 'string' && val) {
    diffFrom.value = val
    void loadDiff()
  }
}

function handleDiffToChange(val: unknown) {
  if (typeof val === 'string' && val) {
    diffTo.value = val
    void loadDiff()
  }
}

function inspectVersionDiff(ver: number) {
  diffFrom.value = String(ver)
  diffTo.value = 'draft'
  void loadDiff()
}

function askRollback(ver: PromptVersionItem, asDraft: boolean) {
  rollbackTarget.value = { ver, asDraft }
}

function cancelRollback() {
  rollbackTarget.value = null
}

async function confirmRollback() {
  if (!props.prompt?.id || !rollbackTarget.value || rollingBack.value) return
  rollingBack.value = true
  try {
    const { ver, asDraft } = rollbackTarget.value
    const updated = await rollbackPromptVersion(props.prompt.id, ver.version, {
      as_draft: asDraft,
      note: asDraft ? `从 v${ver.version} 恢复到草稿` : `回滚至 v${ver.version}`,
    })
    rollbackTarget.value = null
    toast.success(
      asDraft
        ? `已将 v${ver.version} 内容恢复到当前草稿`
        : `已回滚并发布新版本 v${updated.current_version}`,
    )
    emit('rolledBack', updated)
    void loadDetail()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '回滚失败')
  } finally {
    rollingBack.value = false
  }
}

function goLogs() {
  if (!props.prompt?.id) return
  open.value = false
  void router.push(`/logs?tab=traces&prompt_id=${encodeURIComponent(props.prompt.id)}`)
}

function goAgent(agentId: string) {
  open.value = false
  void router.push(`/agents?agent_id=${encodeURIComponent(agentId)}`)
}

function goEvalRun(runId: string) {
  open.value = false
  void router.push(`/evaluations?run=${encodeURIComponent(runId)}`)
}

const chartOption = computed<EChartsCoreOption>(() => {
  const daily = detail.value?.metrics_7d.daily ?? []
  const isDark = theme.isDark
  const primary = isDark ? '#F4F4F2' : '#141413'
  const secondary = isDark ? '#70706C' : '#878782'
  const axisText = isDark ? '#A1A19D' : '#6B6B67'
  const splitLine = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const area = isDark ? 'rgba(244,244,242,0.08)' : 'rgba(20,20,19,0.05)'

  return {
    tooltip: { trigger: 'axis' },
    grid: { top: 24, left: 34, right: 16, bottom: 26 },
    xAxis: {
      type: 'category',
      data: daily.map((d) => d.date.slice(5)),
      axisLabel: { color: axisText, fontSize: 10.5 },
      axisLine: { lineStyle: { color: splitLine } },
    },
    yAxis: [
      {
        type: 'value',
        name: '调用',
        minInterval: 1,
        nameTextStyle: { color: axisText, fontSize: 10 },
        axisLabel: { color: axisText, fontSize: 10.5 },
        splitLine: { lineStyle: { color: splitLine } },
      },
      {
        type: 'value',
        name: 'Tok',
        nameTextStyle: { color: axisText, fontSize: 10 },
        axisLabel: { color: axisText, fontSize: 10.5 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '调用次数',
        type: 'line',
        smooth: true,
        data: daily.map((d) => d.calls),
        lineStyle: { color: primary, width: 2 },
        itemStyle: { color: primary },
        areaStyle: { color: area },
      },
      {
        name: 'Token 消耗',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        data: daily.map((d) => d.tokens),
        lineStyle: { color: secondary, width: 1.5, type: 'dashed' },
        itemStyle: { color: secondary },
      },
    ],
  }
})

const sampleVarsJson = computed(() => {
  const obj: Record<string, string> = {}
  for (const name of props.prompt?.variables ?? []) {
    if (name === 'input' || name === 'message') continue
    obj[name] = props.prompt?.variable_values?.[name] ?? `<${name}>`
  }
  return JSON.stringify(obj, null, 2)
})

const apiBaseUrl = computed(() =>
  typeof window !== 'undefined' ? `${window.location.origin}/api/v1` : '/api/v1',
)

const curlSnippet = computed(() => {
  const pid = props.prompt?.id || '<prompt_id>'
  return `curl -N -X POST "${apiBaseUrl.value}/prompts/${pid}/playground/stream" \\
  -H "Authorization: Bearer $API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '${JSON.stringify({
    message: '请根据模板说明输出结论',
    variable_values: JSON.parse(sampleVarsJson.value || '{}'),
  })}'`
})

const pythonSnippet = computed(() => {
  const pid = props.prompt?.id || '<prompt_id>'
  return `import httpx

with httpx.stream(
    "POST",
    "${apiBaseUrl.value}/prompts/${pid}/playground/stream",
    headers={"Authorization": "Bearer YOUR_API_KEY"},
    json={
        "message": "请根据模板说明输出结论",
        "variable_values": ${sampleVarsJson.value},
    },
    timeout=60,
) as resp:
    for line in resp.iter_lines():
        if line.startswith("data: "):
            print(line[6:])`
})

const tsSnippet = computed(() => {
  const pid = props.prompt?.id || '<prompt_id>'
  return `const res = await fetch("${apiBaseUrl.value}/prompts/${pid}/playground/stream", {
  method: "POST",
  headers: {
    "Authorization": "Bearer YOUR_API_KEY",
    "Content-Type": "application/json",
  },
  body: JSON.stringify({
    message: "请根据模板说明输出结论",
    variable_values: ${sampleVarsJson.value},
  }),
})
const reader = res.body!.getReader()
const decoder = new TextDecoder()
while (true) {
  const { done, value } = await reader.read()
  if (done) break
  console.log(decoder.decode(value))
}`
})

async function copyCode(key: string, text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedKey.value = key
    toast.success('已复制代码片段')
    setTimeout(() => {
      if (copiedKey.value === key) copiedKey.value = ''
    }, 1500)
  } catch {
    toast.error('复制失败，请手动选择')
  }
}

function diffLineClass(type: string): string {
  if (type === 'add') return 'bg-emerald-500/10 text-emerald-800 dark:text-emerald-300'
  if (type === 'remove') return 'bg-destructive/10 text-destructive'
  if (type === 'hunk') return 'bg-muted/70 text-muted-foreground'
  return 'text-foreground/80'
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent side="right" class="flex w-[94vw] flex-col gap-0 p-0 sm:max-w-xl">
      <SheetHeader class="border-b border-border px-5 py-4">
        <SheetTitle class="text-sm font-semibold">
          {{ prompt?.name || '提示词详情' }} · 版本与观测
        </SheetTitle>
        <SheetDescription class="text-xs">
          查看版本快照、在线行级 Diff 回滚、近 7 天调用趋势及流式 API 接入片段。
        </SheetDescription>
      </SheetHeader>

      <div class="flex-1 overflow-y-auto px-5 py-4">
        <Tabs :model-value="activeTab" class="w-full" @update:model-value="setTab">
          <TabsList class="grid w-full grid-cols-3">
            <TabsTrigger value="versions" class="text-xs">
              <History class="mr-1.5 size-3.5" />
              版本与 Diff
            </TabsTrigger>
            <TabsTrigger value="metrics" class="text-xs">
              <Activity class="mr-1.5 size-3.5" />
              调用观测
            </TabsTrigger>
            <TabsTrigger value="api" class="text-xs">
              <Code2 class="mr-1.5 size-3.5" />
              API 接入
            </TabsTrigger>
          </TabsList>

          <!-- Tab 1: Versions & Diff -->
          <TabsContent value="versions" class="mt-4 space-y-4">
            <div
              v-if="loading && !versions.length"
              class="flex items-center justify-center gap-2 py-10 text-xs text-muted-foreground"
            >
              <Loader2 class="size-4 animate-spin" />
              正在加载版本记录...
            </div>

            <template v-else-if="versions.length">
              <!-- Interactive Diff Viewer -->
              <div class="space-y-2.5 rounded-2xl border border-border bg-surface-subtle p-3">
                <div class="flex flex-wrap items-center gap-2 text-xs">
                  <GitCompare class="size-3.5 text-muted-foreground" />
                  <Select :model-value="diffFrom" @update:model-value="handleDiffFromChange">
                    <SelectTrigger class="h-7 w-28 bg-background font-mono text-[11px]">
                      <SelectValue placeholder="基线" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem
                        v-for="v in versions"
                        :key="`f-${v.version}`"
                        :value="String(v.version)"
                        class="font-mono text-xs"
                      >
                        v{{ v.version }}
                      </SelectItem>
                    </SelectContent>
                  </Select>
                  <span class="text-muted-foreground">→</span>
                  <Select :model-value="diffTo" @update:model-value="handleDiffToChange">
                    <SelectTrigger class="h-7 w-28 bg-background font-mono text-[11px]">
                      <SelectValue placeholder="目标" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="draft" class="text-xs">当前草稿</SelectItem>
                      <SelectItem
                        v-for="v in versions"
                        :key="`t-${v.version}`"
                        :value="String(v.version)"
                        class="font-mono text-xs"
                      >
                        v{{ v.version }}
                      </SelectItem>
                    </SelectContent>
                  </Select>
                  <div
                    v-if="diffResult"
                    class="ml-auto flex items-center gap-1.5 font-mono text-[10.5px]"
                  >
                    <span class="text-emerald-700 dark:text-emerald-400"
                      >+{{ diffResult.added_lines }}</span
                    >
                    <span class="text-destructive">-{{ diffResult.removed_lines }}</span>
                  </div>
                </div>

                <div
                  v-if="diffLoading"
                  class="flex items-center justify-center gap-1.5 py-6 text-xs text-muted-foreground"
                >
                  <Loader2 class="size-3.5 animate-spin" />
                  正在计算差异...
                </div>
                <div
                  v-else-if="diffResult"
                  class="max-h-56 overflow-auto rounded-xl border border-border bg-card font-mono text-[11px] leading-5"
                >
                  <template v-if="diffResult.system_diff_lines.length">
                    <div
                      v-for="(line, i) in diffResult.system_diff_lines"
                      :key="`sys-${i}`"
                      class="flex px-2.5 whitespace-pre-wrap break-all"
                      :class="diffLineClass(line.type)"
                    >
                      <span class="w-4 shrink-0 select-none opacity-65">
                        {{ line.type === 'add' ? '+' : line.type === 'remove' ? '-' : '' }}
                      </span>
                      <span class="min-w-0 flex-1">{{ line.text || ' ' }}</span>
                    </div>
                  </template>
                  <p v-else class="py-4 text-center font-sans text-[11.5px] text-muted-foreground">
                    系统提示词正文无差异
                  </p>

                  <div
                    v-if="diffResult.config_changes.length"
                    class="border-t border-border bg-surface-subtle px-3 py-2 font-sans text-[11px]"
                  >
                    <span class="font-medium text-muted-foreground">参数变化：</span>
                    <span
                      v-for="ch in diffResult.config_changes"
                      :key="ch.field"
                      class="ml-2 font-mono text-[10.5px]"
                    >
                      {{ ch.field }}: {{ JSON.stringify(ch.before) }} →
                      {{ JSON.stringify(ch.after) }}
                    </span>
                  </div>
                </div>
              </div>

              <!-- Version Timeline -->
              <div class="space-y-2.5">
                <div
                  v-for="ver in versions"
                  :key="ver.id"
                  class="rounded-2xl border border-border bg-card p-3.5"
                >
                  <div class="flex items-start justify-between gap-2">
                    <div class="min-w-0 flex-1">
                      <div class="flex flex-wrap items-center gap-1.5">
                        <span
                          class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums"
                        >
                          v{{ ver.version }}
                        </span>
                        <span
                          v-if="ver.version_tag"
                          class="rounded-full border border-border px-2 py-0.5 font-mono text-[10px] text-muted-foreground"
                        >
                          {{ ver.version_tag }}
                        </span>
                        <span
                          v-if="ver.version === prompt?.current_version"
                          class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-700 dark:text-emerald-400"
                        >
                          当前最新
                        </span>
                      </div>
                      <p class="mt-1.5 text-xs text-foreground">{{ ver.note || '无发布说明' }}</p>
                      <p class="mt-1 text-[11px] text-muted-foreground">
                        {{ ver.author || '系统' }} · {{ formatDateTime(ver.saved_at) }}
                        <span v-if="ver.model_config?.model" class="ml-1 font-mono">
                          · {{ ver.model_config.model }}
                        </span>
                      </p>
                    </div>
                  </div>
                  <div class="mt-2.5 flex flex-wrap items-center gap-1.5">
                    <Button
                      variant="ghost"
                      size="xs"
                      class="rounded-full text-[11px]"
                      @click="inspectVersionDiff(ver.version)"
                    >
                      <GitCompare class="size-3" />
                      对比草稿
                    </Button>
                    <Button
                      v-if="canEdit"
                      variant="outline"
                      size="xs"
                      class="rounded-full text-[11px]"
                      @click="askRollback(ver, true)"
                    >
                      恢复到草稿
                    </Button>
                    <Button
                      v-if="canEdit && ver.version !== prompt?.current_version"
                      variant="outline"
                      size="xs"
                      class="rounded-full text-[11px]"
                      @click="askRollback(ver, false)"
                    >
                      <RotateCcw class="size-3" />
                      回滚并发布
                    </Button>
                  </div>
                </div>
              </div>
            </template>

            <div
              v-else
              class="rounded-2xl border border-dashed border-border py-12 text-center text-xs text-muted-foreground"
            >
              暂无已发布版本快照，在工作台右上角点击「发布版本」即可创建 v1。
            </div>
          </TabsContent>

          <!-- Tab 2: Metrics & Links -->
          <TabsContent value="metrics" class="mt-4 space-y-4">
            <div
              v-if="loading && !detail"
              class="flex items-center justify-center py-10 text-xs text-muted-foreground"
            >
              <Loader2 class="mr-2 size-4 animate-spin" />
              正在加载观测指标...
            </div>
            <template v-else-if="detail">
              <div class="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                <div class="rounded-xl border border-border bg-surface-subtle p-3">
                  <p class="text-[11px] text-muted-foreground">近 7 天调用</p>
                  <p class="mt-1 text-lg font-bold tabular-nums">
                    {{ detail.metrics_7d.calls_7d }}
                  </p>
                </div>
                <div class="rounded-xl border border-border bg-surface-subtle p-3">
                  <p class="text-[11px] text-muted-foreground">Token 消耗</p>
                  <p class="mt-1 text-lg font-bold tabular-nums">
                    {{ detail.metrics_7d.tokens_7d }}
                  </p>
                </div>
                <div class="rounded-xl border border-border bg-surface-subtle p-3">
                  <p class="text-[11px] text-muted-foreground">P95 耗时</p>
                  <p class="mt-1 text-lg font-bold tabular-nums">
                    {{ detail.metrics_7d.p95_latency_ms }}ms
                  </p>
                </div>
                <div class="rounded-xl border border-border bg-surface-subtle p-3">
                  <p class="text-[11px] text-muted-foreground">估算费用</p>
                  <p class="mt-1 text-lg font-bold tabular-nums">
                    {{ formatCostUsd(detail.metrics_7d.cost_usd_7d) }}
                  </p>
                </div>
              </div>

              <div class="rounded-2xl border border-border bg-card p-3.5">
                <div class="mb-2 flex items-center justify-between">
                  <span class="text-xs font-semibold">7 天调用与 Token 趋势</span>
                  <Button
                    variant="ghost"
                    size="xs"
                    class="rounded-full text-[11px]"
                    @click="goLogs"
                  >
                    下钻调用链
                    <ExternalLink class="size-3" />
                  </Button>
                </div>
                <div class="h-52">
                  <BaseEChart :option="chartOption" />
                </div>
              </div>

              <!-- Bound Agents -->
              <div class="space-y-2 rounded-2xl border border-border bg-card p-3.5">
                <div class="flex items-center gap-1.5 text-xs font-semibold">
                  <Bot class="size-3.5 text-muted-foreground" />
                  关联智能体（{{ detail.bound_agents.length }}）
                </div>
                <div v-if="detail.bound_agents.length" class="space-y-1.5">
                  <button
                    v-for="ag in detail.bound_agents"
                    :key="ag.id"
                    type="button"
                    class="flex w-full cursor-pointer items-center justify-between rounded-xl border border-border px-3 py-2 text-xs transition-colors hover:bg-surface-subtle"
                    @click="goAgent(ag.id)"
                  >
                    <span class="font-medium text-foreground">{{ ag.name }}</span>
                    <ExternalLink class="size-3 text-muted-foreground" />
                  </button>
                </div>
                <p v-else class="text-[11.5px] text-muted-foreground">暂未关联智能体</p>
              </div>

              <!-- Recent Eval Runs -->
              <div class="space-y-2 rounded-2xl border border-border bg-card p-3.5">
                <div class="flex items-center gap-1.5 text-xs font-semibold">
                  <FlaskConical class="size-3.5 text-muted-foreground" />
                  最近评测任务（{{ detail.recent_eval_runs.length }}）
                </div>
                <div v-if="detail.recent_eval_runs.length" class="space-y-1.5">
                  <button
                    v-for="run in detail.recent_eval_runs"
                    :key="run.id"
                    type="button"
                    class="flex w-full cursor-pointer items-center justify-between rounded-xl border border-border px-3 py-2 text-xs transition-colors hover:bg-surface-subtle"
                    @click="goEvalRun(run.id)"
                  >
                    <div class="min-w-0 text-left">
                      <p class="truncate font-medium text-foreground">{{ run.name }}</p>
                      <p class="text-[10.5px] text-muted-foreground tabular-nums">
                        {{ run.dataset_name || '未绑定数据集' }} · A {{ run.pass_rate_a }}% / B
                        {{ run.pass_rate_b }}%
                      </p>
                    </div>
                    <ExternalLink class="size-3 shrink-0 text-muted-foreground" />
                  </button>
                </div>
                <p v-else class="text-[11.5px] text-muted-foreground">暂无引用此模板的评测任务</p>
              </div>
            </template>
          </TabsContent>

          <!-- Tab 3: API Snippets -->
          <TabsContent value="api" class="mt-4 space-y-4">
            <div
              v-for="block in [
                { key: 'curl', title: 'cURL 流式调用', code: curlSnippet },
                { key: 'python', title: 'Python (httpx)', code: pythonSnippet },
                { key: 'ts', title: 'TypeScript (fetch)', code: tsSnippet },
              ]"
              :key="block.key"
              class="overflow-hidden rounded-2xl border border-border bg-card"
            >
              <div
                class="flex items-center justify-between border-b border-border bg-surface-subtle px-3.5 py-2"
              >
                <span class="text-xs font-medium">{{ block.title }}</span>
                <Button
                  variant="ghost"
                  size="xs"
                  class="rounded-full text-[11px]"
                  @click="copyCode(block.key, block.code)"
                >
                  <Check v-if="copiedKey === block.key" class="size-3 text-emerald-600" />
                  <Copy v-else class="size-3" />
                  {{ copiedKey === block.key ? '已复制' : '复制' }}
                </Button>
              </div>
              <pre class="max-h-56 overflow-auto p-3.5 font-mono text-[11px] leading-relaxed">{{
                block.code
              }}</pre>
            </div>
            <p class="text-[11px] leading-relaxed text-muted-foreground">
              调用时需在 API 密钥中勾选
              <code class="font-mono">prompts:run</code> 作用域；如同时挂接知识库检索，请追加
              <code class="font-mono">knowledge:read</code>。
            </p>
          </TabsContent>
        </Tabs>
      </div>
    </SheetContent>
  </Sheet>

  <ConfirmDialog
    :open="!!rollbackTarget"
    :title="rollbackTarget?.asDraft ? '恢复版本到草稿' : '回滚并发布新版本'"
    :message="
      rollbackTarget?.asDraft
        ? `确定将 v${rollbackTarget.ver.version} 的正文、变量与模型参数覆写到当前草稿？`
        : `确定回滚至 v${rollbackTarget?.ver.version} 并生成一个新的已发布版本快照？`
    "
    :confirm-text="rollbackTarget?.asDraft ? '覆盖草稿' : '确认回滚'"
    :loading="rollingBack"
    @confirm="confirmRollback"
    @cancel="cancelRollback"
  />
</template>
