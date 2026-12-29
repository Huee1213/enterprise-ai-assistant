<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  BookOpen,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  ExternalLink,
  Eye,
  FlaskConical,
  Play,
  Plus,
  RefreshCw,
  RotateCw,
  Search,
  Square,
  Trash2,
  UserCheck,
} from '@lucide/vue'
import { cancelEvalRun, deleteEvalRun, downloadEvalReport, rerunEval } from '@/api/evals'
import { useThemeStore } from '@/stores/theme'
import { formatCompactNumber, formatRelativeTime } from '@/utils/format'
import { handleMarkdownCopyClick, renderMarkdown } from '@/utils/markdown'
import type { EvalCaseResult, EvalDataset, EvalRunItem } from '@/types'
import BaseEChart from '@/components/charts/BaseEChart.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const ALL_VALUE = '__all__'

const props = defineProps<{
  runs: EvalRunItem[]
  datasets: EvalDataset[]
  selectedId: string
}>()

const emit = defineEmits<{
  'update:selectedId': [id: string]
  openCreateRun: []
  cloneRun: [run: EvalRunItem]
  openCreateDataset: []
  inspectCase: [evalCase: EvalCaseResult]
  changed: []
}>()

const router = useRouter()
const theme = useThemeStore()

const datasetFilter = ref(ALL_VALUE)
const statusFilter = ref(ALL_VALUE)
const caseSearch = ref('')
const caseCategory = ref(ALL_VALUE)
const caseOutcome = ref<
  'all' | 'candidate' | 'baseline' | 'tie' | 'regressed' | 'failed' | 'reviewed'
>('all')
const expandedExpected = ref<Record<string, boolean>>({})

const cancelling = ref(false)
const rerunning = ref(false)
const deleteTarget = ref<EvalRunItem | null>(null)
const deleting = ref(false)

const filteredRuns = computed(() => {
  return props.runs.filter((r) => {
    if (datasetFilter.value !== ALL_VALUE && r.dataset_id !== datasetFilter.value) return false
    if (statusFilter.value !== ALL_VALUE && r.status !== statusFilter.value) return false
    return true
  })
})

const active = computed(() => {
  const fromFiltered = filteredRuns.value.find((r) => r.id === props.selectedId)
  if (fromFiltered) return fromFiltered
  return props.runs.find((r) => r.id === props.selectedId) ?? filteredRuns.value[0] ?? props.runs[0]
})

watch(
  () => active.value?.id,
  () => {
    caseCategory.value = ALL_VALUE
    caseOutcome.value = 'all'
    caseSearch.value = ''
    expandedExpected.value = {}
  },
)

const isRunning = computed(
  () => active.value?.status === 'queued' || active.value?.status === 'running',
)

const avgA = computed(() => active.value?.avg_score_a ?? active.value?.pass_rate_a ?? 0)
const avgB = computed(() => active.value?.avg_score_b ?? active.value?.pass_rate_b ?? 0)
const passDelta = computed(() =>
  active.value ? active.value.pass_rate_b - active.value.pass_rate_a : 0,
)
const avgDelta = computed(() => avgB.value - avgA.value)
const latencyDelta = computed(() =>
  active.value ? active.value.avg_latency_b - active.value.avg_latency_a : 0,
)
const summary = computed(() => active.value?.summary ?? {})
const passThreshold = computed(
  () => summary.value.pass_threshold ?? active.value?.judge_config?.pass_threshold ?? 80,
)
const hasFailedCases = computed(() => Number(summary.value.failed_cases ?? 0) > 0)

function deltaBadgeCls(val: number): string {
  if (val > 0) return 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
  if (val < 0) return 'bg-destructive/10 text-destructive'
  return 'bg-surface-pill text-muted-foreground'
}

