<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { FlaskConical, Play, Plus, Trash2, X } from '@lucide/vue'
import { createEvalDataset, createEvalRun, deleteEvalRun } from '@/api/evals'
import { useEvalDatasetsQuery, useEvalRunsQuery, useInvalidateEvals } from '@/queries/evals'
import { usePromptsQuery } from '@/queries/prompts'
import { useThemeStore } from '@/stores/theme'
import { formatRelativeTime } from '@/utils/format'
import type { EvalCaseSpec, EvalRunItem } from '@/types'
import BaseEChart from '@/components/charts/BaseEChart.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'

const DEFAULT_SELECT_VALUE = '__default__'

const theme = useThemeStore()
const runsQuery = useEvalRunsQuery(true)
const datasetsQuery = useEvalDatasetsQuery(true)
const promptsQuery = usePromptsQuery(true)
const invalidateEvals = useInvalidateEvals()

const selectedId = ref('')
const triggering = ref(false)
const creatingDataset = ref(false)

const datasetDialogOpen = ref(false)
const dsName = ref('')
const dsDescription = ref('')
const dsCases = ref<EvalCaseSpec[]>([])

const runDialogOpen = ref(false)
const runName = ref('')
const runDatasetId = ref('')
const runBaselineLabel = ref('v1 · 基线策略')
const runCandidateLabel = ref('v2 · 候选策略')
const runBaselinePromptId = ref('')
const runCandidatePromptId = ref('')

const runDatasetSelect = computed({
  get: () => runDatasetId.value || DEFAULT_SELECT_VALUE,
  set: (val: string) => {
    runDatasetId.value = val === DEFAULT_SELECT_VALUE ? '' : val
  },
})

const runBaselinePromptSelect = computed({
  get: () => runBaselinePromptId.value || DEFAULT_SELECT_VALUE,
  set: (val: string) => {
    runBaselinePromptId.value = val === DEFAULT_SELECT_VALUE ? '' : val
  },
})

const runCandidatePromptSelect = computed({
  get: () => runCandidatePromptId.value || DEFAULT_SELECT_VALUE,
  set: (val: string) => {
    runCandidatePromptId.value = val === DEFAULT_SELECT_VALUE ? '' : val
  },
})

const deleteTarget = ref<EvalRunItem | null>(null)
const deleting = ref(false)

const runs = computed(() => runsQuery.data.value ?? [])
const datasets = computed(() => datasetsQuery.data.value ?? [])
const prompts = computed(() => promptsQuery.data.value ?? [])
const active = computed(() => runs.value.find((e) => e.id === selectedId.value) ?? runs.value[0])

watch(
  runs,
  (list) => {
    if (list.length && (!selectedId.value || !list.some((r) => r.id === selectedId.value))) {
      selectedId.value = list[0].id
    } else if (!list.length) {
      selectedId.value = ''
    }
  },
  { immediate: true },
)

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

function openDatasetDialog() {
  dsName.value = ''
  dsDescription.value = ''
  dsCases.value = [
    {
      category: '制度问答',
      input: '一线城市出差住宿上限是多少？需要人工上传截图吗？',
      expected: '750 元/晚，电子发票自动验真，无需人工上传截图。',
    },
  ]
  datasetDialogOpen.value = true
}

function addCaseRow() {
  dsCases.value.push({ category: '常规', input: '', expected: '' })
}

function removeCaseRow(idx: number) {
  dsCases.value.splice(idx, 1)
}

