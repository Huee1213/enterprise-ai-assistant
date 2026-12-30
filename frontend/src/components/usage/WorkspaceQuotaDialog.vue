<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { updateWorkspaceQuota } from '@/api/usage'
import type { WorkspaceQuotaState } from '@/types'
import { formatCompactNumber } from '@/utils/format'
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
import { Progress } from '@/components/ui/progress'
import { Switch } from '@/components/ui/switch'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  workspace: WorkspaceQuotaState | null
}>()

const emit = defineEmits<{
  saved: []
}>()

const QUOTA_PRESETS = [
  { label: '10M', value: 10_000_000 },
  { label: '50M', value: 50_000_000 },
  { label: '68M', value: 68_000_000 },
  { label: '200M', value: 200_000_000 },
  { label: '500M', value: 500_000_000 },
]

const tokenQuotaInput = ref('68000000')
const budgetInput = ref('')
const clearBudget = ref(false)
const thresholdInput = ref('80')
const enforce = ref(false)
const saving = ref(false)

watch(
  () => [open.value, props.workspace] as const,
  ([isOpen, ws]) => {
    if (!isOpen || !ws) return
    tokenQuotaInput.value = String(ws.monthly_token_quota)
    budgetInput.value = ws.monthly_budget_usd != null ? String(ws.monthly_budget_usd) : ''
    clearBudget.value = false
    thresholdInput.value = String(ws.alert_threshold ?? 80)
    enforce.value = Boolean(ws.quota_enforce)
  },
  { immediate: true },
)

const parsedTokenQuota = computed(() => {
  const n = Number(tokenQuotaInput.value.replace(/,/g, '').trim())
  return Number.isFinite(n) ? Math.floor(n) : 0
})

const previewPercent = computed(() => {
  const used = props.workspace?.used_tokens_30d ?? 0
  const limit = Math.max(1, parsedTokenQuota.value || props.workspace?.monthly_token_quota || 1)
  return Math.min(100, Math.round((used / limit) * 100))
})

function applyPreset(val: number) {
  tokenQuotaInput.value = String(val)
}

function handleClearBudget() {
  budgetInput.value = ''
  clearBudget.value = true
}

function closeDialog() {
  open.value = false
}

async function handleSubmit() {
  const ws = props.workspace
  if (!ws || saving.value) return
  if (parsedTokenQuota.value < 100_000 || parsedTokenQuota.value > 1_000_000_000) {
    toast.error('空间月度 Token 配额须在 100,000 到 1,000,000,000 之间')
    return
  }
  const threshold = Number(thresholdInput.value)
  if (!Number.isInteger(threshold) || threshold < 50 || threshold > 99) {
    toast.error('告警阈值须为 50 到 99 之间的整数（%）')
    return
  }
  const rawBudget = budgetInput.value.trim()
  let budgetVal: number | undefined
  if (rawBudget) {
    const parsed = Number(rawBudget)
    if (!Number.isFinite(parsed) || parsed < 1 || parsed > 1_000_000) {
      toast.error('月度费用预算须在 $1 至 $1,000,000 之间')
      return
    }
    budgetVal = parsed
  }

  saving.value = true
  try {
    await updateWorkspaceQuota({
      workspace_id: ws.id,
      monthly_token_quota: parsedTokenQuota.value,
      monthly_budget_usd: budgetVal,
      clear_monthly_budget_usd: !rawBudget && (clearBudget.value || ws.monthly_budget_usd != null),
      quota_alert_threshold: threshold,
      quota_enforce: enforce.value,
    })
    toast.success(`已更新空间「${ws.name}」配额与预算策略`)
    open.value = false
    emit('saved')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存空间配额策略失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>调整工作空间配额与预算</DialogTitle>
        <DialogDescription>
          设置 {{ workspace?.name || '当前工作空间' }} 的滚动 30 日 Token 上限、月度 USD
          预算、告警阈值及超额硬限流开关。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-2">
          <div class="flex items-center justify-between">
            <Label for="ws-token-quota">月度 Token 配额</Label>
            <span class="font-mono text-xs text-muted-foreground tabular-nums">
              {{ formatCompactNumber(parsedTokenQuota || 0) }}
            </span>
          </div>
          <Input
            id="ws-token-quota"
            v-model="tokenQuotaInput"
            type="number"
            min="100000"
            max="1000000000"
            step="1000000"
            class="font-mono tabular-nums"
          />
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="p in QUOTA_PRESETS"
              :key="p.value"
              type="button"
              class="cursor-pointer rounded-full border px-2.5 py-0.5 text-[11px] tabular-nums transition-colors"
              :class="
                parsedTokenQuota === p.value
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
              "
              @click="applyPreset(p.value)"
            >
              {{ p.label }}
            </button>
          </div>
          <div class="rounded-xl border border-border/70 bg-surface-subtle p-2.5">
            <div class="mb-1 flex items-center justify-between text-[11px] text-muted-foreground">
              <span>当前 30 日消耗</span>
              <span class="font-mono tabular-nums">
                {{ formatCompactNumber(workspace?.used_tokens_30d ?? 0) }} ({{ previewPercent }}%)
              </span>
            </div>
            <Progress :model-value="previewPercent" class="h-1.5" />
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <div class="flex items-center justify-between">
              <Label for="ws-budget-usd">月度费用预算 (USD)</Label>
              <button
                v-if="budgetInput"
                type="button"
                class="cursor-pointer text-[11px] text-muted-foreground hover:text-foreground"
                @click="handleClearBudget"
              >
                清除不限
              </button>
            </div>
            <Input
              id="ws-budget-usd"
              v-model="budgetInput"
              type="number"
              min="1"
              max="1000000"
              step="10"
              placeholder="留空表示不限"
              class="font-mono tabular-nums"
            />
          </div>

          <div class="space-y-1.5">
            <Label for="ws-alert-threshold">预警阈值 (%)</Label>
            <Input
              id="ws-alert-threshold"
              v-model="thresholdInput"
              type="number"
              min="50"
              max="99"
              step="1"
              class="font-mono tabular-nums"
            />
          </div>
        </div>

        <div
          class="flex items-center justify-between gap-4 rounded-xl border border-border bg-surface-subtle p-3"
        >
          <div>
            <p class="text-xs font-medium text-foreground">开启空间超额硬限流</p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">
              超额后非超级管理员的对话、OpenAI 接口与 Prompt 调试将返回 429 拦截。
            </p>
          </div>
          <Switch v-model="enforce" />
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" class="rounded-full" @click="closeDialog">取消</Button>
        <Button class="rounded-full" :disabled="saving" @click="handleSubmit">
          {{ saving ? '保存中...' : '保存策略' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