function statusMeta(status: string) {
  if (status === 'running')
    return { label: '运行中', cls: 'bg-sky-500/10 text-sky-700 dark:text-sky-400' }
  if (status === 'queued')
    return { label: '排队中', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  if (status === 'completed')
    return { label: '已完成', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  if (status === 'partial_failed')
    return { label: '部分失败', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  if (status === 'cancelled') return { label: '已中止', cls: 'bg-muted text-muted-foreground' }
  return { label: '执行失败', cls: 'bg-destructive/10 text-destructive' }
}

const categories = computed(() => {
  const set = new Set<string>()
  for (const c of active.value?.cases ?? []) {
    if (c.category) set.add(c.category)
  }
  return Array.from(set)
})

const filteredCases = computed(() => {
  const list = active.value?.cases ?? []
  const q = caseSearch.value.trim().toLowerCase()
  return list.filter((c) => {
    if (caseCategory.value !== ALL_VALUE && c.category !== caseCategory.value) return false
    if (caseOutcome.value === 'candidate' && c.winner !== 'candidate') return false
    if (caseOutcome.value === 'baseline' && c.winner !== 'baseline') return false
    if (caseOutcome.value === 'tie' && c.winner !== 'tie') return false
    if (caseOutcome.value === 'regressed' && !(c.status !== 'failed' && c.score_b < c.score_a))
      return false
    if (caseOutcome.value === 'failed' && c.status !== 'failed') return false
    if (caseOutcome.value === 'reviewed' && !c.human_review) return false
    if (!q) return true
    const hay = `${c.input} ${c.expected} ${c.output_a} ${c.output_b} ${c.rationale}`.toLowerCase()
    return hay.includes(q)
  })
})

const radarOption = computed(() => {
  const run = active.value
  if (!run) return {}
  const dark = theme.isDark
  const c1 = '#8C8C88'
  const c2 = dark ? '#F4F4F2' : '#141413'
  const splitLine = dark ? 'rgba(255,255,255,0.12)' : 'rgba(20,20,19,0.1)'
  const label = dark ? '#D4D4D0' : '#4E4E4A'
  return {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, textStyle: { color: label, fontSize: 11 } },
    radar: {
      radius: '64%',
      indicator: (run.metrics ?? []).map((m) => ({ name: m.label, max: 100 })),
      axisName: { color: label, fontSize: 11.5 },
      splitArea: { areaStyle: { color: ['transparent'] } },
      splitLine: { lineStyle: { color: splitLine } },
      axisLine: { lineStyle: { color: splitLine } },
    },
    series: [
      {
        type: 'radar',
        data: [
          {
            name: run.baseline_label,
            value: (run.metrics ?? []).map((m) => m.baseline),
            lineStyle: { color: c1, width: 1.5, type: 'dashed' },
            itemStyle: { color: c1 },
          },
          {
            name: run.candidate_label,
            value: (run.metrics ?? []).map((m) => m.candidate),
            lineStyle: { color: c2, width: 2 },
            itemStyle: { color: c2 },
            areaStyle: { color: dark ? 'rgba(244,244,242,0.14)' : 'rgba(20,20,19,0.08)' },
          },
        ],
      },
    ],
  }
})

// Historical regression runs for the same dataset (chronological)
const trendRuns = computed(() => {
  const cur = active.value
  if (!cur?.dataset_id) return []
  return props.runs
    .filter((r) => r.dataset_id === cur.dataset_id && r.status !== 'queued')
    .slice()
    .sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime())
})

const showTrendMode = computed(() => trendRuns.value.length >= 2)

const rightChartOption = computed(() => {
  const dark = theme.isDark
  const primary = dark ? '#F4F4F2' : '#141413'
  const secondary = '#8C8C88'
  const grid = dark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const label = dark ? '#A1A19D' : '#6B6B67'

  if (showTrendMode.value) {
    return {
      tooltip: { trigger: 'axis' },
      legend: { right: 8, top: 0, textStyle: { color: label, fontSize: 11 } },
      grid: { left: 46, right: 16, top: 34, bottom: 26 },
      xAxis: {
        type: 'category',
        data: trendRuns.value.map((r) => r.name.slice(0, 10)),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: label, fontSize: 10.5 },
      },
      yAxis: {
        type: 'value',
        min: 0,
        max: 100,
        axisLabel: { color: label, fontSize: 11, formatter: '{value}%' },
        splitLine: { lineStyle: { color: grid } },
      },
      series: [
        {
          name: '基线通过率',
          type: 'line',
          smooth: true,
          symbol: 'circle',
          symbolSize: 6,
          lineStyle: { color: secondary, width: 1.5, type: 'dashed' },
          itemStyle: { color: secondary },
          data: trendRuns.value.map((r) => r.pass_rate_a),
        },
        {
          name: '候选通过率',
          type: 'line',
          smooth: true,
          symbol: 'circle',
          symbolSize: 7,
          lineStyle: { color: primary, width: 2 },
          itemStyle: { color: primary },
          areaStyle: { color: dark ? 'rgba(244,244,242,0.08)' : 'rgba(20,20,19,0.05)' },
          data: trendRuns.value.map((r) => r.pass_rate_b),
        },
      ],
    }
  }

  const breakdown = summary.value.category_breakdown ?? []
  return {
    tooltip: { trigger: 'axis' },
    legend: { right: 8, top: 0, textStyle: { color: label, fontSize: 11 } },
    grid: { left: 42, right: 16, top: 34, bottom: 26 },
    xAxis: {
      type: 'category',
      data: breakdown.map((b) => b.category),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: label, fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: 100,
      axisLabel: { color: label, fontSize: 11 },
      splitLine: { lineStyle: { color: grid } },
    },
    series: [
      {
        name: active.value?.baseline_label || '基线',
        type: 'bar',
        barMaxWidth: 22,
        itemStyle: { color: secondary, borderRadius: [4, 4, 0, 0] },
        data: breakdown.map((b) => b.avg_score_a),
      },
      {
        name: active.value?.candidate_label || '候选',
        type: 'bar',
        barMaxWidth: 22,
        itemStyle: { color: primary, borderRadius: [4, 4, 0, 0] },
        data: breakdown.map((b) => b.avg_score_b),
      },
    ],
  }
})