async function submitDataset() {
  const name = dsName.value.trim()
  if (!name || creatingDataset.value) return
  const validCases = dsCases.value.filter((c) => c.input.trim())
  if (!validCases.length) {
    toast.warning('请至少填写一条有效评测样本')
    return
  }
  creatingDataset.value = true
  try {
    const created = await createEvalDataset({
      name,
      description: dsDescription.value.trim(),
      cases: validCases.map((c) => ({
        category: c.category.trim() || '常规',
        input: c.input.trim(),
        expected: c.expected.trim(),
      })),
    })
    datasetDialogOpen.value = false
    await invalidateEvals()
    runDatasetId.value = created.id
    toast.success(`已创建评测集「${created.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '创建评测集失败')
  } finally {
    creatingDataset.value = false
  }
}

function openRunDialog() {
  const defaultDs = datasets.value[0]
  runDatasetId.value = defaultDs?.id ?? ''
  runName.value = defaultDs ? `${defaultDs.name.slice(0, 14)} 回归评测` : '默认基准 A/B 评测'
  runBaselineLabel.value = 'v1 · 基线策略'
  runCandidateLabel.value = 'v2 · 候选策略'
  runBaselinePromptId.value = ''
  runCandidatePromptId.value = ''
  runDialogOpen.value = true
}

async function submitEvalRun() {
  const name = runName.value.trim()
  if (!name || triggering.value) return
  triggering.value = true
  const selectedDs = datasets.value.find((d) => d.id === runDatasetId.value)
  try {
    const created = await createEvalRun({
      name,
      dataset_id: selectedDs?.id || null,
      dataset_name: selectedDs?.name || '内置基准样本',
      baseline_label: runBaselineLabel.value.trim() || 'v1 · 基线策略',
      candidate_label: runCandidateLabel.value.trim() || 'v2 · 候选策略',
      baseline_prompt_id: runBaselinePromptId.value || null,
      candidate_prompt_id: runCandidatePromptId.value || null,
    })
    runDialogOpen.value = false
    await invalidateEvals()
    selectedId.value = created.id
    toast.success(`已发起并完成评测「${created.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '发起评测失败')
  } finally {
    triggering.value = false
  }
}

function askDeleteRun(run: EvalRunItem) {
  deleteTarget.value = run
}

function cancelDeleteRun() {
  deleteTarget.value = null
}

async function confirmDeleteRun() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    await deleteEvalRun(deleteTarget.value.id)
    deleteTarget.value = null
    await invalidateEvals()
    toast.success('已删除评测记录')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除评测记录失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">评测中心</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            基于基准评测集量化对比不同提示词版本与检索策略
          </p>
        </div>
        <div class="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            class="rounded-full px-3.5 text-xs"
            @click="openDatasetDialog"
          >
            <Plus class="size-3.5" />
            新建评测集
          </Button>
          <Button
            size="sm"
            class="rounded-full px-4 text-xs"
            :disabled="triggering"
            @click="openRunDialog"
          >
            <Play class="size-3.5" />
            {{ triggering ? '评测运行中...' : '发起新 A/B 评测' }}
          </Button>
        </div>
      </div>

      <div v-if="active" class="flex flex-wrap items-center gap-2">
        <button
          v-for="ev in runs"
          :key="ev.id"
          class="cursor-pointer rounded-full border px-3.5 py-1.5 text-xs transition-all duration-150 active:scale-[0.97]"
          :class="
            selectedId === ev.id
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-card text-muted-foreground hover:bg-accent'
          "
          @click="selectedId = ev.id"
        >
          {{ ev.name }}
        </button>
        <Button
          variant="ghost"
          size="icon-xs"
          class="ml-auto text-muted-foreground hover:text-destructive"
          aria-label="删除当前评测记录"
          @click="askDeleteRun(active)"
        >
          <Trash2 class="size-3.5" />
        </Button>
      </div>

      <Transition name="panel-fade" mode="out-in">
        <div v-if="active" :key="active.id" class="space-y-6">
          <!-- Summary Cards + Radar -->
          <div class="grid gap-4 lg:grid-cols-12">
            <div class="grid gap-4 sm:grid-cols-2 lg:col-span-6 lg:content-start">
              <div
                class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
              >
                <p class="text-xs text-muted-foreground">基线 · {{ active.baseline_label }}</p>
                <p class="mt-2 text-3xl font-bold tabular-nums">{{ active.pass_rate_a }}%</p>
                <p class="mt-1 text-[11px] text-muted-foreground">
                  平均耗时 {{ active.avg_latency_a }} ms
                </p>
              </div>
              <div
                class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
              >
                <p class="text-xs text-muted-foreground">候选 · {{ active.candidate_label }}</p>
                <div class="mt-2 flex items-baseline gap-2">
                  <p class="text-3xl font-bold tabular-nums">{{ active.pass_rate_b }}%</p>
                  <span
                    class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-400"
                  >
                    {{ active.pass_rate_b >= active.pass_rate_a ? '+' : ''
                    }}{{ active.pass_rate_b - active.pass_rate_a }}%
                  </span>
                </div>
                <p class="mt-1 text-[11px] text-muted-foreground">
                  平均耗时 {{ active.avg_latency_b }} ms
                </p>
              </div>
              <div
                class="rounded-2xl border border-border bg-surface-subtle p-4 text-xs text-muted-foreground sm:col-span-2"
              >
                评测集：<strong class="text-foreground">{{ active.dataset_name }}</strong> · 完成于
                {{ formatRelativeTime(active.finished_at || active.created_at) }}
                <span v-if="datasets.length" class="ml-2"
                  >（共 {{ datasets.length }} 个评测集）</span
                >
              </div>
            </div>

            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20 lg:col-span-6"
            >
              <h2 class="mb-2 text-sm font-semibold">五维能力雷达</h2>
              <BaseEChart :option="radarOption" height="270px" />
            </div>
          </div>

          <!-- A/B Cases -->
          <div class="space-y-3">
            <h2 class="text-sm font-semibold">A/B 样本对比明细</h2>
            <div
              v-for="c in active.cases"
              :key="c.id"
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="rounded-full bg-surface-pill px-2.5 py-0.5 text-[11px] font-medium">
                  {{ c.category }}
                </span>
                <span class="text-xs text-muted-foreground">{{ c.rationale }}</span>
              </div>
              <p class="mt-2.5 text-sm font-semibold">{{ c.input }}</p>
              <div class="mt-3 grid gap-3 md:grid-cols-2">
                <div class="rounded-xl border border-border/70 bg-surface-subtle p-3.5 text-xs">
                  <div class="mb-1.5 flex justify-between">
                    <span class="text-muted-foreground">{{ active.baseline_label }}</span>
                    <span class="font-mono font-semibold">{{ c.score_a }} 分</span>
                  </div>
                  <p class="leading-relaxed text-foreground/85">{{ c.output_a }}</p>
                </div>
                <div class="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-3.5 text-xs">
                  <div class="mb-1.5 flex justify-between">
                    <span class="font-medium text-emerald-700 dark:text-emerald-400">
                      {{ active.candidate_label }}
                    </span>
                    <span class="font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                      {{ c.score_b }} 分
                    </span>
                  </div>
                  <p class="leading-relaxed text-foreground">{{ c.output_b }}</p>
                </div>
              </div>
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
                ? `当前已有 ${datasets.length} 个评测集，可直接发起一次 A/B 量化评测。`
                : '先创建黄金评测集，或直接使用内置基准样本发起一次 A/B 对比评测。'
            }}
          </p>
          <div class="mt-5 flex flex-wrap justify-center gap-2">
            <Button
              variant="outline"
              size="sm"
              class="rounded-full px-4 text-xs"
              @click="openDatasetDialog"
            >
              <Plus class="size-3.5" />
              新建评测集
            </Button>
            <Button size="sm" class="rounded-full px-4 text-xs" @click="openRunDialog">
              <Play class="size-3.5" />
              发起首次 A/B 评测
            </Button>
          </div>
        </div>
      </Transition>
    </div>

    <!-- Create Dataset Dialog -->
    <Dialog v-model:open="datasetDialogOpen">
      <DialogContent class="max-h-[85vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle class="text-sm">新建评测集</DialogTitle>
          <DialogDescription class="text-xs">
            维护标准问答样本与期望答案，用于量化回归评测。
          </DialogDescription>
        </DialogHeader>
        <div class="space-y-3 py-2">
          <Input
            v-model="dsName"
            placeholder="评测集名称（如：差旅制度回归集）"
            class="h-9 text-sm"
          />
          <Input v-model="dsDescription" placeholder="评测集说明（可选）" class="h-9 text-xs" />
          <div class="space-y-2.5 pt-1">
            <div class="flex items-center justify-between text-xs">
              <span class="font-medium">评测样本（{{ dsCases.length }} 条）</span>
              <Button variant="ghost" size="xs" class="text-xs" @click="addCaseRow">
                <Plus class="size-3.5" />
                添加样本
              </Button>
            </div>
            <TransitionGroup name="list" tag="div" class="space-y-2.5">
              <div
                v-for="(item, idx) in dsCases"
                :key="idx"
                class="space-y-2 rounded-xl border border-border bg-surface-subtle p-3"
              >
                <div class="flex items-center gap-2">
                  <Input
                    v-model="item.category"
                    placeholder="分类"
                    class="h-8 w-28 bg-background text-xs"
                  />
                  <span class="flex-1 text-[11px] text-muted-foreground">样本 #{{ idx + 1 }}</span>
                  <Button
                    v-if="dsCases.length > 1"
                    variant="ghost"
                    size="icon-xs"
                    aria-label="移除样本"
                    @click="removeCaseRow(idx)"
                  >
                    <X class="size-3.5" />
                  </Button>
                </div>
                <Input
                  v-model="item.input"
                  placeholder="测试问题输入"
                  class="h-8 bg-background text-xs"
                />
                <Textarea
                  v-model="item.expected"
                  rows="2"
                  placeholder="期望参考答案或判定要点"
                  class="bg-background text-xs"
                />
              </div>
            </TransitionGroup>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" size="sm" @click="datasetDialogOpen = false">取消</Button>
          <Button
            size="sm"
            class="rounded-full"
            :disabled="!dsName.trim() || creatingDataset"
            @click="submitDataset"
          >
            {{ creatingDataset ? '创建中...' : '保存评测集' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- Create Eval Run Dialog -->
    <Dialog v-model:open="runDialogOpen">
      <DialogContent class="sm:max-w-md">
        <DialogHeader>
          <DialogTitle class="text-sm">发起 A/B 评测</DialogTitle>
          <DialogDescription class="text-xs">
            选择评测集与可选提示词版本，系统将调用当前在线模型完成双侧回答与裁判打分。
          </DialogDescription>
        </DialogHeader>
        <div class="space-y-3 py-2 text-xs">
          <div class="space-y-1">
            <label class="font-medium">评测任务名称</label>
            <Input v-model="runName" placeholder="如：制度问答 v2 对比" class="h-9 text-xs" />
          </div>
          <div class="space-y-1">
            <label class="font-medium">评测集</label>
            <Select v-model="runDatasetSelect">
              <SelectTrigger class="h-9 w-full bg-background text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="DEFAULT_SELECT_VALUE">内置基准样本</SelectItem>
                <SelectItem v-for="ds in datasets" :key="ds.id" :value="ds.id">
                  {{ ds.name }}（{{ ds.case_count }} 条）
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="grid gap-3 sm:grid-cols-2">
            <div class="space-y-1">
              <label class="font-medium">基线标签</label>
              <Input v-model="runBaselineLabel" class="h-9 text-xs" />
            </div>
            <div class="space-y-1">
              <label class="font-medium">候选标签</label>
              <Input v-model="runCandidateLabel" class="h-9 text-xs" />
            </div>
          </div>
          <div v-if="prompts.length" class="grid gap-3 sm:grid-cols-2">
            <div class="space-y-1">
              <label class="font-medium text-muted-foreground">基线提示词（可选）</label>
              <Select v-model="runBaselinePromptSelect">
                <SelectTrigger class="h-9 w-full bg-background text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="DEFAULT_SELECT_VALUE">默认系统策略</SelectItem>
                  <SelectItem v-for="p in prompts" :key="p.id" :value="p.id">
                    {{ p.name }}
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div class="space-y-1">
              <label class="font-medium text-muted-foreground">候选提示词（可选）</label>
              <Select v-model="runCandidatePromptSelect">
                <SelectTrigger class="h-9 w-full bg-background text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="DEFAULT_SELECT_VALUE">增强精排策略</SelectItem>
                  <SelectItem v-for="p in prompts" :key="p.id" :value="p.id">
                    {{ p.name }}
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" size="sm" @click="runDialogOpen = false">取消</Button>
          <Button
            size="sm"
            class="rounded-full"
            :disabled="!runName.trim() || triggering"
            @click="submitEvalRun"
          >
            {{ triggering ? '评测运行中...' : '开始评测' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除评测记录"
      :message="`确定删除「${deleteTarget?.name || ''}」？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDeleteRun"
      @cancel="cancelDeleteRun"
    />
  </div>
</template>
