<script setup lang="ts">
import { computed, ref } from 'vue'
import { useUsageStatsQuery } from '@/queries/audit'
import { useThemeStore } from '@/stores/theme'
import { formatCompactNumber, formatRelativeTime } from '@/utils/format'
import BaseEChart from '@/components/charts/BaseEChart.vue'

const theme = useThemeStore()
const days = ref<7 | 14>(14)
const statsQuery = useUsageStatsQuery(days, true)

const stats = computed(() => statsQuery.data.value)
const daily = computed(() => stats.value?.daily ?? [])
const dates = computed(() => daily.value.map((d) => d.date))

const tokenScale = computed(() => {
  const maxVal = Math.max(
    0,
    ...daily.value.map((d) => Math.max(d.input_tokens, d.output_tokens)),
    ...(stats.value?.by_model ?? []).map((m) => m.tokens),
  )
  if (maxVal >= 1_000_000) return { divisor: 1_000_000, unit: 'M', digits: 2 }
  if (maxVal >= 1_000) return { divisor: 1_000, unit: 'K', digits: 1 }
  return { divisor: 1, unit: '', digits: 0 }
})

const tokenOption = computed(() => {
  const dark = theme.isDark
  const primary = dark ? '#F4F4F2' : '#141413'
  const secondary = '#8C8C88'
  const grid = dark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const label = dark ? '#A1A19D' : '#6B6B67'
  const { divisor, unit, digits } = tokenScale.value
  return {
    tooltip: { trigger: 'axis' },
    legend: { right: 8, top: 0, textStyle: { color: label, fontSize: 11 } },
    grid: { left: 52, right: 16, top: 36, bottom: 26 },
    xAxis: {
      type: 'category',
      data: dates.value,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: label, fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: label, fontSize: 11, formatter: unit ? `{value}${unit}` : '{value}' },
      splitLine: { lineStyle: { color: grid } },
    },
    series: [
      {
        name: '输入 Token',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 5,
        lineStyle: { color: primary, width: 2 },
        itemStyle: { color: primary },
        areaStyle: { color: dark ? 'rgba(244,244,242,0.08)' : 'rgba(20,20,19,0.05)' },
        data: daily.value.map((d) => Number((d.input_tokens / divisor).toFixed(digits))),
      },
      {
        name: '输出 Token',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 4,
        lineStyle: { color: secondary, width: 1.5, type: 'dashed' },
        itemStyle: { color: secondary },
        data: daily.value.map((d) => Number((d.output_tokens / divisor).toFixed(digits))),
      },
    ],
  }
})

const donutOption = computed(() => {
  const dark = theme.isDark
  const palette = dark
    ? ['#F4F4F2', '#A8A8A4', '#70706C', '#484845']
    : ['#141413', '#4E4E4A', '#878782', '#C5C5BF']
  const label = dark ? '#A1A19D' : '#6B6B67'
  const { divisor, unit, digits } = tokenScale.value
  const models = (stats.value?.by_model ?? []).map((m) => ({
    name: m.name,
    value: Number((m.tokens / divisor).toFixed(digits)),
  }))
  return {
    tooltip: { trigger: 'item', formatter: unit ? `{b}: {c}${unit} ({d}%)` : '{b}: {c} ({d}%)' },
    legend: { bottom: 0, itemWidth: 12, itemHeight: 10, textStyle: { color: label, fontSize: 11 } },
    color: palette,
    series: [
      {
        type: 'pie',
        radius: ['52%', '74%'],
        center: ['50%', '43%'],
        label: { show: false },
        data: models,
      },
    ],
  }
})

const latencyOption = computed(() => {
  const dark = theme.isDark
  const bar = dark ? '#F4F4F2' : '#141413'
  const line = dark ? '#8C8C88' : '#73736F'
  const grid = dark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const label = dark ? '#A1A19D' : '#6B6B67'
  return {
    tooltip: { trigger: 'axis' },
    legend: { right: 8, top: 0, textStyle: { color: label, fontSize: 11 } },
    grid: { left: 56, right: 16, top: 36, bottom: 26 },
    xAxis: {
      type: 'category',
      data: dates.value,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: label, fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: label, fontSize: 11, formatter: '{value}ms' },
      splitLine: { lineStyle: { color: grid } },
    },
    series: [
      {
        name: 'TTFT',
        type: 'bar',
        barMaxWidth: 16,
        itemStyle: { color: bar, borderRadius: [4, 4, 0, 0] },
        data: daily.value.map((d) => d.ttft_ms),
      },
      {
        name: 'P95 总耗时',
        type: 'line',
        smooth: true,
        lineStyle: { color: line, width: 1.8 },
        itemStyle: { color: line },
        data: daily.value.map((d) => d.p95_ms),
      },
    ],
  }
})

