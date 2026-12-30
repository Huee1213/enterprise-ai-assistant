<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  Bot,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  KeyRound,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
  User,
  Wrench,
  X,
} from '@lucide/vue'
import { consumeTelemetryEvents, exportAuditLogsFile, exportTracesFile } from '@/api/audit'
import {
  useAuditLogsQuery,
  useInvalidateTelemetry,
  useTelemetryMetaQuery,
  useTracesQuery,
} from '@/queries/audit'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime } from '@/utils/format'
import type { AuditLogItem, TelemetrySSEEvent, TraceItem } from '@/types'
import AuditDetailSheet from '@/components/logs/AuditDetailSheet.vue'
import LogsCleanupDialog from '@/components/logs/LogsCleanupDialog.vue'
import TraceDetailSheet from '@/components/logs/TraceDetailSheet.vue'
import TraceToEvalDialog from '@/components/logs/TraceToEvalDialog.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const ALL_VALUE = '__all__'
const PAGE_SIZE = 20
const MAX_SSE_RETRIES = 5

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const invalidateTelemetry = useInvalidateTelemetry()

const canManageEvals = computed(() => auth.hasPermission('evals.manage'))
const isSuperAdmin = computed(() => auth.isSuperAdmin)

// ── Active Tab ────────────────────────────────────────────────────────────
const activeTab = ref<'traces' | 'audit'>('traces')

// ── Traces Filters & Pagination ───────────────────────────────────────────
const traceSearchText = ref('')
const debouncedTraceQ = ref('')
let traceSearchTimer: number | null = null
const traceSource = ref<'' | 'web' | 'api_key'>('')
const traceStatus = ref<string>(ALL_VALUE)
const traceMode = ref<string>(ALL_VALUE)
const traceModel = ref<string>(ALL_VALUE)
const traceDays = ref<number>(0)
const traceMinLatencyMs = ref<number>(0)
const traceHasToolsOnly = ref(false)
const traceSortBy = ref<string>('created_at')
const traceApiKeyId = ref('')
const traceAgentId = ref('')
const tracePromptId = ref('')
const traceRequestId = ref('')
const traceUsername = ref('')
const tracePage = ref(1)

// ── Audit Filters & Pagination ────────────────────────────────────────────
const auditSearchText = ref('')
const debouncedAuditQ = ref('')
let auditSearchTimer: number | null = null
const auditRisk = ref<'' | 'high' | 'medium' | 'low'>('')
const auditCategory = ref<string>(ALL_VALUE)
const auditDays = ref<number>(0)
const auditRequestId = ref('')
const auditUsername = ref('')
const auditPage = ref(1)

// ── Drawers & Dialogs ─────────────────────────────────────────────────────
const traceSheetOpen = ref(false)
const selectedTraceId = ref<string | null>(null)
const auditSheetOpen = ref(false)
const selectedAuditId = ref<number | null>(null)
const evalDialogOpen = ref(false)
const evalTargetTrace = ref<TraceItem | null>(null)
const cleanupOpen = ref(false)
const exporting = ref(false)

// ── Real-time SSE State ───────────────────────────────────────────────────
const liveEnabled = ref(true)
const liveConnected = ref(false)
const pendingTraceCount = ref(0)
const pendingAuditCount = ref(0)
let sseAbort: AbortController | null = null
let sseRetryTimer: number | null = null
let sseRetries = 0
let unmounted = false

const pendingTotal = computed(() => pendingTraceCount.value + pendingAuditCount.value)

function stopSse() {
  if (sseRetryTimer !== null) {
    window.clearTimeout(sseRetryTimer)
    sseRetryTimer = null
  }
  if (sseAbort) {
    sseAbort.abort()
    sseAbort = null
  }
  liveConnected.value = false
}

function handleSseEvent(ev: TelemetrySSEEvent) {
  if (ev.event === 'connected') {
    liveConnected.value = true
    sseRetries = 0
    return
  }
  if (ev.event === 'trace_created') {
    pendingTraceCount.value += 1
  } else if (ev.event === 'audit_created') {
    pendingAuditCount.value += 1
  }
}

async function startSse() {
  stopSse()
  if (!liveEnabled.value || unmounted) return
  const controller = new AbortController()
  sseAbort = controller
  try {
    await consumeTelemetryEvents(handleSseEvent, controller.signal)
    liveConnected.value = false
  } catch {
    liveConnected.value = false
    if (
      !controller.signal.aborted &&
      liveEnabled.value &&
      !unmounted &&
      sseRetries < MAX_SSE_RETRIES
    ) {
      sseRetries += 1
      sseRetryTimer = window.setTimeout(() => {
        void startSse()
      }, 4000)
    }
  }
}

function toggleLive() {
  liveEnabled.value = !liveEnabled.value
  if (liveEnabled.value) {
    sseRetries = 0
    void startSse()
  } else {
    stopSse()
  }
}

async function handleRefresh() {
  pendingTraceCount.value = 0
  pendingAuditCount.value = 0
  await invalidateTelemetry()
}

// ── Route Query Sync ──────────────────────────────────────────────────────
function syncFromRoute() {
  const tabVal = route.query.tab
  if (tabVal === 'audit' || tabVal === 'traces') {
    activeTab.value = tabVal
  }
  const keyVal = typeof route.query.api_key_id === 'string' ? route.query.api_key_id.trim() : ''
  traceApiKeyId.value = keyVal
  if (keyVal) {
    traceSource.value = 'api_key'
    activeTab.value = 'traces'
  }
  const agentVal = typeof route.query.agent_id === 'string' ? route.query.agent_id.trim() : ''
  traceAgentId.value = agentVal
  if (agentVal) {
    activeTab.value = 'traces'
  }
  const promptVal = typeof route.query.prompt_id === 'string' ? route.query.prompt_id.trim() : ''
  tracePromptId.value = promptVal
  if (promptVal) {
    activeTab.value = 'traces'
  }
  const reqVal = typeof route.query.request_id === 'string' ? route.query.request_id.trim() : ''
  if (reqVal) {
    traceRequestId.value = reqVal
    auditRequestId.value = reqVal
  } else {
    traceRequestId.value = ''
    auditRequestId.value = ''
  }
  const userVal = typeof route.query.username === 'string' ? route.query.username.trim() : ''
  if (userVal) {
    traceUsername.value = userVal
    auditUsername.value = userVal
  } else {
    traceUsername.value = ''
    auditUsername.value = ''
  }
  const modelVal = typeof route.query.model === 'string' ? route.query.model.trim() : ''
  traceModel.value = modelVal || ALL_VALUE
  const modeVal = typeof route.query.mode === 'string' ? route.query.mode.trim() : ''
  traceMode.value = modeVal || ALL_VALUE
  const sourceVal = typeof route.query.source === 'string' ? route.query.source.trim() : ''
  if (sourceVal === 'web' || sourceVal === 'api_key') {
    traceSource.value = sourceVal
  } else if (!keyVal) {
    traceSource.value = ''
  }
  const statusVal = typeof route.query.status === 'string' ? route.query.status.trim() : ''
  traceStatus.value =
    statusVal === 'ok' || statusVal === 'error' || statusVal === 'interrupted'
      ? statusVal
      : ALL_VALUE
  const daysVal = typeof route.query.days === 'string' ? Number(route.query.days) : NaN
  if (Number.isInteger(daysVal) && daysVal > 0 && daysVal <= 90) {
    traceDays.value = daysVal
  }
}

