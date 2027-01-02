<script setup lang="ts">
import { computed, ref } from 'vue'
import { Database, Shield, TrendingDown, TrendingUp } from '@lucide/vue'
import type { EChartsCoreOption } from 'echarts/core'
import { useProfileUsageQuery } from '@/queries/profile'
import { useThemeStore } from '@/stores/theme'
import type { ProfileOverview, ProfileQuotaItem } from '@/types'
import { formatCompactNumber } from '@/utils/format'
import BaseEChart from '@/components/charts/BaseEChart.vue'
import { Badge } from '@/components/ui/badge'
import { Progress } from '@/components/ui/progress'

const props = defineProps<{
  overview: ProfileOverview | null
}>()

const theme = useThemeStore()
const days = ref(30)
const usageQuery = useProfileUsageQuery(days, true)

const WINDOW_OPTIONS = [
  { value: 7, label: '近 7 天' },
  { value: 14, label: '近 14 天' },
  { value: 30, label: '近 30 天' },
  { value: 90, label: '近 90 天' },
]

function setDays(val: number) {
  days.value = val
}

const usage = computed(() => usageQuery.data.value ?? null)
const summary = computed(() => usage.value?.summary ?? null)

const deltaPct = computed(() => summary.value?.delta_tokens_pct ?? null)

const quotaRows = computed<
  Array<{ key: string; title: string; subtitle: string; item: ProfileQuotaItem | null }>
>(() => {
  const q = props.overview?.quota
  return [
    {
      key: 'personal',
      title: '个人月度配额',
      subtitle: q?.personal.quota_enforce ? '超额硬限流已开启' : '软提醒 / 按空间上限约束',
      item: q?.personal ?? null,
    },
    {
      key: 'department',
      title: `部门配额 · ${q?.department.department || '默认部门'}`,
      subtitle: q?.department.monthly_token_quota
        ? q.department.quota_enforce
          ? '部门级硬限流已开启'
          : '部门级软预警'
        : '未单独设置部门配额上限',
      item: q?.department ?? null,
    },
    {
      key: 'workspace',
      title: `工作空间 · ${q?.workspace.workspace_name || '默认企业空间'}`,
      subtitle: q?.workspace.quota_enforce ? '空间硬限流已开启' : '全空间近 30 天汇总用量',
      item: q?.workspace ?? null,
    },
  ]
})

function quotaBarClass(status?: string): string {
  if (status === 'exceeded') return 'bg-destructive'
  if (status === 'warning') return 'bg-amber-500'
  return 'bg-primary'
}

