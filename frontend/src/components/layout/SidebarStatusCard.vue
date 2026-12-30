<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useDocumentVisibility, useIntervalFn } from '@vueuse/core'
import { Activity, BarChart3, ChevronRight, Layers, RefreshCw } from '@lucide/vue'
import { useJobsQuery } from '@/queries/jobs'
import { useAuthStore } from '@/stores/auth'
import type { HealthStatus, ServiceStatus, WorkspacesPayload } from '@/types'
import { formatCompactNumber, formatUptime } from '@/utils/format'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Progress } from '@/components/ui/progress'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

type ServiceHealthState = 'loading' | 'ok' | 'warn' | 'error'

interface NormalizedService {
  key: string
  name: string
  shortLabel: string
  state: ServiceHealthState
  info: string
  configurable?: boolean
}

const props = withDefaults(
  defineProps<{
    collapsed?: boolean
    workspacesPayload: WorkspacesPayload | null
    health: HealthStatus | null
    healthLoading?: boolean
    healthError?: boolean
    activeWorkspaceName?: string
  }>(),
  {
    collapsed: false,
    healthLoading: false,
    healthError: false,
    activeWorkspaceName: '默认企业空间',
  },
)

const emit = defineEmits<{
  refresh: []
  navigate: [path: string]
}>()

const auth = useAuthStore()
const popoverOpen = ref(false)

const canManageSettings = computed(
  () => auth.effectiveIsAdmin && auth.hasPermission('agent.config'),
)
const canViewUsage = computed(() => auth.effectiveIsAdmin && auth.hasPermission('audit.view'))
const canViewJobs = computed(() => auth.effectiveIsAdmin && auth.hasPermission('batches.view'))

const jobsQuery = useJobsQuery('', canViewJobs)

const activeJobsCount = computed(() => {
  if (!canViewJobs.value) return 0
  const list = jobsQuery.data.value ?? []
  return list.filter((j) => j.status === 'running' || j.status === 'queued').length
})

const failedJobsCount = computed(() => {
  if (!canViewJobs.value) return 0
  const list = jobsQuery.data.value ?? []
  return list.filter((j) => j.status === 'failed').length
})

function isHealthyStatus(status?: string): boolean {
  return status === 'connected' || status === 'configured' || status === 'ok'
}

function findRawService(services: ServiceStatus[], patterns: string[]): ServiceStatus | undefined {
  return services.find((s) => {
    const n = s.name.toLowerCase()
    return patterns.some((p) => n.includes(p))
  })
}

function resolveServiceState(
  raw: ServiceStatus | undefined,
  fallbackBool: boolean | undefined,
  isCore: boolean,
): ServiceHealthState {
  if (!props.health) {
    if (props.healthError) return 'error'
    return 'loading'
  }
  const ok = raw ? isHealthyStatus(raw.status) : Boolean(fallbackBool)
  if (ok) return 'ok'
  return isCore ? 'error' : 'warn'
}

function resolveServiceInfo(
  raw: ServiceStatus | undefined,
  state: ServiceHealthState,
  warnFallback: string,
): string {
  if (state === 'loading') return '检测中...'
  if (!props.health && props.healthError) return '不可达'
  const info = raw?.info?.trim()
  if (info) return info
  if (state === 'ok') return '正常'
  if (state === 'warn') return warnFallback
  return '离线'
}

