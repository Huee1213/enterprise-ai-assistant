<script setup lang="ts">
import { ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Check, Copy, RefreshCw } from '@lucide/vue'
import { rotateApiKey, rotateMyApiKey } from '@/api/apiKeys'
import type { ApiKeyItem, ApiKeyRotateResponse } from '@/types'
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
  targetKey: ApiKeyItem | null
  personalMode?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  personalMode: false,
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  rotated: [res: ApiKeyRotateResponse]
}>()

const graceHours = ref<number>(24)
const newName = ref('')
const rotating = ref(false)
const revealedKey = ref<string | null>(null)
const copied = ref(false)

const graceOptions = [
  { value: 0, label: '立即吊销旧密钥', desc: '安全性最高，旧密钥即刻返回 401' },
  { value: 24, label: '24 小时宽限期', desc: '新旧密钥双活 24 小时后旧密钥自动失效' },
  { value: 72, label: '72 小时宽限期', desc: '适合跨日发布的多服务平滑切换' },
  { value: 168, label: '7 天宽限期', desc: '适合外部合作方低频调度系统过渡' },
]

watch(
  () => [props.open, props.targetKey?.id],
  ([isOpen]) => {
    if (isOpen) {
      graceHours.value = 24
      newName.value = props.targetKey?.name || ''
      revealedKey.value = null
      copied.value = false
    } else {
      revealedKey.value = null
    }
  },
  { immediate: true },
)

function selectGrace(val: number) {
  graceHours.value = val
}

function handleClose() {
  revealedKey.value = null
  emit('update:open', false)
}

function handleOpenChange(val: boolean) {
  if (!val) revealedKey.value = null
  emit('update:open', val)
}

async function copySecret() {
  if (!revealedKey.value) return
  try {
    await navigator.clipboard.writeText(revealedKey.value)
    copied.value = true
    toast.success('已复制新密钥')
    window.setTimeout(() => {
      copied.value = false
    }, 1500)
  } catch {
    toast.info('请手动选中复制')
  }
}

async function handleRotate() {
  if (!props.targetKey || rotating.value) return
  rotating.value = true
  try {
    const payload = {
      grace_period_hours: graceHours.value,
      new_name: newName.value.trim() || undefined,
    }
    const res = props.personalMode
      ? await rotateMyApiKey(props.targetKey.id, payload)
      : await rotateApiKey(props.targetKey.id, payload)
    revealedKey.value = res.new_key.raw_key || `${res.new_key.key_prefix}••••`
    emit('rotated', res)
    toast.success(
      res.grace_period_hours === 0
        ? '已轮换密钥并立即吊销旧密钥'
        : `已轮换密钥，旧密钥将在 ${res.grace_period_hours} 小时后过期`,
    )
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '轮换失败')
  } finally {
    rotating.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="handleOpenChange">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <div class="flex items-center gap-2">
          <RefreshCw class="size-4 text-muted-foreground" />
          <DialogTitle class="text-sm">
            {{ revealedKey ? '新密钥已签发' : '平滑轮换 API 密钥' }}
          </DialogTitle>
        </div>
        <DialogDescription class="text-xs">
          {{
            revealedKey
              ? '新密钥明文仅展示一次，请立即更新外部服务配置。'
              : `基于「${targetKey?.name || ''}」克隆全部权限与安全策略并签发新密钥。`
          }}
        </DialogDescription>
      </DialogHeader>

      <Transition name="panel-fade" mode="out-in">
        <div v-if="revealedKey" key="revealed" class="space-y-3 py-1">
          <div
            class="flex items-center gap-2 rounded-xl border border-emerald-500/35 bg-emerald-500/5 px-3 py-2.5"
          >
            <code class="min-w-0 flex-1 break-all font-mono text-xs">{{ revealedKey }}</code>
            <Button variant="ghost" size="icon-xs" aria-label="复制新密钥" @click="copySecret">
              <Check v-if="copied" class="size-3.5 text-emerald-600" />
              <Copy v-else class="size-3.5" />
            </Button>
          </div>
          <p class="text-[11.5px] text-muted-foreground">
            {{
              graceHours === 0
                ? '旧密钥已被立即吊销，后续使用旧密钥的请求将返回 401。'
                : `旧密钥保留 ${graceHours} 小时宽限期，到期后将自动失效。`
            }}
          </p>
        </div>

        <div v-else key="config" class="space-y-4 py-1">
          <div class="space-y-1.5">
            <Label for="rotate-name" class="text-xs">新密钥名称</Label>
            <Input id="rotate-name" v-model="newName" class="h-9 text-xs" />
          </div>
          <div class="space-y-2">
            <Label class="text-xs">旧密钥过渡策略</Label>
            <div class="space-y-1.5">
              <button
                v-for="opt in graceOptions"
                :key="opt.value"
                type="button"
                class="flex w-full items-start justify-between rounded-xl border px-3 py-2.5 text-left transition-colors"
                :class="
                  graceHours === opt.value
                    ? 'border-primary bg-accent/50'
                    : 'border-border hover:bg-surface-subtle'
                "
                @click="selectGrace(opt.value)"
              >
                <div>
                  <p class="text-xs font-medium text-foreground">{{ opt.label }}</p>
                  <p class="text-[11px] text-muted-foreground">{{ opt.desc }}</p>
                </div>
                <span
                  class="mt-1 size-2 rounded-full"
                  :class="graceHours === opt.value ? 'bg-primary' : 'bg-border'"
                />
              </button>
            </div>
          </div>
        </div>
      </Transition>

      <DialogFooter>
        <Button v-if="revealedKey" size="sm" class="rounded-full px-5" @click="handleClose">
          我已保存
        </Button>
        <template v-else>
          <Button variant="outline" size="sm" class="rounded-full" @click="handleClose"
            >取消</Button
          >
          <Button size="sm" class="rounded-full px-5" :disabled="rotating" @click="handleRotate">
            {{ rotating ? '轮换中...' : '确认轮换' }}
          </Button>
        </template>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
