<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  ArrowUpRight,
  Building2,
  Calculator,
  Download,
  KeyRound,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Settings2,
  Trash2,
  TrendingDown,
  TrendingUp,
  Users,
} from '@lucide/vue'
import { consumeTelemetryEvents } from '@/api/audit'
import {
  deleteDepartmentQuota,
  deleteModelPricing,
  exportUsageReportFile,
  type UsageExportScope,
  upsertModelPricing,
} from '@/api/usage'
import {
  useInvalidateUsage,
  useModelPricingQuery,
  useQuotaGovernanceQuery,
  useUsageAnalyticsQuery,
} from '@/queries/usage'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'
import type {
  ApiKeyQuotaItem,
  DepartmentQuotaItem,
  MemberQuotaItem,
  ModelPricingItem,
  TelemetrySSEEvent,
  UsageAnalyticsParams,
  UsageByModelItem,
  UsageByUserItem,
} from '@/types'
import { formatCompactNumber, formatRelativeTime } from '@/utils/format'
import BaseEChart from '@/components/charts/BaseEChart.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import CostRecalculateDialog from '@/components/usage/CostRecalculateDialog.vue'
import DepartmentQuotaDialog from '@/components/usage/DepartmentQuotaDialog.vue'
import ModelPricingDialog, {
  type ModelPricingDraft,
} from '@/components/usage/ModelPricingDialog.vue'
import QuotaQuickEditDialog, {
  type QuotaQuickEditTarget,
} from '@/components/usage/QuotaQuickEditDialog.vue'
import WorkspaceQuotaDialog from '@/components/usage/WorkspaceQuotaDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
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
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const ALL_VALUE = '__all__'
const DAY_OPTIONS: Array<{ label: string; value: number }> = [
  { label: '今日', value: 1 },
  { label: '近 7 天', value: 7 },
  { label: '近 14 天', value: 14 },
  { label: '近 30 天', value: 30 },
  { label: '近 90 天', value: 90 },
]

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const theme = useThemeStore()
const invalidateUsage = useInvalidateUsage()

// ── Permissions ───────────────────────────────────────────────────────────
const canEditWorkspaceOrPricing = computed(() => auth.hasPermission('agent.config'))
const canEditUsersAndDepts = computed(() => auth.hasPermission('users.edit'))
const canEditApiKeys = computed(() => auth.hasPermission('apikeys.manage'))

// ── Tab & Filter State ────────────────────────────────────────────────────
const activeTab = ref<'overview' | 'quotas' | 'pricing'>('overview')
const days = ref<number>(14)
const filterModel = ref<string>(ALL_VALUE)
const filterMode = ref<string>(ALL_VALUE)
const filterSource = ref<'' | 'web' | 'api_key'>('')
const filterDept = ref<string>(ALL_VALUE)

const trendChartMode = ref<'tokens' | 'cost_calls'>('tokens')
const donutDimension = ref<'model' | 'mode' | 'source' | 'department'>('model')

// Member Usage table state (Overview tab)
const overviewUserSearch = ref('')
const overviewUserSort = ref<'tokens' | 'cost' | 'requests' | 'latency'>('tokens')

// Quota tab state
const quotaSubTab = ref<'departments' | 'members' | 'api_keys'>('departments')
const quotaMemberSearch = ref('')
const quotaMemberStatus = ref<'all' | 'warning' | 'exceeded' | 'enforced'>('all')
const quotaKeySearch = ref('')
const quotaKeyStatus = ref<'all' | 'warning' | 'exceeded' | 'limited'>('all')
const selectedMemberIds = ref<string[]>([])

// Pricing tab state
const pricingSearch = ref('')
const pricingSourceFilter = ref<'all' | 'custom' | 'builtin'>('all')

// Dialogs & confirmation state
const wsDialogOpen = ref(false)
const deptDialogOpen = ref(false)
const deptEditTarget = ref<DepartmentQuotaItem | null>(null)
const quickEditOpen = ref(false)
const quickEditTarget = ref<QuotaQuickEditTarget | null>(null)
const pricingDialogOpen = ref(false)
const pricingEditTarget = ref<ModelPricingItem | ModelPricingDraft | null>(null)
const recalcDialogOpen = ref(false)

const confirmOpen = ref(false)
const confirmTitle = ref('')
const confirmMessage = ref('')
const confirmLoading = ref(false)
const pendingDeleteAction = ref<(() => Promise<void>) | null>(null)

const exporting = ref(false)
const refreshing = ref(false)

// SSE real-time hint
const pendingTraceCount = ref(0)
let sseAbort: AbortController | null = null
let unmounted = false

function startSse() {
  if (sseAbort) {
    sseAbort.abort()
    sseAbort = null
  }
  if (unmounted) return
  const controller = new AbortController()
  sseAbort = controller
  void consumeTelemetryEvents((ev: TelemetrySSEEvent) => {
    if (ev.event === 'trace_created') {
      pendingTraceCount.value += 1
    }
  }, controller.signal).catch(() => {
    // Graceful silence in offline/test environments
  })
}

onMounted(() => {
  startSse()
})

onUnmounted(() => {
  unmounted = true
  if (sseAbort) {
    sseAbort.abort()
    sseAbort = null
  }
})

// ── Route Query Sync ──────────────────────────────────────────────────────
function syncTabFromRoute() {
  const t = route.query.tab
  if (t === 'quotas' || t === 'pricing' || t === 'overview') {
    activeTab.value = t
  }
}

watch(
  () => route.query.tab,
  () => syncTabFromRoute(),
  { immediate: true },
)

function handleTabChange(val: string | number) {
  const next = val === 'quotas' || val === 'pricing' ? val : 'overview'
  activeTab.value = next
  const nextQuery: Record<string, string> = {}
  for (const [k, v] of Object.entries(route.query)) {
    if (typeof v === 'string' && v) nextQuery[k] = v
  }
  nextQuery.tab = next
  void router.replace({ query: nextQuery })
}

// ── Queries ───────────────────────────────────────────────────────────────
const analyticsParams = computed<UsageAnalyticsParams>(() => ({
  days: days.value,
  model: filterModel.value === ALL_VALUE ? '' : filterModel.value,
  mode: filterMode.value === ALL_VALUE ? '' : filterMode.value,
  source: filterSource.value,
  department: filterDept.value === ALL_VALUE ? '' : filterDept.value,
}))

const analyticsQuery = useUsageAnalyticsQuery(analyticsParams, true)
const quotasQuery = useQuotaGovernanceQuery(true)
const pricingQuery = useModelPricingQuery(true)

const stats = computed(() => analyticsQuery.data.value)
const quotas = computed(() => quotasQuery.data.value)
const pricing = computed(() => pricingQuery.data.value)

const hasActiveFilters = computed(
  () =>
    filterModel.value !== ALL_VALUE ||
    filterMode.value !== ALL_VALUE ||
    filterSource.value !== '' ||
    filterDept.value !== ALL_VALUE,
)

function resetFilters() {
  filterModel.value = ALL_VALUE
  filterMode.value = ALL_VALUE
  filterSource.value = ''
  filterDept.value = ALL_VALUE
}

function setSourceFilter(src: '' | 'web' | 'api_key') {
  filterSource.value = src
}

function setDays(val: number) {
  days.value = val
}

async function handleRefresh() {
  if (refreshing.value) return
  refreshing.value = true
  pendingTraceCount.value = 0
  try {
    await invalidateUsage()
  } finally {
    refreshing.value = false
  }
}

// ── Formatting Helpers ────────────────────────────────────────────────────
function formatUsd(val?: number | null, precise = false): string {
  const c = val ?? 0
  if (c === 0) return '$0.00'
  if (precise || (c > 0 && c < 0.01)) return `$${c.toFixed(4)}`
  return `$${c.toFixed(2)}`
}

function formatPricePerM(val: number): string {
  if (val === 0) return '$0'
  return val < 0.1 ? `$${val.toFixed(3)}` : `$${val.toFixed(2)}`
}

function formatDelta(val: number | null | undefined): string {
  if (val === null || val === undefined) return ''
  const sign = val > 0 ? '+' : ''
  return `${sign}${val}%`
}

function quotaStatusMeta(status?: string): { label: string; cls: string; barCls: string } {
  if (status === 'exceeded') {
    return {
      label: '已超额',
      cls: 'bg-destructive/10 text-destructive',
      barCls: 'bg-destructive',
    }
  }
  if (status === 'warning') {
    return {
      label: '预警中',
      cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
      barCls: 'bg-amber-500',
    }
  }
  if (status === 'unlimited') {
    return {
      label: '不限额',
      cls: 'bg-muted text-muted-foreground',
      barCls: '',
    }
  }
  return {
    label: '正常',
    cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
    barCls: '',
  }
}

