<script setup lang="ts">
import { computed, ref } from 'vue'
import { RefreshCw } from '@lucide/vue'
import { useHealthQuery } from '@/queries/health'
import type { ServiceStatus } from '@/types'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

type HealthState = 'loading' | 'ok' | 'warn' | 'error'

interface NormalizedItem {
  key: string
  label: string
  state: HealthState
  info: string
}

withDefaults(
  defineProps<{
    compact?: boolean
  }>(),
  {
    compact: false,
  },
)

const open = ref(false)
const healthQuery = useHealthQuery()

const health = computed(() => healthQuery.data.value ?? null)
const isLoading = computed(() => healthQuery.isPending.value || healthQuery.isLoading.value)
const hasError = computed(() => Boolean(healthQuery.error.value) && !health.value)

function isHealthyStatus(status?: string): boolean {
  return status === 'connected' || status === 'configured' || status === 'ok'
}

function findRaw(services: ServiceStatus[], patterns: string[]): ServiceStatus | undefined {
  return services.find((s) => {
    const n = s.name.toLowerCase()
    return patterns.some((p) => n.includes(p))
  })
}

function resolveState(
  raw: ServiceStatus | undefined,
  fallbackBool: boolean | undefined,
  isCore: boolean,
): HealthState {
  if (!health.value) {
    return hasError.value ? 'error' : 'loading'
  }
  const ok = raw ? isHealthyStatus(raw.status) : Boolean(fallbackBool)
  if (ok) return 'ok'
  return isCore ? 'error' : 'warn'
}

function resolveInfo(raw: ServiceStatus | undefined, state: HealthState, warnText: string): string {
  if (state === 'loading') return '检测中'
  if (!health.value && hasError.value) return '不可达'
  const info = raw?.info?.trim()
  if (info) return info
  if (state === 'ok') return '就绪'
  if (state === 'warn') return warnText
  return '离线'
}

const services = computed<NormalizedItem[]>(() => {
  const list = health.value?.services ?? []
  const dbRaw = findRaw(list, ['postgres', 'pgvector', 'database'])
  const redisRaw = findRaw(list, ['valkey', 'redis'])
  const workerRaw = findRaw(list, ['taskiq', 'worker'])
  const searxRaw = findRaw(list, ['searxng', 'search'])
  const embRaw = findRaw(list, ['embedding', 'embed'])
  const llmRaw = findRaw(list, ['llm'])

  const dbState = resolveState(dbRaw, health.value?.db_connected, true)
  const redisState = resolveState(redisRaw, health.value?.redis_connected, true)
  const workerState = resolveState(workerRaw, health.value?.worker_alive, false)
  const searxState = resolveState(searxRaw, undefined, false)
  const embState = resolveState(embRaw, health.value?.embedding_ready, false)
  const llmState = resolveState(llmRaw, health.value?.llm_configured, false)

  return [
    {
      key: 'db',
      label: 'PostgreSQL / pgvector',
      state: dbState,
      info: resolveInfo(dbRaw, dbState, '未就绪'),
    },
    {
      key: 'redis',
      label: 'Valkey / Redis',
      state: redisState,
      info: resolveInfo(redisRaw, redisState, '未就绪'),
    },
    {
      key: 'worker',
      label: 'Taskiq Worker',
      state: workerState,
      info: resolveInfo(workerRaw, workerState, '无心跳'),
    },
    {
      key: 'searx',
      label: 'SearXNG',
      state: searxState,
      info: resolveInfo(searxRaw, searxState, '未连接'),
    },
    {
      key: 'emb',
      label: 'Embedding',
      state: embState,
      info: resolveInfo(embRaw, embState, '未配置'),
    },
    { key: 'llm', label: 'LLM', state: llmState, info: resolveInfo(llmRaw, llmState, '未配置') },
  ]
})

const overallState = computed<HealthState>(() => {
  if (!health.value) return hasError.value ? 'error' : 'loading'
  if (!health.value.db_connected || !health.value.redis_connected) return 'error'
  if (services.value.some((s) => s.state === 'warn' || s.state === 'error')) return 'warn'
  return 'ok'
})

const summaryLabel = computed(() => {
  if (overallState.value === 'loading') return '正在检测服务...'
  if (overallState.value === 'error') return '核心服务异常'
  if (overallState.value === 'warn') return '核心服务就绪'
  return '全部服务正常'
})

const dotClassMap: Record<HealthState, string> = {
  loading: 'bg-muted-foreground/50 animate-pulse',
  ok: 'bg-emerald-500',
  warn: 'bg-amber-500',
  error: 'bg-destructive',
}

function handleRefresh() {
  void healthQuery.refetch()
}
</script>

<template>
  <Popover v-model:open="open">
    <PopoverTrigger as-child>
      <button
        type="button"
        class="inline-flex cursor-pointer items-center gap-2 rounded-full border border-border bg-card/80 px-3 py-1.5 text-xs text-muted-foreground transition-colors duration-150 hover:bg-accent hover:text-foreground"
        :aria-label="`服务状态：${summaryLabel}`"
      >
        <span class="size-2 shrink-0 rounded-full" :class="dotClassMap[overallState]" />
        <span v-if="!compact" class="font-medium text-foreground/90">{{ summaryLabel }}</span>
        <span v-else class="font-medium text-foreground/90">
          {{ overallState === 'error' ? '异常' : '服务' }}
        </span>
        <span
          v-if="!compact && health?.version"
          class="font-mono text-[10.5px] text-muted-foreground tabular-nums"
        >
          v{{ health.version }}
        </span>
      </button>
    </PopoverTrigger>
    <PopoverContent side="top" :align="compact ? 'end' : 'start'" class="w-72 rounded-2xl p-3.5">
      <div class="mb-2.5 flex items-center justify-between gap-2">
        <div>
          <p class="text-xs font-semibold text-foreground">平台基础设施状态</p>
          <p class="mt-0.5 text-[11px] text-muted-foreground">
            {{ summaryLabel }}
            <span v-if="health?.version" class="ml-1 font-mono tabular-nums">
              · v{{ health.version }}
            </span>
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label="刷新服务状态"
          :disabled="isLoading"
          @click="handleRefresh"
        >
          <RefreshCw class="size-3.5" :class="{ 'animate-spin': isLoading }" />
        </Button>
      </div>
      <div class="divide-y divide-border/70 rounded-xl border border-border bg-surface-subtle">
        <div
          v-for="item in services"
          :key="item.key"
          class="flex items-center justify-between gap-2 px-3 py-2"
        >
          <div class="flex min-w-0 items-center gap-2">
            <span class="size-1.5 shrink-0 rounded-full" :class="dotClassMap[item.state]" />
            <span class="truncate text-[11.5px] text-foreground">{{ item.label }}</span>
          </div>
          <span class="max-w-[110px] truncate font-mono text-[10.5px] text-muted-foreground">
            {{ item.info }}
          </span>
        </div>
      </div>
    </PopoverContent>
  </Popover>
</template>