const normalizedServices = computed<NormalizedService[]>(() => {
  const list = props.health?.services ?? []
  const dbRaw = findRawService(list, ['postgres', 'pgvector', 'database'])
  const redisRaw = findRawService(list, ['valkey', 'redis'])
  const workerRaw = findRawService(list, ['taskiq', 'worker'])
  const searxRaw = findRawService(list, ['searxng', 'search'])
  const llmRaw = findRawService(list, ['llm'])
  const embRaw = findRawService(list, ['embedding', 'embed'])

  const dbState = resolveServiceState(dbRaw, props.health?.db_connected, true)
  const redisState = resolveServiceState(redisRaw, props.health?.redis_connected, true)
  const workerState = resolveServiceState(workerRaw, props.health?.worker_alive, false)
  const searxState = resolveServiceState(searxRaw, undefined, false)
  const llmState = resolveServiceState(llmRaw, props.health?.llm_configured, false)
  const embState = resolveServiceState(embRaw, props.health?.embedding_ready, false)

  return [
    {
      key: 'db',
      name: 'PostgreSQL / pgvector',
      shortLabel: 'PG',
      state: dbState,
      info: resolveServiceInfo(dbRaw, dbState, '异常'),
    },
    {
      key: 'redis',
      name: 'Valkey / Redis',
      shortLabel: 'Valkey',
      state: redisState,
      info: resolveServiceInfo(redisRaw, redisState, '异常'),
    },
    {
      key: 'worker',
      name: 'Taskiq Worker',
      shortLabel: 'Taskiq',
      state: workerState,
      info: resolveServiceInfo(workerRaw, workerState, '无心跳'),
    },
    {
      key: 'searxng',
      name: 'SearXNG',
      shortLabel: 'SearXNG',
      state: searxState,
      info: resolveServiceInfo(searxRaw, searxState, '不可达'),
    },
    {
      key: 'llm',
      name: 'LLM',
      shortLabel: 'LLM',
      state: llmState,
      info: resolveServiceInfo(llmRaw, llmState, '未配置'),
      configurable: true,
    },
    {
      key: 'embedding',
      name: 'Embedding',
      shortLabel: 'Embedding',
      state: embState,
      info: resolveServiceInfo(embRaw, embState, '未就绪'),
      configurable: true,
    },
  ]
})

const coreServices = computed(() => normalizedServices.value.slice(0, 3))

const llmModelName = computed(() => {
  const llm = normalizedServices.value.find((s) => s.key === 'llm')
  if (!llm || llm.state !== 'ok') return ''
  if (!llm.info || llm.info === '正常') return ''
  return llm.info
})

const errorCount = computed(
  () => normalizedServices.value.filter((s) => s.state === 'error').length,
)
const warnCount = computed(() => normalizedServices.value.filter((s) => s.state === 'warn').length)
const issueCount = computed(() => errorCount.value + warnCount.value)

const overallState = computed<ServiceHealthState>(() => {
  if (!props.health) {
    if (props.healthError) return 'error'
    return 'loading'
  }
  if (errorCount.value > 0) return 'error'
  if (warnCount.value > 0) return 'warn'
  return 'ok'
})

const overallBadge = computed(() => {
  if (overallState.value === 'loading') {
    return { text: '检测中', cls: 'bg-muted text-muted-foreground' }
  }
  if (overallState.value === 'error') {
    return {
      text: !props.health && props.healthError ? '连接异常' : '核心异常',
      cls: 'bg-destructive/10 text-destructive',
    }
  }
  if (overallState.value === 'warn') {
    return {
      text: `${issueCount.value} 项待关注`,
      cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
    }
  }
  return {
    text: '全部正常',
    cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
  }
})

const collapsedTriggerRingClass = computed(() => {
  if (overallState.value === 'error') return 'border-destructive/50 bg-destructive/5'
  if (overallState.value === 'warn') return 'border-amber-500/50 bg-amber-500/5'
  if (canViewJobs.value && activeJobsCount.value > 0) return 'border-sky-500/50 bg-sky-500/5'
  return 'border-border/70 bg-card hover:border-foreground/25 hover:bg-surface-subtle'
})

function dotClass(state: ServiceHealthState): string {
  if (state === 'loading') return 'bg-muted-foreground/45 animate-pulse'
  if (state === 'ok') return 'bg-emerald-500'
  if (state === 'warn') return 'bg-amber-500'
  return 'bg-destructive'
}

// Dual-Dimension Quotas
const wsQuota = computed(() => {
  const q = props.workspacesPayload?.quota
  const used = q?.used_tokens_30d ?? 0
  const limit = Math.max(1, q?.monthly_token_quota ?? 68_000_000)
  const percent = q?.percent ?? Math.min(100, Math.round((used / limit) * 100))
  const threshold = Math.max(50, Math.min(99, q?.alert_threshold ?? 80))
  const usedCost = q?.used_cost_usd_30d ?? 0
  const budgetLimit = q?.monthly_budget_usd ?? null
  const budgetPercent =
    q?.budget_percent !== undefined
      ? q.budget_percent
      : budgetLimit != null
        ? Math.min(100, Math.round((usedCost / Math.max(0.0001, budgetLimit)) * 100))
        : null
  const enforce = Boolean(q?.quota_enforce)
  const exceeded =
    used >= limit ||
    percent >= 100 ||
    (budgetLimit != null && (usedCost >= budgetLimit || (budgetPercent ?? 0) >= 100))
  const warning =
    !exceeded &&
    (percent >= threshold || (budgetLimit != null && (budgetPercent ?? 0) >= threshold))
  return {
    used,
    limit,
    percent,
    threshold,
    usedCost,
    budgetLimit,
    budgetPercent,
    enforce,
    exceeded,
    warning,
  }
})

