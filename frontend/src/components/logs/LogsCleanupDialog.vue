<script setup lang="ts">
import { ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Trash2 } from '@lucide/vue'
import { cleanupTelemetryLogs } from '@/api/audit'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

interface Props {
  open: boolean
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  cleaned: []
}>()

const target = ref<'traces' | 'audit_logs' | 'both'>('traces')
const olderThanDays = ref(90)
const statusFilter = ref<'all' | 'error_only'>('all')
const cleaning = ref(false)

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      target.value = 'traces'
      olderThanDays.value = 90
      statusFilter.value = 'all'
    }
  },
)

function setTarget(val: 'traces' | 'audit_logs' | 'both') {
  target.value = val
}

function setDays(val: number) {
  olderThanDays.value = val
}

function setStatusFilter(val: 'all' | 'error_only') {
  statusFilter.value = val
}

function handleClose() {
  emit('update:open', false)
}

async function handleConfirm() {
  if (cleaning.value) return
  const days = Number(olderThanDays.value)
  if (!Number.isFinite(days) || days < 7) {
    toast.error('最短保留天数不能少于 7 天')
    return
  }
  cleaning.value = true
  try {
    const res = await cleanupTelemetryLogs({
      target: target.value,
      older_than_days: Math.round(days),
      status_filter: statusFilter.value,
    })
    toast.success(
      `清理完成：删除追踪 ${res.deleted_traces} 条、审计日志 ${res.deleted_audits} 条（已记录审计）`,
    )
    emit('cleaned')
    emit('update:open', false)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '清理失败')
  } finally {
    cleaning.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="handleClose">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <div class="flex items-center gap-2">
          <Trash2 class="size-4 text-destructive" />
          <DialogTitle class="text-base">清理历史日志（超级管理员）</DialogTitle>
        </div>
        <DialogDescription class="text-xs">
          按保留天数清理过期记录（最短保留 7 天）。清理行为本身将强制写入
          <code>audit.cleanup</code> 高危审计日志。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-1.5">
          <Label class="text-xs">清理对象</Label>
          <div class="grid grid-cols-3 gap-1.5">
            <button
              v-for="opt in [
                { id: 'traces', label: 'LLM 追踪' },
                { id: 'audit_logs', label: '审计日志' },
                { id: 'both', label: '全部清理' },
              ] as const"
              :key="opt.id"
              type="button"
              class="rounded-xl border px-3 py-2 text-xs transition-colors"
              :class="
                target === opt.id
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'border-border bg-card text-muted-foreground hover:bg-surface-subtle hover:text-foreground'
              "
              @click="setTarget(opt.id)"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>

        <div class="space-y-2">
          <Label for="cleanup-days" class="text-xs">保留最近天数（早于此时间的将被删除）</Label>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="d in [30, 90, 180, 365]"
              :key="d"
              type="button"
              class="rounded-full border px-3 py-1 text-[11.5px] transition-colors"
              :class="
                olderThanDays === d
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
              "
              @click="setDays(d)"
            >
              {{ d }} 天
            </button>
          </div>
          <Input
            id="cleanup-days"
            v-model.number="olderThanDays"
            type="number"
            min="7"
            max="3650"
            class="h-9 max-w-[160px] font-mono text-xs tabular-nums"
          />
        </div>

        <div v-if="target !== 'audit_logs'" class="space-y-1.5">
          <Label class="text-xs">追踪状态范围</Label>
          <div class="flex gap-1.5">
            <button
              v-for="opt in [
                { id: 'all', label: '全部状态' },
                { id: 'error_only', label: '仅异常记录' },
              ] as const"
              :key="opt.id"
              type="button"
              class="rounded-full border px-3 py-1 text-[11.5px] transition-colors"
              :class="
                statusFilter === opt.id
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
              "
              @click="setStatusFilter(opt.id)"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>
      </div>

      <DialogFooter class="gap-2">
        <Button variant="outline" size="sm" class="rounded-full" @click="handleClose">取消</Button>
        <Button
          variant="destructive"
          size="sm"
          class="rounded-full px-5"
          :disabled="cleaning"
          @click="handleConfirm"
        >
          {{ cleaning ? '清理中...' : '确认清理' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
