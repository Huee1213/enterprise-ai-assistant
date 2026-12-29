<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { batchUpdateUsers } from '@/api/users'
import type { UserInfo } from '@/types'
import ComboboxInput from '@/components/common/ComboboxInput.vue'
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

interface Props {
  open: boolean
  mode: 'department' | 'quota'
  selectedUsers: UserInfo[]
  departments: string[]
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  updated: []
}>()

const QUOTA_PRESETS = [
  { key: 'inherit', label: '继承空间（清除限制）' },
  { key: '500k', label: '500K' },
  { key: '2m', label: '2M' },
  { key: '10m', label: '10M' },
  { key: 'custom', label: '自定义' },
] as const

const department = ref('默认部门')
const quotaPreset = ref<'inherit' | '500k' | '2m' | '10m' | 'custom'>('2m')
const customQuota = ref<string | number>('2000000')
const quotaEnforce = ref(false)
const submitting = ref(false)

const resolvedQuota = computed<number | null>(() => {
  if (quotaPreset.value === 'inherit') return null
  if (quotaPreset.value === '500k') return 500_000
  if (quotaPreset.value === '2m') return 2_000_000
  if (quotaPreset.value === '10m') return 10_000_000
  const raw = String(customQuota.value ?? '').trim()
  if (!/^\d+$/.test(raw)) return -1
  const parsed = Number.parseInt(raw, 10)
  if (!Number.isFinite(parsed) || parsed < 1_000 || parsed > 1_000_000_000) return -1
  return parsed
})

const canSubmit = computed(() => {
  if (submitting.value || props.selectedUsers.length === 0) return false
  if (props.mode === 'department') return Boolean(department.value.trim())
  return resolvedQuota.value !== -1
})

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      department.value = props.selectedUsers[0]?.department || '默认部门'
      quotaPreset.value = '2m'
      customQuota.value = '2000000'
      quotaEnforce.value = false
    }
  },
)

function selectPreset(key: (typeof QUOTA_PRESETS)[number]['key']) {
  quotaPreset.value = key
  if (key === 'inherit') quotaEnforce.value = false
}

function close() {
  emit('update:open', false)
}

async function submit() {
  if (!canSubmit.value) return
  submitting.value = true
  try {
    const ids = props.selectedUsers.map((u) => u.id)
    if (props.mode === 'department') {
      const res = await batchUpdateUsers({
        user_ids: ids,
        department: department.value.trim(),
      })
      toast.success(`已更新 ${res.updated} 名成员的部门`)
    } else {
      const quota = resolvedQuota.value
      const res =
        quota === null
          ? await batchUpdateUsers({
              user_ids: ids,
              clear_monthly_token_quota: true,
            })
          : await batchUpdateUsers({
              user_ids: ids,
              monthly_token_quota: quota,
              quota_enforce: quotaEnforce.value,
            })
      toast.success(`已更新 ${res.updated} 名成员的月度配额策略`)
    }
    emit('update:open', false)
    emit('updated')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量更新失败')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent class="sm:max-w-sm">
      <DialogHeader>
        <DialogTitle class="text-sm font-semibold">
          {{ props.mode === 'department' ? '批量调整部门' : '批量设置 30 日配额' }}
        </DialogTitle>
        <DialogDescription class="text-xs">
          将对选中的 {{ props.selectedUsers.length }} 名成员应用变更（自动跳过无权限修改的账号）。
        </DialogDescription>
      </DialogHeader>

      <div v-if="props.mode === 'department'" class="space-y-2 py-2">
        <Label for="batch-edit-dept" class="text-[11.5px] text-muted-foreground">目标部门</Label>
        <ComboboxInput
          v-model="department"
          input-id="batch-edit-dept"
          :options="props.departments"
          placeholder="选择或输入目标部门"
          :mono="false"
        />
      </div>

      <div v-else class="space-y-3 py-2">
        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="preset in QUOTA_PRESETS"
            :key="preset.key"
            type="button"
            class="rounded-full border px-2.5 py-1 text-[11px] transition-colors"
            :class="
              quotaPreset === preset.key
                ? 'border-primary bg-primary text-primary-foreground'
                : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
            "
            @click="selectPreset(preset.key)"
          >
            {{ preset.label }}
          </button>
        </div>

        <div v-if="quotaPreset === 'custom'" class="space-y-1">
          <Input
            id="batch-edit-custom-quota"
            v-model="customQuota"
            name="customQuota"
            aria-label="自定义月度 Token 配额"
            type="number"
            min="1000"
            max="1000000000"
            placeholder="1,000 ~ 1,000,000,000"
            class="h-9 font-mono text-xs tabular-nums"
          />
          <p v-if="resolvedQuota === -1" class="text-[11px] text-destructive">
            请输入 1,000 至 1,000,000,000 之间的整数
          </p>
        </div>

        <div
          v-if="quotaPreset !== 'inherit'"
          class="flex items-center justify-between rounded-xl border border-border bg-surface-subtle px-3 py-2.5"
        >
          <div>
            <p class="text-xs font-medium">超额硬限流</p>
            <p class="text-[10.5px] text-muted-foreground">开启后超额请求返回 429 拦截</p>
          </div>
          <Switch v-model="quotaEnforce" />
        </div>
      </div>

      <DialogFooter>
        <Button type="button" variant="outline" size="sm" class="rounded-full" @click="close">
          取消
        </Button>
        <Button
          type="button"
          size="sm"
          class="rounded-full px-5"
          :disabled="!canSubmit"
          @click="submit"
        >
          {{ submitting ? '保存中...' : '确认应用' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
