<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { RotateCw, ScrollText } from '@lucide/vue'
import { retryJob } from '@/api/jobs'
import { useHealthQuery } from '@/queries/health'
import { useInvalidateJobs, useJobsQuery } from '@/queries/jobs'
import { formatRelativeTime } from '@/utils/format'
import type { BackgroundJobItem } from '@/types'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

const filter = ref<'all' | 'running' | 'completed' | 'failed'>('all')
const jobsQuery = useJobsQuery(
  computed(() => (filter.value === 'all' ? '' : filter.value)),
  true,
)
const invalidateJobs = useInvalidateJobs()
const healthQuery = useHealthQuery({ poll: false })

const logJob = ref<BackgroundJobItem | null>(null)
const logOpen = ref(false)
const retryingId = ref<string | null>(null)

const jobs = computed(() => jobsQuery.data.value ?? [])
const workerAlive = computed(() => healthQuery.data.value?.worker_alive ?? true)

const filterOptions: Array<{ id: 'all' | 'running' | 'completed' | 'failed'; label: string }> = [
  { id: 'all', label: '全部' },
  { id: 'running', label: '运行中' },
  { id: 'completed', label: '已完成' },
  { id: 'failed', label: '失败' },
]

function statusInfo(status: string) {
  if (status === 'running') {
    return { label: '运行中', cls: 'bg-sky-500/10 text-sky-700 dark:text-sky-400' }
  }
  if (status === 'queued') {
    return { label: '排队中', cls: 'bg-amber-500/10 text-amber-700 dark:text-amber-400' }
  }
  if (status === 'completed') {
    return { label: '已完成', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  }
  return { label: '失败', cls: 'bg-destructive/10 text-destructive' }
}

function typeLabel(jobType: string) {
  if (jobType === 'doc_ingest') return '文档解析'
  if (jobType === 'eval_run') return '批量评测'
  if (jobType === 'embedding_reindex') return '索引重建'
  return jobType
}

function openLogs(job: BackgroundJobItem) {
  logJob.value = job
  logOpen.value = true
}

async function handleRetry(job: BackgroundJobItem) {
  retryingId.value = job.id
  try {
    const updated = await retryJob(job.id)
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
    retryingId.value = null
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">异步任务</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            Taskiq 批处理队列监控、执行进度与失败重试
          </p>
        </div>
        <span
          class="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition-colors duration-300"
          :class="
            workerAlive
              ? 'border-emerald-500/30 bg-emerald-500/5 text-emerald-700 dark:text-emerald-400'
              : 'border-amber-500/30 bg-amber-500/5 text-amber-700 dark:text-amber-400'
          "
        >
          <span
            class="size-1.5 rounded-full transition-colors duration-300"
            :class="workerAlive ? 'bg-emerald-500' : 'bg-amber-500'"
          />
          {{ workerAlive ? '执行节点在线' : '执行节点待心跳' }}
        </span>
      </div>

      <div class="flex flex-wrap gap-1.5">
        <button
          v-for="opt in filterOptions"
          :key="opt.id"
          class="cursor-pointer rounded-full border px-3 py-1 text-xs transition-all duration-150 active:scale-[0.97]"
          :class="
            filter === opt.id
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-background text-muted-foreground hover:bg-accent'
          "
          @click="filter = opt.id"
        >
          {{ opt.label }}
        </button>
      </div>

      <div class="overflow-hidden rounded-2xl border border-border bg-card">
        <table class="w-full text-left text-[13px]">
          <thead
            class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
          >
            <tr>
              <th class="px-4 py-3">任务名称</th>
              <th class="px-4 py-3">类型</th>
              <th class="px-4 py-3">状态</th>
              <th class="w-48 px-4 py-3">进度</th>
              <th class="px-4 py-3">触发人</th>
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
                <p class="font-medium">{{ j.name }}</p>
                <p class="font-mono text-[10.5px] text-muted-foreground">
                  {{ j.id }} · {{ formatRelativeTime(j.created_at) }}
                  <span v-if="j.duration_label"> · 耗时 {{ j.duration_label }}</span>
                </p>
              </td>
              <td class="px-4 py-3 text-xs text-muted-foreground">{{ typeLabel(j.job_type) }}</td>
              <td class="px-4 py-3">
                <span
                  class="rounded-full px-2 py-0.5 text-[10.5px] font-medium transition-colors duration-200"
                  :class="statusInfo(j.status).cls"
                >
                  {{ statusInfo(j.status).label }}
                </span>
              </td>
              <td class="px-4 py-3">
                <div class="flex items-center gap-2">
                  <Progress :model-value="j.progress" class="h-1.5 flex-1" />
                  <span class="w-9 text-right font-mono text-[11px] tabular-nums">
                    {{ j.progress }}%
                  </span>
                </div>
              </td>
              <td class="px-4 py-3 text-xs">{{ j.triggered_by || '系统' }}</td>
              <td class="px-4 py-3 text-right">
                <div class="inline-flex gap-1">
                  <Button
                    v-if="j.status === 'failed'"
                    variant="ghost"
                    size="xs"
                    :disabled="retryingId === j.id"
                    @click="handleRetry(j)"
                  >
                    <RotateCw class="size-3" />
                    重试
                  </Button>
                  <Button variant="ghost" size="xs" @click="openLogs(j)">
                    <ScrollText class="size-3" />
                    日志
                  </Button>
                </div>
              </td>
            </tr>
            <tr v-if="!jobs.length">
              <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
                暂无异步任务记录
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <Sheet v-model:open="logOpen">
      <SheetContent side="right" class="w-[92vw] sm:max-w-lg">
        <SheetHeader v-if="logJob">
          <SheetTitle class="text-sm">{{ logJob.name }}</SheetTitle>
          <SheetDescription class="font-mono text-xs">
            {{ logJob.id }} · {{ logJob.processed }}/{{ logJob.total }}
          </SheetDescription>
        </SheetHeader>
        <div
          v-if="logJob?.error_message"
          class="mt-4 rounded-xl border border-destructive/30 bg-destructive/5 p-3 text-xs text-destructive"
        >
          {{ logJob.error_message }}
        </div>
        <div
          v-if="logJob"
          class="mt-4 space-y-2 rounded-xl border border-border bg-surface-subtle p-4 font-mono text-[11.5px] leading-relaxed"
        >
          <p v-for="(line, i) in logJob.logs" :key="i">{{ line }}</p>
          <p v-if="!logJob.logs?.length" class="text-muted-foreground">暂无执行日志输出</p>
        </div>
      </SheetContent>
    </Sheet>
  </div>
</template>
