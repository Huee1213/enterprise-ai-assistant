<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { updateApiKey } from '@/api/apiKeys'
import { batchUpdateUsers, updateUser } from '@/api/users'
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

export interface QuotaQuickEditTarget {
  mode: 'member' | 'member-batch' | 'api-key'
  id?: string
  ids?: string[]
  label: string
  currentQuota?: number | null
  currentEnforce?: boolean
}

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  target: QuotaQuickEditTarget | null
}>()

const emit = defineEmits<{
  saved: []
}>()

const PRESETS = [
  { label: '1M', value: 1_000_000 },
  { label: '5M', value: 5_000_000 },
  { label: '10M', value: 10_000_000 },
  { label: '50M', value: 50_000_000 },
]

const quotaInput = ref('')
const clearQuota = ref(false)
const enforce = ref(false)
const saving = ref(false)

const isApiKey = computed(() => props.target?.mode === 'api-key')
const title = computed(() => {
  if (!props.target) return '调整配额'
  if (props.target.mode === 'member-batch') return '批量调整成员配额'
  if (props.target.mode === 'api-key') return '调整 API 密钥配额'
  return '调整成员配额'
})

watch(
  () => [open.value, props.target] as const,
  ([isOpen, t]) => {
    if (!isOpen || !t) return
    quotaInput.value = t.currentQuota != null ? String(t.currentQuota) : ''
    clearQuota.value = false
    enforce.value = Boolean(t.currentEnforce)
  },
  { immediate: true },
)

function applyPreset(val: number) {
  quotaInput.value = String(val)
  clearQuota.value = false
}

function setUnlimited() {
  quotaInput.value = ''
  clearQuota.value = true
  enforce.value = false
}

function closeDialog() {
  open.value = false
}

async function handleSubmit() {
  const t = props.target
  if (!t || saving.value) return
  const raw = quotaInput.value.replace(/,/g, '').trim()
  let quotaVal: number | null = null
  if (!clearQuota.value && raw) {
    const n = Math.floor(Number(raw))
    if (!Number.isFinite(n) || n < 1_000 || n > 1_000_000_000) {
      toast.error('月度 Token 配额须在 1,000 到 1,000,000,000 之间')
      return
    }
    quotaVal = n
  }

  saving.value = true
  try {
    if (t.mode === 'api-key' && t.id) {
      await updateApiKey(t.id, {
        monthly_token_quota: quotaVal ?? undefined,
        clear_monthly_token_quota: quotaVal === null,
      })
      toast.success(`已更新密钥「${t.label}」配额`)
    } else if (t.mode === 'member-batch' && t.ids?.length) {
      await batchUpdateUsers({
        user_ids: t.ids,
        monthly_token_quota: quotaVal ?? undefined,
        clear_monthly_token_quota: quotaVal === null,
        quota_enforce: quotaVal !== null ? enforce.value : false,
      })
      toast.success(`已批量更新 ${t.ids.length} 位成员的配额`)
    } else if (t.mode === 'member' && t.id) {
      await updateUser(t.id, {
        monthly_token_quota: quotaVal ?? undefined,
        clear_monthly_token_quota: quotaVal === null,
        quota_enforce: quotaVal !== null ? enforce.value : false,
      })
      toast.success(`已更新成员「${t.label}」配额`)
    }
    open.value = false
    emit('saved')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新配额失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ title }}</DialogTitle>
        <DialogDescription>
          目标：{{ target?.label || '—' }}（滚动 30 日 Token 配额）
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-2">
          <div class="flex items-center justify-between">
            <Label for="quick-quota-val">月度 Token 上限</Label>
            <button
              type="button"
              class="cursor-pointer text-[11px] text-muted-foreground hover:text-foreground"
              @click="setUnlimited"
            >
              设为不限额
            </button>
          </div>
          <Input
            id="quick-quota-val"
            v-model="quotaInput"
            type="number"
            min="1000"
            max="1000000000"
            step="100000"
            placeholder="留空表示不限额"
            class="font-mono tabular-nums"
          />
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="p in PRESETS"
              :key="p.value"
              type="button"
              class="cursor-pointer rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] text-muted-foreground hover:text-foreground"
              @click="applyPreset(p.value)"
            >
              {{ p.label }}
            </button>
          </div>
        </div>

        <div
          v-if="!isApiKey"
          class="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-subtle p-3"
        >
          <div>
            <p class="text-xs font-medium text-foreground">超额硬限流</p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">
              关闭则仅作预警提示；开启后达上限返回 429。
            </p>
          </div>
          <Switch v-model="enforce" />
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" class="rounded-full" @click="closeDialog">取消</Button>
        <Button class="rounded-full" :disabled="saving" @click="handleSubmit">
          {{ saving ? '保存中...' : '确认更新' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
