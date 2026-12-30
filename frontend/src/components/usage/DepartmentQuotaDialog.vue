<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { upsertDepartmentQuota } from '@/api/usage'
import type { DepartmentQuotaItem } from '@/types'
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
import { Switch } from '@/components/ui/switch'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  target: DepartmentQuotaItem | null
  existingDepartments: string[]
}>()

const emit = defineEmits<{
  saved: []
}>()

const departmentName = ref('')
const tokenQuotaInput = ref('')
const budgetInput = ref('')
const thresholdInput = ref('80')
const enforce = ref(false)
const note = ref('')
const saving = ref(false)

const isEditing = computed(() => Boolean(props.target?.department))

watch(
  () => [open.value, props.target] as const,
  ([isOpen, target]) => {
    if (!isOpen) return
    if (target) {
      departmentName.value = target.department
      tokenQuotaInput.value =
        target.monthly_token_quota != null ? String(target.monthly_token_quota) : ''
      budgetInput.value = target.monthly_budget_usd != null ? String(target.monthly_budget_usd) : ''
      thresholdInput.value = String(target.alert_threshold ?? 80)
      enforce.value = Boolean(target.quota_enforce)
      note.value = target.note || ''
    } else {
      departmentName.value = ''
      tokenQuotaInput.value = ''
      budgetInput.value = ''
      thresholdInput.value = '80'
      enforce.value = false
      note.value = ''
    }
  },
  { immediate: true },
)

function pickDepartment(name: string) {
  departmentName.value = name
}

function closeDialog() {
  open.value = false
}

async function handleSubmit() {
  if (saving.value) return
  const dept = departmentName.value.trim()
  if (!dept) {
    toast.error('请填写或选择部门名称')
    return
  }
  const threshold = Number(thresholdInput.value)
  if (!Number.isInteger(threshold) || threshold < 50 || threshold > 99) {
    toast.error('告警阈值须为 50 到 99 之间的整数（%）')
    return
  }
  const rawTok = tokenQuotaInput.value.replace(/,/g, '').trim()
  let tokVal: number | null = null
  if (rawTok) {
    const n = Math.floor(Number(rawTok))
    if (!Number.isFinite(n) || n < 1_000 || n > 1_000_000_000) {
      toast.error('部门月度 Token 配额须在 1,000 到 1,000,000,000 之间')
      return
    }
    tokVal = n
  }
  const rawBud = budgetInput.value.trim()
  let budVal: number | null = null
  if (rawBud) {
    const b = Number(rawBud)
    if (!Number.isFinite(b) || b < 1 || b > 1_000_000) {
      toast.error('部门月度预算须在 $1 到 $1,000,000 之间')
      return
    }
    budVal = b
  }

  saving.value = true
  try {
    await upsertDepartmentQuota({
      department: dept,
      monthly_token_quota: tokVal,
      clear_monthly_token_quota: tokVal === null,
      monthly_budget_usd: budVal,
      clear_monthly_budget_usd: budVal === null,
      quota_enforce: enforce.value && (tokVal !== null || budVal !== null),
      alert_threshold: threshold,
      note: note.value.trim(),
    })
    toast.success(`已保存部门「${dept}」配额策略`)
    open.value = false
    emit('saved')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存部门配额失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ isEditing ? '编辑部门配额策略' : '新增部门配额策略' }}</DialogTitle>
        <DialogDescription>
          按部门统计所属成员近 30 日 Token 与费用消耗，支持独立预警阈值与可选超额硬限流。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-1.5">
          <Label for="dept-name">部门名称</Label>
          <Input
            id="dept-name"
            v-model="departmentName"
            :disabled="isEditing"
            placeholder="例如：研发中心 / 市场部"
          />
          <div v-if="!isEditing && existingDepartments.length" class="flex flex-wrap gap-1 pt-1">
            <button
              v-for="d in existingDepartments.slice(0, 8)"
              :key="d"
              type="button"
              class="cursor-pointer rounded-full border border-border bg-surface-subtle px-2 py-0.5 text-[11px] text-muted-foreground hover:text-foreground"
              @click="pickDepartment(d)"
            >
              {{ d }}
            </button>
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label for="dept-token-quota">月度 Token 上限</Label>
            <Input
              id="dept-token-quota"
              v-model="tokenQuotaInput"
              type="number"
              min="1000"
              max="1000000000"
              step="100000"
              placeholder="留空不限"
              class="font-mono tabular-nums"
            />
          </div>
          <div class="space-y-1.5">
            <Label for="dept-budget-usd">月度预算 (USD)</Label>
            <Input
              id="dept-budget-usd"
              v-model="budgetInput"
              type="number"
              min="1"
              max="1000000"
              step="10"
              placeholder="留空不限"
              class="font-mono tabular-nums"
            />
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label for="dept-alert-threshold">预警阈值 (%)</Label>
            <Input
              id="dept-alert-threshold"
              v-model="thresholdInput"
              type="number"
              min="50"
              max="99"
              step="1"
              class="font-mono tabular-nums"
            />
          </div>
          <div class="space-y-1.5">
            <Label for="dept-note">成本中心备注</Label>
            <Input id="dept-note" v-model="note" maxlength="240" placeholder="可选说明" />
          </div>
        </div>

        <div
          class="flex items-center justify-between gap-4 rounded-xl border border-border bg-surface-subtle p-3"
        >
          <div>
            <p class="text-xs font-medium text-foreground">开启部门超额硬限流</p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">
              开启后，该部门近 30 日用量或预算达上限将拦截部门成员的新调用（超管除外）。
            </p>
          </div>
          <Switch v-model="enforce" />
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" class="rounded-full" @click="closeDialog">取消</Button>
        <Button class="rounded-full" :disabled="saving" @click="handleSubmit">
          {{ saving ? '保存中...' : '保存配额' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