const personalQuota = computed(() => {
  const pq = props.workspacesPayload?.personal_quota
  const threshold = wsQuota.value.threshold
  const used = pq?.used_tokens_30d ?? auth.user?.tokens_30d ?? 0
  const limit =
    pq?.monthly_token_quota !== undefined
      ? pq.monthly_token_quota
      : (auth.user?.monthly_token_quota ?? null)
  const enforce = pq?.quota_enforce ?? auth.user?.quota_enforce ?? false
  const percent =
    pq?.percent !== undefined
      ? pq.percent
      : limit !== null
        ? Math.min(100, Math.round((used / Math.max(1, limit)) * 100))
        : null
  const exceeded = limit !== null && (used >= limit || (percent ?? 0) >= 100)
  const warning = limit !== null && !exceeded && (percent ?? 0) >= threshold
  return { used, limit, enforce, percent, exceeded, warning }
})

function quotaIndicatorClass(exceeded: boolean, warning: boolean): string {
  if (exceeded) return 'bg-destructive'
  if (warning) return 'bg-amber-500'
  return ''
}

function quotaTextClass(exceeded: boolean, warning: boolean): string {
  if (exceeded) return 'text-destructive'
  if (warning) return 'text-amber-600 dark:text-amber-400'
  return 'text-muted-foreground'
}

const primaryQuota = computed(() => {
  if (auth.effectiveIsAdmin) {
    return {
      title: '空间月度配额',
      valueLabel: `${wsQuota.value.percent}%`,
      percent: wsQuota.value.percent,
      subline: `已用 ${formatCompactNumber(wsQuota.value.used)} / ${formatCompactNumber(wsQuota.value.limit)}`,
      exceeded: wsQuota.value.exceeded,
      warning: wsQuota.value.warning,
      badge:
        wsQuota.value.enforce && (wsQuota.value.warning || wsQuota.value.exceeded) ? '硬限流' : '',
    }
  }
  if (personalQuota.value.limit !== null) {
    const pct = personalQuota.value.percent ?? 0
    return {
      title: '个人 30 日配额',
      valueLabel: `${pct}%`,
      percent: pct,
      subline: `已用 ${formatCompactNumber(personalQuota.value.used)} / ${formatCompactNumber(personalQuota.value.limit)}`,
      exceeded: personalQuota.value.exceeded,
      warning: personalQuota.value.warning,
      badge:
        personalQuota.value.enforce && (personalQuota.value.warning || personalQuota.value.exceeded)
          ? '硬限流'
          : '',
    }
  }
  return {
    title: '个人 30 日用量',
    valueLabel: formatCompactNumber(personalQuota.value.used),
    percent: wsQuota.value.percent,
    subline: `个人不限额 · 空间 ${wsQuota.value.percent}%`,
    exceeded: wsQuota.value.exceeded,
    warning: wsQuota.value.warning,
    badge: '',
  }
})

const collapsedTooltipText = computed(() => {
  const parts = coreServices.value.map((s) => {
    const label = s.state === 'ok' ? '正常' : s.state === 'loading' ? '检测中' : s.info
    return `${s.shortLabel} ${label}`
  })
  return `${primaryQuota.value.title} ${primaryQuota.value.valueLabel} · ${parts.join(' / ')}`
})

function triggerRefresh() {
  emit('refresh')
  if (canViewJobs.value) {
    void jobsQuery.refetch()
  }
}

function goAndClose(path: string) {
  popoverOpen.value = false
  emit('navigate', path)
}

function openModelsConfig() {
  goAndClose('/settings?tab=models')
}

function openSystemStatus() {
  goAndClose('/settings?tab=system')
}

function openUsage() {
  goAndClose('/usage')
}

function openBatches() {
  goAndClose('/batches')
}

// Visibility-aware 60s background refresh (independent of SettingsView manual poll)
const visibility = useDocumentVisibility()

useIntervalFn(() => {
  if (visibility.value === 'visible') {
    triggerRefresh()
  }
}, 60_000)

watch(visibility, (next, prev) => {
  if (prev === 'hidden' && next === 'visible') {
    triggerRefresh()
  }
})