function pricingSourceMeta(source?: string): { label: string; cls: string } {
  if (source === 'custom') {
    return { label: '自定义', cls: 'bg-sky-500/10 text-sky-700 dark:text-sky-400' }
  }
  if (source === 'default') {
    return { label: '默认兜底', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  return { label: '内置', cls: 'bg-surface-pill text-muted-foreground' }
}

function exhaustionText(val: number | null | undefined): string {
  if (val === null || val === undefined) return '暂无触顶风险'
  if (val <= 0) return '已达上限'
  if (val > 365) return '365+ 天'
  return `约 ${val} 天`
}

// ── Charts ────────────────────────────────────────────────────────────────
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

const trendOption = computed(() => {
  const dark = theme.isDark
  const primary = dark ? '#F4F4F2' : '#141413'
  const secondary = '#8C8C88'
  const grid = dark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const label = dark ? '#A1A19D' : '#6B6B67'

  if (trendChartMode.value === 'cost_calls') {
    return {
      tooltip: { trigger: 'axis' },
      legend: { right: 8, top: 0, textStyle: { color: label, fontSize: 11 } },
      grid: { left: 52, right: 48, top: 36, bottom: 26 },
      xAxis: {
        type: 'category',
        data: dates.value,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: label, fontSize: 11 },
      },
      yAxis: [
        {
          type: 'value',
          axisLabel: { color: label, fontSize: 11, formatter: '${value}' },
          splitLine: { lineStyle: { color: grid } },
        },
        {
          type: 'value',
          axisLabel: { color: label, fontSize: 11 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: '估算费用 ($)',
          type: 'bar',
          barMaxWidth: 16,
          itemStyle: { color: primary, borderRadius: [4, 4, 0, 0] },
          data: daily.value.map((d) => Number((d.cost_usd ?? 0).toFixed(4))),
        },
        {
          name: '调用次数',
          type: 'line',
          yAxisIndex: 1,
          smooth: true,
          symbol: 'circle',
          symbolSize: 4,
          lineStyle: { color: secondary, width: 1.8 },
          itemStyle: { color: secondary },
          data: daily.value.map((d) => d.requests),
        },
      ],
    }
  }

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

  let items: Array<{ name: string; value: number }> = []
  if (donutDimension.value === 'mode') {
    items = (stats.value?.by_mode ?? []).map((m) => ({
      name: m.label,
      value: Number((m.tokens / divisor).toFixed(digits)),
    }))
  } else if (donutDimension.value === 'source') {
    items = (stats.value?.by_source ?? []).map((s) => ({
      name: s.label,
      value: Number((s.tokens / divisor).toFixed(digits)),
    }))
  } else if (donutDimension.value === 'department') {
    items = (stats.value?.by_department ?? []).map((d) => ({
      name: d.department,
      value: Number((d.tokens / divisor).toFixed(digits)),
    }))
  } else {
    items = (stats.value?.by_model ?? []).map((m) => ({
      name: m.name,
      value: Number((m.tokens / divisor).toFixed(digits)),
    }))
  }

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
        data: items,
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
        data: daily.value.map((d) => d.p95_ms ?? 0),
      },
    ],
  }
})

const errorOption = computed(() => {
  const dark = theme.isDark
  const bar = dark ? '#70706C' : '#878782'
  const line = dark ? '#F4F4F2' : '#141413'
  const grid = dark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const label = dark ? '#A1A19D' : '#6B6B67'
  return {
    tooltip: { trigger: 'axis' },
    legend: { right: 8, top: 0, textStyle: { color: label, fontSize: 11 } },
    grid: { left: 48, right: 44, top: 36, bottom: 26 },
    xAxis: {
      type: 'category',
      data: dates.value,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: label, fontSize: 11 },
    },
    yAxis: [
      {
        type: 'value',
        axisLabel: { color: label, fontSize: 11 },
        splitLine: { lineStyle: { color: grid } },
      },
      {
        type: 'value',
        min: 0,
        max: 100,
        axisLabel: { color: label, fontSize: 11, formatter: '{value}%' },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '调用次数',
        type: 'bar',
        barMaxWidth: 16,
        itemStyle: { color: bar, borderRadius: [4, 4, 0, 0] },
        data: daily.value.map((d) => d.requests),
      },
      {
        name: '异常率 (%)',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        lineStyle: { color: line, width: 1.8 },
        itemStyle: { color: line },
        data: daily.value.map((d) => d.error_rate ?? 0),
      },
    ],
  }
})

// ── KPI Computed Values ───────────────────────────────────────────────────
const kpiTokens = computed(() => formatCompactNumber(stats.value?.total_tokens ?? 0))
const kpiRequests = computed(() => (stats.value?.total_requests ?? 0).toLocaleString('zh-CN'))
const kpiTtft = computed(() => String(stats.value?.avg_ttft_ms ?? 0))
const kpiCost = computed(() => formatUsd(stats.value?.total_cost_usd ?? 0))
const comparison = computed(() => stats.value?.comparison)

// ── Filtered Lists ────────────────────────────────────────────────────────
const filterModelsList = computed(() => stats.value?.filters_meta?.models ?? [])
const filterModesList = computed(() => stats.value?.filters_meta?.modes ?? [])
const filterDeptsList = computed(() => stats.value?.filters_meta?.departments ?? [])

const overviewUsers = computed<UsageByUserItem[]>(() => {
  const q = overviewUserSearch.value.trim().toLowerCase()
  const base = (stats.value?.by_user ?? []).filter((u) => {
    if (!q) return true
    return (
      u.username.toLowerCase().includes(q) ||
      (u.display_name || '').toLowerCase().includes(q) ||
      (u.department || '').toLowerCase().includes(q)
    )
  })
  return [...base].sort((a, b) => {
    if (overviewUserSort.value === 'cost') return (b.cost_usd ?? 0) - (a.cost_usd ?? 0)
    if (overviewUserSort.value === 'requests') return (b.requests ?? 0) - (a.requests ?? 0)
    if (overviewUserSort.value === 'latency')
      return (b.avg_latency_ms ?? 0) - (a.avg_latency_ms ?? 0)
    return (b.total_tokens ?? 0) - (a.total_tokens ?? 0)
  })
})

const filteredQuotaMembers = computed<MemberQuotaItem[]>(() => {
  const q = quotaMemberSearch.value.trim().toLowerCase()
  return (quotas.value?.members ?? []).filter((m) => {
    if (quotaMemberStatus.value === 'warning' && m.status !== 'warning') return false
    if (quotaMemberStatus.value === 'exceeded' && m.status !== 'exceeded') return false
    if (quotaMemberStatus.value === 'enforced' && !m.quota_enforce) return false
    if (!q) return true
    return (
      m.username.toLowerCase().includes(q) ||
      m.display_name.toLowerCase().includes(q) ||
      m.department.toLowerCase().includes(q)
    )
  })
})

const filteredQuotaApiKeys = computed<ApiKeyQuotaItem[]>(() => {
  const q = quotaKeySearch.value.trim().toLowerCase()
  return (quotas.value?.api_keys ?? []).filter((k) => {
    if (quotaKeyStatus.value === 'warning' && k.quota_status !== 'warning') return false
    if (quotaKeyStatus.value === 'exceeded' && k.quota_status !== 'exceeded') return false
    if (quotaKeyStatus.value === 'limited' && k.monthly_token_quota == null) return false
    if (!q) return true
    return k.name.toLowerCase().includes(q) || k.key_prefix.toLowerCase().includes(q)
  })
})

const filteredPricingItems = computed<ModelPricingItem[]>(() => {
  const q = pricingSearch.value.trim().toLowerCase()
  return (pricing.value?.items ?? []).filter((item) => {
    if (pricingSourceFilter.value === 'custom' && item.source !== 'custom') return false
    if (pricingSourceFilter.value === 'builtin' && item.source !== 'builtin') return false
    if (!q) return true
    return (
      item.model_pattern.toLowerCase().includes(q) ||
      item.display_name.toLowerCase().includes(q) ||
      item.provider.toLowerCase().includes(q)
    )
  })
})

const existingDeptNames = computed(() => (quotas.value?.departments ?? []).map((d) => d.department))

const allVisibleMembersSelected = computed(() => {
  if (!filteredQuotaMembers.value.length) return false
  return filteredQuotaMembers.value.every((m) => selectedMemberIds.value.includes(m.id))
})

function toggleSelectAllMembers(checked: boolean | 'indeterminate') {
  if (checked === true) {
    selectedMemberIds.value = filteredQuotaMembers.value.map((m) => m.id)
  } else {
    selectedMemberIds.value = []
  }
}

function toggleSelectMember(userId: string, checked: boolean | 'indeterminate') {
  if (checked === true) {
    if (!selectedMemberIds.value.includes(userId)) {
      selectedMemberIds.value = [...selectedMemberIds.value, userId]
    }
  } else {
    selectedMemberIds.value = selectedMemberIds.value.filter((id) => id !== userId)
  }
}

// ── Navigation / Drill-down ───────────────────────────────────────────────
function goToLogs(query: Record<string, string>) {
  void router.push({ path: '/logs', query: { tab: 'traces', ...query } })
}

function openErrorLogs() {
  goToLogs({ status: 'error' })
}

function drillUserLogs(username: string) {
  goToLogs({ username })
}

function drillModelLogs(modelName: string) {
  goToLogs({ model: modelName })
}

function drillApiKeyLogs(apiKeyId: string) {
  goToLogs({ api_key_id: apiKeyId })
}

function drillDepartmentOverview(dept: string) {
  filterDept.value = dept
  handleTabChange('overview')
}

function jumpToQuotaTab() {
  handleTabChange('quotas')
}

function focusQuotaStatus(status: 'warning' | 'exceeded' | 'enforced') {
  quotaSubTab.value = 'members'
  quotaMemberStatus.value = status
  quotaKeyStatus.value = status === 'enforced' ? 'limited' : status
}

function resetQuotaFilters() {
  quotaMemberStatus.value = 'all'
  quotaKeyStatus.value = 'all'
  quotaMemberSearch.value = ''
  quotaKeySearch.value = ''
}

// ── Dialog Openers & Mutations ────────────────────────────────────────────
function openWorkspaceQuotaDialog() {
  wsDialogOpen.value = true
}

function openNewDepartmentDialog() {
  deptEditTarget.value = null
  deptDialogOpen.value = true
}

function openEditDepartmentDialog(item: DepartmentQuotaItem) {
  deptEditTarget.value = item
  deptDialogOpen.value = true
}

function openMemberQuickEdit(u: {
  user_id?: string | null
  id?: string
  display_name?: string
  username: string
  monthly_token_quota?: number | null
  quota_enforce?: boolean
}) {
  const id = u.id || u.user_id
  if (!id) return
  quickEditTarget.value = {
    mode: 'member',
    id,
    label: u.display_name || u.username,
    currentQuota: u.monthly_token_quota ?? null,
    currentEnforce: Boolean(u.quota_enforce),
  }
  quickEditOpen.value = true
}