watch(
  () => [
    route.query.tab,
    route.query.api_key_id,
    route.query.agent_id,
    route.query.prompt_id,
    route.query.request_id,
    route.query.username,
    route.query.model,
    route.query.mode,
    route.query.source,
    route.query.status,
    route.query.days,
  ],
  () => {
    syncFromRoute()
  },
  { immediate: true },
)

function updateRouteQuery(patch: Record<string, string | undefined>) {
  const nextQuery: Record<string, string> = {}
  for (const [k, v] of Object.entries(route.query)) {
    if (typeof v === 'string' && v) nextQuery[k] = v
  }
  for (const [k, v] of Object.entries(patch)) {
    if (v) {
      nextQuery[k] = v
    } else {
      delete nextQuery[k]
    }
  }
  void router.replace({ query: nextQuery })
}

function handleTabChange(val: string | number) {
  const next = val === 'audit' ? 'audit' : 'traces'
  activeTab.value = next
  updateRouteQuery({ tab: next })
}

// ── Debounced Search Watchers ─────────────────────────────────────────────
watch(traceSearchText, (val) => {
  if (traceSearchTimer !== null) window.clearTimeout(traceSearchTimer)
  traceSearchTimer = window.setTimeout(() => {
    debouncedTraceQ.value = val.trim()
    tracePage.value = 1
  }, 250)
})

watch(auditSearchText, (val) => {
  if (auditSearchTimer !== null) window.clearTimeout(auditSearchTimer)
  auditSearchTimer = window.setTimeout(() => {
    debouncedAuditQ.value = val.trim()
    auditPage.value = 1
  }, 250)
})

onMounted(() => {
  void startSse()
})

onUnmounted(() => {
  unmounted = true
  stopSse()
  if (traceSearchTimer !== null) window.clearTimeout(traceSearchTimer)
  if (auditSearchTimer !== null) window.clearTimeout(auditSearchTimer)
})

// ── Queries ───────────────────────────────────────────────────────────────
const metaQuery = useTelemetryMetaQuery(true)
const meta = computed(
  () =>
    metaQuery.data.value ?? {
      models: [],
      modes: [],
      audit_categories: [],
      resource_types: [],
      slow_threshold_ms: 3000,
    },
)
const slowThresholdMs = computed(() => meta.value.slow_threshold_ms || 3000)
const slowThresholdLabel = computed(() => `${Math.round(slowThresholdMs.value / 100) / 10}s`)

const traceParams = computed(() => ({
  page: tracePage.value,
  page_size: PAGE_SIZE,
  q: debouncedTraceQ.value,
  status: traceStatus.value === ALL_VALUE ? '' : traceStatus.value,
  mode: traceMode.value === ALL_VALUE ? '' : traceMode.value,
  model: traceModel.value === ALL_VALUE ? '' : traceModel.value,
  username: traceUsername.value,
  api_key_id: traceApiKeyId.value,
  agent_id: traceAgentId.value || undefined,
  prompt_id: tracePromptId.value || undefined,
  source: traceSource.value,
  request_id: traceRequestId.value,
  days: traceDays.value > 0 ? traceDays.value : undefined,
  min_latency_ms: traceMinLatencyMs.value > 0 ? traceMinLatencyMs.value : undefined,
  has_tools: traceHasToolsOnly.value ? true : undefined,
  sort_by: traceSortBy.value,
  sort_order: 'desc',
}))

const auditParams = computed(() => ({
  page: auditPage.value,
  page_size: PAGE_SIZE,
  q: debouncedAuditQ.value,
  risk: auditRisk.value,
  category: auditCategory.value === ALL_VALUE ? '' : auditCategory.value,
  username: auditUsername.value,
  request_id: auditRequestId.value,
  days: auditDays.value > 0 ? auditDays.value : undefined,
}))

const tracesQuery = useTracesQuery(traceParams, true)
const auditQuery = useAuditLogsQuery(auditParams, true)

const traces = computed(() => tracesQuery.data.value?.items ?? [])
const traceTotal = computed(() => tracesQuery.data.value?.total ?? 0)
const traceTotalPages = computed(() => Math.max(1, Math.ceil(traceTotal.value / PAGE_SIZE)))
const traceStats = computed(
  () =>
    tracesQuery.data.value?.stats ?? {
      total: 0,
      ok_count: 0,
      error_count: 0,
      interrupted_count: 0,
      slow_count: 0,
      api_key_count: 0,
      success_rate: 0,
      avg_latency_ms: 0,
      p95_latency_ms: 0,
      total_tokens: 0,
      total_cost_usd: 0,
    },
)

const auditLogs = computed(() => auditQuery.data.value?.items ?? [])
const auditTotal = computed(() => auditQuery.data.value?.total ?? 0)
const auditTotalPages = computed(() => Math.max(1, Math.ceil(auditTotal.value / PAGE_SIZE)))
const auditStats = computed(
  () =>
    auditQuery.data.value?.stats ?? {
      total: 0,
      high_risk: 0,
      medium_risk: 0,
      low_risk: 0,
      unique_users: 0,
      unique_ips: 0,
      by_category: {},
    },
)

const modeLabelMap = computed(() => {
  const m = new Map<string, string>()
  for (const item of meta.value.modes) {
    m.set(item.key, item.label)
  }
  return m
})

// ── Trace Filter Actions ──────────────────────────────────────────────────
function setTraceSource(val: '' | 'web' | 'api_key') {
  traceSource.value = val
  tracePage.value = 1
  if (val !== 'api_key' && traceApiKeyId.value) {
    clearApiKeyFilter()
  }
}

