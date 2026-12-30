<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { recalculateHistoricalCosts } from '@/api/usage'
import type { CostRecalculateResponse } from '@/types'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const open = defineModel<boolean>('open', { default: false })

const emit = defineEmits<{
  done: []
}>()

const rangeDays = ref<'7' | '30' | '90' | 'all'>('30')
const modelFilter = ref('')
const previewing = ref(false)
const executing = ref(false)
const preview = ref<CostRecalculateResponse | null>(null)

watch(
  () => [open.value, rangeDays.value, modelFilter.value] as const,
  () => {
    preview.value = null
  },
)

const deltaClass = computed(() => {
  if (!preview.value) return 'text-foreground'
  if (preview.value.delta_cost_usd > 0) return 'text-amber-600 dark:text-amber-400'
  if (preview.value.delta_cost_usd < 0) return 'text-emerald-600 dark:text-emerald-400'
  return 'text-muted-foreground'
})

function formatUsd(val: number): string {
  const abs = Math.abs(val)
  const str = abs > 0 && abs < 0.01 ? abs.toFixed(4) : abs.toFixed(2)
  return val < 0 ? `-$${str}` : `$${str}`
}

function closeDialog() {
  open.value = false
}

async function runPreview() {
  if (previewing.value) return
  previewing.value = true
  try {
    preview.value = await recalculateHistoricalCosts({
      days: rangeDays.value === 'all' ? null : Number(rangeDays.value),
      model: modelFilter.value.trim(),
      dry_run: true,
    })
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '预览重算影响失败')
  } finally {
    previewing.value = false
  }
}

async function executeRecalculate() {
  if (executing.value) return
  executing.value = true
  try {
    const res = await recalculateHistoricalCosts({
      days: rangeDays.value === 'all' ? null : Number(rangeDays.value),
      model: modelFilter.value.trim(),
      dry_run: false,
    })
    toast.success(`已完成重算：更新 ${res.updated_rows} / ${res.matched_rows} 条调用记录`)
    open.value = false
    emit('done')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '执行历史费用重算失败')
  } finally {
    executing.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>重算历史估算费用</DialogTitle>
        <DialogDescription>
          按当前最新生效的模型定价规则重新计算历史调用的估算费用。建议先预览影响范围再确认执行。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label>重算时间范围</Label>
            <Select v-model="rangeDays">
              <SelectTrigger class="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="7">近 7 天</SelectItem>
                <SelectItem value="30">近 30 天</SelectItem>
                <SelectItem value="90">近 90 天</SelectItem>
                <SelectItem value="all">全部历史</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="space-y-1.5">
            <Label for="recalc-model">限定模型（可选）</Label>
            <Input
              id="recalc-model"
              v-model="modelFilter"
              placeholder="留空表示全部模型"
              class="font-mono text-xs"
            />
          </div>
        </div>

        <div
          v-if="preview"
          class="space-y-2 rounded-xl border border-border bg-surface-subtle p-3.5 text-xs"
        >
          <div class="flex items-center justify-between">
            <span class="text-muted-foreground">匹配调用 / 需更新</span>
            <span class="font-mono font-medium tabular-nums">
              {{ preview.matched_rows }} 条 / {{ preview.updated_rows }} 条
            </span>
          </div>
          <div class="flex items-center justify-between">
            <span class="text-muted-foreground">原估算总额 → 新估算总额</span>
            <span class="font-mono font-medium tabular-nums">
              {{ formatUsd(preview.previous_cost_usd) }} → {{ formatUsd(preview.new_cost_usd) }}
            </span>
          </div>
          <div class="flex items-center justify-between border-t border-border/70 pt-2">
            <span class="text-muted-foreground">净差额</span>
            <span class="font-mono font-semibold tabular-nums" :class="deltaClass">
              {{ preview.delta_cost_usd > 0 ? '+' : '' }}{{ formatUsd(preview.delta_cost_usd) }}
            </span>
          </div>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" class="rounded-full" @click="closeDialog">取消</Button>
        <Button v-if="!preview" class="rounded-full" :disabled="previewing" @click="runPreview">
          {{ previewing ? '预览计算中...' : '预览影响' }}
        </Button>
        <Button
          v-else
          class="rounded-full"
          :disabled="executing || preview.updated_rows === 0"
          @click="executeRecalculate"
        >
          {{ executing ? '重算写入中...' : `确认重算 (${preview.updated_rows})` }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
