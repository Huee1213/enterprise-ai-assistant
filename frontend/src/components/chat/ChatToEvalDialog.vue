<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { FlaskConical } from '@lucide/vue'
import { saveMessageToEvalApi } from '@/api/chat'
import { useEvalDatasetsQuery, useInvalidateEvals } from '@/queries/evals'
import type { Message } from '@/types'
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
import { Textarea } from '@/components/ui/textarea'

const NEW_DATASET_SENTINEL = '__new__'

interface Props {
  open: boolean
  message: Message | null
  previousQuery?: string
  kbIds?: string[]
}

const props = withDefaults(defineProps<Props>(), {
  previousQuery: '',
  kbIds: () => [],
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  saved: []
}>()

const router = useRouter()
const datasetsQuery = useEvalDatasetsQuery(computed(() => props.open))
const invalidateEvals = useInvalidateEvals()

const targetChoice = ref<string>(NEW_DATASET_SENTINEL)
const newDatasetName = ref('')
const category = ref('问答回归')
const caseInput = ref('')
const caseExpected = ref('')
const contextHint = ref('')
const saving = ref(false)
const savedDatasetId = ref<string | null>(null)

const datasets = computed(() => datasetsQuery.data.value ?? [])

watch(
  () => [props.open, props.message?.id],
  ([isOpen]) => {
    if (isOpen && props.message) {
      savedDatasetId.value = null
      const fb = props.message.feedback
      category.value = fb?.rating === 'down' ? '差评修复' : '问答回归'
      caseInput.value = props.previousQuery || ''
      caseExpected.value = props.message.content || ''
      const sourcesHint = (props.message.sources ?? [])
        .map((s) => s.source)
        .filter(Boolean)
        .slice(0, 3)
        .join(', ')
      const parts: string[] = []
      if (props.message.trace_id) parts.push(`Trace ${props.message.trace_id}`)
      if (sourcesHint) parts.push(`引用：${sourcesHint}`)
      if (fb?.rating === 'down' && (fb.reasons?.length || fb.comment)) {
        parts.push(`反馈：${(fb.reasons ?? []).join('、')} ${fb.comment ?? ''}`.trim())
      }
      contextHint.value = parts.join(' · ')
      targetChoice.value = datasets.value[0]?.id ?? NEW_DATASET_SENTINEL
      newDatasetName.value = ''
    }
  },
  { immediate: true },
)

watch(datasets, (list) => {
  if (
    props.open &&
    targetChoice.value === NEW_DATASET_SENTINEL &&
    list.length > 0 &&
    !newDatasetName.value
  ) {
    targetChoice.value = list[0]!.id
  }
})

function handleTargetChange(val: unknown) {
  targetChoice.value = typeof val === 'string' ? val : NEW_DATASET_SENTINEL
}

function handleClose() {
  emit('update:open', false)
}

function goEvaluations() {
  emit('update:open', false)
  void router.push('/evaluations')
}

async function handleSubmit() {
  if (!props.message?.backendId || saving.value) return
  if (!caseInput.value.trim()) {
    toast.error('请填写用例输入问题')
    return
  }
  const isNew = targetChoice.value === NEW_DATASET_SENTINEL
  if (isNew && !newDatasetName.value.trim()) {
    toast.error('请输入新建评测集名称')
    return
  }
  saving.value = true
  try {
    const res = await saveMessageToEvalApi(props.message.backendId, {
      dataset_id: isNew ? null : targetChoice.value,
      new_dataset_name: isNew ? newDatasetName.value.trim() : '',
      category: category.value.trim() || '问答回归',
      query: caseInput.value.trim(),
      expected: caseExpected.value.trim(),
      context_hint: contextHint.value.trim(),
      kb_ids: props.kbIds,
    })
    await invalidateEvals()
    savedDatasetId.value = res.dataset_id
    toast.success(`已沉淀至评测集「${res.dataset_name}」（共 ${res.case_count} 条用例）`)
    emit('saved')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '沉淀评测用例失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent class="sm:max-w-lg">
      <DialogHeader>
        <DialogTitle class="flex items-center gap-2 text-sm font-semibold">
          <FlaskConical class="size-4 text-muted-foreground" />
          沉淀为评测用例
        </DialogTitle>
        <DialogDescription class="text-xs">
          将当前问答对与引用上下文保存到评测集，便于后续回归测试与质量追踪。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-3.5 py-1">
        <div class="space-y-1.5">
          <Label class="text-xs">目标评测集</Label>
          <Select :model-value="targetChoice" @update:model-value="handleTargetChange">
            <SelectTrigger class="h-8 text-xs">
              <SelectValue placeholder="选择评测集" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="ds in datasets" :key="ds.id" :value="ds.id" class="text-xs">
                {{ ds.name }}（{{ ds.case_count ?? 0 }} 条）
              </SelectItem>
              <SelectItem :value="NEW_DATASET_SENTINEL" class="text-xs font-medium">
                + 新建评测集
              </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div v-if="targetChoice === NEW_DATASET_SENTINEL" class="space-y-1.5">
          <Label class="text-xs">新评测集名称</Label>
          <Input v-model="newDatasetName" placeholder="例如：线上差评回归集" class="h-8 text-xs" />
        </div>

        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label class="text-xs">用例分类</Label>
            <Input v-model="category" placeholder="问答回归" class="h-8 text-xs" />
          </div>
          <div class="space-y-1.5">
            <Label class="text-xs">上下文备注</Label>
            <Input v-model="contextHint" placeholder="引用来源 / Trace" class="h-8 text-xs" />
          </div>
        </div>

        <div class="space-y-1.5">
          <Label class="text-xs">提问输入（Input）</Label>
          <Textarea v-model="caseInput" rows="2" class="text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label class="text-xs">参考期望答案（Expected）</Label>
          <Textarea v-model="caseExpected" rows="4" class="text-xs" />
        </div>
      </div>

      <DialogFooter class="gap-2 sm:gap-2">
        <Button
          v-if="savedDatasetId"
          variant="outline"
          size="sm"
          class="rounded-full text-xs"
          @click="goEvaluations"
        >
          前往评测中心
        </Button>
        <Button variant="outline" size="sm" class="rounded-full text-xs" @click="handleClose">
          {{ savedDatasetId ? '完成' : '取消' }}
        </Button>
        <Button
          v-if="!savedDatasetId"
          size="sm"
          class="rounded-full text-xs"
          :disabled="saving || !props.message?.backendId"
          @click="handleSubmit"
        >
          {{ saving ? '保存中...' : '保存用例' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