function openBatchMemberQuotaDialog() {
  if (!selectedMemberIds.value.length) return
  quickEditTarget.value = {
    mode: 'member-batch',
    ids: [...selectedMemberIds.value],
    label: `已选 ${selectedMemberIds.value.length} 位成员`,
  }
  quickEditOpen.value = true
}

function openApiKeyQuickEdit(k: ApiKeyQuotaItem) {
  quickEditTarget.value = {
    mode: 'api-key',
    id: k.id,
    label: k.name,
    currentQuota: k.monthly_token_quota ?? null,
  }
  quickEditOpen.value = true
}

function openNewPricingDialog() {
  pricingEditTarget.value = null
  pricingDialogOpen.value = true
}

function openEditPricingDialog(item: ModelPricingItem) {
  pricingEditTarget.value = item
  pricingDialogOpen.value = true
}

function openModelCostEdit(m: UsageByModelItem) {
  pricingEditTarget.value = {
    model_pattern: m.name,
    display_name: m.name,
    input_price_per_m: m.input_price_per_m ?? 0,
    output_price_per_m: m.output_price_per_m ?? 0,
    enabled: true,
  }
  pricingDialogOpen.value = true
}

function openRecalculateDialog() {
  recalcDialogOpen.value = true
}

async function handleTogglePricingEnabled(item: ModelPricingItem, nextVal: boolean) {
  if (!canEditWorkspaceOrPricing.value || !item.rule_id) return
  try {
    await upsertModelPricing({
      model_pattern: item.model_pattern,
      display_name: item.display_name,
      provider: item.provider,
      input_price_per_m: item.input_price_per_m,
      output_price_per_m: item.output_price_per_m,
      enabled: nextVal,
    })
    toast.success(`${nextVal ? '已启用' : '已停用'}模型「${item.model_pattern}」覆盖规则`)
    await invalidateUsage()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新规则状态失败')
  }
}

function requestDeleteDepartmentPolicy(item: DepartmentQuotaItem) {
  confirmTitle.value = '移除部门配额策略'
  confirmMessage.value = `确定移除部门「${item.department}」的配额与预算策略？移除后该部门成员将不再受部门级配额限制。`
  pendingDeleteAction.value = async () => {
    await deleteDepartmentQuota(item.department)
    toast.success(`已移除部门「${item.department}」配额策略`)
    await invalidateUsage()
  }
  confirmOpen.value = true
}

function requestDeletePricingRule(item: ModelPricingItem) {
  if (!item.rule_id) return
  const ruleId = item.rule_id
  confirmTitle.value = '删除自定义模型单价'
  confirmMessage.value = `确定删除模型「${item.model_pattern}」的自定义单价？删除后将恢复使用内置目录或默认兜底单价。`
  pendingDeleteAction.value = async () => {
    await deleteModelPricing(ruleId)
    toast.success(`已恢复模型「${item.model_pattern}」默认计费`)
    await invalidateUsage()
  }
  confirmOpen.value = true
}

function cancelConfirm() {
  confirmOpen.value = false
  pendingDeleteAction.value = null
}

async function executeConfirm() {
  if (!pendingDeleteAction.value || confirmLoading.value) return
  confirmLoading.value = true
  try {
    await pendingDeleteAction.value()
    confirmOpen.value = false
    pendingDeleteAction.value = null
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '操作失败')
  } finally {
    confirmLoading.value = false
  }
}

async function handleSavedReload() {
  selectedMemberIds.value = []
  await invalidateUsage()
}

