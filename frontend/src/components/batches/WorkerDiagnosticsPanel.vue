<script setup lang="ts">
import { AlertTriangle, Cpu, RefreshCw, Server } from '@lucide/vue'
import { formatRelativeTime, formatUptime } from '@/utils/format'
import type { WorkerDiagnosticsResponse } from '@/types'
import { Button } from '@/components/ui/button'

defineProps<{
  diagnostics: WorkerDiagnosticsResponse | null
  loading?: boolean
}>()

const emit = defineEmits<{
  refresh: []
}>()

function brokerLabel(mode?: string): string {
  if (mode === 'in_memory') return 'In-Memory Broker'
  if (mode === 'redis_streams') return 'Valkey Streams Broker'
  return mode || '未知'
}
</script>

<template>
  <div class="rounded-2xl border border-border bg-surface-subtle p-4 text-xs">
    <div class="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-border/60">
      <div class="flex flex-wrap items-center gap-2.5">
        <Server class="size-4 text-muted-foreground" />
        <span class="font-semibold text-foreground">Worker 节点与队列诊断</span>
        <span
          class="rounded-full border border-border bg-card px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
        >
          {{ brokerLabel(diagnostics?.broker_mode) }}
        </span>
        <span v-if="diagnostics?.checked_at" class="text-[11px] text-muted-foreground">
          检测于 {{ formatRelativeTime(diagnostics.checked_at) }}
        </span>
      </div>
      <Button variant="ghost" size="xs" :disabled="loading" @click="emit('refresh')">
        <RefreshCw class="size-3" :class="loading ? 'animate-spin' : ''" />
        刷新诊断
      </Button>
    </div>

    <div class="mt-3 grid gap-3 sm:grid-cols-3">
      <div class="rounded-xl border border-border/70 bg-card px-3.5 py-2.5">
        <p class="text-[11px] text-muted-foreground">在线节点</p>
        <p class="mt-1 font-mono text-lg font-semibold tabular-nums">
          {{ diagnostics?.nodes?.length ?? 0 }}
        </p>
      </div>
      <div class="rounded-xl border border-border/70 bg-card px-3.5 py-2.5">
        <p class="text-[11px] text-muted-foreground">排队 / 执行中</p>
        <p class="mt-1 font-mono text-lg font-semibold tabular-nums">
          {{ diagnostics?.queued_count ?? 0 }} / {{ diagnostics?.running_count ?? 0 }}
        </p>
      </div>
      <div
        class="rounded-xl border px-3.5 py-2.5"
        :class="
          (diagnostics?.stale_running_count ?? 0) > 0
            ? 'border-amber-500/40 bg-amber-500/5'
            : 'border-border/70 bg-card'
        "
      >
        <p class="text-[11px] text-muted-foreground">运行超时预警（&gt;15m）</p>
        <div class="mt-1 flex items-center gap-1.5">
          <AlertTriangle
            v-if="(diagnostics?.stale_running_count ?? 0) > 0"
            class="size-4 text-amber-600 dark:text-amber-400"
          />
          <p class="font-mono text-lg font-semibold tabular-nums">
            {{ diagnostics?.stale_running_count ?? 0 }}
          </p>
        </div>
      </div>
    </div>

    <div v-if="diagnostics?.nodes?.length" class="mt-3 grid gap-2.5 md:grid-cols-2">
      <div
        v-for="node in diagnostics.nodes"
        :key="node.node_id"
        class="flex flex-col gap-2 rounded-xl border border-border/80 bg-card p-3.5"
      >
        <div class="flex items-center justify-between gap-2">
          <div class="flex min-w-0 items-center gap-2">
            <span class="size-2 shrink-0 rounded-full bg-emerald-500" />
            <Cpu class="size-3.5 shrink-0 text-muted-foreground" />
            <span class="truncate font-mono text-xs font-medium">{{ node.node_id }}</span>
          </div>
          <span class="shrink-0 font-mono text-[10.5px] text-muted-foreground tabular-nums">
            PID {{ node.pid || '-' }}
          </span>
        </div>
        <div
          class="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted-foreground tabular-nums"
        >
          <span>主机：{{ node.hostname || '-' }}</span>
          <span>运行时长：{{ formatUptime(node.uptime_seconds || 0) }}</span>
          <span>活跃：{{ node.active_tasks ?? 0 }}</span>
          <span class="text-emerald-700 dark:text-emerald-400"
            >完成：{{ node.completed_tasks ?? 0 }}</span
          >
          <span :class="(node.failed_tasks ?? 0) > 0 ? 'text-destructive' : ''">
            失败：{{ node.failed_tasks ?? 0 }}
          </span>
        </div>
      </div>
    </div>

    <p
      v-else
      class="mt-3 rounded-xl border border-dashed border-border bg-card px-4 py-4 text-center text-[11.5px] text-muted-foreground"
    >
      {{
        diagnostics?.broker_mode === 'in_memory'
          ? '当前运行于进程内 In-Memory 模式，异步任务由 API 进程直接调度执行。'
          : '暂未检测到活跃 Taskiq Worker 节点心跳，重试任务将自动降级为后台协程执行。'
      }}
    </p>
  </div>
</template>
