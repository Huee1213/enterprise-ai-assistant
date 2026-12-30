<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { upsertModelPricing } from '@/api/usage'
import type { ModelPricingItem } from '@/types'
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

export interface ModelPricingDraft {
  model_pattern: string
  display_name?: string
  provider?: string
  input_price_per_m?: number
  output_price_per_m?: number
  enabled?: boolean
}

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  target: ModelPricingItem | ModelPricingDraft | null
}>()

const emit = defineEmits<{
  saved: []
}>()

const pattern = ref('')
const displayName = ref('')
const provider = ref('')
const inputPrice = ref('0')
const outputPrice = ref('0')
const enabled = ref(true)
const saving = ref(false)

const isEditingCustom = computed(() =>
  Boolean(props.target && 'rule_id' in props.target && props.target.rule_id),
)

watch(
  () => [open.value, props.target] as const,
  ([isOpen, t]) => {
    if (!isOpen) return
    if (t) {
      pattern.value = t.model_pattern || ''
      displayName.value = t.display_name || t.model_pattern || ''
      provider.value = t.provider || ''
      inputPrice.value = String(t.input_price_per_m ?? 0)
      outputPrice.value = String(t.output_price_per_m ?? 0)
      enabled.value = t.enabled !== false
    } else {
      pattern.value = ''
      displayName.value = ''
      provider.value = ''
      inputPrice.value = '0'
      outputPrice.value = '0'
      enabled.value = true
    }
  },
  { immediate: true },
)

const previewCost = computed(() => {
  const inP = Math.max(0, Number(inputPrice.value) || 0)
  const outP = Math.max(0, Number(outputPrice.value) || 0)
  // Sample: 100K input tokens + 50K output tokens
  const cost = 0.1 * inP + 0.05 * outP
  return cost === 0 ? '$0.00' : `$${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(3)}`
})

function closeDialog() {
  open.value = false
}

async function handleSubmit() {
  if (saving.value) return
  const pat = pattern.value.trim().toLowerCase()
  if (!pat) {
    toast.error('请填写模型匹配模式（如 gpt-4.1 或 deepseek-v3）')
    return
  }
  const inP = Number(inputPrice.value)
  const outP = Number(outputPrice.value)
  if (!Number.isFinite(inP) || inP < 0 || !Number.isFinite(outP) || outP < 0) {
    toast.error('输入与输出单价须为大于等于 0 的数字')
    return
  }

  saving.value = true
  try {
    await upsertModelPricing({
      model_pattern: pat,
      display_name: displayName.value.trim() || pat,
      provider: provider.value.trim(),
      input_price_per_m: inP,
      output_price_per_m: outP,
      enabled: enabled.value,
    })
    toast.success(`已保存模型「${pat}」单价规则`)
    open.value = false
    emit('saved')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存模型单价失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ isEditingCustom ? '编辑自定义模型单价' : '配置模型单价规则' }}</DialogTitle>
        <DialogDescription>
          按每百万 Token（USD / 1M tokens）计费。自定义规则优先于内置目录；双价设为 0
          表示免费本地模型。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-1.5">
          <Label for="mp-pattern">模型匹配模式</Label>
          <Input
            id="mp-pattern"
            v-model="pattern"
            :disabled="isEditingCustom"
            placeholder="例如：gpt-4.1 或 ollama/"
            class="font-mono text-xs"
          />
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label for="mp-display">展示名称</Label>
            <Input id="mp-display" v-model="displayName" placeholder="例如：GPT-4.1 协议价" />
          </div>
          <div class="space-y-1.5">
            <Label for="mp-provider">模型厂商</Label>
            <Input id="mp-provider" v-model="provider" placeholder="openai / deepseek / ollama" />
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label for="mp-input-price">输入单价 (USD / 1M)</Label>
            <Input
              id="mp-input-price"
              v-model="inputPrice"
              type="number"
              min="0"
              max="10000"
              step="0.01"
              class="font-mono tabular-nums"
            />
          </div>
          <div class="space-y-1.5">
            <Label for="mp-output-price">输出单价 (USD / 1M)</Label>
            <Input
              id="mp-output-price"
              v-model="outputPrice"
              type="number"
              min="0"
              max="10000"
              step="0.01"
              class="font-mono tabular-nums"
            />
          </div>
        </div>

        <div
          class="flex items-center justify-between rounded-xl border border-border/70 bg-surface-subtle px-3.5 py-2.5 text-xs"
        >
          <span class="text-muted-foreground">试算参考（100K 输入 + 50K 输出）</span>
          <span class="font-mono font-semibold text-foreground tabular-nums">{{
            previewCost
          }}</span>
        </div>

        <div
          class="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-subtle p-3"
        >
          <div>
            <p class="text-xs font-medium text-foreground">启用该覆盖规则</p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">
              停用后将回退匹配内置目录或默认兜底单价，并实时同步所有 Worker。
            </p>
          </div>
          <Switch v-model="enabled" />
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" class="rounded-full" @click="closeDialog">取消</Button>
        <Button class="rounded-full" :disabled="saving" @click="handleSubmit">
          {{ saving ? '保存中...' : '保存单价' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