const kpiTokens = computed(() => formatCompactNumber(stats.value?.total_tokens ?? 0))
const kpiRequests = computed(() => (stats.value?.total_requests ?? 0).toLocaleString('zh-CN'))
const kpiTtft = computed(() => String(stats.value?.avg_ttft_ms ?? 0))
const kpiCost = computed(() => {
  const c = stats.value?.total_cost_usd ?? 0
  return `$${c > 0 && c < 0.01 ? c.toFixed(4) : c.toFixed(2)}`
})
const byUser = computed(() => stats.value?.by_user ?? [])
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight text-foreground">用量与配额</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            Token 消耗趋势、模型分布与响应延迟实时监控
          </p>
        </div>
        <div class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
          <button
            class="cursor-pointer rounded-full px-3 py-1 text-xs transition-all duration-200 active:scale-[0.97]"
            :class="
              days === 7
                ? 'bg-background font-medium text-foreground shadow-xs'
                : 'text-muted-foreground hover:text-foreground'
            "
            @click="days = 7"
          >
            近 7 天
          </button>
          <button
            class="cursor-pointer rounded-full px-3 py-1 text-xs transition-all duration-200 active:scale-[0.97]"
            :class="
              days === 14
                ? 'bg-background font-medium text-foreground shadow-xs'
                : 'text-muted-foreground hover:text-foreground'
            "
            @click="days = 14"
          >
            近 14 天
          </button>
        </div>
      </div>

      <!-- KPIs -->
      <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div
          class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
        >
          <p class="text-xs text-muted-foreground">总消耗 Token</p>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">{{ kpiTokens }}</p>
        </div>
        <div
          class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
        >
          <p class="text-xs text-muted-foreground">累计调用次数</p>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">{{ kpiRequests }}</p>
        </div>
        <div
          class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
        >
          <p class="text-xs text-muted-foreground">平均首字延迟 (TTFT)</p>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
            {{ kpiTtft }} <span class="text-sm font-normal text-muted-foreground">ms</span>
          </p>
        </div>
        <div
          class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
        >
          <p class="text-xs text-muted-foreground">估算费用</p>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">{{ kpiCost }}</p>
        </div>
      </div>

      <!-- Charts Row -->
      <div class="grid gap-4 lg:grid-cols-3">
        <div
          class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20 lg:col-span-2"
        >
          <h2 class="mb-2 text-sm font-semibold">Token 消耗趋势</h2>
          <BaseEChart :option="tokenOption" height="270px" />
        </div>
        <div
          class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20"
        >
          <h2 class="mb-2 text-sm font-semibold">
            模型用量分布{{ tokenScale.unit ? ` (${tokenScale.unit})` : '' }}
          </h2>
          <BaseEChart :option="donutOption" height="270px" />
        </div>
      </div>

      <div
        class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20"
      >
        <h2 class="mb-2 text-sm font-semibold">首字延迟与 P95 总耗时趋势</h2>
        <BaseEChart :option="latencyOption" height="240px" />
      </div>

      <!-- Per-user Table -->
      <div class="overflow-hidden rounded-2xl border border-border bg-card">
        <div class="border-b border-border px-5 py-3.5">
          <h2 class="text-sm font-semibold">成员调用明细</h2>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full text-left text-[13px]">
            <thead
              class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
            >
              <tr>
                <th class="px-5 py-2.5">成员</th>
                <th class="px-5 py-2.5">部门</th>
                <th class="px-5 py-2.5 text-right">近 {{ days }} 日 Token</th>
                <th class="px-5 py-2.5 text-right">最近活跃</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border/70">
              <tr
                v-for="u in byUser"
                :key="u.username"
                class="transition-colors duration-150 hover:bg-surface-subtle"
              >
                <td class="px-5 py-3 font-medium">{{ u.display_name || u.username }}</td>
                <td class="px-5 py-3 text-xs text-muted-foreground">
                  {{ u.department || '默认部门' }}
                </td>
                <td class="px-5 py-3 text-right font-mono text-xs tabular-nums">
                  {{ formatCompactNumber(u.total_tokens) }}
                </td>
                <td class="px-5 py-3 text-right text-xs text-muted-foreground">
                  {{ formatRelativeTime(u.last_active_at) }}
                </td>
              </tr>
              <tr v-if="!byUser.length">
                <td colspan="4" class="py-8 text-center text-xs text-muted-foreground">
                  暂无调用明细数据
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>