function quotaStatusBadge(status?: string): { text: string; cls: string } {
  if (status === 'exceeded') return { text: '已超限', cls: 'bg-destructive/10 text-destructive' }
  if (status === 'warning')
    return { text: '接近上限', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  if (status === 'unlimited') return { text: '不限额', cls: 'bg-muted text-muted-foreground' }
  return { text: '正常', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
}

const KB_ROLE_LABELS: Record<string, { label: string; cls: string }> = {
  super_admin: { label: '超管全权', cls: 'bg-foreground text-background' },
  owner: { label: '所有者', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' },
  editor: { label: '可编辑', cls: 'bg-sky-500/10 text-sky-700 dark:text-sky-400' },
  viewer: { label: '仅查看', cls: 'bg-muted text-muted-foreground' },
  department: { label: '部门可见', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' },
  public: { label: '全员公共', cls: 'bg-muted text-muted-foreground' },
}

function kbRoleMeta(role: string) {
  return KB_ROLE_LABELS[role] ?? { label: role, cls: 'bg-muted text-muted-foreground' }
}

const trendOption = computed<EChartsCoreOption>(() => {
  const isDark = theme.isDark
  const primary = isDark ? '#F4F4F2' : '#141413'
  const secondary = isDark ? '#A8A8A4' : '#4E4E4A'
  const axisText = isDark ? '#A1A19D' : '#6B6B67'
  const gridLine = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const areaFill = isDark ? 'rgba(244,244,242,0.08)' : 'rgba(20,20,19,0.05)'

  const daily = usage.value?.daily ?? []
  const labels = daily.map((d) => d.date.slice(5))
  const promptData = daily.map((d) => d.prompt_tokens)
  const completionData = daily.map((d) => d.completion_tokens)

  return {
    tooltip: { trigger: 'axis' },
    legend: {
      bottom: 0,
      textStyle: { color: axisText, fontSize: 11 },
      itemWidth: 12,
      itemHeight: 8,
    },
    grid: { top: 16, left: 48, right: 16, bottom: 34 },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: labels,
      axisLine: { lineStyle: { color: gridLine } },
      axisLabel: { color: axisText, fontSize: 10 },
    },
    yAxis: {
      type: 'value',
      axisLabel: {
        color: axisText,
        fontSize: 10,
        formatter: (v: number) => formatCompactNumber(v),
      },
      splitLine: { lineStyle: { color: gridLine } },
    },
    series: [
      {
        name: '输入 Token',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: promptData,
        lineStyle: { color: primary, width: 2 },
        itemStyle: { color: primary },
        areaStyle: { color: areaFill },
      },
      {
        name: '输出 Token',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: completionData,
        lineStyle: { color: secondary, width: 1.5, type: 'dashed' },
        itemStyle: { color: secondary },
      },
    ],
  }
})

const modelOption = computed<EChartsCoreOption>(() => {
  const isDark = theme.isDark
  const palette = isDark
    ? ['#F4F4F2', '#A8A8A4', '#70706C', '#484845', '#2F2F2D']
    : ['#141413', '#4E4E4A', '#878782', '#C5C5BF', '#E0E0DC']
  const axisText = isDark ? '#A1A19D' : '#6B6B67'
  const items = (usage.value?.by_model ?? []).slice(0, 5)

  return {
    color: palette,
    tooltip: {
      trigger: 'item',
      formatter: (p: { name?: string; value?: number; percent?: number }) =>
        `${p.name || ''}: ${formatCompactNumber(Number(p.value || 0))} (${p.percent ?? 0}%)`,
    },
    legend: {
      bottom: 0,
      textStyle: { color: axisText, fontSize: 11 },
      itemWidth: 10,
      itemHeight: 10,
    },
    series: [
      {
        name: '模型分布',
        type: 'pie',
        radius: ['52%', '74%'],
        center: ['50%', '43%'],
        label: { show: false },
        data: items.map((m) => ({ name: m.model, value: m.total_tokens })),
      },
    ],
  }
})

const hasUsageData = computed(() => (summary.value?.requests ?? 0) > 0)
const permissionGroups = computed(() => props.overview?.permission_groups ?? [])
const knowledgeBases = computed(() => props.overview?.knowledge_bases ?? [])
</script>

<template>
  <div class="space-y-5">
    <!-- Time Window Bar -->
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 class="text-sm font-semibold">个人用量统计</h2>
        <p class="text-[11.5px] text-muted-foreground">
          按你本人账号归集的大模型调用与 Token 消耗。
        </p>
      </div>
      <div
        class="flex items-center gap-1 rounded-full border border-border bg-surface-subtle p-0.5"
      >
        <button
          v-for="opt in WINDOW_OPTIONS"
          :key="opt.value"
          type="button"
          class="rounded-full px-3 py-1 text-[11px] font-medium transition-all"
          :class="
            days === opt.value
              ? 'bg-primary text-primary-foreground'
              : 'text-muted-foreground hover:text-foreground'
          "
          @click="setDays(opt.value)"
        >
          {{ opt.label }}
        </button>
      </div>
    </div>

    <!-- KPI Cards -->
    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div class="rounded-2xl border border-border bg-card p-4">
        <p class="text-[11.5px] text-muted-foreground">Token 总消耗</p>
        <p class="mt-1.5 text-2xl font-bold tracking-tight tabular-nums">
          {{ formatCompactNumber(summary?.total_tokens ?? 0) }}
        </p>
        <p class="mt-1 flex items-center gap-1 text-[11px] text-muted-foreground tabular-nums">
          <template v-if="deltaPct !== null">
            <TrendingUp v-if="deltaPct >= 0" class="size-3 text-amber-500" />
            <TrendingDown v-else class="size-3 text-emerald-500" />
            <span>环比 {{ deltaPct >= 0 ? '+' : '' }}{{ deltaPct }}%</span>
          </template>
          <span v-else>对比上一周期暂无基线</span>
        </p>
      </div>

      <div class="rounded-2xl border border-border bg-card p-4">
        <p class="text-[11.5px] text-muted-foreground">请求次数</p>
        <p class="mt-1.5 text-2xl font-bold tracking-tight tabular-nums">
          {{ formatCompactNumber(summary?.requests ?? 0) }}
        </p>
        <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
          错误率 {{ summary?.error_rate ?? 0 }}%
        </p>
      </div>

      <div class="rounded-2xl border border-border bg-card p-4">
        <p class="text-[11.5px] text-muted-foreground">估算费用</p>
        <p class="mt-1.5 text-2xl font-bold tracking-tight tabular-nums">
          ${{ (summary?.cost_usd ?? 0).toFixed(4) }}
        </p>
        <p class="mt-1 text-[11px] text-muted-foreground">基于当前模型定价目录</p>
      </div>

      <div class="rounded-2xl border border-border bg-card p-4">
        <p class="text-[11.5px] text-muted-foreground">平均总耗时</p>
        <p class="mt-1.5 text-2xl font-bold tracking-tight tabular-nums">
          {{ summary?.avg_latency_ms ?? 0 }}ms
        </p>
        <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
          平均首字 {{ summary?.avg_ttft_ms ?? 0 }}ms
        </p>
      </div>
    </div>

    <!-- 3-Tier Quota Bars -->
    <div class="space-y-4 rounded-2xl border border-border bg-card p-5">
      <div>
        <h3 class="text-sm font-semibold">三层配额使用情况（近 30 天）</h3>
        <p class="mt-0.5 text-[11.5px] text-muted-foreground">
          配额按「个人 / 部门 / 工作空间」三层联动管控，达到 80% 预警、100% 触发限流策略。
        </p>
      </div>

      <div class="space-y-3.5 border-t border-border/60 pt-3.5">
        <div v-for="row in quotaRows" :key="row.key" class="space-y-1.5">
          <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div class="min-w-0">
              <span class="font-medium">{{ row.title }}</span>
              <span class="ml-2 text-[11px] text-muted-foreground">{{ row.subtitle }}</span>
            </div>
            <div class="flex items-center gap-2 tabular-nums">
              <span class="text-[11.5px] text-muted-foreground">
                {{ formatCompactNumber(row.item?.used_tokens_30d ?? 0) }}
                <template v-if="row.item?.monthly_token_quota">
                  / {{ formatCompactNumber(row.item.monthly_token_quota) }} ({{
                    row.item.percent ?? 0
                  }}%)
                </template>
                <template v-else> / 无硬上限</template>
              </span>
              <span
                class="rounded-full px-2 py-0.5 text-[10px] font-medium"
                :class="quotaStatusBadge(row.item?.status).cls"
              >
                {{ quotaStatusBadge(row.item?.status).text }}
              </span>
            </div>
          </div>
          <Progress
            :model-value="row.item?.percent ?? 0"
            class="h-1.5"
            :indicator-class="quotaBarClass(row.item?.status)"
          />
        </div>
      </div>
    </div>

    <!-- Monochrome ECharts Dual Grid -->
    <div class="grid gap-4 lg:grid-cols-12">
      <div class="rounded-2xl border border-border bg-card p-5 lg:col-span-8">
        <h3 class="text-sm font-semibold">每日 Token 消耗趋势</h3>
        <p class="mt-0.5 text-[11.5px] text-muted-foreground">
          输入 Token（实线）与输出 Token（虚线）
        </p>
        <div class="mt-3">
          <BaseEChart v-if="hasUsageData" :option="trendOption" height="230px" />
          <div
            v-else
            class="flex h-[230px] items-center justify-center rounded-xl border border-dashed border-border text-xs text-muted-foreground"
          >
            当前时间窗内暂无个人调用数据
          </div>
        </div>
      </div>

      <div class="rounded-2xl border border-border bg-card p-5 lg:col-span-4">
        <h3 class="text-sm font-semibold">模型调用分布</h3>
        <p class="mt-0.5 text-[11.5px] text-muted-foreground">Top 5 模型 Token 占比</p>
        <div class="mt-3">
          <BaseEChart
            v-if="(usage?.by_model?.length ?? 0) > 0"
            :option="modelOption"
            height="230px"
          />
          <div
            v-else
            class="flex h-[230px] items-center justify-center rounded-xl border border-dashed border-border text-xs text-muted-foreground"
          >
            暂无模型使用分布
          </div>
        </div>
      </div>
    </div>

    <!-- Permissions & Accessible Knowledge Bases -->
    <div class="grid gap-4 lg:grid-cols-2">
      <div class="space-y-3 rounded-2xl border border-border bg-card p-5">
        <div class="flex items-center justify-between gap-2">
          <h3 class="flex items-center gap-2 text-sm font-semibold">
            <Shield class="size-4" />
            我的 RBAC 权限清单
          </h3>
          <Badge v-if="overview?.is_all_permissions" class="rounded-full text-[10.5px]">
            超级管理员全权限
          </Badge>
        </div>

        <div
          v-if="!permissionGroups.length"
          class="rounded-xl border border-dashed border-border py-6 text-center text-xs text-muted-foreground"
        >
          普通成员基础权限（可使用智能问答、提示词、个人中心与个人 API 密钥）
        </div>
        <div v-else class="max-h-[260px] space-y-3 overflow-y-auto pr-1">
          <div v-for="grp in permissionGroups" :key="grp.group" class="space-y-1.5">
            <p class="text-[11px] font-medium text-muted-foreground">{{ grp.label }}</p>
            <div class="flex flex-wrap gap-1.5">
              <Badge
                v-for="p in grp.perms"
                :key="p.key"
                variant="secondary"
                class="rounded-full text-[10.5px] font-normal"
              >
                {{ p.label }}
              </Badge>
            </div>
          </div>
        </div>
      </div>

      <div class="space-y-3 rounded-2xl border border-border bg-card p-5">
        <div class="flex items-center justify-between gap-2">
          <h3 class="flex items-center gap-2 text-sm font-semibold">
            <Database class="size-4" />
            可访问的知识库
          </h3>
          <span class="font-mono text-[11px] text-muted-foreground tabular-nums">
            共 {{ knowledgeBases.length }} 个
          </span>
        </div>

        <div
          v-if="!knowledgeBases.length"
          class="rounded-xl border border-dashed border-border py-6 text-center text-xs text-muted-foreground"
        >
          暂未关联任何可访问知识库
        </div>
        <div v-else class="max-h-[260px] space-y-2 overflow-y-auto pr-1">
          <div
            v-for="kb in knowledgeBases"
            :key="kb.kb_id"
            class="flex items-center justify-between gap-2 rounded-xl border border-border/70 bg-surface-subtle px-3 py-2 text-xs"
          >
            <div class="min-w-0">
              <p class="truncate font-medium">{{ kb.kb_name }}</p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
                文档 {{ kb.doc_count }} 篇
              </p>
            </div>
            <span
              class="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium"
              :class="kbRoleMeta(kb.role).cls"
            >
              {{ kbRoleMeta(kb.role).label }}
            </span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
