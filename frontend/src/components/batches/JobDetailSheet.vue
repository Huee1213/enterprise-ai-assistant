<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  Copy,
  Download,
  ExternalLink,
  RotateCw,
  Search,
  Square,
  Trash2,
} from '@lucide/vue'
import { formatRelativeTime } from '@/utils/format'
import type { BackgroundJobItem } from '@/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Switch } from '@/components/ui/switch'

const props = defineProps<{
  open: boolean
  job: BackgroundJobItem | null
  busy?: boolean
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  retry: [job: BackgroundJobItem]
  cancel: [job: BackgroundJobItem, force: boolean]
  delete: [job: BackgroundJobItem]
  navigateTarget: [job: BackgroundJobItem]
}>()

const logKeyword = ref('')
const errorsOnly = ref(false)

watch(
  () => props.job?.id,
  () => {
    logKeyword.value = ''
    errorsOnly.value = false
  },
)

const statusBadge = computed(() => {
  const s = props.job?.status
  if (s === 'running')
    return { label: '运行中', cls: 'bg-sky-500/10 text-sky-700 dark:text-sky-400' }
  if (s === 'queued')
    return { label: '排队中', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  if (s === 'completed')
    return { label: '已完成', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  if (s === 'cancelled') return { label: '已中止', cls: 'bg-muted text-muted-foreground' }
  return { label: '失败', cls: 'bg-destructive/10 text-destructive' }
})

const typeText = computed(() => {
  const t = props.job?.job_type
  if (t === 'doc_ingest') return '文档解析'
  if (t === 'kb_reindex') return '知识库重索引'
  if (t === 'eval_run') return '批量评测'
  if (t === 'embedding_reindex') return '索引重建'
  return t || '-'
})

const targetActionLabel = computed(() => {
  const t = props.job?.job_type
  if (t === 'eval_run') return '查看评测报告'
  if (t === 'doc_ingest' || t === 'kb_reindex') return '前往知识库存储'
  if (t === 'embedding_reindex') return '前往模型设置'
  return ''
})

const metadataEntries = computed(() => {
  const meta = props.job?.metadata
  if (!meta || typeof meta !== 'object') return []
  return Object.entries(meta)
    .filter(([, v]) => v !== null && v !== undefined && String(v).trim() !== '')
    .map(([k, v]) => ({ key: k, value: String(v) }))
})

const filteredLogs = computed(() => {
  const lines = props.job?.logs ?? []
  const kw = logKeyword.value.trim().toLowerCase()
  return lines.filter((line) => {
    if (errorsOnly.value && !/error|fail|失败|异常|中止/i.test(line)) return false
    if (!kw) return true
    return line.toLowerCase().includes(kw)
  })
})

const isActive = computed(() => props.job?.status === 'queued' || props.job?.status === 'running')
const canRetry = computed(
  () =>
    props.job?.status === 'failed' ||
    props.job?.status === 'cancelled' ||
    props.job?.status === 'completed',
)
const canDelete = computed(() => props.job && props.job.status !== 'running')

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function isErrorLine(line: string): boolean {
  return /error|fail|失败|异常/i.test(line)
}

async function copyLogs() {
  const lines = props.job?.logs ?? []
  if (!lines.length) {
    toast.info('暂无可复制的日志')
    return
  }
  try {
    await navigator.clipboard.writeText(lines.join('\n'))
    toast.success('已复制全部执行日志')
  } catch {
    toast.error('复制失败，请手动选中复制')
  }
}

function downloadLogs() {
  if (!props.job) return
  const lines = props.job.logs ?? []
  const content = [
    `# 任务: ${props.job.name}`,
    `# ID: ${props.job.id}`,
    `# 类型: ${props.job.job_type} | 状态: ${props.job.status} | 进度: ${props.job.progress}%`,
    `# 触发人: ${props.job.triggered_by || '系统'} | 重试次数: ${props.job.retry_count ?? 0}`,
    props.job.error_message ? `# 错误: ${props.job.error_message}` : '',
    '',
    ...lines,
  ]
    .filter((l, idx) => idx !== 4 || Boolean(l))
    .join('\n')
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${props.job.id}.log`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function triggerRetry() {
  if (props.job) emit('retry', props.job)
}

function triggerCancel() {
  if (props.job) emit('cancel', props.job, false)
}

function triggerForceCancel() {
  if (props.job) emit('cancel', props.job, true)
}

function triggerDelete() {
  if (props.job) emit('delete', props.job)
}

function triggerNavigate() {
  if (props.job) emit('navigateTarget', props.job)
}
</script>

<template>
  <Sheet :open="open" @update:open="handleOpenChange">
    <SheetContent side="right" class="w-[92vw] overflow-y-auto sm:max-w-xl">
      <SheetHeader v-if="job" class="border-b border-border/70 pb-4">
        <div class="flex flex-wrap items-center gap-2 pr-6">
          <span class="rounded-full bg-surface-pill px-2.5 py-0.5 text-[11px] font-medium">
            {{ typeText }}
          </span>
          <span class="rounded-full px-2.5 py-0.5 text-[11px] font-medium" :class="statusBadge.cls">
            {{ statusBadge.label }}
          </span>
          <span
            v-if="(job.retry_count ?? 0) > 0"
            class="rounded-full border border-border px-2 py-0.5 font-mono text-[10px] text-muted-foreground tabular-nums"
          >
            已重试 {{ job.retry_count }} 次
          </span>
          <span
            v-if="job.cancel_requested && job.status === 'running'"
            class="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300"
          >
            中止中
          </span>
        </div>
        <SheetTitle class="pt-1 text-left text-base leading-snug">{{ job.name }}</SheetTitle>
        <SheetDescription class="font-mono text-[11px]">
          {{ job.id }} · {{ job.processed }}/{{ job.total }} · 耗时 {{ job.duration_label || '-' }}
        </SheetDescription>
      </SheetHeader>

      <div v-if="job" class="space-y-4 py-4 text-xs">
        <!-- Progress bar -->
        <div class="space-y-1.5 rounded-xl border border-border bg-surface-subtle p-3.5">
          <div class="flex items-center justify-between">
            <span class="font-medium">执行进度</span>
            <span class="font-mono font-semibold tabular-nums">{{ job.progress }}%</span>
          </div>
          <Progress :model-value="job.progress" class="h-1.5" />
          <div class="grid gap-1.5 pt-2 text-[11px] text-muted-foreground sm:grid-cols-2">
            <span>触发人：{{ job.triggered_by || '系统' }}</span>
            <span>创建于：{{ formatRelativeTime(job.created_at) }}</span>
            <span>开始于：{{ job.started_at ? formatRelativeTime(job.started_at) : '—' }}</span>
            <span>结束于：{{ job.finished_at ? formatRelativeTime(job.finished_at) : '—' }}</span>
          </div>
        </div>

        <!-- Business metadata tags -->
        <div v-if="metadataEntries.length" class="flex flex-wrap gap-1.5">
          <span
            v-for="item in metadataEntries"
            :key="item.key"
            class="rounded-full border border-border bg-card px-2.5 py-0.5 font-mono text-[10.5px] text-muted-foreground"
          >
            {{ item.key }}: <strong class="text-foreground">{{ item.value }}</strong>
          </span>
        </div>

        <!-- Error banner -->
        <div
          v-if="job.error_message"
          class="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/5 p-3.5 text-destructive"
        >
          <AlertTriangle class="mt-0.5 size-4 shrink-0" />
          <p class="leading-relaxed break-words">{{ job.error_message }}</p>
        </div>

        <!-- Action bar -->
        <div class="flex flex-wrap items-center gap-2">
          <Button
            v-if="targetActionLabel"
            variant="outline"
            size="sm"
            class="rounded-full text-xs"
            @click="triggerNavigate"
          >
            <ExternalLink class="size-3.5" />
            {{ targetActionLabel }}
          </Button>
          <Button
            v-if="canRetry"
            variant="outline"
            size="sm"
            class="rounded-full text-xs"
            :disabled="busy"
            @click="triggerRetry"
          >
            <RotateCw class="size-3.5" />
            重试任务
          </Button>
          <Button
            v-if="isActive"
            variant="outline"
            size="sm"
            class="rounded-full text-xs"
            :disabled="busy"
            @click="triggerCancel"
          >
            <Square class="size-3" />
            中止
          </Button>
          <Button
            v-if="job.status === 'running' && job.cancel_requested"
            variant="destructive"
            size="sm"
            class="rounded-full text-xs"
            :disabled="busy"
            @click="triggerForceCancel"
          >
            强制中止
          </Button>
          <Button
            v-if="canDelete"
            variant="ghost"
            size="sm"
            class="ml-auto rounded-full text-xs text-muted-foreground hover:text-destructive"
            :disabled="busy"
            @click="triggerDelete"
          >
            <Trash2 class="size-3.5" />
            删除记录
          </Button>
        </div>

        <!-- Log viewer -->
        <div class="space-y-2.5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="font-semibold">
              执行日志（{{ filteredLogs.length }}/{{ job.logs?.length ?? 0 }}）
            </p>
            <div class="flex items-center gap-1">
              <Button variant="ghost" size="xs" @click="copyLogs">
                <Copy class="size-3" />
                复制
              </Button>
              <Button variant="ghost" size="xs" @click="downloadLogs">
                <Download class="size-3" />
                下载 .log
              </Button>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-3">
            <div class="relative min-w-[180px] flex-1">
              <Search
                class="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground"
              />
              <Input
                v-model="logKeyword"
                placeholder="筛选日志关键字..."
                class="h-8 pl-8 text-xs"
              />
            </div>
            <label class="flex shrink-0 items-center gap-1.5 text-[11px] text-muted-foreground">
              <Switch v-model="errorsOnly" />
              仅看错误
            </label>
          </div>

          <div
            class="max-h-80 space-y-1.5 overflow-y-auto rounded-xl border border-border bg-surface-subtle p-4 font-mono text-[11.5px] leading-relaxed"
          >
            <p
              v-for="(line, i) in filteredLogs"
              :key="i"
              class="break-all"
              :class="isErrorLine(line) ? 'text-destructive' : 'text-foreground/90'"
            >
              {{ line }}
            </p>
            <p v-if="!filteredLogs.length" class="text-muted-foreground">
              {{ job.logs?.length ? '当前筛选条件下无匹配日志' : '暂无执行日志输出' }}
            </p>
          </div>
        </div>
      </div>
    </SheetContent>
  </Sheet>
</template>
