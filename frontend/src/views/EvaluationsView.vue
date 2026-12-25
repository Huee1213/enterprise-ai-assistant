<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Play } from '@lucide/vue'
import { createEvalRun } from '@/api/evals'
import { useEvalDatasetsQuery, useEvalRunsQuery, useInvalidateEvals } from '@/queries/evals'
import { useThemeStore } from '@/stores/theme'
import { formatRelativeTime } from '@/utils/format'
import BaseEChart from '@/components/charts/BaseEChart.vue'
import { Button } from '@/components/ui/button'

const theme = useThemeStore()
const runsQuery = useEvalRunsQuery(true)
const datasetsQuery = useEvalDatasetsQuery(true)
const invalidateEvals = useInvalidateEvals()

const selectedId = ref('')
const triggering = ref(false)

const runs = computed(() => runsQuery.data.value ?? [])
const datasets = computed(() => datasetsQuery.data.value ?? [])
const active = computed(() => runs.value.find((e) => e.id === selectedId.value) ?? runs.value[0])

watch(
  runs,
  (list) => {
    if (list.length && (!selectedId.value || !list.some((r) => r.id === selectedId.value))) {
      selectedId.value = list[0].id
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

async function triggerEval() {
  if (triggering.value) return
  const ds = datasets.value[0]
  if (!ds) {
    toast.info('暂无可用黄金评测集')
    return
  }
  triggering.value = true
  try {
    const created = await createEvalRun({
      name: `${ds.name.slice(0, 10)} 回归评测`,
      dataset_id: ds.id,
      dataset_name: ds.name,
      baseline_label: 'v1 · 基线模型',
      candidate_label: 'v2 · 精排候选',
    })
    await invalidateEvals()
    selectedId.value = created.id
    toast.success(`已发起并完成评测「${created.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '发起评测失败')
  } finally {
    triggering.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div v-if="active" class="mx-auto max-w-6xl space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">评测中心</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            基于黄金评测集量化对比不同 Prompt 版本与检索策略
          </p>
        </div>
        <Button
          size="sm"
          class="rounded-full px-4 text-xs"
          :disabled="triggering"
          @click="triggerEval"
        >
          <Play class="size-3.5" />
          {{ triggering ? '评测运行中...' : '发起新 A/B 评测' }}
        </Button>
      </div>

      <div class="flex flex-wrap gap-2">
        <button
          v-for="ev in runs"
          :key="ev.id"
          class="rounded-full border px-3.5 py-1.5 text-xs transition-colors"
          :class="
            selectedId === ev.id
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-card text-muted-foreground hover:bg-accent'
          "
          @click="selectedId = ev.id"
        >
          {{ ev.name }}
        </button>
      </div>

      <!-- Summary Cards + Radar -->
      <div class="grid gap-4 lg:grid-cols-12">
        <div class="grid gap-4 sm:grid-cols-2 lg:col-span-6 lg:content-start">
          <div class="rounded-2xl border border-border bg-card p-5">
            <p class="text-xs text-muted-foreground">基线 · {{ active.baseline_label }}</p>
            <p class="mt-2 text-3xl font-bold tabular-nums">{{ active.pass_rate_a }}%</p>
            <p class="mt-1 text-[11px] text-muted-foreground">
              平均耗时 {{ active.avg_latency_a }} ms
            </p>
          </div>
          <div class="rounded-2xl border border-border bg-card p-5">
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
          </div>
        </div>

        <div class="rounded-2xl border border-border bg-card p-5 lg:col-span-6">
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
          class="rounded-2xl border border-border bg-card p-5"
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
    <div v-else class="flex h-full items-center justify-center text-xs text-muted-foreground">
      暂无评测记录
    </div>
  </div>
</template>