function setTraceDays(val: number) {
  traceDays.value = val
  tracePage.value = 1
}

function handleTraceModeChange(val: unknown) {
  traceMode.value = typeof val === 'string' ? val : ALL_VALUE
  tracePage.value = 1
}

function handleTraceStatusChange(val: unknown) {
  traceStatus.value = typeof val === 'string' ? val : ALL_VALUE
  tracePage.value = 1
}

function handleTraceModelChange(val: unknown) {
  traceModel.value = typeof val === 'string' ? val : ALL_VALUE
  tracePage.value = 1
}

function handleTraceSortChange(val: unknown) {
  traceSortBy.value = typeof val === 'string' ? val : 'created_at'
  tracePage.value = 1
}

function toggleToolsOnly() {
  traceHasToolsOnly.value = !traceHasToolsOnly.value
  tracePage.value = 1
}

function clickTraceKpiAll() {
  traceStatus.value = ALL_VALUE
  traceMinLatencyMs.value = 0
  tracePage.value = 1
}

function clickTraceKpiStatus(st: string) {
  traceStatus.value = traceStatus.value === st ? ALL_VALUE : st
  traceMinLatencyMs.value = 0
  tracePage.value = 1
}

function clickTraceKpiSlow() {
  traceMinLatencyMs.value = traceMinLatencyMs.value > 0 ? 0 : slowThresholdMs.value
  tracePage.value = 1
}

function clickTraceKpiTokens() {
  traceSortBy.value = traceSortBy.value === 'total_tokens' ? 'created_at' : 'total_tokens'
  tracePage.value = 1
}

function clearApiKeyFilter() {
  traceApiKeyId.value = ''
  tracePage.value = 1
  updateRouteQuery({ api_key_id: undefined })
}

function clearAgentFilter() {
  traceAgentId.value = ''
  tracePage.value = 1
  updateRouteQuery({ agent_id: undefined })
}

function clearPromptFilter() {
  tracePromptId.value = ''
  tracePage.value = 1
  updateRouteQuery({ prompt_id: undefined })
}

function clearRequestIdFilter() {
  traceRequestId.value = ''
  auditRequestId.value = ''
  tracePage.value = 1
  auditPage.value = 1
  updateRouteQuery({ request_id: undefined })
}

function clearUsernameFilter() {
  traceUsername.value = ''
  auditUsername.value = ''
  tracePage.value = 1
  auditPage.value = 1
  updateRouteQuery({ username: undefined })
}

const hasActiveTraceFilter = computed(
  () =>
    Boolean(traceSearchText.value.trim()) ||
    traceSource.value !== '' ||
    traceStatus.value !== ALL_VALUE ||
    traceMode.value !== ALL_VALUE ||
    traceModel.value !== ALL_VALUE ||
    traceDays.value > 0 ||
    traceMinLatencyMs.value > 0 ||
    traceHasToolsOnly.value ||
    traceSortBy.value !== 'created_at' ||
    Boolean(traceApiKeyId.value) ||
    Boolean(traceAgentId.value) ||
    Boolean(tracePromptId.value) ||
    Boolean(traceRequestId.value) ||
    Boolean(traceUsername.value),
)

function resetTraceFilters() {
  if (traceSearchTimer !== null) {
    window.clearTimeout(traceSearchTimer)
    traceSearchTimer = null
  }
  traceSearchText.value = ''
  debouncedTraceQ.value = ''
  traceSource.value = ''
  traceStatus.value = ALL_VALUE
  traceMode.value = ALL_VALUE
  traceModel.value = ALL_VALUE
  traceDays.value = 0
  traceMinLatencyMs.value = 0
  traceHasToolsOnly.value = false
  traceSortBy.value = 'created_at'
  traceApiKeyId.value = ''
  traceAgentId.value = ''
  tracePromptId.value = ''
  traceRequestId.value = ''
  traceUsername.value = ''
  tracePage.value = 1
  updateRouteQuery({
    api_key_id: undefined,
    agent_id: undefined,
    prompt_id: undefined,
    request_id: undefined,
    username: undefined,
  })
}

// ── Audit Filter Actions ──────────────────────────────────────────────────
function setAuditRisk(val: '' | 'high' | 'medium' | 'low') {
  auditRisk.value = auditRisk.value === val && val !== '' ? '' : val
  auditPage.value = 1
}

function setAuditDays(val: number) {
  auditDays.value = val
  auditPage.value = 1
}

function handleAuditCategoryChange(val: unknown) {
  auditCategory.value = typeof val === 'string' ? val : ALL_VALUE
  auditPage.value = 1
}

const hasActiveAuditFilter = computed(
  () =>
    Boolean(auditSearchText.value.trim()) ||
    auditRisk.value !== '' ||
    auditCategory.value !== ALL_VALUE ||
    auditDays.value > 0 ||
    Boolean(auditRequestId.value) ||
    Boolean(auditUsername.value),
)

function resetAuditFilters() {
  if (auditSearchTimer !== null) {
    window.clearTimeout(auditSearchTimer)
    auditSearchTimer = null
  }
  auditSearchText.value = ''
  debouncedAuditQ.value = ''
  auditRisk.value = ''
  auditCategory.value = ALL_VALUE
  auditDays.value = 0
  auditRequestId.value = ''
  auditUsername.value = ''
  auditPage.value = 1
  updateRouteQuery({ request_id: undefined, username: undefined })
}

// ── Pagination ────────────────────────────────────────────────────────────
function prevTracePage() {
  if (tracePage.value > 1) tracePage.value -= 1
}

function nextTracePage() {
  if (tracePage.value < traceTotalPages.value) tracePage.value += 1
}

function prevAuditPage() {
  if (auditPage.value > 1) auditPage.value -= 1
}

function nextAuditPage() {
  if (auditPage.value < auditTotalPages.value) auditPage.value += 1
}

// ── Drawers & Cross-Module Actions ────────────────────────────────────────
function openTraceSheet(traceId: string) {
  selectedTraceId.value = traceId
  traceSheetOpen.value = true
}

function openTraceRow(tr: TraceItem) {
  openTraceSheet(tr.id)
}

function openAuditRow(a: AuditLogItem) {
  selectedAuditId.value = a.id
  auditSheetOpen.value = true
}

function handleFilterByUser(username: string) {
  traceUsername.value = username
  tracePage.value = 1
  activeTab.value = 'traces'
  updateRouteQuery({ tab: 'traces', username })
}