// ── Export Report ─────────────────────────────────────────────────────────
async function handleExport(scope: UsageExportScope, fmt: 'csv' | 'json') {
  if (exporting.value) return
  exporting.value = true
  try {
    const { blob, filename } = await exportUsageReportFile({
      ...analyticsParams.value,
      scope,
      fmt,
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    toast.success(`已导出 ${filename}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出报表失败')
  } finally {
    exporting.value = false
  }
}

function setTrendMode(mode: 'tokens' | 'cost_calls') {
  trendChartMode.value = mode
}

function setDonutDimension(dim: 'model' | 'mode' | 'source' | 'department') {
  donutDimension.value = dim
}

function setPricingSourceFilter(src: 'all' | 'custom' | 'builtin') {
  pricingSourceFilter.value = src
}

function setQuotaMemberStatus(st: 'all' | 'warning' | 'exceeded' | 'enforced') {
  quotaMemberStatus.value = st
}

function setQuotaKeyStatus(st: 'all' | 'warning' | 'exceeded' | 'limited') {
  quotaKeyStatus.value = st
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-5">
      <!-- Page Header -->
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight text-foreground">用量与配额</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            多维消耗分析、月度预测、四层配额治理与模型成本定价中心
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <button
            v-if="pendingTraceCount > 0"
            type="button"
            class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-sky-500/35 bg-sky-500/10 px-3 py-1 text-xs font-medium text-sky-700 transition-colors hover:bg-sky-500/15 dark:text-sky-400"
            @click="handleRefresh"
          >
            <Activity class="size-3.5 animate-pulse" />
            <span>{{ pendingTraceCount }} 条新调用，点击刷新</span>
          </button>

          <div class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
            <button
              v-for="opt in DAY_OPTIONS"
              :key="opt.value"
              type="button"
              class="cursor-pointer rounded-full px-2.5 py-1 text-xs transition-all duration-200 active:scale-[0.97]"
              :class="
                days === opt.value
                  ? 'bg-background font-medium text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              "
              @click="setDays(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button variant="outline" size="sm" class="rounded-full" :disabled="exporting">
                <Download class="mr-1.5 size-3.5" />
                导出
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" class="w-44">
              <DropdownMenuItem @click="handleExport('summary', 'csv')"
                >汇总指标 (CSV)</DropdownMenuItem
              >
              <DropdownMenuItem @click="handleExport('daily', 'csv')"
                >每日明细 (CSV)</DropdownMenuItem
              >
              <DropdownMenuItem @click="handleExport('models', 'csv')"
                >模型成本 (CSV)</DropdownMenuItem
              >
              <DropdownMenuItem @click="handleExport('departments', 'csv')"
                >部门分摊 (CSV)</DropdownMenuItem
              >
              <DropdownMenuItem @click="handleExport('members', 'csv')"
                >成员明细 (CSV)</DropdownMenuItem
              >
              <DropdownMenuItem @click="handleExport('api_keys', 'csv')"
                >密钥明细 (CSV)</DropdownMenuItem
              >
              <DropdownMenuSeparator />
              <DropdownMenuItem @click="handleExport('summary', 'json')"
                >完整报表 (JSON)</DropdownMenuItem
              >
            </DropdownMenuContent>
          </DropdownMenu>

          <Button
            variant="outline"
            size="icon-sm"
            class="rounded-full"
            aria-label="刷新用量与配额数据"
            title="刷新数据"
            :disabled="refreshing"
            @click="handleRefresh"
          >
            <RefreshCw class="size-3.5" :class="refreshing ? 'animate-spin' : ''" />
          </Button>
        </div>
      </div>

      <!-- Tabs Navigation -->
      <Tabs :model-value="activeTab" class="space-y-5" @update:model-value="handleTabChange">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <TabsList class="rounded-full bg-surface-subtle p-1">
            <TabsTrigger value="overview" class="rounded-full px-4 text-xs">用量总览</TabsTrigger>
            <TabsTrigger value="quotas" class="rounded-full px-4 text-xs">
              配额治理
              <span
                v-if="
                  (quotas?.summary.exceeded_count ?? 0) + (quotas?.summary.warning_count ?? 0) > 0
                "
                class="ml-1.5 rounded-full bg-amber-500/15 px-1.5 py-0 font-mono text-[10px] text-amber-700 tabular-nums dark:text-amber-300"
              >
                {{ (quotas?.summary.exceeded_count ?? 0) + (quotas?.summary.warning_count ?? 0) }}
              </span>
            </TabsTrigger>
            <TabsTrigger value="pricing" class="rounded-full px-4 text-xs">成本与定价</TabsTrigger>
          </TabsList>

          <!-- Global Filter Bar (Overview & Pricing) -->
          <div v-if="activeTab !== 'quotas'" class="flex flex-wrap items-center gap-2">
            <Select v-model="filterModel">
              <SelectTrigger class="h-8 w-[148px] rounded-full text-xs">
                <SelectValue placeholder="全部模型" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="ALL_VALUE">全部模型</SelectItem>
                <SelectItem v-for="m in filterModelsList" :key="m" :value="m">{{ m }}</SelectItem>
              </SelectContent>
            </Select>

            <Select v-model="filterMode">
              <SelectTrigger class="h-8 w-[132px] rounded-full text-xs">
                <SelectValue placeholder="全部模式" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="ALL_VALUE">全部模式</SelectItem>
                <SelectItem v-for="md in filterModesList" :key="md.key" :value="md.key">
                  {{ md.label }}
                </SelectItem>
              </SelectContent>
            </Select>

            <Select v-model="filterDept">
              <SelectTrigger class="h-8 w-[130px] rounded-full text-xs">
                <SelectValue placeholder="全部部门" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="ALL_VALUE">全部部门</SelectItem>
                <SelectItem v-for="d in filterDeptsList" :key="d" :value="d">{{ d }}</SelectItem>
              </SelectContent>
            </Select>

            <div class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
              <button
                type="button"
                class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                :class="
                  filterSource === ''
                    ? 'bg-background font-medium text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                "
                @click="setSourceFilter('')"
              >
                全部来源
              </button>
              <button
                type="button"
                class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                :class="
                  filterSource === 'web'
                    ? 'bg-background font-medium text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                "
                @click="setSourceFilter('web')"
              >
                Web
              </button>
              <button
                type="button"
                class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                :class="
                  filterSource === 'api_key'
                    ? 'bg-background font-medium text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                "
                @click="setSourceFilter('api_key')"
              >
                API 密钥
              </button>
            </div>

            <Button
              v-if="hasActiveFilters"
              variant="ghost"
              size="sm"
              class="h-8 rounded-full px-2.5 text-xs text-muted-foreground"
              @click="resetFilters"
            >
              <RotateCcw class="mr-1 size-3" />
              重置
            </Button>
          </div>
        </div>

        <!-- ═══════════════════ TAB 1: OVERVIEW ═══════════════════ -->
        <TabsContent value="overview" class="space-y-5">
          <!-- Workspace Quota & Forecast Banner -->
          <div v-if="quotas" class="rounded-2xl border border-border bg-surface-subtle p-4">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-xs font-semibold text-foreground">
                  {{ quotas.workspace.name }} · 30 日配额水位
                </span>
                <Badge
                  variant="secondary"
                  class="rounded-full text-[10.5px] font-medium"
                  :class="quotaStatusMeta(quotas.workspace.status).cls"
                >
                  {{ quotaStatusMeta(quotas.workspace.status).label }}
                </Badge>
                <Badge
                  v-if="quotas.workspace.quota_enforce"
                  variant="secondary"
                  class="rounded-full bg-destructive/10 text-[10.5px] text-destructive"
                >
                  已启硬限流
                </Badge>
              </div>
              <Button variant="outline" size="xs" class="rounded-full" @click="jumpToQuotaTab">
                <Settings2 class="mr-1 size-3" />
                管理四层配额
              </Button>
            </div>

            <div class="mt-3 grid gap-4 md:grid-cols-3">
              <div class="space-y-1.5">
                <div class="flex items-center justify-between text-[11px]">
                  <span class="text-muted-foreground"
                    >Token 配额（阈值 {{ quotas.workspace.alert_threshold }}%）</span
                  >
                  <span class="font-mono font-medium tabular-nums">
                    {{ formatCompactNumber(quotas.workspace.used_tokens_30d) }} /
                    {{ formatCompactNumber(quotas.workspace.monthly_token_quota) }}
                    ({{ quotas.workspace.token_percent }}%)
                  </span>
                </div>
                <Progress
                  :model-value="quotas.workspace.token_percent"
                  :indicator-class="quotaStatusMeta(quotas.workspace.status).barCls"
                  class="h-1.5"
                />
              </div>

              <div class="space-y-1.5">
                <div class="flex items-center justify-between text-[11px]">
                  <span class="text-muted-foreground">月度费用预算</span>
                  <span class="font-mono font-medium tabular-nums">
                    {{ formatUsd(quotas.workspace.used_cost_usd_30d) }}
                    <template v-if="quotas.workspace.monthly_budget_usd != null">
                      / {{ formatUsd(quotas.workspace.monthly_budget_usd) }} ({{
                        quotas.workspace.budget_percent ?? 0
                      }}%)
                    </template>
                    <template v-else>· 未设上限</template>
                  </span>
                </div>
                <Progress :model-value="quotas.workspace.budget_percent ?? 0" class="h-1.5" />
              </div>

              <div
                class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/70 bg-card px-3 py-2 text-[11px]"
              >
                <div>
                  <p class="text-muted-foreground">
                    日均消耗（近 {{ quotas.forecast.basis_days }} 日）
                  </p>
                  <p class="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                    {{ formatCompactNumber(quotas.forecast.avg_daily_tokens) }} ·
                    {{ formatUsd(quotas.forecast.avg_daily_cost_usd) }}/天
                  </p>
                </div>
                <div class="text-right">
                  <p class="text-muted-foreground">预计触顶</p>
                  <p class="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                    {{ exhaustionText(quotas.forecast.days_to_token_exhaustion) }}
                  </p>
                </div>
              </div>
            </div>
          </div>

          <!-- KPI Cards -->
          <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
            >
              <div class="flex items-center justify-between">
                <p class="text-xs text-muted-foreground">总消耗 Token</p>
                <span
                  v-if="comparison?.tokens_delta_pct != null"
                  class="inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 font-mono text-[10px] tabular-nums"
                  :class="
                    comparison.tokens_delta_pct > 0
                      ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                      : 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  "
                >
                  <TrendingUp v-if="comparison.tokens_delta_pct > 0" class="size-2.5" />
                  <TrendingDown v-else class="size-2.5" />
                  {{ formatDelta(comparison.tokens_delta_pct) }}
                </span>
              </div>
              <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">{{ kpiTokens }}</p>
              <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
                输入 {{ formatCompactNumber(stats?.total_input_tokens ?? 0) }} · 输出
                {{ formatCompactNumber(stats?.total_output_tokens ?? 0) }}
              </p>
            </div>

            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
            >
              <div class="flex items-center justify-between">
                <p class="text-xs text-muted-foreground">累计调用次数</p>
                <span
                  v-if="comparison?.requests_delta_pct != null"
                  class="inline-flex items-center gap-0.5 rounded-full bg-surface-pill px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground tabular-nums"
                >
                  {{ formatDelta(comparison.requests_delta_pct) }}
                </span>
              </div>
              <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">{{ kpiRequests }}</p>
              <p
                class="mt-1 flex items-center gap-1.5 text-[11px] text-muted-foreground tabular-nums"
              >
                <span>成功率 {{ stats?.success_rate ?? 0 }}%</span>
                <button
                  v-if="(stats?.error_requests ?? 0) > 0"
                  type="button"
                  class="cursor-pointer font-medium text-destructive hover:underline"
                  @click="openErrorLogs"
                >
                  异常 {{ stats?.error_requests }}
                </button>
              </p>
            </div>

            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
            >
              <div class="flex items-center justify-between">
                <p class="text-xs text-muted-foreground">平均首字延迟 (TTFT)</p>
                <span
                  v-if="comparison?.ttft_delta_pct != null"
                  class="inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 font-mono text-[10px] tabular-nums"
                  :class="
                    comparison.ttft_delta_pct > 0
                      ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                      : 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  "
                >
                  {{ formatDelta(comparison.ttft_delta_pct) }}
                </span>
              </div>
              <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
                {{ kpiTtft }} <span class="text-sm font-normal text-muted-foreground">ms</span>
              </p>
              <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
                P95 总耗时 {{ stats?.p95_latency_ms ?? 0 }} ms
              </p>
            </div>

            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
            >
              <div class="flex items-center justify-between">
                <p class="text-xs text-muted-foreground">估算费用</p>
                <span
                  v-if="comparison?.cost_delta_pct != null"
                  class="inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 font-mono text-[10px] tabular-nums"
                  :class="
                    comparison.cost_delta_pct > 0
                      ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                      : 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  "
                >
                  {{ formatDelta(comparison.cost_delta_pct) }}
                </span>
              </div>
              <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">{{ kpiCost }}</p>
              <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
                单次均价 {{ formatUsd(stats?.avg_cost_per_request_usd ?? 0, true) }}
              </p>
            </div>
          </div>

          <!-- Charts Row 1 -->
          <div class="grid gap-4 lg:grid-cols-3">
            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20 lg:col-span-2"
            >
              <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h2 class="text-sm font-semibold">
                  {{ trendChartMode === 'tokens' ? 'Token 消耗趋势' : '费用与调用量趋势' }}
                </h2>
                <div class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
                  <button
                    type="button"
                    class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                    :class="
                      trendChartMode === 'tokens'
                        ? 'bg-background font-medium text-foreground shadow-xs'
                        : 'text-muted-foreground hover:text-foreground'
                    "
                    @click="setTrendMode('tokens')"
                  >
                    Token 趋势
                  </button>
                  <button
                    type="button"
                    class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                    :class="
                      trendChartMode === 'cost_calls'
                        ? 'bg-background font-medium text-foreground shadow-xs'
                        : 'text-muted-foreground hover:text-foreground'
                    "
                    @click="setTrendMode('cost_calls')"
                  >
                    费用与调用量
                  </button>
                </div>
              </div>
              <BaseEChart :option="trendOption" height="270px" />
            </div>

            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20"
            >
              <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h2 class="text-sm font-semibold">用量分布</h2>
                <div class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
                  <button
                    v-for="dim in [
                      { k: 'model', l: '模型' },
                      { k: 'mode', l: '模式' },
                      { k: 'source', l: '来源' },
                      { k: 'department', l: '部门' },
                    ] as const"
                    :key="dim.k"
                    type="button"
                    class="cursor-pointer rounded-full px-2 py-0.5 text-[10.5px] transition-colors"
                    :class="
                      donutDimension === dim.k
                        ? 'bg-background font-medium text-foreground shadow-xs'
                        : 'text-muted-foreground hover:text-foreground'
                    "
                    @click="setDonutDimension(dim.k)"
                  >
                    {{ dim.l }}
                  </button>
                </div>
              </div>
              <BaseEChart :option="donutOption" height="270px" />
            </div>
          </div>

          <!-- Charts Row 2 -->
          <div class="grid gap-4 lg:grid-cols-2">
            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20"
            >
              <h2 class="mb-2 text-sm font-semibold">首字延迟与 P95 总耗时趋势</h2>
              <BaseEChart :option="latencyOption" height="240px" />
            </div>

            <div
              class="rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/20"
            >
              <h2 class="mb-2 text-sm font-semibold">每日调用量与异常率趋势</h2>
              <BaseEChart :option="errorOption" height="240px" />
            </div>
          </div>

          <!-- Per-user Usage Table -->
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <div
              class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3.5"
            >
              <h2 class="text-sm font-semibold">成员调用明细</h2>
              <div class="flex flex-wrap items-center gap-2">
                <div class="relative w-48">
                  <Search
                    class="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground"
                  />
                  <Input
                    v-model="overviewUserSearch"
                    placeholder="搜索成员或部门..."
                    class="h-7 rounded-full pl-8 text-xs"
                  />
                </div>
                <Select v-model="overviewUserSort">
                  <SelectTrigger class="h-7 w-[112px] rounded-full text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="tokens">按 Token</SelectItem>
                    <SelectItem value="cost">按费用</SelectItem>
                    <SelectItem value="requests">按调用次数</SelectItem>
                    <SelectItem value="latency">按延迟</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div class="overflow-x-auto">
              <table class="w-full text-left text-[13px]">
                <thead
                  class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
                >
                  <tr>
                    <th class="px-5 py-2.5">成员</th>
                    <th class="px-4 py-2.5">部门</th>
                    <th class="px-4 py-2.5 text-right">调用次数</th>
                    <th class="px-4 py-2.5 text-right">近 {{ days }} 日 Token</th>
                    <th class="px-4 py-2.5 text-right">平均延迟</th>
                    <th class="px-4 py-2.5 text-right">估算费用</th>
                    <th class="px-4 py-2.5">30 日配额水位</th>
                    <th class="px-4 py-2.5 text-right">最近活跃</th>
                    <th class="px-5 py-2.5 text-right">操作</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-border/70">
                  <tr
                    v-for="u in overviewUsers"
                    :key="u.username"
                    class="transition-colors duration-150 hover:bg-surface-subtle"
                  >
                    <td class="px-5 py-3">
                      <p class="font-medium text-foreground">{{ u.display_name || u.username }}</p>
                      <p class="font-mono text-[11px] text-muted-foreground">@{{ u.username }}</p>
                    </td>
                    <td class="px-4 py-3 text-xs text-muted-foreground">
                      {{ u.department || '默认部门' }}
                    </td>
                    <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                      {{ (u.requests ?? 0).toLocaleString('zh-CN') }}
                    </td>
                    <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                      {{ formatCompactNumber(u.total_tokens) }}
                    </td>
                    <td
                      class="px-4 py-3 text-right font-mono text-xs text-muted-foreground tabular-nums"
                    >
                      {{ u.avg_latency_ms ?? 0 }} ms
                    </td>
                    <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                      {{ formatUsd(u.cost_usd) }}
                    </td>
                    <td class="px-4 py-3">
                      <div v-if="u.monthly_token_quota != null" class="w-28 space-y-1">
                        <div class="flex items-center justify-between text-[10.5px] tabular-nums">
                          <span>{{ u.quota_percent ?? 0 }}%</span>
                          <span class="text-muted-foreground">
                            {{ formatCompactNumber(u.monthly_token_quota) }}
                          </span>
                        </div>
                        <Progress
                          :model-value="u.quota_percent ?? 0"
                          :indicator-class="quotaStatusMeta(u.quota_status).barCls"
                          class="h-1.5"
                        />
                      </div>
                      <span v-else class="text-[11px] text-muted-foreground">不限额</span>
                    </td>
                    <td class="px-4 py-3 text-right text-xs text-muted-foreground">
                      {{ formatRelativeTime(u.last_active_at) }}
                    </td>
                    <td class="px-5 py-3 text-right">
                      <div class="inline-flex items-center gap-1">
                        <Button
                          variant="ghost"
                          size="xs"
                          class="rounded-full text-[11px]"
                          @click="drillUserLogs(u.username)"
                        >
                          追踪
                          <ArrowUpRight class="ml-0.5 size-3" />
                        </Button>
                        <Button
                          v-if="canEditUsersAndDepts && u.user_id"
                          variant="ghost"
                          size="xs"
                          class="rounded-full text-[11px]"
                          @click="openMemberQuickEdit(u)"
                        >
                          调额
                        </Button>
                      </div>
                    </td>
                  </tr>
                  <tr v-if="!overviewUsers.length">
                    <td colspan="9" class="py-8 text-center text-xs text-muted-foreground">
                      暂无匹配的成员调用明细数据
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </TabsContent>

        <!-- ═══════════════════ TAB 2: QUOTAS ═══════════════════ -->
        <TabsContent value="quotas" class="space-y-5">
          <!-- 4 Clickable Governance KPIs -->
          <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <button
              type="button"
              class="cursor-pointer rounded-2xl border border-border bg-card p-5 text-left transition-all hover:border-foreground/25 hover:shadow-xs"
              @click="resetQuotaFilters"
            >
              <p class="text-xs text-muted-foreground">空间 30 日水位</p>
              <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
                {{ quotas?.workspace.token_percent ?? 0 }}%
              </p>
              <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
                {{ formatCompactNumber(quotas?.workspace.used_tokens_30d ?? 0) }} /
                {{ formatCompactNumber(quotas?.workspace.monthly_token_quota ?? 0) }}
              </p>
            </button>

            <button
              type="button"
              class="cursor-pointer rounded-2xl border border-border bg-card p-5 text-left transition-all hover:border-amber-500/40 hover:shadow-xs"
              @click="focusQuotaStatus('warning')"
            >
              <p class="text-xs text-muted-foreground">预警中实体</p>
              <p
                class="mt-2 text-2xl font-bold tracking-tight text-amber-600 tabular-nums dark:text-amber-400"
              >
                {{ quotas?.summary.warning_count ?? 0 }}
              </p>
              <p class="mt-1 text-[11px] text-muted-foreground">点击筛选预警成员与密钥</p>
            </button>

            <button
              type="button"
              class="cursor-pointer rounded-2xl border border-border bg-card p-5 text-left transition-all hover:border-destructive/40 hover:shadow-xs"
              @click="focusQuotaStatus('exceeded')"
            >
              <p class="text-xs text-muted-foreground">已超额实体</p>
              <p class="mt-2 text-2xl font-bold tracking-tight text-destructive tabular-nums">
                {{ quotas?.summary.exceeded_count ?? 0 }}
              </p>
              <p class="mt-1 text-[11px] text-muted-foreground">点击筛选已达上限对象</p>
            </button>

            <button
              type="button"
              class="cursor-pointer rounded-2xl border border-border bg-card p-5 text-left transition-all hover:border-foreground/25 hover:shadow-xs"
              @click="focusQuotaStatus('enforced')"
            >
              <p class="text-xs text-muted-foreground">已启用硬控/限额</p>
              <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
                {{ quotas?.summary.enforced_count ?? 0 }}
              </p>
              <p class="mt-1 text-[11px] text-muted-foreground">
                部门 {{ quotas?.summary.configured_departments ?? 0 }} · 成员
                {{ quotas?.summary.configured_members ?? 0 }} · 密钥
                {{ quotas?.summary.configured_api_keys ?? 0 }}
              </p>
            </button>
          </div>

          <!-- Workspace Policy Card -->
          <div v-if="quotas" class="rounded-2xl border border-border bg-card p-5">
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div class="flex items-center gap-2">
                  <Building2 class="size-4 text-foreground" />
                  <h2 class="text-sm font-semibold">
                    工作空间配额策略 · {{ quotas.workspace.name }}
                  </h2>
                  <Badge
                    variant="secondary"
                    class="rounded-full text-[10.5px]"
                    :class="quotaStatusMeta(quotas.workspace.status).cls"
                  >
                    {{ quotaStatusMeta(quotas.workspace.status).label }}
                  </Badge>
                  <Badge
                    variant="secondary"
                    class="rounded-full text-[10.5px]"
                    :class="
                      quotas.workspace.quota_enforce
                        ? 'bg-destructive/10 text-destructive'
                        : 'bg-surface-pill text-muted-foreground'
                    "
                  >
                    {{ quotas.workspace.quota_enforce ? '超额硬限流' : '软预警模式' }}
                  </Badge>
                </div>
                <p class="mt-1 text-xs text-muted-foreground">
                  告警阈值 {{ quotas.workspace.alert_threshold }}% · 近
                  {{ quotas.forecast.basis_days }} 日均消耗
                  {{ formatCompactNumber(quotas.forecast.avg_daily_tokens) }} Token（{{
                    formatUsd(quotas.forecast.avg_daily_cost_usd)
                  }}/天）· 预计 30 日总量
                  {{ formatCompactNumber(quotas.forecast.projected_30d_tokens) }}
                </p>
              </div>
              <Button
                v-if="canEditWorkspaceOrPricing"
                size="sm"
                class="rounded-full"
                @click="openWorkspaceQuotaDialog"
              >
                调整空间策略
              </Button>
            </div>

            <div class="mt-4 grid gap-4 md:grid-cols-2">
              <div class="rounded-xl border border-border/70 bg-surface-subtle p-3.5">
                <div class="mb-1.5 flex items-center justify-between text-xs">
                  <span class="text-muted-foreground">30 日 Token 水位</span>
                  <span class="font-mono font-medium tabular-nums">
                    {{ formatCompactNumber(quotas.workspace.used_tokens_30d) }} /
                    {{ formatCompactNumber(quotas.workspace.monthly_token_quota) }}
                    ({{ quotas.workspace.token_percent }}%)
                  </span>
                </div>
                <Progress
                  :model-value="quotas.workspace.token_percent"
                  :indicator-class="quotaStatusMeta(quotas.workspace.status).barCls"
                  class="h-1.5"
                />
                <p class="mt-1.5 text-[11px] text-muted-foreground tabular-nums">
                  预计 Token 触顶：{{ exhaustionText(quotas.forecast.days_to_token_exhaustion) }}
                </p>
              </div>

              <div class="rounded-xl border border-border/70 bg-surface-subtle p-3.5">
                <div class="mb-1.5 flex items-center justify-between text-xs">
                  <span class="text-muted-foreground">30 日 USD 预算水位</span>
                  <span class="font-mono font-medium tabular-nums">
                    {{ formatUsd(quotas.workspace.used_cost_usd_30d) }}
                    <template v-if="quotas.workspace.monthly_budget_usd != null">
                      / {{ formatUsd(quotas.workspace.monthly_budget_usd) }} ({{
                        quotas.workspace.budget_percent ?? 0
                      }}%)
                    </template>
                    <template v-else>· 未设预算上限</template>
                  </span>
                </div>
                <Progress :model-value="quotas.workspace.budget_percent ?? 0" class="h-1.5" />
                <p class="mt-1.5 text-[11px] text-muted-foreground tabular-nums">
                  预计预算触顶：{{ exhaustionText(quotas.forecast.days_to_budget_exhaustion) }}
                </p>
              </div>
            </div>
          </div>

          <!-- Tier Sub-tabs -->
          <Tabs v-model="quotaSubTab" class="space-y-4">
            <TabsList class="rounded-full bg-surface-subtle p-1">
              <TabsTrigger value="departments" class="rounded-full px-3.5 text-xs">
                <Building2 class="mr-1.5 size-3.5" />
                部门配额
              </TabsTrigger>
              <TabsTrigger value="members" class="rounded-full px-3.5 text-xs">
                <Users class="mr-1.5 size-3.5" />
                成员配额
              </TabsTrigger>
              <TabsTrigger value="api_keys" class="rounded-full px-3.5 text-xs">
                <KeyRound class="mr-1.5 size-3.5" />
                API 密钥配额
              </TabsTrigger>
            </TabsList>

            <!-- Departments Sub-tab -->
            <TabsContent value="departments">
              <div class="overflow-hidden rounded-2xl border border-border bg-card">
                <div
                  class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3.5"
                >
                  <div>
                    <h3 class="text-sm font-semibold">部门月度配额与预算</h3>
                    <p class="text-[11.5px] text-muted-foreground">
                      汇总部门下全体成员近 30 日调用量，支持独立成本中心备注与硬限流策略
                    </p>
                  </div>
                  <Button
                    v-if="canEditUsersAndDepts"
                    size="sm"
                    class="rounded-full"
                    @click="openNewDepartmentDialog"
                  >
                    <Plus class="mr-1 size-3.5" />
                    新增部门配额
                  </Button>
                </div>
                <div class="overflow-x-auto">
                  <table class="w-full text-left text-[13px]">
                    <thead
                      class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
                    >
                      <tr>
                        <th class="px-5 py-2.5">部门</th>
                        <th class="px-4 py-2.5 text-right">成员数</th>
                        <th class="px-4 py-2.5">Token 配额进度</th>
                        <th class="px-4 py-2.5">USD 预算进度</th>
                        <th class="px-4 py-2.5">状态 / 策略</th>
                        <th class="px-4 py-2.5">备注</th>
                        <th class="px-5 py-2.5 text-right">操作</th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-border/70">
                      <tr
                        v-for="d in quotas?.departments ?? []"
                        :key="d.department"
                        class="transition-colors hover:bg-surface-subtle"
                      >
                        <td class="px-5 py-3">
                          <button
                            type="button"
                            class="cursor-pointer font-medium text-foreground hover:underline"
                            @click="drillDepartmentOverview(d.department)"
                          >
                            {{ d.department }}
                          </button>
                        </td>
                        <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                          {{ d.member_count }}
                        </td>
                        <td class="px-4 py-3">
                          <div v-if="d.monthly_token_quota != null" class="w-36 space-y-1">
                            <div
                              class="flex items-center justify-between text-[10.5px] font-mono tabular-nums"
                            >
                              <span>{{ formatCompactNumber(d.used_tokens_30d) }}</span>
                              <span class="text-muted-foreground">
                                / {{ formatCompactNumber(d.monthly_token_quota) }}
                              </span>
                            </div>
                            <Progress
                              :model-value="d.token_percent ?? 0"
                              :indicator-class="quotaStatusMeta(d.status).barCls"
                              class="h-1.5"
                            />
                          </div>
                          <span v-else class="font-mono text-xs text-muted-foreground tabular-nums">
                            {{ formatCompactNumber(d.used_tokens_30d) }} · 不限
                          </span>
                        </td>
                        <td class="px-4 py-3">
                          <div v-if="d.monthly_budget_usd != null" class="w-32 space-y-1">
                            <div
                              class="flex items-center justify-between text-[10.5px] font-mono tabular-nums"
                            >
                              <span>{{ formatUsd(d.used_cost_usd_30d) }}</span>
                              <span class="text-muted-foreground">
                                / {{ formatUsd(d.monthly_budget_usd) }}
                              </span>
                            </div>
                            <Progress :model-value="d.budget_percent ?? 0" class="h-1.5" />
                          </div>
                          <span v-else class="font-mono text-xs text-muted-foreground tabular-nums">
                            {{ formatUsd(d.used_cost_usd_30d) }} · 不限
                          </span>
                        </td>
                        <td class="px-4 py-3">
                          <div class="flex flex-wrap items-center gap-1">
                            <Badge
                              variant="secondary"
                              class="rounded-full text-[10.5px]"
                              :class="quotaStatusMeta(d.status).cls"
                            >
                              {{ quotaStatusMeta(d.status).label }}
                            </Badge>
                            <Badge
                              v-if="d.quota_enforce"
                              variant="secondary"
                              class="rounded-full bg-destructive/10 text-[10px] text-destructive"
                            >
                              硬限流
                            </Badge>
                          </div>
                        </td>
                        <td class="px-4 py-3 text-xs text-muted-foreground">
                          {{ d.note || '—' }}
                        </td>
                        <td class="px-5 py-3 text-right">
                          <div class="inline-flex items-center gap-1">
                            <Button
                              v-if="canEditUsersAndDepts"
                              variant="ghost"
                              size="xs"
                              class="rounded-full text-[11px]"
                              @click="openEditDepartmentDialog(d)"
                            >
                              {{ d.has_policy ? '编辑' : '设限' }}
                            </Button>
                            <Button
                              v-if="canEditUsersAndDepts && d.has_policy"
                              variant="ghost"
                              size="icon-xs"
                              class="text-muted-foreground hover:text-destructive"
                              aria-label="移除部门配额"
                              @click="requestDeleteDepartmentPolicy(d)"
                            >
                              <Trash2 class="size-3.5" />
                            </Button>
                          </div>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </TabsContent>

            <!-- Members Sub-tab -->
            <TabsContent value="members">
              <div class="overflow-hidden rounded-2xl border border-border bg-card">
                <div
                  class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3.5"
                >
                  <div class="flex flex-wrap items-center gap-2">
                    <div class="relative w-48">
                      <Search
                        class="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground"
                      />
                      <Input
                        v-model="quotaMemberSearch"
                        placeholder="搜索成员..."
                        class="h-8 rounded-full pl-8 text-xs"
                      />
                    </div>
                    <div
                      class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5"
                    >
                      <button
                        v-for="st in [
                          { k: 'all', l: '全部' },
                          { k: 'warning', l: '预警中' },
                          { k: 'exceeded', l: '已超额' },
                          { k: 'enforced', l: '硬限流' },
                        ] as const"
                        :key="st.k"
                        type="button"
                        class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                        :class="
                          quotaMemberStatus === st.k
                            ? 'bg-background font-medium text-foreground shadow-xs'
                            : 'text-muted-foreground hover:text-foreground'
                        "
                        @click="setQuotaMemberStatus(st.k)"
                      >
                        {{ st.l }}
                      </button>
                    </div>
                  </div>
                  <Button
                    v-if="canEditUsersAndDepts && selectedMemberIds.length > 0"
                    size="sm"
                    class="rounded-full"
                    @click="openBatchMemberQuotaDialog"
                  >
                    批量调额 ({{ selectedMemberIds.length }})
                  </Button>
                </div>

                <div class="overflow-x-auto">
                  <table class="w-full text-left text-[13px]">
                    <thead
                      class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
                    >
                      <tr>
                        <th v-if="canEditUsersAndDepts" class="w-10 px-4 py-2.5">
                          <Checkbox
                            :model-value="allVisibleMembersSelected"
                            aria-label="全选当前成员"
                            @update:model-value="toggleSelectAllMembers"
                          />
                        </th>
                        <th class="px-4 py-2.5">成员</th>
                        <th class="px-4 py-2.5">部门</th>
                        <th class="px-4 py-2.5 text-right">30 日消耗 / 费用</th>
                        <th class="px-4 py-2.5">配额水位</th>
                        <th class="px-4 py-2.5">状态 / 策略</th>
                        <th class="px-5 py-2.5 text-right">操作</th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-border/70">
                      <tr
                        v-for="m in filteredQuotaMembers"
                        :key="m.id"
                        class="transition-colors hover:bg-surface-subtle"
                      >
                        <td v-if="canEditUsersAndDepts" class="px-4 py-3">
                          <Checkbox
                            :model-value="selectedMemberIds.includes(m.id)"
                            :aria-label="`选择成员 ${m.username}`"
                            @update:model-value="(val) => toggleSelectMember(m.id, val)"
                          />
                        </td>
                        <td class="px-4 py-3">
                          <p class="font-medium">{{ m.display_name }}</p>
                          <p class="font-mono text-[11px] text-muted-foreground">
                            @{{ m.username }}
                          </p>
                        </td>
                        <td class="px-4 py-3 text-xs text-muted-foreground">{{ m.department }}</td>
                        <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                          {{ formatCompactNumber(m.used_tokens_30d) }} ·
                          {{ formatUsd(m.used_cost_usd_30d) }}
                        </td>
                        <td class="px-4 py-3">
                          <div v-if="m.monthly_token_quota != null" class="w-32 space-y-1">
                            <div
                              class="flex items-center justify-between text-[10.5px] font-mono tabular-nums"
                            >
                              <span>{{ m.percent ?? 0 }}%</span>
                              <span class="text-muted-foreground">
                                {{ formatCompactNumber(m.monthly_token_quota) }}
                              </span>
                            </div>
                            <Progress
                              :model-value="m.percent ?? 0"
                              :indicator-class="quotaStatusMeta(m.status).barCls"
                              class="h-1.5"
                            />
                          </div>
                          <span v-else class="text-xs text-muted-foreground">不限额</span>
                        </td>
                        <td class="px-4 py-3">
                          <div class="flex flex-wrap items-center gap-1">
                            <Badge
                              variant="secondary"
                              class="rounded-full text-[10.5px]"
                              :class="quotaStatusMeta(m.status).cls"
                            >
                              {{ quotaStatusMeta(m.status).label }}
                            </Badge>
                            <Badge
                              v-if="m.quota_enforce"
                              variant="secondary"
                              class="rounded-full bg-destructive/10 text-[10px] text-destructive"
                            >
                              硬限流
                            </Badge>
                          </div>
                        </td>
                        <td class="px-5 py-3 text-right">
                          <div class="inline-flex items-center gap-1">
                            <Button
                              variant="ghost"
                              size="xs"
                              class="rounded-full text-[11px]"
                              @click="drillUserLogs(m.username)"
                            >
                              追踪
                            </Button>
                            <Button
                              v-if="canEditUsersAndDepts"
                              variant="ghost"
                              size="xs"
                              class="rounded-full text-[11px]"
                              @click="openMemberQuickEdit(m)"
                            >
                              调额
                            </Button>
                          </div>
                        </td>
                      </tr>
                      <tr v-if="!filteredQuotaMembers.length">
                        <td
                          :colspan="canEditUsersAndDepts ? 7 : 6"
                          class="py-8 text-center text-xs text-muted-foreground"
                        >
                          没有匹配的成员配额记录
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </TabsContent>

            <!-- API Keys Sub-tab -->
            <TabsContent value="api_keys">
              <div class="overflow-hidden rounded-2xl border border-border bg-card">
                <div
                  class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3.5"
                >
                  <div class="flex flex-wrap items-center gap-2">
                    <div class="relative w-48">
                      <Search
                        class="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground"
                      />
                      <Input
                        v-model="quotaKeySearch"
                        placeholder="搜索密钥名称或前缀..."
                        class="h-8 rounded-full pl-8 text-xs"
                      />
                    </div>
                    <div
                      class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5"
                    >
                      <button
                        v-for="st in [
                          { k: 'all', l: '全部' },
                          { k: 'limited', l: '已设配额' },
                          { k: 'warning', l: '预警中' },
                          { k: 'exceeded', l: '已超额' },
                        ] as const"
                        :key="st.k"
                        type="button"
                        class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                        :class="
                          quotaKeyStatus === st.k
                            ? 'bg-background font-medium text-foreground shadow-xs'
                            : 'text-muted-foreground hover:text-foreground'
                        "
                        @click="setQuotaKeyStatus(st.k)"
                      >
                        {{ st.l }}
                      </button>
                    </div>
                  </div>
                </div>

                <div class="overflow-x-auto">
                  <table class="w-full text-left text-[13px]">
                    <thead
                      class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
                    >
                      <tr>
                        <th class="px-5 py-2.5">密钥名称</th>
                        <th class="px-4 py-2.5">来源 / RPM</th>
                        <th class="px-4 py-2.5 text-right">30 日消耗 / 费用</th>
                        <th class="px-4 py-2.5">配额水位</th>
                        <th class="px-4 py-2.5">状态</th>
                        <th class="px-5 py-2.5 text-right">操作</th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-border/70">
                      <tr
                        v-for="k in filteredQuotaApiKeys"
                        :key="k.id"
                        class="transition-colors hover:bg-surface-subtle"
                      >
                        <td class="px-5 py-3">
                          <p class="font-medium">{{ k.name }}</p>
                          <p class="font-mono text-[11px] text-muted-foreground">
                            {{ k.key_prefix }}...
                          </p>
                        </td>
                        <td class="px-4 py-3 text-xs text-muted-foreground tabular-nums">
                          {{ k.owner_type === 'personal' ? '个人' : '空间' }} ·
                          {{ k.rate_limit_rpm }} RPM
                        </td>
                        <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                          {{ formatCompactNumber(k.used_tokens_30d) }} ·
                          {{ formatUsd(k.used_cost_usd_30d) }}
                        </td>
                        <td class="px-4 py-3">
                          <div v-if="k.monthly_token_quota != null" class="w-32 space-y-1">
                            <div
                              class="flex items-center justify-between text-[10.5px] font-mono tabular-nums"
                            >
                              <span>{{ k.percent ?? 0 }}%</span>
                              <span class="text-muted-foreground">
                                {{ formatCompactNumber(k.monthly_token_quota) }}
                              </span>
                            </div>
                            <Progress
                              :model-value="k.percent ?? 0"
                              :indicator-class="quotaStatusMeta(k.quota_status).barCls"
                              class="h-1.5"
                            />
                          </div>
                          <span v-else class="text-xs text-muted-foreground">不限额</span>
                        </td>
                        <td class="px-4 py-3">
                          <Badge
                            variant="secondary"
                            class="rounded-full text-[10.5px]"
                            :class="quotaStatusMeta(k.quota_status).cls"
                          >
                            {{ quotaStatusMeta(k.quota_status).label }}
                          </Badge>
                        </td>
                        <td class="px-5 py-3 text-right">
                          <div class="inline-flex items-center gap-1">
                            <Button
                              variant="ghost"
                              size="xs"
                              class="rounded-full text-[11px]"
                              @click="drillApiKeyLogs(k.id)"
                            >
                              追踪
                            </Button>
                            <Button
                              v-if="canEditApiKeys"
                              variant="ghost"
                              size="xs"
                              class="rounded-full text-[11px]"
                              @click="openApiKeyQuickEdit(k)"
                            >
                              调额
                            </Button>
                          </div>
                        </td>
                      </tr>
                      <tr v-if="!filteredQuotaApiKeys.length">
                        <td colspan="6" class="py-8 text-center text-xs text-muted-foreground">
                          暂无匹配的 API 密钥配额记录
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </TabsContent>
          </Tabs>
        </TabsContent>

        <!-- ═══════════════════ TAB 3: COST & PRICING ═══════════════════ -->
        <TabsContent value="pricing" class="space-y-5">
          <!-- Model Cost Breakdown -->
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <div
              class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-3.5"
            >
              <div>
                <h2 class="text-sm font-semibold">模型性能与成本明细</h2>
                <p class="text-[11.5px] text-muted-foreground">
                  按当前时间窗与筛选条件展示各模型的计费单价来源、延迟表现、异常率及费用占比
                </p>
              </div>
              <Button
                variant="outline"
                size="xs"
                class="rounded-full"
                @click="handleExport('models', 'csv')"
              >
                <Download class="mr-1 size-3" />
                导出 CSV
              </Button>
            </div>
            <div class="overflow-x-auto">
              <table class="w-full text-left text-[13px]">
                <thead
                  class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
                >
                  <tr>
                    <th class="px-5 py-2.5">模型</th>
                    <th class="px-4 py-2.5">单价 (USD/1M)</th>
                    <th class="px-4 py-2.5 text-right">调用 / 异常率</th>
                    <th class="px-4 py-2.5 text-right">输入 / 输出 Token</th>
                    <th class="px-4 py-2.5 text-right">TTFT / P95</th>
                    <th class="px-4 py-2.5 text-right">估算费用</th>
                    <th class="px-4 py-2.5">占比</th>
                    <th class="px-5 py-2.5 text-right">操作</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-border/70">
                  <tr
                    v-for="m in stats?.by_model ?? []"
                    :key="m.name"
                    class="transition-colors hover:bg-surface-subtle"
                  >
                    <td class="px-5 py-3 font-mono text-xs font-medium">{{ m.name }}</td>
                    <td class="px-4 py-3">
                      <div class="flex items-center gap-1.5">
                        <Badge
                          variant="secondary"
                          class="rounded-full text-[10px]"
                          :class="pricingSourceMeta(m.pricing_source).cls"
                        >
                          {{ pricingSourceMeta(m.pricing_source).label }}
                        </Badge>
                        <span class="font-mono text-[11px] text-muted-foreground tabular-nums">
                          {{ formatPricePerM(m.input_price_per_m ?? 0) }} /
                          {{ formatPricePerM(m.output_price_per_m ?? 0) }}
                        </span>
                      </div>
                    </td>
                    <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                      {{ m.requests }}
                      <span
                        class="ml-1 text-[11px]"
                        :class="
                          (m.error_rate ?? 0) > 0 ? 'text-destructive' : 'text-muted-foreground'
                        "
                      >
                        ({{ m.error_rate ?? 0 }}%)
                      </span>
                    </td>
                    <td
                      class="px-4 py-3 text-right font-mono text-xs text-muted-foreground tabular-nums"
                    >
                      {{ formatCompactNumber(m.input_tokens ?? 0) }} /
                      {{ formatCompactNumber(m.output_tokens ?? 0) }}
                    </td>
                    <td
                      class="px-4 py-3 text-right font-mono text-xs text-muted-foreground tabular-nums"
                    >
                      {{ m.avg_ttft_ms ?? 0 }} / {{ m.p95_ms ?? 0 }} ms
                    </td>
                    <td class="px-4 py-3 text-right font-mono text-xs font-medium tabular-nums">
                      {{ formatUsd(m.cost_usd) }}
                    </td>
                    <td class="px-4 py-3">
                      <div class="flex w-20 items-center gap-1.5">
                        <Progress :model-value="m.share_pct ?? 0" class="h-1.5 flex-1" />
                        <span
                          class="w-9 text-right font-mono text-[10.5px] text-muted-foreground tabular-nums"
                        >
                          {{ m.share_pct ?? 0 }}%
                        </span>
                      </div>
                    </td>
                    <td class="px-5 py-3 text-right">
                      <div class="inline-flex items-center gap-1">
                        <Button
                          variant="ghost"
                          size="xs"
                          class="rounded-full text-[11px]"
                          @click="drillModelLogs(m.name)"
                        >
                          追踪
                        </Button>
                        <Button
                          v-if="canEditWorkspaceOrPricing"
                          variant="ghost"
                          size="xs"
                          class="rounded-full text-[11px]"
                          @click="openModelCostEdit(m)"
                        >
                          调价
                        </Button>
                      </div>
                    </td>
                  </tr>
                  <tr v-if="!stats?.by_model?.length">
                    <td colspan="8" class="py-8 text-center text-xs text-muted-foreground">
                      当前时间窗暂无模型调用记录
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- Department Chargeback -->
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <div
              class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-3.5"
            >
              <div>
                <h2 class="text-sm font-semibold">部门成本分摊（Chargeback）</h2>
                <p class="text-[11.5px] text-muted-foreground">
                  按成员所属部门汇总消耗、人均用量与预算执行率
                </p>
              </div>
              <Button
                variant="outline"
                size="xs"
                class="rounded-full"
                @click="handleExport('departments', 'csv')"
              >
                <Download class="mr-1 size-3" />
                导出 CSV
              </Button>
            </div>
            <div class="overflow-x-auto">
              <table class="w-full text-left text-[13px]">
                <thead
                  class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
                >
                  <tr>
                    <th class="px-5 py-2.5">部门</th>
                    <th class="px-4 py-2.5 text-right">人数 / 活跃</th>
                    <th class="px-4 py-2.5 text-right">调用次数</th>
                    <th class="px-4 py-2.5 text-right">总 Token</th>
                    <th class="px-4 py-2.5 text-right">人均 Token</th>
                    <th class="px-4 py-2.5 text-right">分摊费用</th>
                    <th class="px-4 py-2.5">Token 占比</th>
                    <th class="px-5 py-2.5 text-right">预算执行率</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-border/70">
                  <tr
                    v-for="d in stats?.by_department ?? []"
                    :key="d.department"
                    class="transition-colors hover:bg-surface-subtle"
                  >
                    <td class="px-5 py-3 font-medium">{{ d.department }}</td>
                    <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                      {{ d.member_count }} / {{ d.active_members }}
                    </td>
                    <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                      {{ d.requests }}
                    </td>
                    <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                      {{ formatCompactNumber(d.tokens) }}
                    </td>
                    <td
                      class="px-4 py-3 text-right font-mono text-xs text-muted-foreground tabular-nums"
                    >
                      {{ formatCompactNumber(d.avg_tokens_per_member) }}
                    </td>
                    <td class="px-4 py-3 text-right font-mono text-xs font-medium tabular-nums">
                      {{ formatUsd(d.cost_usd) }}
                    </td>
                    <td class="px-4 py-3">
                      <div class="flex w-20 items-center gap-1.5">
                        <Progress :model-value="d.share_pct" class="h-1.5 flex-1" />
                        <span
                          class="w-9 text-right font-mono text-[10.5px] text-muted-foreground tabular-nums"
                        >
                          {{ d.share_pct }}%
                        </span>
                      </div>
                    </td>
                    <td class="px-5 py-3 text-right font-mono text-xs tabular-nums">
                      <span v-if="d.budget_percent != null">{{ d.budget_percent }}%</span>
                      <span v-else class="text-muted-foreground">—</span>
                    </td>
                  </tr>
                  <tr v-if="!stats?.by_department?.length">
                    <td colspan="8" class="py-8 text-center text-xs text-muted-foreground">
                      暂无部门分摊数据
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- Model Pricing Directory -->
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <div
              class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3.5"
            >
              <div>
                <h2 class="text-sm font-semibold">模型单价目录</h2>
                <p class="text-[11.5px] text-muted-foreground">
                  自定义覆盖 {{ pricing?.custom_count ?? 0 }} 条 · 内置目录
                  {{ pricing?.builtin_count ?? 0 }} 条 · 未命中兜底 ${{
                    pricing?.fallback.input_price_per_m ?? 0.5
                  }}
                  / ${{ pricing?.fallback.output_price_per_m ?? 2.0 }}
                </p>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <div class="relative w-44">
                  <Search
                    class="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground"
                  />
                  <Input
                    v-model="pricingSearch"
                    placeholder="搜索模型或厂商..."
                    class="h-8 rounded-full pl-8 text-xs"
                  />
                </div>
                <div class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
                  <button
                    v-for="src in [
                      { k: 'all', l: '全部' },
                      { k: 'custom', l: '自定义' },
                      { k: 'builtin', l: '内置' },
                    ] as const"
                    :key="src.k"
                    type="button"
                    class="cursor-pointer rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                    :class="
                      pricingSourceFilter === src.k
                        ? 'bg-background font-medium text-foreground shadow-xs'
                        : 'text-muted-foreground hover:text-foreground'
                    "
                    @click="setPricingSourceFilter(src.k)"
                  >
                    {{ src.l }}
                  </button>
                </div>
                <Button
                  v-if="canEditWorkspaceOrPricing"
                  variant="outline"
                  size="sm"
                  class="rounded-full"
                  @click="openRecalculateDialog"
                >
                  <Calculator class="mr-1.5 size-3.5" />
                  重算历史费用
                </Button>
                <Button
                  v-if="canEditWorkspaceOrPricing"
                  size="sm"
                  class="rounded-full"
                  @click="openNewPricingDialog"
                >
                  <Plus class="mr-1 size-3.5" />
                  新增单价规则
                </Button>
              </div>
            </div>

            <div class="overflow-x-auto">
              <table class="w-full text-left text-[13px]">
                <thead
                  class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
                >
                  <tr>
                    <th class="px-5 py-2.5">匹配模式</th>
                    <th class="px-4 py-2.5">展示名 / 厂商</th>
                    <th class="px-4 py-2.5">来源</th>
                    <th class="px-4 py-2.5 text-right">输入 (USD/1M)</th>
                    <th class="px-4 py-2.5 text-right">输出 (USD/1M)</th>
                    <th class="px-4 py-2.5 text-right">30 日消耗</th>
                    <th class="px-4 py-2.5 text-center">启用</th>
                    <th class="px-5 py-2.5 text-right">操作</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-border/70">
                  <tr
                    v-for="item in filteredPricingItems"
                    :key="item.key"
                    class="transition-colors hover:bg-surface-subtle"
                  >
                    <td class="px-5 py-2.5 font-mono text-xs font-medium">
                      {{ item.model_pattern }}
                    </td>
                    <td class="px-4 py-2.5 text-xs text-muted-foreground">
                      {{ item.display_name }}
                      <span v-if="item.provider" class="ml-1 font-mono text-[10.5px]">
                        · {{ item.provider }}
                      </span>
                    </td>
                    <td class="px-4 py-2.5">
                      <Badge
                        variant="secondary"
                        class="rounded-full text-[10px]"
                        :class="pricingSourceMeta(item.source).cls"
                      >
                        {{ pricingSourceMeta(item.source).label }}
                      </Badge>
                    </td>
                    <td class="px-4 py-2.5 text-right font-mono text-xs tabular-nums">
                      {{ formatPricePerM(item.input_price_per_m) }}
                    </td>
                    <td class="px-4 py-2.5 text-right font-mono text-xs tabular-nums">
                      {{ formatPricePerM(item.output_price_per_m) }}
                    </td>
                    <td
                      class="px-4 py-2.5 text-right font-mono text-xs text-muted-foreground tabular-nums"
                    >
                      <span v-if="item.tokens_30d > 0">
                        {{ formatCompactNumber(item.tokens_30d) }} ({{
                          formatUsd(item.cost_usd_30d)
                        }})
                      </span>
                      <span v-else>—</span>
                    </td>
                    <td class="px-4 py-2.5 text-center">
                      <Switch
                        v-if="item.rule_id && canEditWorkspaceOrPricing"
                        :model-value="item.enabled"
                        @update:model-value="
                          (val) => handleTogglePricingEnabled(item, Boolean(val))
                        "
                      />
                      <span v-else class="text-[11px] text-muted-foreground">默认启用</span>
                    </td>
                    <td class="px-5 py-2.5 text-right">
                      <div class="inline-flex items-center gap-1">
                        <Button
                          v-if="canEditWorkspaceOrPricing"
                          variant="ghost"
                          size="xs"
                          class="rounded-full text-[11px]"
                          @click="openEditPricingDialog(item)"
                        >
                          {{ item.rule_id ? '编辑' : '覆盖' }}
                        </Button>
                        <Button
                          v-if="canEditWorkspaceOrPricing && item.rule_id"
                          variant="ghost"
                          size="icon-xs"
                          class="text-muted-foreground hover:text-destructive"
                          aria-label="删除自定义单价"
                          @click="requestDeletePricingRule(item)"
                        >
                          <Trash2 class="size-3.5" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                  <tr v-if="!filteredPricingItems.length">
                    <td colspan="8" class="py-8 text-center text-xs text-muted-foreground">
                      没有匹配的模型单价规则
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>

    <!-- Dialogs -->
    <WorkspaceQuotaDialog
      v-model:open="wsDialogOpen"
      :workspace="quotas?.workspace ?? null"
      @saved="handleSavedReload"
    />
    <DepartmentQuotaDialog
      v-model:open="deptDialogOpen"
      :target="deptEditTarget"
      :existing-departments="existingDeptNames"
      @saved="handleSavedReload"
    />
    <QuotaQuickEditDialog
      v-model:open="quickEditOpen"
      :target="quickEditTarget"
      @saved="handleSavedReload"
    />
    <ModelPricingDialog
      v-model:open="pricingDialogOpen"
      :target="pricingEditTarget"
      @saved="handleSavedReload"
    />
    <CostRecalculateDialog v-model:open="recalcDialogOpen" @done="handleSavedReload" />
    <ConfirmDialog
      :open="confirmOpen"
      :title="confirmTitle"
      :message="confirmMessage"
      confirm-text="确认删除"
      :destructive="true"
      :loading="confirmLoading"
      @confirm="executeConfirm"
      @cancel="cancelConfirm"
    />
  </div>
</template>
