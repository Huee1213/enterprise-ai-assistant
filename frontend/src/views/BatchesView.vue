<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  DatabaseZap,
  ExternalLink,
  MoreHorizontal,
  Radio,
  RotateCcw,
  RotateCw,
  ScrollText,
  Search,
  Square,
  Trash2,
} from '@lucide/vue'
import {
  batchRetryJobs,
  cancelJob,
  cleanupJobs,
  consumeJobsEvents,
  deleteJob,
  retryJob,
  triggerReindexJob,
} from '@/api/jobs'
import { useHealthQuery } from '@/queries/health'
import { useInvalidateJobs, useJobsPageQuery, useWorkerDiagnosticsQuery } from '@/queries/jobs'
import { useAuthStore } from '@/stores/auth'
import { formatRelativeTime } from '@/utils/format'
import type { BackgroundJobItem } from '@/types'
import JobCleanupDialog from '@/components/batches/JobCleanupDialog.vue'
import JobDetailSheet from '@/components/batches/JobDetailSheet.vue'
import WorkerDiagnosticsPanel from '@/components/batches/WorkerDiagnosticsPanel.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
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

const ALL_VALUE = '__all__'

const router = useRouter()
const auth = useAuthStore()

const statusFilter = ref<
  | 'all'
  | 'active'
  | 'queued'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'failed_or_cancelled'
>('all')
const typeFilter = ref(ALL_VALUE)
const searchText = ref('')
const debouncedSearch = ref('')
const page = ref(1)
const pageSize = ref(15)

const selectedIds = ref<string[]>([])
const diagOpen = ref(false)
const cleanupOpen = ref(false)
const liveEnabled = ref(true)
const sseConnected = ref(false)
const livePatchMap = ref<Record<string, BackgroundJobItem>>({})

const detailJobId = ref<string | null>(null)
const detailOpen = ref(false)
const busyId = ref<string | null>(null)
const opsBusy = ref(false)

const deleteTarget = ref<BackgroundJobItem | null>(null)
const batchDeleteOpen = ref(false)
const deleting = ref(false)

let searchTimer: number | null = null
let sseAbort: AbortController | null = null

watch(searchText, (val) => {
  if (searchTimer !== null) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    debouncedSearch.value = val.trim()
    page.value = 1
  }, 220)
})

const canTriggerReindex = computed(() => auth.hasPermission('agent.config'))

const queryParams = computed(() => ({
  status: statusFilter.value === 'all' ? '' : statusFilter.value,
  job_type: typeFilter.value === ALL_VALUE ? '' : typeFilter.value,
  q: debouncedSearch.value,
  page: page.value,
  page_size: pageSize.value,
}))

const jobsPageQuery = useJobsPageQuery(queryParams, true)
const diagnosticsQuery = useWorkerDiagnosticsQuery(true)
const healthQuery = useHealthQuery({ poll: false })
const invalidateJobs = useInvalidateJobs()

const stats = computed(
  () =>
    jobsPageQuery.data.value?.stats ?? {
      total: 0,
      queued: 0,
      running: 0,
      active: 0,
      completed: 0,
      failed: 0,
      cancelled: 0,
      success_rate: 100,
      avg_duration_seconds: 0,
      by_type: {},
    },
)

const total = computed(() => jobsPageQuery.data.value?.total ?? 0)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

const jobs = computed<BackgroundJobItem[]>(() => {
  const base = jobsPageQuery.data.value?.items ?? []
  return base.map((item) => livePatchMap.value[item.id] ?? item)
})

const activeDetailJob = computed<BackgroundJobItem | null>(() => {
  if (!detailJobId.value) return null
  return (
    livePatchMap.value[detailJobId.value] ??
    jobs.value.find((j) => j.id === detailJobId.value) ??
    null
  )
})

const diagnostics = computed(() => diagnosticsQuery.data.value ?? null)
const workerAlive = computed(
  () => diagnostics.value?.worker_alive ?? healthQuery.data.value?.worker_alive ?? true,
)

const hasFilters = computed(
  () =>
    statusFilter.value !== 'all' ||
    typeFilter.value !== ALL_VALUE ||
    Boolean(searchText.value.trim()),
)

const selectableOnPage = computed(() => jobs.value.map((j) => j.id))
const allSelectedOnPage = computed(
  () =>
    selectableOnPage.value.length > 0 &&
    selectableOnPage.value.every((id) => selectedIds.value.includes(id)),
)