function onRightChartClick(params: unknown) {
  if (!showTrendMode.value) return
  const p = params as { dataIndex?: number }
  if (typeof p?.dataIndex !== 'number') return
  const target = trendRuns.value[p.dataIndex]
  if (target) emit('update:selectedId', target.id)
}

function selectRun(val: unknown) {
  emit('update:selectedId', String(val ?? ''))
}

function toggleExpected(id: string) {
  expandedExpected.value = {
    ...expandedExpected.value,
    [id]: !expandedExpected.value[id],
  }
}

function onMarkdownClick(e: MouseEvent) {
  void handleMarkdownCopyClick(e)
}

function sideSummaryLabel(cfg?: EvalRunItem['baseline_config']): string {
  if (!cfg) return '默认系统策略'
  const parts: string[] = []
  if (cfg.target_type === 'prompt' && cfg.prompt_name) {
    parts.push(`Prompt: ${cfg.prompt_name}${cfg.prompt_version ? ` v${cfg.prompt_version}` : ''}`)
  } else if (cfg.target_type === 'agent' && cfg.agent_name) {
    parts.push(`Agent: ${cfg.agent_name}`)
  } else {
    parts.push('自定义指令')
  }
  if (cfg.model) parts.push(cfg.model)
  if (cfg.retrieval_mode && cfg.retrieval_mode !== 'none' && cfg.kb_names?.length) {
    parts.push(`RAG(${cfg.retrieval_mode}): ${cfg.kb_names.join('、')}`)
  } else {
    parts.push('无 RAG')
  }
  return parts.join(' · ')
}

function goPromptStudio(promptId?: string | null) {
  if (promptId) void router.push(`/prompts/${promptId}`)
}

function goBatches() {
  void router.push('/batches')
}

function setOutcomeFilter(
  val: 'all' | 'candidate' | 'baseline' | 'tie' | 'regressed' | 'failed' | 'reviewed',
) {
  caseOutcome.value = val
}

function caseCardWinnerCls(c: EvalCaseResult): string {
  if (c.status === 'failed') return 'border-destructive/35 bg-destructive/[0.03]'
  if (c.winner === 'candidate') return 'border-emerald-500/35 bg-emerald-500/[0.04]'
  if (c.winner === 'baseline') return 'border-border/70 bg-surface-subtle'
  return 'border-border/70 bg-surface-subtle'
}

function baselineBoxCls(c: EvalCaseResult): string {
  if (c.winner === 'baseline') return 'border-emerald-500/35 bg-emerald-500/[0.04]'
  return 'border-border/70 bg-surface-subtle'
}