function handleFilterByApiKey(apiKeyId: string) {
  traceApiKeyId.value = apiKeyId
  traceSource.value = 'api_key'
  tracePage.value = 1
  activeTab.value = 'traces'
  updateRouteQuery({ tab: 'traces', api_key_id: apiKeyId })
}

function handleFilterByAgent(agentId: string) {
  traceAgentId.value = agentId
  tracePage.value = 1
  activeTab.value = 'traces'
  updateRouteQuery({ tab: 'traces', agent_id: agentId })
}

function handleFilterByRequestId(requestId: string) {
  traceRequestId.value = requestId
  auditRequestId.value = requestId
  tracePage.value = 1
  auditPage.value = 1
  activeTab.value = 'audit'
  updateRouteQuery({ tab: 'audit', request_id: requestId })
}

function handleFilterAuditReqFromSheet(requestId: string) {
  auditRequestId.value = requestId
  traceRequestId.value = requestId
  auditPage.value = 1
  tracePage.value = 1
  updateRouteQuery({ request_id: requestId })
}

function handleOpenEvalDialog(trace: TraceItem) {
  evalTargetTrace.value = trace
  evalDialogOpen.value = true
}

function openCleanupDialog() {
  cleanupOpen.value = true
}

async function handleEvalSaved() {
  await invalidateTelemetry()
}

async function handleCleaned() {
  pendingTraceCount.value = 0
  pendingAuditCount.value = 0
  tracePage.value = 1
  auditPage.value = 1
  await invalidateTelemetry()
}

// ── Export ────────────────────────────────────────────────────────────────
function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