watch(jobs, () => {
  const currentSet = new Set(jobs.value.map((j) => j.id))
  selectedIds.value = selectedIds.value.filter((id) => currentSet.has(id))
})

const filterOptions: Array<{
  id: 'all' | 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  label: string
}> = [
  { id: 'all', label: '全部' },
  { id: 'queued', label: '排队中' },
  { id: 'running', label: '运行中' },
  { id: 'completed', label: '已完成' },
  { id: 'failed', label: '失败' },
  { id: 'cancelled', label: '已中止' },
]

function statusInfo(status: string) {
  if (status === 'running') {
    return { label: '运行中', cls: 'bg-sky-500/10 text-sky-700 dark:text-sky-400' }
  }
  if (status === 'queued') {
    return { label: '排队中', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  if (status === 'completed') {
    return { label: '已完成', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  }
  if (status === 'cancelled') {
    return { label: '已中止', cls: 'bg-muted text-muted-foreground' }
  }
  return { label: '失败', cls: 'bg-destructive/10 text-destructive' }
}

function typeLabel(jobType: string) {
  if (jobType === 'doc_ingest') return '文档解析'
  if (jobType === 'kb_reindex') return '知识库重索引'
  if (jobType === 'eval_run') return '批量评测'
  if (jobType === 'embedding_reindex') return '索引重建'
  return jobType
}

function stopSse() {
  if (sseAbort) {
    sseAbort.abort()
    sseAbort = null
  }
  sseConnected.value = false
}

function startSse() {
  if (!liveEnabled.value || sseAbort) return
  sseAbort = new AbortController()
  void consumeJobsEvents((ev) => {
    if (ev.event === 'connected') {
      sseConnected.value = true
    } else if (ev.event === 'job_update' && ev.data && typeof ev.data === 'object') {
      const updated = ev.data as BackgroundJobItem
      if (updated.id) {
        livePatchMap.value = { ...livePatchMap.value, [updated.id]: updated }
        if (['completed', 'failed', 'cancelled', 'queued'].includes(updated.status)) {
          void invalidateJobs()
        }
      }
    }
  }, sseAbort.signal)
    .catch(() => {
      sseConnected.value = false
    })
    .finally(() => {
      sseConnected.value = false
    })
}

watch(liveEnabled, (enabled) => {
  if (enabled) startSse()
  else stopSse()
})

onMounted(() => {
  if (liveEnabled.value) startSse()
})

onUnmounted(() => {
  stopSse()
  if (searchTimer !== null) window.clearTimeout(searchTimer)
})

function toggleLive() {
  liveEnabled.value = !liveEnabled.value
}

function toggleDiagnostics() {
  diagOpen.value = !diagOpen.value
}

async function refreshDiagnostics() {
  await invalidateJobs()
}

function setStatusFilter(val: typeof statusFilter.value) {
  statusFilter.value = statusFilter.value === val && val !== 'all' ? 'all' : val
  page.value = 1
}

function setAllFilter() {
  statusFilter.value = 'all'
  page.value = 1
}

function resetFilters() {
  statusFilter.value = 'all'
  typeFilter.value = ALL_VALUE
  searchText.value = ''
  debouncedSearch.value = ''
  page.value = 1
}

function toggleAllOnPage(val: boolean | 'indeterminate') {
  selectedIds.value = val === true ? [...selectableOnPage.value] : []
}

function toggleRow(jobId: string, val: boolean | 'indeterminate') {
  if (val === true) {
    if (!selectedIds.value.includes(jobId)) selectedIds.value = [...selectedIds.value, jobId]
  } else {
    selectedIds.value = selectedIds.value.filter((id) => id !== jobId)
  }
}

function clearSelection() {
  selectedIds.value = []
}

function prevPage() {
  if (page.value > 1) page.value -= 1
}

function nextPage() {
  if (page.value < totalPages.value) page.value += 1
}

function openDetails(job: BackgroundJobItem) {
  detailJobId.value = job.id
  detailOpen.value = true
}

function navigateTarget(job: BackgroundJobItem) {
  if (job.job_type === 'eval_run' && job.target_id) {
    void router.push({ path: '/evaluations', query: { run: job.target_id } })
  } else if (job.job_type === 'doc_ingest' || job.job_type === 'kb_reindex') {
    void router.push('/storage')
  } else if (job.job_type === 'embedding_reindex') {
    void router.push('/settings')
  }
}

async function handleRetry(job: BackgroundJobItem) {
  busyId.value = job.id
  try {
    const updated = await retryJob(job.id)
    livePatchMap.value = { ...livePatchMap.value, [updated.id]: updated }
    await invalidateJobs()
    if (updated.status === 'failed') {
      toast.error(updated.error_message || `任务「${job.name}」重试仍失败`)
    } else if (updated.status === 'running' || updated.status === 'queued') {
      toast.info(`任务「${job.name}」已重新入队执行`)
    } else {
      toast.success(`任务「${job.name}」重试完成`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '任务重试失败')
  } finally {
    busyId.value = null
  }
}

async function handleCancel(job: BackgroundJobItem, force = false) {
  busyId.value = job.id
  try {
    const updated = await cancelJob(job.id, force)
    livePatchMap.value = { ...livePatchMap.value, [updated.id]: updated }
    await invalidateJobs()
    toast.info(force ? `已强制中止「${job.name}」` : `已发送中止信号：${job.name}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '中止任务失败')
  } finally {
    busyId.value = null
  }
}

async function handleTriggerReindex() {
  if (opsBusy.value) return
  opsBusy.value = true
  try {
    const job = await triggerReindexJob()
    await invalidateJobs()
    if (job.status === 'failed') {
      toast.error(job.error_message || '全量向量重索引失败')
    } else if (job.status === 'completed') {
      toast.success('全量向量重索引已完成')
    } else {
      toast.info('已发起全量向量重索引任务')
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '发起重索引失败')
  } finally {
    opsBusy.value = false
  }
}

async function handleRetryAllFailed() {
  if (opsBusy.value) return
  opsBusy.value = true
  try {
    const res = await batchRetryJobs({ retry_all_failed: true })
    await invalidateJobs()
    toast.success(`已重新触发 ${res.retried_count} 个失败任务`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量重试失败')
  } finally {
    opsBusy.value = false
  }
}

async function handleBatchRetrySelected() {
  if (!selectedIds.value.length || opsBusy.value) return
  opsBusy.value = true
  try {
    const res = await batchRetryJobs({ job_ids: [...selectedIds.value] })
    selectedIds.value = []
    await invalidateJobs()
    toast.success(`已重试 ${res.retried_count} 个任务（跳过 ${res.skipped_count} 个）`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量重试失败')
  } finally {
    opsBusy.value = false
  }
}

function openCleanupDialog() {
  cleanupOpen.value = true
}

async function onCleaned() {
  livePatchMap.value = {}
  selectedIds.value = []
  await invalidateJobs()
}

function askDelete(job: BackgroundJobItem) {
  deleteTarget.value = job
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    const targetId = deleteTarget.value.id
    await deleteJob(targetId)
    deleteTarget.value = null
    if (detailJobId.value === targetId) detailOpen.value = false
    const nextMap = { ...livePatchMap.value }
    delete nextMap[targetId]
    livePatchMap.value = nextMap
    await invalidateJobs()
    toast.success('已删除任务记录')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除任务记录失败')
  } finally {
    deleting.value = false
  }
}

function askBatchDelete() {
  if (selectedIds.value.length) batchDeleteOpen.value = true
}

function cancelBatchDelete() {
  batchDeleteOpen.value = false
}

async function confirmBatchDelete() {
  if (!selectedIds.value.length || deleting.value) return
  deleting.value = true
  try {
    const res = await cleanupJobs({ job_ids: [...selectedIds.value] })
    batchDeleteOpen.value = false
    selectedIds.value = []
    livePatchMap.value = {}
    await invalidateJobs()
    toast.success(`已删除 ${res.deleted_count} 条终态任务记录`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量删除失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-5">
      <!-- Page Header -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">异步任务</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            Taskiq 批处理队列监控、实时日志追踪、故障重试与节点诊断
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" class="rounded-full px-3 text-xs" @click="toggleLive">
            <Radio
              class="size-3.5"
              :class="
                liveEnabled
                  ? sseConnected
                    ? 'animate-pulse text-emerald-600 dark:text-emerald-400'
                    : 'text-sky-600 dark:text-sky-400'
                  : 'text-muted-foreground'
              "
            />
            {{ liveEnabled ? '实时推送' : '已暂停' }}
          </Button>

          <button
            type="button"
            class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs transition-colors"
            :class="
              workerAlive
                ? 'border-emerald-500/30 bg-emerald-500/5 text-emerald-700 dark:text-emerald-400'
                : 'border-amber-500/30 bg-amber-500/5 text-amber-700 dark:text-amber-400'
            "
            @click="toggleDiagnostics"
          >
            <span
              class="size-1.5 rounded-full"
              :class="workerAlive ? 'bg-emerald-500' : 'bg-amber-500'"
            />
            {{ workerAlive ? `节点在线 (${diagnostics?.nodes?.length || 1})` : '执行节点待心跳' }}
            <ChevronDown
              class="size-3 transition-transform duration-200"
              :class="diagOpen ? 'rotate-180' : ''"
            />
          </button>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <Button size="sm" class="rounded-full px-3.5 text-xs" :disabled="opsBusy">
                <MoreHorizontal class="size-3.5" />
                运维操作
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem v-if="canTriggerReindex" @select="handleTriggerReindex">
                <DatabaseZap class="size-3.5" />
                发起全量向量重索引
              </DropdownMenuItem>
              <DropdownMenuItem :disabled="stats.failed === 0" @select="handleRetryAllFailed">
                <RotateCw class="size-3.5" />
                一键重试全部失败（{{ stats.failed }}）
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem @select="openCleanupDialog">
                <Trash2 class="size-3.5" />
                清理历史任务记录
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      <!-- Expandable Worker Diagnostics -->
      <Transition name="panel-fade">
        <WorkerDiagnosticsPanel
          v-if="diagOpen"
          :diagnostics="diagnostics"
          :loading="diagnosticsQuery.isLoading?.value ?? false"
          @refresh="refreshDiagnostics"
        />
      </Transition>

      <!-- 4 Interactive KPI Cards -->
      <div class="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-all duration-150 hover:border-foreground/25"
          :class="
            statusFilter === 'all' ? 'border-foreground ring-1 ring-foreground/15' : 'border-border'
          "
          @click="setAllFilter"
        >
          <p class="text-xs text-muted-foreground">总任务数</p>
          <div class="mt-2 flex items-baseline gap-2">
            <span class="text-2xl font-bold tabular-nums">{{ stats.total }}</span>
            <span class="text-[11px] text-muted-foreground tabular-nums">
              成功率 {{ stats.success_rate }}%
            </span>
          </div>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            平均耗时 {{ stats.avg_duration_seconds }}s
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-all duration-150 hover:border-foreground/25"
          :class="
            statusFilter === 'active'
              ? 'border-foreground ring-1 ring-foreground/15'
              : 'border-border'
          "
          @click="setStatusFilter('active')"
        >
          <p class="text-xs text-muted-foreground">运行 / 排队中</p>
          <p class="mt-2 text-2xl font-bold text-sky-700 tabular-nums dark:text-sky-400">
            {{ stats.active }}
          </p>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            运行 {{ stats.running }} · 排队 {{ stats.queued }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-all duration-150 hover:border-foreground/25"
          :class="
            statusFilter === 'completed'
              ? 'border-foreground ring-1 ring-foreground/15'
              : 'border-border'
          "
          @click="setStatusFilter('completed')"
        >
          <p class="text-xs text-muted-foreground">已完成</p>
          <p class="mt-2 text-2xl font-bold text-emerald-700 tabular-nums dark:text-emerald-400">
            {{ stats.completed }}
          </p>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            解析 {{ stats.by_type?.doc_ingest ?? 0 }} · 评测 {{ stats.by_type?.eval_run ?? 0 }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-all duration-150 hover:border-foreground/25"
          :class="
            statusFilter === 'failed_or_cancelled'
              ? 'border-foreground ring-1 ring-foreground/15'
              : 'border-border'
          "
          @click="setStatusFilter('failed_or_cancelled')"
        >
          <p class="text-xs text-muted-foreground">失败 / 已中止</p>
          <p
            class="mt-2 text-2xl font-bold tabular-nums"
            :class="stats.failed > 0 ? 'text-destructive' : 'text-foreground'"
          >
            {{ stats.failed + stats.cancelled }}
          </p>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            失败 {{ stats.failed }} · 中止 {{ stats.cancelled }}
          </p>
        </button>
      </div>

      <!-- Filters Toolbar -->
      <div class="flex flex-wrap items-center gap-2">
        <div class="relative w-full sm:w-64">
          <Search
            class="pointer-events-none absolute top-2.5 left-3 size-3.5 text-muted-foreground"
          />
          <Input
            v-model="searchText"
            placeholder="搜索任务名、ID 或触发人..."
            class="h-9 pl-9 text-xs"
          />
        </div>

        <Select v-model="typeFilter">
          <SelectTrigger class="h-9 w-32 bg-card text-xs">
            <SelectValue placeholder="全部类型" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem :value="ALL_VALUE">全部类型</SelectItem>
            <SelectItem value="doc_ingest">文档解析</SelectItem>
            <SelectItem value="kb_reindex">知识库重索引</SelectItem>
            <SelectItem value="eval_run">批量评测</SelectItem>
            <SelectItem value="embedding_reindex">索引重建</SelectItem>
          </SelectContent>
        </Select>

        <div class="flex flex-wrap gap-1">
          <button
            v-for="opt in filterOptions"
            :key="opt.id"
            type="button"
            class="cursor-pointer rounded-full border px-3 py-1 text-xs transition-all duration-150 active:scale-[0.97]"
            :class="
              statusFilter === opt.id
                ? 'border-foreground bg-foreground text-background'
                : 'border-border bg-background text-muted-foreground hover:bg-accent'
            "
            @click="statusFilter = opt.id"
          >
            {{ opt.label }}
          </button>
        </div>

        <Button
          v-if="hasFilters"
          variant="ghost"
          size="xs"
          class="ml-auto text-xs"
          @click="resetFilters"
        >
          <RotateCcw class="size-3" />
          重置筛选
        </Button>
      </div>

      <!-- Contextual Batch Bar -->
      <div
        v-if="selectedIds.length"
        class="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-foreground/20 bg-surface-subtle px-4 py-2.5 text-xs"
      >
        <span class="font-medium tabular-nums">已选择 {{ selectedIds.length }} 项任务</span>
        <div class="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="xs"
            class="rounded-full"
            :disabled="opsBusy"
            @click="handleBatchRetrySelected"
          >
            <RotateCw class="size-3" />
            批量重试
          </Button>
          <Button
            variant="destructive"
            size="xs"
            class="rounded-full"
            :disabled="opsBusy"
            @click="askBatchDelete"
          >
            <Trash2 class="size-3" />
            批量删除
          </Button>
          <Button variant="ghost" size="xs" @click="clearSelection">取消</Button>
        </div>
      </div>

      <!-- Data Table -->
      <div class="overflow-x-auto rounded-2xl border border-border bg-card">
        <table class="w-full min-w-[820px] text-left text-[13px]">
          <thead
            class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
          >
            <tr>
              <th class="w-10 px-4 py-3">
                <Checkbox
                  :model-value="allSelectedOnPage"
                  aria-label="全选当前页任务"
                  @update:model-value="toggleAllOnPage"
                />
              </th>
              <th class="px-3 py-3">任务名称</th>
              <th class="px-3 py-3">类型</th>
              <th class="px-3 py-3">状态</th>
              <th class="w-48 px-3 py-3">进度</th>
              <th class="px-3 py-3">触发人</th>
              <th class="px-4 py-3 text-right">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border/70">
            <tr
              v-for="j in jobs"
              :key="j.id"
              class="transition-colors duration-150 hover:bg-surface-subtle"
            >
              <td class="px-4 py-3">
                <Checkbox
                  :model-value="selectedIds.includes(j.id)"
                  :aria-label="`选择任务 ${j.name}`"
                  @update:model-value="toggleRow(j.id, $event)"
                />
              </td>
              <td class="px-3 py-3">
                <div class="flex items-center gap-2">
                  <p class="font-medium">{{ j.name }}</p>
                  <span
                    v-if="(j.retry_count ?? 0) > 0"
                    class="rounded-full bg-surface-pill px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground tabular-nums"
                  >
                    ×{{ j.retry_count }}
                  </span>
                </div>
                <p class="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                  {{ j.id }} · {{ formatRelativeTime(j.created_at) }}
                  <span v-if="j.duration_label && j.duration_label !== '-'">
                    · 耗时 {{ j.duration_label }}
                  </span>
                </p>
              </td>
              <td class="px-3 py-3 text-xs text-muted-foreground">{{ typeLabel(j.job_type) }}</td>
              <td class="px-3 py-3">
                <span
                  class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                  :class="statusInfo(j.status).cls"
                >
                  {{ statusInfo(j.status).label }}
                </span>
              </td>
              <td class="px-3 py-3">
                <div class="flex items-center gap-2">
                  <Progress :model-value="j.progress" class="h-1.5 flex-1" />
                  <span class="w-9 text-right font-mono text-[11px] tabular-nums">
                    {{ j.progress }}%
                  </span>
                </div>
                <p
                  v-if="j.total > 0"
                  class="mt-0.5 font-mono text-[10px] text-muted-foreground tabular-nums"
                >
                  {{ j.processed }} / {{ j.total }}
                </p>
              </td>
              <td class="px-3 py-3 text-xs">{{ j.triggered_by || '系统' }}</td>
              <td class="px-4 py-3 text-right">
                <div class="inline-flex items-center gap-0.5">
                  <Button
                    v-if="j.job_type === 'eval_run' && j.target_id"
                    variant="ghost"
                    size="xs"
                    @click="navigateTarget(j)"
                  >
                    <ExternalLink class="size-3" />
                    查看报告
                  </Button>
                  <Button
                    v-if="j.status === 'failed' || j.status === 'cancelled'"
                    variant="ghost"
                    size="xs"
                    :disabled="busyId === j.id"
                    @click="handleRetry(j)"
                  >
                    <RotateCw class="size-3" />
                    重试
                  </Button>
                  <Button
                    v-if="j.status === 'queued' || j.status === 'running'"
                    variant="ghost"
                    size="xs"
                    :disabled="busyId === j.id"
                    @click="handleCancel(j, false)"
                  >
                    <Square class="size-3" />
                    中止
                  </Button>
                  <Button variant="ghost" size="xs" @click="openDetails(j)">
                    <ScrollText class="size-3" />
                    日志
                  </Button>
                  <Button
                    v-if="j.status !== 'running'"
                    variant="ghost"
                    size="icon-xs"
                    class="text-muted-foreground hover:text-destructive"
                    aria-label="删除任务记录"
                    title="删除任务记录"
                    @click="askDelete(j)"
                  >
                    <Trash2 class="size-3.5" />
                  </Button>
                </div>
              </td>
            </tr>
            <tr v-if="!jobs.length">
              <td colspan="7" class="py-12 text-center text-xs text-muted-foreground">
                {{ hasFilters ? '未找到符合筛选条件的任务' : '暂无异步任务记录' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Pagination -->
      <div
        v-if="total > pageSize"
        class="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground"
      >
        <span class="tabular-nums"
          >共 {{ total }} 条任务 · 第 {{ page }} / {{ totalPages }} 页</span
        >
        <div class="flex items-center gap-1.5">
          <Button
            variant="outline"
            size="icon-xs"
            aria-label="上一页"
            title="上一页"
            :disabled="page <= 1"
            @click="prevPage"
          >
            <ChevronLeft class="size-3.5" />
          </Button>
          <Button
            variant="outline"
            size="icon-xs"
            aria-label="下一页"
            title="下一页"
            :disabled="page >= totalPages"
            @click="nextPage"
          >
            <ChevronRight class="size-3.5" />
          </Button>
        </div>
      </div>
    </div>

    <JobDetailSheet
      v-model:open="detailOpen"
      :job="activeDetailJob"
      :busy="Boolean(activeDetailJob && busyId === activeDetailJob.id)"
      @retry="handleRetry"
      @cancel="handleCancel"
      @delete="askDelete"
      @navigate-target="navigateTarget"
    />

    <JobCleanupDialog v-model:open="cleanupOpen" @cleaned="onCleaned" />

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除任务记录"
      :message="`确定删除「${deleteTarget?.name || ''}」的执行记录？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />

    <ConfirmDialog
      :open="batchDeleteOpen"
      title="批量删除任务记录"
      :message="`确定删除已勾选的 ${selectedIds.length} 条记录？（运行中与排队中任务将被跳过保护）`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmBatchDelete"
      @cancel="cancelBatchDelete"
    />
  </div>
</template>