watch(popoverOpen, (isOpen) => {
  if (isOpen) {
    triggerRefresh()
  }
})
</script>

<template>
  <Popover v-model:open="popoverOpen">
    <!-- Expanded Sidebar Card -->
    <PopoverTrigger v-if="!collapsed" as-child>
      <button
        type="button"
        data-testid="sidebar-status-trigger"
        aria-label="查看运行状态与配额详情"
        class="group w-full cursor-pointer rounded-xl border border-border bg-card p-3 text-left transition-all duration-150 hover:border-foreground/25 hover:bg-surface-subtle/70 active:scale-[0.99]"
      >
        <!-- Row 1: Primary Quota Title & Value -->
        <div class="mb-1.5 flex items-center justify-between gap-2 text-[11.5px]">
          <span class="flex min-w-0 items-center gap-1.5">
            <span class="truncate font-medium text-foreground">{{ primaryQuota.title }}</span>
            <span
              v-if="primaryQuota.badge"
              class="shrink-0 rounded-full bg-destructive/10 px-1.5 py-0 text-[9.5px] font-medium text-destructive"
            >
              {{ primaryQuota.badge }}
            </span>
          </span>
          <span
            class="shrink-0 font-mono text-[11.5px] font-medium tabular-nums"
            :class="quotaTextClass(primaryQuota.exceeded, primaryQuota.warning)"
          >
            {{ primaryQuota.valueLabel }}
          </span>
        </div>

        <!-- Row 2: Semantic Progress & Compact Subline -->
        <Progress
          :model-value="primaryQuota.percent"
          :indicator-class="quotaIndicatorClass(primaryQuota.exceeded, primaryQuota.warning)"
          class="h-1.5"
        />
        <p class="mt-1.5 truncate text-[10.5px] text-muted-foreground tabular-nums">
          {{ primaryQuota.subline }}
        </p>

        <!-- Row 3: Infra Dots & Concise Status Cue -->
        <div class="mt-2.5 flex items-center justify-between gap-2 text-[10.5px]">
          <div class="flex shrink-0 items-center gap-2 text-muted-foreground">
            <span
              v-for="svc in coreServices"
              :key="svc.key"
              class="flex items-center gap-1"
              :title="`${svc.name}: ${svc.info}`"
            >
              <span
                class="size-1.5 rounded-full transition-colors duration-300"
                :class="dotClass(svc.state)"
              />
              <span>{{ svc.shortLabel }}</span>
            </span>
          </div>

          <div class="flex min-w-0 items-center gap-1">
            <span
              v-if="canViewJobs && activeJobsCount > 0"
              class="inline-flex shrink-0 items-center gap-1 rounded-full bg-sky-500/10 px-1.5 py-0 text-[10px] font-medium text-sky-700 tabular-nums dark:text-sky-400"
            >
              <span class="size-1.5 animate-pulse rounded-full bg-sky-500" />
              {{ activeJobsCount }} 任务中
            </span>
            <span
              v-else-if="overallState === 'error'"
              class="shrink-0 rounded-full bg-destructive/10 px-1.5 py-0 text-[10px] font-medium text-destructive"
            >
              {{ !health && healthError ? '连接异常' : '核心异常' }}
            </span>
            <span
              v-else-if="overallState === 'warn'"
              class="shrink-0 rounded-full bg-amber-500/15 px-1.5 py-0 text-[10px] font-medium text-amber-700 tabular-nums dark:text-amber-300"
            >
              {{ issueCount }} 待关注
            </span>
            <span
              v-else-if="llmModelName"
              class="max-w-[78px] truncate font-mono text-[10px] text-muted-foreground"
              :title="llmModelName"
            >
              {{ llmModelName }}
            </span>
            <ChevronRight
              v-else
              class="size-3 shrink-0 text-muted-foreground/70 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-foreground"
            />
          </div>
        </div>
      </button>
    </PopoverTrigger>

    <!-- Collapsed Sidebar Trigger -->
    <Tooltip v-else :disabled="popoverOpen">
      <TooltipTrigger as-child>
        <PopoverTrigger as-child>
          <button
            type="button"
            data-testid="sidebar-status-trigger-collapsed"
            aria-label="运行状态与配额"
            class="flex cursor-pointer items-center gap-1 rounded-full border px-2 py-1.5 transition-all duration-150 active:scale-[0.96]"
            :class="collapsedTriggerRingClass"
          >
            <span
              v-for="svc in coreServices"
              :key="svc.key"
              class="size-1.5 rounded-full transition-colors duration-300"
              :class="dotClass(svc.state)"
            />
          </button>
        </PopoverTrigger>
      </TooltipTrigger>
      <TooltipContent side="right" :side-offset="8">
        {{ collapsedTooltipText }}
      </TooltipContent>
    </Tooltip>

    <!-- Diagnostic Popover Panel -->
    <PopoverContent
      side="right"
      align="end"
      :side-offset="10"
      class="w-[360px] max-w-[calc(100vw-2rem)] overflow-hidden rounded-2xl border border-border bg-popover p-0 shadow-lg"
    >
      <!-- Header -->
      <div class="flex items-start justify-between gap-2 border-b border-border px-4 py-3">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <h3 class="text-xs font-semibold text-foreground">运行状态与配额</h3>
            <span
              class="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
              :class="overallBadge.cls"
            >
              {{ overallBadge.text }}
            </span>
          </div>
          <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
            <span v-if="health?.version">v{{ health.version }}</span>
            <span v-else>v2.5</span>
            <span v-if="health?.uptime_seconds">
              · 运行 {{ formatUptime(health.uptime_seconds) }}</span
            >
          </p>
        </div>
        <button
          type="button"
          aria-label="立即刷新状态"
          title="立即刷新状态"
          class="flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
          :disabled="healthLoading"
          @click="triggerRefresh"
        >
          <RefreshCw class="size-3.5" :class="healthLoading ? 'animate-spin' : ''" />
        </button>
      </div>

      <!-- Dual-Dimension Quota Section -->
      <div class="space-y-3 border-b border-border px-4 py-3">
        <div class="space-y-1.5">
          <div class="flex items-center justify-between gap-2 text-[11px]">
            <span class="flex min-w-0 items-center gap-1.5 font-medium text-foreground">
              <span class="truncate">空间配额 · {{ activeWorkspaceName }}</span>
              <span
                v-if="wsQuota.enforce"
                class="shrink-0 rounded-full bg-surface-pill px-1.5 py-0 text-[9.5px] font-normal text-muted-foreground"
              >
                硬限流
              </span>
            </span>
            <span
              class="shrink-0 font-mono tabular-nums"
              :class="quotaTextClass(wsQuota.exceeded, wsQuota.warning)"
            >
              {{ formatCompactNumber(wsQuota.used) }} / {{ formatCompactNumber(wsQuota.limit) }} ({{
                wsQuota.percent
              }}%)
            </span>
          </div>
          <Progress
            :model-value="wsQuota.percent"
            :indicator-class="quotaIndicatorClass(wsQuota.exceeded, wsQuota.warning)"
            class="h-1.5"
          />
        </div>

        <div v-if="wsQuota.budgetLimit != null" class="space-y-1.5">
          <div class="flex items-center justify-between gap-2 text-[11px]">
            <span class="font-medium text-foreground">月度费用预算</span>
            <span
              class="shrink-0 font-mono tabular-nums"
              :class="
                quotaTextClass(
                  wsQuota.usedCost >= wsQuota.budgetLimit,
                  wsQuota.usedCost < wsQuota.budgetLimit &&
                    (wsQuota.budgetPercent ?? 0) >= wsQuota.threshold,
                )
              "
            >
              ${{ wsQuota.usedCost.toFixed(2) }} / ${{ wsQuota.budgetLimit.toFixed(2) }} ({{
                wsQuota.budgetPercent ?? 0
              }}%)
            </span>
          </div>
          <Progress
            :model-value="wsQuota.budgetPercent ?? 0"
            :indicator-class="
              quotaIndicatorClass(
                wsQuota.usedCost >= wsQuota.budgetLimit,
                wsQuota.usedCost < wsQuota.budgetLimit &&
                  (wsQuota.budgetPercent ?? 0) >= wsQuota.threshold,
              )
            "
            class="h-1.5"
          />
        </div>

        <div class="space-y-1.5">
          <div class="flex items-center justify-between gap-2 text-[11px]">
            <span class="flex items-center gap-1.5 font-medium text-foreground">
              我的 30 日用量
              <span
                v-if="personalQuota.limit !== null"
                class="rounded-full bg-surface-pill px-1.5 py-0 text-[9.5px] font-normal text-muted-foreground"
              >
                {{ personalQuota.enforce ? '硬限流' : '软预警' }}
              </span>
            </span>
            <span
              v-if="personalQuota.limit !== null"
              class="shrink-0 font-mono tabular-nums"
              :class="quotaTextClass(personalQuota.exceeded, personalQuota.warning)"
            >
              {{ formatCompactNumber(personalQuota.used) }} /
              {{ formatCompactNumber(personalQuota.limit) }}
              ({{ personalQuota.percent ?? 0 }}%)
            </span>
            <span v-else class="shrink-0 font-mono text-muted-foreground tabular-nums">
              {{ formatCompactNumber(personalQuota.used) }} · 不限额
            </span>
          </div>
          <Progress
            v-if="personalQuota.limit !== null"
            :model-value="personalQuota.percent ?? 0"
            :indicator-class="quotaIndicatorClass(personalQuota.exceeded, personalQuota.warning)"
            class="h-1.5"
          />
        </div>
      </div>

      <!-- 6 Services Diagnostics -->
      <div class="divide-y divide-border/60 px-4 py-1.5">
        <div
          v-for="svc in normalizedServices"
          :key="svc.key"
          data-testid="popover-service-row"
          class="flex items-center justify-between gap-3 py-2 text-[11.5px]"
        >
          <div data-testid="popover-service-label" class="flex shrink-0 items-center gap-2">
            <span class="size-1.5 shrink-0 rounded-full" :class="dotClass(svc.state)" />
            <span class="whitespace-nowrap font-medium text-foreground">{{ svc.name }}</span>
          </div>
          <div
            data-testid="popover-service-info"
            class="flex min-w-0 flex-1 items-center justify-end gap-1.5"
          >
            <span
              class="min-w-0 truncate text-right font-mono text-[10.5px]"
              :class="
                svc.state === 'error'
                  ? 'text-destructive'
                  : svc.state === 'warn'
                    ? 'text-amber-700 dark:text-amber-300'
                    : 'text-muted-foreground'
              "
              :title="svc.info"
            >
              {{ svc.info }}
            </span>
            <button
              v-if="svc.configurable && svc.state === 'warn' && canManageSettings"
              type="button"
              class="shrink-0 cursor-pointer rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-700 transition-colors hover:bg-amber-500/25 dark:text-amber-300"
              @click="openModelsConfig"
            >
              去配置
            </button>
          </div>
        </div>
      </div>

      <!-- Active / Failed Background Jobs Banner -->
      <div
        v-if="canViewJobs && (activeJobsCount > 0 || failedJobsCount > 0)"
        class="border-t border-border px-4 py-2.5"
      >
        <button
          type="button"
          class="flex w-full cursor-pointer items-center justify-between rounded-xl border border-border/80 bg-surface-subtle px-3 py-2 text-[11.5px] transition-colors hover:bg-accent"
          @click="openBatches"
        >
          <span class="flex items-center gap-2 font-medium text-foreground">
            <span
              class="size-1.5 rounded-full"
              :class="activeJobsCount > 0 ? 'animate-pulse bg-sky-500' : 'bg-destructive'"
            />
            后台异步任务
          </span>
          <span class="flex items-center gap-1.5 text-[10.5px] tabular-nums">
            <span v-if="activeJobsCount > 0" class="text-sky-700 dark:text-sky-400">
              {{ activeJobsCount }} 运行中
            </span>
            <span v-if="failedJobsCount > 0" class="text-destructive">
              {{ failedJobsCount }} 失败
            </span>
          </span>
        </button>
      </div>

      <!-- Footer Quick Links -->
      <div
        class="flex flex-wrap items-center gap-1 border-t border-border bg-surface-subtle px-2.5 py-2"
      >
        <button
          v-if="canViewUsage"
          type="button"
          class="flex flex-1 cursor-pointer items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium text-foreground/85 transition-colors hover:bg-accent hover:text-foreground"
          @click="openUsage"
        >
          <BarChart3 class="size-3.5" />
          用量分析
        </button>
        <button
          v-if="canViewJobs"
          type="button"
          class="flex flex-1 cursor-pointer items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium text-foreground/85 transition-colors hover:bg-accent hover:text-foreground"
          @click="openBatches"
        >
          <Layers class="size-3.5" />
          异步任务
        </button>
        <button
          type="button"
          class="flex flex-1 cursor-pointer items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium text-foreground/85 transition-colors hover:bg-accent hover:text-foreground"
          @click="openSystemStatus"
        >
          <Activity class="size-3.5" />
          运行状态
        </button>
      </div>
    </PopoverContent>
  </Popover>
</template>