async function handleCancel() {
  if (!active.value || cancelling.value) return
  cancelling.value = true
  try {
    await cancelEvalRun(active.value.id)
    emit('changed')
    toast.info('已发送中止指令')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '中止评测失败')
  } finally {
    cancelling.value = false
  }
}

async function handleRerun(mode: 'clone' | 'retry_failed') {
  if (!active.value || rerunning.value) return
  rerunning.value = true
  try {
    const res = await rerunEval(active.value.id, { mode })
    emit('changed')
    emit('update:selectedId', res.id)
    toast.success(mode === 'retry_failed' ? '已完成失败样本重试' : `已重跑创建「${res.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '操作失败')
  } finally {
    rerunning.value = false
  }
}

async function handleExport(fmt: 'markdown' | 'csv' | 'json') {
  if (!active.value) return
  try {
    await downloadEvalReport(active.value.id, fmt, active.value.name)
    toast.success(`已导出 ${fmt.toUpperCase()} 报告`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出报告失败')
  }
}

function askDelete() {
  if (active.value) deleteTarget.value = active.value
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    await deleteEvalRun(deleteTarget.value.id)
    deleteTarget.value = null
    emit('changed')
    toast.success('已删除评测记录')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除评测记录失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="space-y-5">
    <!-- Filter & Run Switcher Bar -->
    <div v-if="runs.length" class="flex flex-wrap items-center gap-2">
      <Select v-model="datasetFilter">
        <SelectTrigger class="h-9 w-40 bg-card text-xs">
          <SelectValue placeholder="全部评测集" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem :value="ALL_VALUE">全部评测集</SelectItem>
          <SelectItem v-for="ds in datasets" :key="ds.id" :value="ds.id">{{ ds.name }}</SelectItem>
        </SelectContent>
      </Select>

      <Select v-model="statusFilter">
        <SelectTrigger class="h-9 w-28 bg-card text-xs">
          <SelectValue placeholder="全部状态" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem :value="ALL_VALUE">全部状态</SelectItem>
          <SelectItem value="completed">已完成</SelectItem>
          <SelectItem value="running">运行中</SelectItem>
          <SelectItem value="partial_failed">部分失败</SelectItem>
          <SelectItem value="failed">执行失败</SelectItem>
          <SelectItem value="cancelled">已中止</SelectItem>
        </SelectContent>
      </Select>

      <Select :model-value="active?.id || ''" @update:model-value="selectRun">
        <SelectTrigger class="h-9 min-w-[220px] flex-1 bg-card text-xs sm:flex-none sm:w-80">
          <SelectValue placeholder="选择评测任务" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem v-for="ev in filteredRuns" :key="ev.id" :value="ev.id">
            {{ ev.name }}（{{ statusMeta(ev.status).label }}）
          </SelectItem>
        </SelectContent>
      </Select>

      <div v-if="active" class="ml-auto flex flex-wrap items-center gap-1.5">
        <Button
          v-if="hasFailedCases && !isRunning"
          variant="outline"
          size="sm"
          class="rounded-full text-xs"
          :disabled="rerunning"
          @click="handleRerun('retry_failed')"
        >
          <RotateCw class="size-3.5" />
          重试失败样本
        </Button>

        <Button
          variant="outline"
          size="icon-sm"
          aria-label="基于此配置克隆新评测"
          title="基于此配置克隆新评测"
          @click="emit('cloneRun', active)"
        >
          <Copy class="size-3.5" />
        </Button>

        <Button
          variant="outline"
          size="icon-sm"
          aria-label="重跑此评测"
          title="重跑此评测"
          :disabled="rerunning"
          @click="handleRerun('clone')"
        >
          <RefreshCw class="size-3.5" />
        </Button>

        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <Button variant="outline" size="sm" class="rounded-full text-xs">
              <Download class="size-3.5" />
              导出
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem @select="handleExport('markdown')"
              >导出 Markdown 报告</DropdownMenuItem
            >
            <DropdownMenuItem @select="handleExport('csv')">导出 CSV 明细表</DropdownMenuItem>
            <DropdownMenuItem @select="handleExport('json')">导出完整 JSON</DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem @select="goBatches">查看异步任务日志</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <Button
          variant="ghost"
          size="icon-sm"
          class="text-muted-foreground hover:text-destructive"
          aria-label="删除当前评测记录"
          title="删除当前评测记录"
          @click="askDelete"
        >
          <Trash2 class="size-3.5" />
        </Button>
      </div>
    </div>

    <Transition name="panel-fade" mode="out-in">
      <div v-if="active" :key="active.id" class="space-y-5">
        <!-- Status, Execution Mode & Progress Banners -->
        <div
          v-if="isRunning"
          class="space-y-2.5 rounded-2xl border border-sky-500/35 bg-sky-500/5 p-4 text-xs"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="size-2 animate-pulse rounded-full bg-sky-500" />
              <span class="font-semibold text-sky-800 dark:text-sky-300">
                评测{{ active.status === 'queued' ? '排队中' : '执行中' }}：{{
                  active.processed_cases ?? 0
                }}
                / {{ active.total_cases ?? 0 }} 条样本
              </span>
              <span class="font-mono text-muted-foreground tabular-nums"
                >{{ active.progress ?? 0 }}%</span
              >
            </div>
            <Button
              variant="outline"
              size="xs"
              class="rounded-full text-xs"
              :disabled="cancelling"
              @click="handleCancel"
            >
              <Square class="size-3" />
              {{ cancelling ? '中止中...' : '中止任务' }}
            </Button>
          </div>
          <Progress :model-value="active.progress ?? 0" class="h-1.5" />
        </div>

        <div
          v-if="active.execution_mode === 'simulated'"
          class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/35 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-800 dark:text-amber-300"
        >
          <span>
            <strong>离线演练模式</strong>：未调用外部在线 LLM，当前分数仅用于流程与界面验证。
          </span>
          <span class="font-mono text-[11px] opacity-80">execution_mode: simulated</span>
        </div>

        <div
          v-if="
            active.error_message &&
            (active.status === 'failed' || active.status === 'partial_failed')
          "
          class="flex flex-wrap items-start gap-2 rounded-xl border border-destructive/35 bg-destructive/5 px-4 py-3 text-xs text-destructive"
        >
          <AlertTriangle class="mt-0.5 size-4 shrink-0" />
          <div class="flex-1">
            <p class="font-medium">
              {{ active.status === 'failed' ? '任务执行失败' : '部分样本执行失败' }}
            </p>
            <p class="mt-0.5 opacity-90">{{ active.error_message }}</p>
          </div>
        </div>

        <!-- 4 KPI Cards -->
        <div class="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
          <div class="rounded-2xl border border-border bg-card p-4">
            <p class="truncate text-xs text-muted-foreground">基线 · {{ active.baseline_label }}</p>
            <div class="mt-2 flex items-baseline gap-2">
              <p class="text-3xl font-bold tabular-nums">{{ active.pass_rate_a }}%</p>
              <span class="text-xs text-muted-foreground tabular-nums">均分 {{ avgA }}</span>
            </div>
            <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
              通过阈值 ≥{{ passThreshold }} · 过线 {{ summary.passed_a ?? 0 }} 条
            </p>
          </div>

          <div class="rounded-2xl border border-border bg-card p-4">
            <p class="truncate text-xs text-muted-foreground">
              候选 · {{ active.candidate_label }}
            </p>
            <div class="mt-2 flex items-baseline gap-2">
              <p class="text-3xl font-bold tabular-nums">{{ active.pass_rate_b }}%</p>
              <span
                class="rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums"
                :class="deltaBadgeCls(passDelta)"
              >
                {{ passDelta >= 0 ? '+' : '' }}{{ passDelta }}%
              </span>
            </div>
            <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
              均分 {{ avgB }}（{{ avgDelta >= 0 ? '+' : '' }}{{ avgDelta }}）· 过线
              {{ summary.passed_b ?? 0 }} 条
            </p>
          </div>

          <div class="rounded-2xl border border-border bg-card p-4">
            <p class="text-xs text-muted-foreground">胜负分布</p>
            <div class="mt-2 flex items-baseline gap-1.5 font-mono text-xl font-bold tabular-nums">
              <span class="text-emerald-700 dark:text-emerald-400">{{ summary.wins_b ?? 0 }}</span>
              <span class="text-xs font-normal text-muted-foreground">胜 /</span>
              <span>{{ summary.ties ?? 0 }}</span>
              <span class="text-xs font-normal text-muted-foreground">平 /</span>
              <span class="text-destructive">{{ summary.wins_a ?? 0 }}</span>
              <span class="text-xs font-normal text-muted-foreground">负</span>
            </div>
            <p class="mt-1.5 text-[11px] text-muted-foreground tabular-nums">
              失败 {{ summary.failed_cases ?? 0 }} · 人工复核 {{ summary.reviewed_cases ?? 0 }}
            </p>
          </div>

          <div class="rounded-2xl border border-border bg-card p-4">
            <p class="text-xs text-muted-foreground">延迟与成本</p>
            <div class="mt-2 flex items-baseline gap-2">
              <p class="text-2xl font-bold tabular-nums">
                {{ active.avg_latency_b
                }}<span class="ml-0.5 text-xs font-normal text-muted-foreground">ms</span>
              </p>
              <span
                class="rounded-full px-2 py-0.5 text-[10.5px] font-medium tabular-nums"
                :class="deltaBadgeCls(-latencyDelta)"
              >
                {{ latencyDelta >= 0 ? '+' : '' }}{{ latencyDelta }}ms
              </span>
            </div>
            <p class="mt-1.5 text-[11px] text-muted-foreground tabular-nums">
              基线 {{ active.avg_latency_a }}ms ·
              {{
                formatCompactNumber(
                  (summary.total_prompt_tokens ?? 0) + (summary.total_completion_tokens ?? 0),
                )
              }}
              tok
              <template v-if="summary.est_cost_usd">
                · ${{ summary.est_cost_usd.toFixed(4) }}</template
              >
            </p>
          </div>
        </div>

        <!-- Strategy Snapshot Comparison -->
        <div
          class="grid gap-3 rounded-2xl border border-border bg-surface-subtle p-4 text-xs md:grid-cols-2"
        >
          <div class="flex items-start justify-between gap-2">
            <div class="min-w-0">
              <span class="text-[11px] font-medium text-muted-foreground"
                >基线策略 · {{ active.baseline_label }}</span
              >
              <p class="mt-0.5 truncate text-foreground/90">
                {{ sideSummaryLabel(active.baseline_config) }}
              </p>
            </div>
            <Button
              v-if="active.baseline_config?.prompt_id || active.baseline_prompt_id"
              variant="ghost"
              size="icon-xs"
              aria-label="前往提示词工作台查看基线"
              title="查看基线提示词"
              @click="
                goPromptStudio(active.baseline_config?.prompt_id || active.baseline_prompt_id)
              "
            >
              <ExternalLink class="size-3.5" />
            </Button>
          </div>
          <div
            class="flex items-start justify-between gap-2 border-t border-border/60 pt-2.5 md:border-t-0 md:border-l md:pt-0 md:pl-4"
          >
            <div class="min-w-0">
              <span class="text-[11px] font-medium text-muted-foreground"
                >候选策略 · {{ active.candidate_label }}</span
              >
              <p class="mt-0.5 truncate text-foreground/90">
                {{ sideSummaryLabel(active.candidate_config) }}
              </p>
            </div>
            <Button
              v-if="active.candidate_config?.prompt_id || active.candidate_prompt_id"
              variant="ghost"
              size="icon-xs"
              aria-label="前往提示词工作台查看候选"
              title="查看候选提示词"
              @click="
                goPromptStudio(active.candidate_config?.prompt_id || active.candidate_prompt_id)
              "
            >
              <ExternalLink class="size-3.5" />
            </Button>
          </div>
          <div
            class="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border/60 pt-2.5 text-[11px] text-muted-foreground md:col-span-2"
          >
            <span
              >评测集：<strong class="text-foreground">{{ active.dataset_name }}</strong></span
            >
            <span
              >裁判模型：<strong class="font-mono text-foreground">{{
                active.judge_config?.model || '系统默认模型'
              }}</strong></span
            >
            <span
              class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
              :class="statusMeta(active.status).cls"
            >
              {{ statusMeta(active.status).label }}
            </span>
            <span
              class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
              :class="
                active.execution_mode === 'live'
                  ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
              "
            >
              {{ active.execution_mode === 'live' ? '在线实测' : '离线演练' }}
            </span>
            <span class="ml-auto"
              >更新于 {{ formatRelativeTime(active.finished_at || active.created_at) }}</span
            >
          </div>
        </div>

        <!-- Dual Charts: Radar + Trend/Category Bar -->
        <div class="grid gap-4 lg:grid-cols-12">
          <div class="rounded-2xl border border-border bg-card p-5 lg:col-span-6">
            <h2 class="mb-2 text-sm font-semibold">五维能力雷达</h2>
            <BaseEChart :option="radarOption" height="270px" />
          </div>
          <div class="rounded-2xl border border-border bg-card p-5 lg:col-span-6">
            <div class="mb-2 flex items-center justify-between">
              <h2 class="text-sm font-semibold">
                {{ showTrendMode ? '同评测集回归趋势' : '分分类均分对比' }}
              </h2>
              <span v-if="showTrendMode" class="text-[11px] text-muted-foreground">
                点击数据点可切换历史报告
              </span>
            </div>
            <BaseEChart
              :option="rightChartOption"
              height="270px"
              @chart-click="onRightChartClick"
            />
          </div>
        </div>

        <!-- Case Comparison List -->
        <div class="space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="text-sm font-semibold">
              A/B 样本对比明细（{{ filteredCases.length }}/{{ active.cases.length }}）
            </h2>
            <div class="relative w-full sm:w-64">
              <Search
                class="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground"
              />
              <Input
                v-model="caseSearch"
                placeholder="搜索问题、回答或评语..."
                class="h-8 pl-8 text-xs"
              />
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="opt in [
                { id: 'all', label: '全部' },
                { id: 'candidate', label: '候选胜' },
                { id: 'baseline', label: '基线胜' },
                { id: 'tie', label: '平局' },
                { id: 'regressed', label: '退化样本' },
                { id: 'failed', label: '执行失败' },
                { id: 'reviewed', label: '已人工复核' },
              ] as const"
              :key="opt.id"
              type="button"
              class="cursor-pointer rounded-full border px-3 py-1 text-[11px] transition-colors"
              :class="
                caseOutcome === opt.id
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border bg-card text-muted-foreground hover:bg-accent'
              "
              @click="setOutcomeFilter(opt.id)"
            >
              {{ opt.label }}
            </button>

            <Select v-if="categories.length > 1" v-model="caseCategory">
              <SelectTrigger class="ml-auto h-7 w-32 bg-card text-[11px]">
                <SelectValue placeholder="全部分类" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="ALL_VALUE">全部分类</SelectItem>
                <SelectItem v-for="cat in categories" :key="cat" :value="cat">{{ cat }}</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div
            v-for="c in filteredCases"
            :key="c.id"
            class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="rounded-full bg-surface-pill px-2.5 py-0.5 text-[11px] font-medium">
                  {{ c.category }}
                </span>
                <span
                  class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                  :class="
                    c.status === 'failed' || c.winner === 'baseline'
                      ? 'bg-destructive/10 text-destructive'
                      : c.winner === 'candidate'
                        ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                        : 'bg-surface-pill text-muted-foreground'
                  "
                >
                  {{
                    c.status === 'failed'
                      ? '执行失败'
                      : c.winner === 'candidate'
                        ? '候选胜'
                        : c.winner === 'baseline'
                          ? '基线胜'
                          : '平局'
                  }}
                </span>
                <span
                  v-if="c.human_review"
                  class="inline-flex items-center gap-1 rounded-full bg-sky-500/10 px-2 py-0.5 text-[10.5px] font-medium text-sky-700 dark:text-sky-400"
                >
                  <UserCheck class="size-3" />
                  已复核
                </span>
              </div>
              <Button variant="ghost" size="xs" class="text-xs" @click="emit('inspectCase', c)">
                <Eye class="size-3.5" />
                详情 / 人工复核
              </Button>
            </div>

            <p class="mt-2.5 text-sm font-semibold leading-snug">{{ c.input }}</p>

            <div v-if="c.expected" class="mt-2">
              <button
                type="button"
                class="flex cursor-pointer items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                @click="toggleExpected(c.id)"
              >
                <ChevronDown v-if="expandedExpected[c.id]" class="size-3.5" />
                <ChevronRight v-else class="size-3.5" />
                参考答案
              </button>
              <p
                v-if="expandedExpected[c.id]"
                class="mt-1 rounded-lg bg-surface-subtle px-3 py-2 text-xs leading-relaxed text-muted-foreground"
              >
                {{ c.expected }}
              </p>
            </div>

            <div
              v-if="c.status === 'failed'"
              class="mt-3 rounded-xl border border-destructive/30 bg-destructive/5 p-3.5 text-xs text-destructive"
            >
              {{ c.error || c.rationale }}
            </div>

            <div v-else class="mt-3 grid gap-3 md:grid-cols-2">
              <div class="rounded-xl border p-3.5 text-xs" :class="baselineBoxCls(c)">
                <div class="mb-1.5 flex items-center justify-between gap-2">
                  <span class="truncate font-medium text-muted-foreground">{{
                    active.baseline_label
                  }}</span>
                  <span class="shrink-0 font-mono font-semibold tabular-nums">
                    {{ c.score_a }} 分
                    <span v-if="c.latency_a" class="font-normal text-muted-foreground"
                      >· {{ c.latency_a }}ms</span
                    >
                  </span>
                </div>
                <div
                  class="markdown-body line-clamp-6 text-[12.5px] leading-relaxed"
                  @click="onMarkdownClick"
                  v-html="renderMarkdown(c.output_a)"
                />
                <div
                  v-if="c.sources_a?.length"
                  class="mt-2 flex items-center gap-1 text-[10.5px] text-muted-foreground"
                >
                  <BookOpen class="size-3" />
                  引用 {{ c.sources_a.length }} 条切片
                </div>
              </div>

              <div class="rounded-xl border p-3.5 text-xs" :class="caseCardWinnerCls(c)">
                <div class="mb-1.5 flex items-center justify-between gap-2">
                  <span class="truncate font-medium">{{ active.candidate_label }}</span>
                  <span class="shrink-0 font-mono font-semibold tabular-nums">
                    {{ c.score_b }} 分
                    <span v-if="c.latency_b" class="font-normal text-muted-foreground"
                      >· {{ c.latency_b }}ms</span
                    >
                  </span>
                </div>
                <div
                  class="markdown-body line-clamp-6 text-[12.5px] leading-relaxed"
                  @click="onMarkdownClick"
                  v-html="renderMarkdown(c.output_b)"
                />
                <div
                  v-if="c.sources_b?.length"
                  class="mt-2 flex items-center gap-1 text-[10.5px] text-muted-foreground"
                >
                  <BookOpen class="size-3" />
                  引用 {{ c.sources_b.length }} 条切片
                </div>
              </div>
            </div>

            <p class="mt-2.5 text-[11.5px] text-muted-foreground">裁判评语：{{ c.rationale }}</p>
          </div>

          <div
            v-if="!filteredCases.length"
            class="rounded-2xl border border-dashed border-border bg-card py-10 text-center text-xs text-muted-foreground"
          >
            当前筛选条件下暂无样本记录
          </div>
        </div>
      </div>

      <div
        v-else
        key="empty"
        class="flex flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-card px-6 py-16 text-center"
      >
        <div
          class="mb-3 flex size-11 items-center justify-center rounded-2xl bg-surface-pill text-muted-foreground"
        >
          <FlaskConical class="size-5" />
        </div>
        <h2 class="text-sm font-semibold">暂无评测记录</h2>
        <p class="mt-1 max-w-md text-xs text-muted-foreground">
          {{
            datasets.length
              ? `当前已有 ${datasets.length} 个评测集，可直接发起一次多维 A/B 量化评测。`
              : '先创建黄金评测集，或直接使用内置基准样本发起一次 A/B 对比评测。'
          }}
        </p>
        <div class="mt-5 flex flex-wrap justify-center gap-2">
          <Button
            variant="outline"
            size="sm"
            class="rounded-full px-4 text-xs"
            @click="emit('openCreateDataset')"
          >
            <Plus class="size-3.5" />
            新建评测集
          </Button>
          <Button size="sm" class="rounded-full px-4 text-xs" @click="emit('openCreateRun')">
            <Play class="size-3.5" />
            发起首次 A/B 评测
          </Button>
        </div>
      </div>
    </Transition>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除评测记录"
      :message="`确定删除「${deleteTarget?.name || ''}」？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