async function handleExport(fmt: 'csv' | 'jsonl') {
  if (exporting.value) return
  exporting.value = true
  try {
    if (activeTab.value === 'traces') {
      const { blob, filename } = await exportTracesFile({
        fmt,
        q: debouncedTraceQ.value,
        status: traceStatus.value === ALL_VALUE ? '' : traceStatus.value,
        mode: traceMode.value === ALL_VALUE ? '' : traceMode.value,
        model: traceModel.value === ALL_VALUE ? '' : traceModel.value,
        username: traceUsername.value,
        api_key_id: traceApiKeyId.value,
        agent_id: traceAgentId.value || undefined,
        prompt_id: tracePromptId.value || undefined,
        source: traceSource.value,
        request_id: traceRequestId.value,
        days: traceDays.value > 0 ? traceDays.value : undefined,
        min_latency_ms: traceMinLatencyMs.value > 0 ? traceMinLatencyMs.value : undefined,
        has_tools: traceHasToolsOnly.value ? true : undefined,
      })
      triggerBlobDownload(blob, filename)
    } else {
      const { blob, filename } = await exportAuditLogsFile({
        fmt,
        q: debouncedAuditQ.value,
        risk: auditRisk.value,
        category: auditCategory.value === ALL_VALUE ? '' : auditCategory.value,
        username: auditUsername.value,
        request_id: auditRequestId.value,
        days: auditDays.value > 0 ? auditDays.value : undefined,
      })
      triggerBlobDownload(blob, filename)
    }
    toast.success(`已导出 ${fmt.toUpperCase()} 文件`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出失败')
  } finally {
    exporting.value = false
  }
}

function exportCsv() {
  void handleExport('csv')
}

function exportJsonl() {
  void handleExport('jsonl')
}

// ── Formatters ────────────────────────────────────────────────────────────
function formatCost(cost: number | undefined): string {
  const v = Number(cost ?? 0)
  if (v <= 0) return '$0.0000'
  if (v < 0.0001) return '<$0.0001'
  return `$${v.toFixed(4)}`
}

function traceStatusMeta(status: string) {
  if (status === 'ok') {
    return { label: '成功', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  }
  if (status === 'interrupted') {
    return { label: '待审批', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  return { label: '异常', cls: 'bg-destructive/10 text-destructive' }
}

function riskMeta(risk: string | undefined) {
  if (risk === 'high') {
    return { label: '高危', cls: 'bg-destructive/10 text-destructive' }
  }
  if (risk === 'medium') {
    return { label: '中风险', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  return { label: '低风险', cls: 'bg-surface-pill text-muted-foreground' }
}

function detailSummary(detail: Record<string, unknown>): string {
  const entries = Object.entries(detail || {})
  if (!entries.length) return ''
  return entries
    .slice(0, 2)
    .map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
    .join(', ')
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <!-- Page Header -->
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">日志与追踪</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            查看 Agent 多阶段调用链瀑布图、API 密钥调用溯源、实时遥测事件流与系统安全审计记录
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <!-- Live SSE Toggle Pill -->
          <button
            type="button"
            class="inline-flex h-8 items-center gap-1.5 rounded-full border border-border bg-card px-3 text-xs transition-colors hover:bg-surface-subtle"
            :aria-label="liveEnabled ? '暂停实时监听' : '开启实时监听'"
            @click="toggleLive"
          >
            <span
              class="size-2 rounded-full"
              :class="
                liveEnabled && liveConnected
                  ? 'animate-pulse bg-emerald-500'
                  : liveEnabled
                    ? 'bg-amber-500'
                    : 'bg-muted-foreground/40'
              "
            />
            <span class="font-medium text-foreground">
              {{ liveEnabled ? (liveConnected ? '实时监听中' : '实时就绪') : '已暂停' }}
            </span>
            <Pause v-if="liveEnabled" class="size-3 text-muted-foreground" />
            <Play v-else class="size-3 text-muted-foreground" />
          </button>

          <!-- Pending Event Badge & Manual Refresh -->
          <Button
            variant="outline"
            size="sm"
            class="h-8 rounded-full text-xs"
            @click="handleRefresh"
          >
            <RefreshCw class="size-3.5" />
            <span v-if="pendingTotal > 0">{{ pendingTotal }} 条新事件 · 刷新</span>
            <span v-else>刷新</span>
          </Button>

          <!-- Export Menu -->
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button
                variant="outline"
                size="sm"
                class="h-8 rounded-full text-xs"
                :disabled="exporting"
              >
                <Download class="size-3.5" />
                {{ exporting ? '导出中...' : '导出' }}
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" class="w-44">
              <DropdownMenuItem class="text-xs" @select="exportCsv">
                CSV (Excel 兼容)
              </DropdownMenuItem>
              <DropdownMenuItem class="text-xs" @select="exportJsonl">
                JSONL (原始结构)
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>

          <!-- Super Admin Cleanup -->
          <Button
            v-if="isSuperAdmin"
            variant="outline"
            size="sm"
            class="h-8 rounded-full border-destructive/30 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
            @click="openCleanupDialog"
          >
            <Trash2 class="size-3.5" />
            清理历史日志
          </Button>
        </div>
      </div>

      <Tabs :model-value="activeTab" @update:model-value="handleTabChange">
        <TabsList>
          <TabsTrigger value="traces" class="text-xs">
            Agent 运行追踪
            <span
              v-if="pendingTraceCount > 0"
              class="ml-1.5 rounded-full bg-foreground px-1.5 py-0 font-mono text-[10px] text-background"
            >
              +{{ pendingTraceCount }}
            </span>
          </TabsTrigger>
          <TabsTrigger value="audit" class="text-xs">
            系统审计日志
            <span
              v-if="pendingAuditCount > 0"
              class="ml-1.5 rounded-full bg-foreground px-1.5 py-0 font-mono text-[10px] text-background"
            >
              +{{ pendingAuditCount }}
            </span>
          </TabsTrigger>
        </TabsList>

        <!-- ── Traces Tab ── -->
        <TabsContent value="traces" class="mt-4 space-y-4">
          <!-- 5 Clickable KPI Cards -->
          <div class="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <button
              type="button"
              class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
              :class="
                traceStatus === ALL_VALUE && traceMinLatencyMs === 0
                  ? 'border-foreground/40'
                  : 'border-border'
              "
              @click="clickTraceKpiAll"
            >
              <p class="text-[11.5px] text-muted-foreground">全部追踪</p>
              <p class="mt-1 font-mono text-xl font-semibold tracking-tight tabular-nums">
                {{ traceStats.total.toLocaleString() }}
              </p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
                API 密钥 {{ traceStats.api_key_count }}
              </p>
            </button>

            <button
              type="button"
              class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
              :class="traceStatus === 'ok' ? 'border-emerald-500/60' : 'border-border'"
              @click="clickTraceKpiStatus('ok')"
            >
              <p class="text-[11.5px] text-muted-foreground">成功调用</p>
              <p
                class="mt-1 font-mono text-xl font-semibold tracking-tight text-emerald-700 tabular-nums dark:text-emerald-400"
              >
                {{ traceStats.ok_count.toLocaleString() }}
              </p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
                成功率 {{ traceStats.success_rate }}%
              </p>
            </button>

            <button
              type="button"
              class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
              :class="traceStatus === 'error' ? 'border-destructive/60' : 'border-border'"
              @click="clickTraceKpiStatus('error')"
            >
              <p class="text-[11.5px] text-muted-foreground">异常失败</p>
              <p
                class="mt-1 font-mono text-xl font-semibold tracking-tight tabular-nums"
                :class="traceStats.error_count > 0 ? 'text-destructive' : 'text-foreground'"
              >
                {{ traceStats.error_count.toLocaleString() }}
              </p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
                待审批 {{ traceStats.interrupted_count }}
              </p>
            </button>

            <button
              type="button"
              class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
              :class="traceMinLatencyMs > 0 ? 'border-amber-500/60' : 'border-border'"
              @click="clickTraceKpiSlow"
            >
              <p class="text-[11.5px] text-muted-foreground">慢调用 (≥{{ slowThresholdLabel }})</p>
              <p
                class="mt-1 font-mono text-xl font-semibold tracking-tight tabular-nums"
                :class="
                  traceStats.slow_count > 0
                    ? 'text-amber-700 dark:text-amber-300'
                    : 'text-foreground'
                "
              >
                {{ traceStats.slow_count.toLocaleString() }}
              </p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
                P95 {{ traceStats.p95_latency_ms }} ms
              </p>
            </button>

            <button
              type="button"
              class="col-span-2 rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle lg:col-span-1"
              :class="traceSortBy === 'total_tokens' ? 'border-foreground/40' : 'border-border'"
              @click="clickTraceKpiTokens"
            >
              <p class="text-[11.5px] text-muted-foreground">Token 消耗</p>
              <p class="mt-1 font-mono text-xl font-semibold tracking-tight tabular-nums">
                {{ traceStats.total_tokens.toLocaleString() }}
              </p>
              <p class="mt-0.5 font-mono text-[10.5px] text-muted-foreground tabular-nums">
                估算 {{ formatCost(traceStats.total_cost_usd) }}
              </p>
            </button>
          </div>

          <!-- Traces Filter Bar -->
          <div class="space-y-2.5">
            <div class="flex flex-wrap items-center gap-2">
              <div class="relative min-w-[220px] flex-1 sm:max-w-xs">
                <Search
                  class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
                />
                <Input
                  v-model="traceSearchText"
                  placeholder="搜索 tr-ID、问题、模型或 Request ID..."
                  class="h-8 pl-8 text-xs"
                />
              </div>

              <!-- Source Pills -->
              <div class="flex items-center gap-0.5 rounded-full bg-muted p-0.5">
                <button
                  v-for="opt in [
                    { id: '', label: '全部来源' },
                    { id: 'web', label: '网页会话' },
                    { id: 'api_key', label: 'API 密钥' },
                  ] as const"
                  :key="opt.id || 'all'"
                  type="button"
                  class="rounded-full px-2.5 py-1 text-[11.5px] transition-colors"
                  :class="
                    traceSource === opt.id
                      ? 'bg-card font-medium text-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground'
                  "
                  @click="setTraceSource(opt.id)"
                >
                  {{ opt.label }}
                </button>
              </div>

              <!-- Days Pills -->
              <div class="flex items-center gap-0.5 rounded-full bg-muted p-0.5">
                <button
                  v-for="opt in [
                    { v: 1, label: '24h' },
                    { v: 7, label: '7天' },
                    { v: 30, label: '30天' },
                    { v: 0, label: '全部' },
                  ]"
                  :key="opt.v"
                  type="button"
                  class="rounded-full px-2.5 py-1 text-[11.5px] transition-colors"
                  :class="
                    traceDays === opt.v
                      ? 'bg-card font-medium text-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground'
                  "
                  @click="setTraceDays(opt.v)"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <Select :model-value="traceMode" @update:model-value="handleTraceModeChange">
                <SelectTrigger class="h-8 w-[144px] text-xs">
                  <SelectValue placeholder="全部模式" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="ALL_VALUE" class="text-xs">全部模式</SelectItem>
                  <SelectItem v-for="m in meta.modes" :key="m.key" :value="m.key" class="text-xs">
                    {{ m.label }}
                  </SelectItem>
                </SelectContent>
              </Select>

              <Select :model-value="traceStatus" @update:model-value="handleTraceStatusChange">
                <SelectTrigger class="h-8 w-[112px] text-xs">
                  <SelectValue placeholder="全部状态" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="ALL_VALUE" class="text-xs">全部状态</SelectItem>
                  <SelectItem value="ok" class="text-xs">成功</SelectItem>
                  <SelectItem value="interrupted" class="text-xs">待审批</SelectItem>
                  <SelectItem value="error" class="text-xs">异常</SelectItem>
                </SelectContent>
              </Select>

              <Select :model-value="traceModel" @update:model-value="handleTraceModelChange">
                <SelectTrigger class="h-8 w-[160px] text-xs">
                  <SelectValue placeholder="全部模型" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="ALL_VALUE" class="text-xs">全部模型</SelectItem>
                  <SelectItem
                    v-for="m in meta.models"
                    :key="m"
                    :value="m"
                    class="font-mono text-xs"
                  >
                    {{ m }}
                  </SelectItem>
                </SelectContent>
              </Select>

              <Select :model-value="traceSortBy" @update:model-value="handleTraceSortChange">
                <SelectTrigger class="h-8 w-[132px] text-xs">
                  <SelectValue placeholder="排序方式" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="created_at" class="text-xs">最新调用</SelectItem>
                  <SelectItem value="latency_ms" class="text-xs">耗时最高</SelectItem>
                  <SelectItem value="total_tokens" class="text-xs">Token 最多</SelectItem>
                  <SelectItem value="ttft_ms" class="text-xs">TTFT 最高</SelectItem>
                  <SelectItem value="cost_usd" class="text-xs">费用最高</SelectItem>
                </SelectContent>
              </Select>

              <button
                type="button"
                class="inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-xs transition-colors"
                :class="
                  traceHasToolsOnly
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border bg-card text-muted-foreground hover:text-foreground'
                "
                @click="toggleToolsOnly"
              >
                <Wrench class="size-3" />
                仅含工具调用
              </button>

              <Button
                v-if="hasActiveTraceFilter"
                variant="ghost"
                size="sm"
                class="h-8 rounded-full text-xs text-muted-foreground"
                @click="resetTraceFilters"
              >
                <RotateCcw class="size-3" />
                重置筛选
              </Button>
            </div>

            <!-- Active Context Pills -->
            <div
              v-if="
                traceApiKeyId || traceAgentId || tracePromptId || traceRequestId || traceUsername
              "
              class="flex flex-wrap items-center gap-1.5"
            >
              <div
                v-if="traceAgentId"
                class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-pill px-2.5 py-1 text-[11px]"
              >
                <Bot class="size-3 text-muted-foreground" />
                <span class="font-mono">Agent: {{ traceAgentId.slice(0, 8) }}...</span>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="size-4 p-0"
                  aria-label="清除智能体筛选"
                  @click="clearAgentFilter"
                >
                  <X class="size-3" />
                </Button>
              </div>
              <div
                v-if="tracePromptId"
                class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-pill px-2.5 py-1 text-[11px]"
              >
                <FileText class="size-3 text-muted-foreground" />
                <span class="font-mono">Prompt: {{ tracePromptId.slice(0, 8) }}...</span>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="size-4 p-0"
                  aria-label="清除提示词筛选"
                  @click="clearPromptFilter"
                >
                  <X class="size-3" />
                </Button>
              </div>
              <div
                v-if="traceApiKeyId"
                class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-pill px-2.5 py-1 text-[11px]"
              >
                <KeyRound class="size-3 text-muted-foreground" />
                <span class="font-mono">API Key: {{ traceApiKeyId.slice(0, 8) }}...</span>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="size-4 p-0"
                  aria-label="清除密钥筛选"
                  @click="clearApiKeyFilter"
                >
                  <X class="size-3" />
                </Button>
              </div>
              <div
                v-if="traceUsername"
                class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-pill px-2.5 py-1 text-[11px]"
              >
                <User class="size-3 text-muted-foreground" />
                <span>成员: {{ traceUsername }}</span>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="size-4 p-0"
                  aria-label="清除成员筛选"
                  @click="clearUsernameFilter"
                >
                  <X class="size-3" />
                </Button>
              </div>
              <div
                v-if="traceRequestId"
                class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-pill px-2.5 py-1 text-[11px]"
              >
                <Activity class="size-3 text-muted-foreground" />
                <span class="font-mono">Request: {{ traceRequestId.slice(0, 12) }}...</span>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="size-4 p-0"
                  aria-label="清除请求 ID 筛选"
                  @click="clearRequestIdFilter"
                >
                  <X class="size-3" />
                </Button>
              </div>
            </div>
          </div>

          <!-- Traces Table -->
          <div class="overflow-x-auto rounded-2xl border border-border bg-card">
            <table class="w-full min-w-[780px] text-left text-[13px]">
              <thead
                class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
              >
                <tr>
                  <th class="px-4 py-3">追踪 ID / 问题摘要</th>
                  <th class="px-4 py-3">模型</th>
                  <th class="px-4 py-3">状态</th>
                  <th class="px-4 py-3">来源 / 成员</th>
                  <th class="px-4 py-3 text-right">Token / 费用</th>
                  <th class="px-4 py-3 text-right">TTFT / 总耗时</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/70">
                <tr
                  v-for="tr in traces"
                  :key="tr.id"
                  class="cursor-pointer transition-colors duration-150 hover:bg-surface-subtle"
                  @click="openTraceRow(tr)"
                >
                  <td class="max-w-[340px] px-4 py-3">
                    <p class="truncate font-medium text-foreground">
                      {{ tr.query_preview || `${tr.mode} 调用` }}
                    </p>
                    <div
                      class="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[10.5px] text-muted-foreground"
                    >
                      <span>{{ tr.id }}</span>
                      <span>· {{ formatDateTime(tr.timestamp) }}</span>
                      <span class="rounded-full bg-surface-pill px-1.5 py-0 font-sans text-[10px]">
                        {{ modeLabelMap.get(tr.mode) || tr.mode }}
                      </span>
                      <span
                        v-if="tr.agent_name"
                        class="inline-flex items-center gap-0.5 rounded-full bg-surface-pill px-1.5 py-0 font-sans text-[10px] text-foreground"
                      >
                        <Bot class="size-2.5" />
                        {{ tr.agent_name }}
                      </span>
                      <span
                        v-if="tr.tool_calls_count > 0"
                        class="inline-flex items-center gap-0.5 rounded-full bg-surface-pill px-1.5 py-0 text-[10px] text-foreground"
                      >
                        <Wrench class="size-2.5" />
                        {{ tr.tool_calls_count }}
                      </span>
                    </div>
                  </td>
                  <td class="px-4 py-3 font-mono text-xs">{{ tr.model }}</td>
                  <td class="px-4 py-3">
                    <span
                      class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                      :class="traceStatusMeta(tr.status).cls"
                    >
                      {{ traceStatusMeta(tr.status).label }}
                    </span>
                  </td>
                  <td class="px-4 py-3 text-xs">
                    <p class="text-foreground">{{ tr.username || 'system' }}</p>
                    <span
                      v-if="tr.api_key_id"
                      class="mt-0.5 inline-flex items-center gap-1 rounded-full bg-surface-pill px-2 py-0 font-mono text-[10px] text-muted-foreground"
                    >
                      <KeyRound class="size-2.5" />
                      {{ tr.api_key_name || tr.api_key_prefix || 'API Key' }}
                    </span>
                  </td>
                  <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                    <p class="text-foreground">{{ tr.total_tokens.toLocaleString() }}</p>
                    <p class="text-[10.5px] text-muted-foreground">{{ formatCost(tr.cost_usd) }}</p>
                  </td>
                  <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                    <p
                      :class="
                        tr.latency_ms >= slowThresholdMs
                          ? 'font-semibold text-amber-700 dark:text-amber-300'
                          : 'text-foreground'
                      "
                    >
                      {{ tr.latency_ms }} ms
                    </p>
                    <p class="text-[10.5px] text-muted-foreground">TTFT {{ tr.ttft_ms }} ms</p>
                  </td>
                </tr>
                <tr v-if="tracesQuery.isLoading.value && !traces.length">
                  <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
                    正在加载调用追踪记录...
                  </td>
                </tr>
                <tr v-else-if="!traces.length">
                  <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
                    暂无匹配的调用追踪记录
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- Traces Pagination -->
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span
              >共 {{ traceTotal.toLocaleString() }} 条 · 第 {{ tracePage }} /
              {{ traceTotalPages }} 页</span
            >
            <div class="flex items-center gap-1.5">
              <Button
                variant="outline"
                size="xs"
                class="rounded-full"
                :disabled="tracePage <= 1"
                @click="prevTracePage"
              >
                <ChevronLeft class="size-3.5" />
                上一页
              </Button>
              <Button
                variant="outline"
                size="xs"
                class="rounded-full"
                :disabled="tracePage >= traceTotalPages"
                @click="nextTracePage"
              >
                下一页
                <ChevronRight class="size-3.5" />
              </Button>
            </div>
          </div>
        </TabsContent>

        <!-- ── Audit Logs Tab ── -->
        <TabsContent value="audit" class="mt-4 space-y-4">
          <!-- 4 Clickable KPI Cards -->
          <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <button
              type="button"
              class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
              :class="auditRisk === '' ? 'border-foreground/40' : 'border-border'"
              @click="setAuditRisk('')"
            >
              <p class="text-[11.5px] text-muted-foreground">审计事件总数</p>
              <p class="mt-1 font-mono text-xl font-semibold tracking-tight tabular-nums">
                {{ auditStats.total.toLocaleString() }}
              </p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
                低风险 {{ auditStats.low_risk }}
              </p>
            </button>

            <button
              type="button"
              class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
              :class="auditRisk === 'high' ? 'border-destructive/60' : 'border-border'"
              @click="setAuditRisk('high')"
            >
              <p class="text-[11.5px] text-muted-foreground">高危操作</p>
              <p
                class="mt-1 font-mono text-xl font-semibold tracking-tight tabular-nums"
                :class="auditStats.high_risk > 0 ? 'text-destructive' : 'text-foreground'"
              >
                {{ auditStats.high_risk.toLocaleString() }}
              </p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground">删除 / 吊销 / 清理 / 权限</p>
            </button>

            <button
              type="button"
              class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
              :class="auditRisk === 'medium' ? 'border-amber-500/60' : 'border-border'"
              @click="setAuditRisk('medium')"
            >
              <p class="text-[11.5px] text-muted-foreground">中风险操作</p>
              <p
                class="mt-1 font-mono text-xl font-semibold tracking-tight tabular-nums"
                :class="
                  auditStats.medium_risk > 0
                    ? 'text-amber-700 dark:text-amber-300'
                    : 'text-foreground'
                "
              >
                {{ auditStats.medium_risk.toLocaleString() }}
              </p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground">新建 / 修改 / 轮换 / 发布</p>
            </button>

            <div class="rounded-2xl border border-border bg-card p-4 text-left">
              <p class="text-[11.5px] text-muted-foreground">活跃操作人 / 来源 IP</p>
              <p class="mt-1 font-mono text-xl font-semibold tracking-tight tabular-nums">
                {{ auditStats.unique_users.toLocaleString() }}
              </p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
                {{ auditStats.unique_ips }} 个独立 IP
              </p>
            </div>
          </div>

          <!-- Audit Filter Bar -->
          <div class="flex flex-wrap items-center gap-2">
            <div class="relative min-w-[220px] flex-1 sm:max-w-xs">
              <Search
                class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                v-model="auditSearchText"
                placeholder="搜索操作人、动作、资源、IP 或 Request ID..."
                class="h-8 pl-8 text-xs"
              />
            </div>

            <!-- Risk Pills -->
            <div class="flex items-center gap-0.5 rounded-full bg-muted p-0.5">
              <button
                v-for="opt in [
                  { id: '', label: '全部风险' },
                  { id: 'high', label: '高危' },
                  { id: 'medium', label: '中风险' },
                  { id: 'low', label: '低风险' },
                ] as const"
                :key="opt.id || 'all'"
                type="button"
                class="rounded-full px-2.5 py-1 text-[11.5px] transition-colors"
                :class="
                  auditRisk === opt.id
                    ? 'bg-card font-medium text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                "
                @click="setAuditRisk(opt.id)"
              >
                {{ opt.label }}
              </button>
            </div>

            <Select :model-value="auditCategory" @update:model-value="handleAuditCategoryChange">
              <SelectTrigger class="h-8 w-[150px] text-xs">
                <SelectValue placeholder="全部分类" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="ALL_VALUE" class="text-xs">全部分类</SelectItem>
                <SelectItem
                  v-for="cat in meta.audit_categories"
                  :key="cat.key"
                  :value="cat.key"
                  class="text-xs"
                >
                  {{ cat.label }}
                </SelectItem>
              </SelectContent>
            </Select>

            <!-- Days Pills -->
            <div class="flex items-center gap-0.5 rounded-full bg-muted p-0.5">
              <button
                v-for="opt in [
                  { v: 1, label: '24h' },
                  { v: 7, label: '7天' },
                  { v: 30, label: '30天' },
                  { v: 0, label: '全部' },
                ]"
                :key="opt.v"
                type="button"
                class="rounded-full px-2.5 py-1 text-[11.5px] transition-colors"
                :class="
                  auditDays === opt.v
                    ? 'bg-card font-medium text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                "
                @click="setAuditDays(opt.v)"
              >
                {{ opt.label }}
              </button>
            </div>

            <Button
              v-if="hasActiveAuditFilter"
              variant="ghost"
              size="sm"
              class="h-8 rounded-full text-xs text-muted-foreground"
              @click="resetAuditFilters"
            >
              <RotateCcw class="size-3" />
              重置筛选
            </Button>
          </div>

          <!-- Audit Context Pills -->
          <div v-if="auditRequestId || auditUsername" class="flex flex-wrap items-center gap-1.5">
            <div
              v-if="auditUsername"
              class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-pill px-2.5 py-1 text-[11px]"
            >
              <User class="size-3 text-muted-foreground" />
              <span>成员: {{ auditUsername }}</span>
              <Button
                variant="ghost"
                size="icon-xs"
                class="size-4 p-0"
                aria-label="清除成员筛选"
                @click="clearUsernameFilter"
              >
                <X class="size-3" />
              </Button>
            </div>
            <div
              v-if="auditRequestId"
              class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-pill px-2.5 py-1 text-[11px]"
            >
              <Activity class="size-3 text-muted-foreground" />
              <span class="font-mono">Request: {{ auditRequestId.slice(0, 12) }}...</span>
              <Button
                variant="ghost"
                size="icon-xs"
                class="size-4 p-0"
                aria-label="清除请求 ID 筛选"
                @click="clearRequestIdFilter"
              >
                <X class="size-3" />
              </Button>
            </div>
          </div>

          <!-- Audit Table -->
          <div class="overflow-x-auto rounded-2xl border border-border bg-card">
            <table class="w-full min-w-[780px] text-left text-[13px]">
              <thead
                class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
              >
                <tr>
                  <th class="px-4 py-3">时间</th>
                  <th class="px-4 py-3">操作人</th>
                  <th class="px-4 py-3">风险</th>
                  <th class="px-4 py-3">动作</th>
                  <th class="px-4 py-3">分类 / 资源对象</th>
                  <th class="px-4 py-3">IP / Request ID</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/70">
                <tr
                  v-for="a in auditLogs"
                  :key="a.id"
                  class="cursor-pointer transition-colors duration-150 hover:bg-surface-subtle"
                  @click="openAuditRow(a)"
                >
                  <td class="whitespace-nowrap px-4 py-3 text-xs text-muted-foreground">
                    {{ formatDateTime(a.created_at) }}
                  </td>
                  <td class="px-4 py-3 font-medium">{{ a.username || 'system' }}</td>
                  <td class="px-4 py-3">
                    <span
                      class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                      :class="riskMeta(a.risk).cls"
                    >
                      {{ riskMeta(a.risk).label }}
                    </span>
                  </td>
                  <td class="px-4 py-3">
                    <p class="font-medium text-foreground">{{ a.action_label || a.action }}</p>
                    <p class="font-mono text-[10.5px] text-muted-foreground">{{ a.action }}</p>
                  </td>
                  <td class="max-w-[260px] px-4 py-3 text-xs text-muted-foreground">
                    <p class="truncate text-foreground">
                      {{ a.category_label || a.category || '—' }}
                      <span
                        v-if="a.resource_type"
                        class="font-mono text-[11px] text-muted-foreground"
                      >
                        · {{ a.resource_type }} {{ a.resource_id }}
                      </span>
                    </p>
                    <p v-if="detailSummary(a.detail)" class="truncate text-[10.5px]">
                      {{ detailSummary(a.detail) }}
                    </p>
                  </td>
                  <td class="px-4 py-3 font-mono text-xs text-muted-foreground">
                    <p>{{ a.ip_address || '—' }}</p>
                    <p v-if="a.request_id" class="text-[10px]">{{ a.request_id.slice(0, 10) }}</p>
                  </td>
                </tr>
                <tr v-if="auditQuery.isLoading.value && !auditLogs.length">
                  <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
                    正在加载审计日志...
                  </td>
                </tr>
                <tr v-else-if="!auditLogs.length">
                  <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
                    暂无匹配的审计日志
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- Audit Pagination -->
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span
              >共 {{ auditTotal.toLocaleString() }} 条 · 第 {{ auditPage }} /
              {{ auditTotalPages }} 页</span
            >
            <div class="flex items-center gap-1.5">
              <Button
                variant="outline"
                size="xs"
                class="rounded-full"
                :disabled="auditPage <= 1"
                @click="prevAuditPage"
              >
                <ChevronLeft class="size-3.5" />
                上一页
              </Button>
              <Button
                variant="outline"
                size="xs"
                class="rounded-full"
                :disabled="auditPage >= auditTotalPages"
                @click="nextAuditPage"
              >
                下一页
                <ChevronRight class="size-3.5" />
              </Button>
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>

    <!-- Drawers & Dialogs -->
    <TraceDetailSheet
      v-model:open="traceSheetOpen"
      :trace-id="selectedTraceId"
      :can-manage-evals="canManageEvals"
      @select-trace="openTraceSheet"
      @filter-by-user="handleFilterByUser"
      @filter-by-api-key="handleFilterByApiKey"
      @filter-by-agent="handleFilterByAgent"
      @filter-by-request-id="handleFilterByRequestId"
      @open-eval-dialog="handleOpenEvalDialog"
    />

    <AuditDetailSheet
      v-model:open="auditSheetOpen"
      :log-id="selectedAuditId"
      @filter-by-request-id="handleFilterAuditReqFromSheet"
      @open-trace="openTraceSheet"
    />

    <TraceToEvalDialog
      v-model:open="evalDialogOpen"
      :trace="evalTargetTrace"
      @saved="handleEvalSaved"
    />

    <LogsCleanupDialog v-model:open="cleanupOpen" @cleaned="handleCleaned" />
  </div>
</template>
