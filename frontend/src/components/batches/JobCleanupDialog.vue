<script setup lang="ts">
import { ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { cleanupJobs } from '@/api/jobs'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const props = defineProps<{
  open: boolean
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  cleaned: [deletedCount: number]
}>()

const includeCompleted = ref(true)
const includeFailed = ref(true)
const includeCancelled = ref(true)
const olderThanDays = ref('7')
const cleaning = ref(false)

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      includeCompleted.value = true
      includeFailed.value = false
      includeCancelled.value = true
      olderThanDays.value = '7'
    }
  },
)

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function closeDialog() {
  emit('update:open', false)
}

function setCompleted(val: boolean | 'indeterminate') {
  includeCompleted.value = val === true
}

function setFailed(val: boolean | 'indeterminate') {
  includeFailed.value = val === true
}

function setCancelled(val: boolean | 'indeterminate') {
  includeCancelled.value = val === true
}

async function submitCleanup() {
  const statuses: Array<'completed' | 'failed' | 'cancelled'> = []
  if (includeCompleted.value) statuses.push('completed')
  if (includeFailed.value) statuses.push('failed')
  if (includeCancelled.value) statuses.push('cancelled')
  if (!statuses.length) {
    toast.warning('请至少勾选一种终态类型')
    return
  }
  cleaning.value = true
  try {
    const res = await cleanupJobs({
      statuses,
      older_than_days: Number(olderThanDays.value) || 0,
    })
    emit('cleaned', res.deleted_count)
    emit('update:open', false)
    toast.success(`已清理 ${res.deleted_count} 条历史任务记录`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '清理历史记录失败')
  } finally {
    cleaning.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="handleOpenChange">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle class="text-sm">清理历史异步任务</DialogTitle>
        <DialogDescription class="text-xs">
          仅清理已结束的终态记录，运行中与排队中的任务会被自动跳过保护。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-2 text-xs">
        <div class="space-y-2">
          <p class="font-medium">待清理状态</p>
          <div class="flex flex-wrap gap-4">
            <label class="flex cursor-pointer items-center gap-2">
              <Checkbox :model-value="includeCompleted" @update:model-value="setCompleted" />
              已完成
            </label>
            <label class="flex cursor-pointer items-center gap-2">
              <Checkbox :model-value="includeFailed" @update:model-value="setFailed" />
              失败
            </label>
            <label class="flex cursor-pointer items-center gap-2">
              <Checkbox :model-value="includeCancelled" @update:model-value="setCancelled" />
              已中止
            </label>
          </div>
        </div>

        <div class="space-y-1.5">
          <label class="font-medium">时间范围</label>
          <Select v-model="olderThanDays">
            <SelectTrigger class="h-9 w-full bg-background text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="0">全部匹配终态记录</SelectItem>
              <SelectItem value="7">仅 7 天前的历史记录</SelectItem>
              <SelectItem value="30">仅 30 天前的历史记录</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" size="sm" @click="closeDialog">取消</Button>
        <Button
          variant="destructive"
          size="sm"
          class="rounded-full"
          :disabled="cleaning"
          @click="submitCleanup"
        >
          {{ cleaning ? '清理中...' : '确认清理' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
