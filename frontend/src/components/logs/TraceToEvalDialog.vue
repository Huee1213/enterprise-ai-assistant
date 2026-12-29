<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { FlaskConical } from '@lucide/vue'
import { convertTraceToEvalCase } from '@/api/audit'
import { useEvalDatasetsQuery, useInvalidateEvals } from '@/queries/evals'
import type { TraceItem } from '@/types'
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
  trace: TraceItem | null
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  saved: []
}>()

const router = useRouter()
const datasetsQuery = useEvalDatasetsQuery(computed(() => props.open))
const invalidateEvals = useInvalidateEvals()

const targetChoice = ref<string>(NEW_DATASET_SENTINEL)
const newDatasetName = ref('')
const category = ref('线上回归')
const caseInput = ref('')
const caseExpected = ref('')
const contextHint = ref('')
const saving = ref(false)
const savedDatasetId = ref<string | null>(null)

const datasets = computed(() => datasetsQuery.data.value ?? [])

watch(
  () => [props.open, props.trace?.id],
  ([isOpen]) => {
    if (isOpen && props.trace) {
      savedDatasetId.value = null
      category.value = props.trace.status === 'ok' ? '线上回归' : '异常修复'
      caseInput.value = props.trace.query_preview || ''
      caseExpected.value = props.trace.response_preview || ''
      const sourcesHint = (props.trace.sources ?? [])
        .map((s) => s.source)
        .filter(Boolean)
        .slice(0, 3)
        .join(', ')
      contextHint.value = sourcesHint
        ? `来源追踪 ${props.trace.id} · 引用：${sourcesHint}`
        : `来源追踪 ${props.trace.id} · 模型 ${props.trace.model}`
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
  if (!props.trace || saving.value) return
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
    const res = await convertTraceToEvalCase(props.trace.id, {
      dataset_id: isNew ? null : targetChoice.value,
      new_dataset_name: isNew ? newDatasetName.value.trim() : '',
      category: category.value.trim() || '线上回归',
      input: caseInput.value.trim(),
      expected: caseExpected.value.trim(),
      context_hint: contextHint.value.trim(),
      tags: ['from-trace'],
    })
    savedDatasetId.value = res.dataset_id
    await invalidateEvals()
    emit('saved')
    toast.success(
      res.created_dataset
        ? `已创建评测集「${res.dataset_name}」并写入回归用例`
        : `已追加回归用例至「${res.dataset_name}」`,
    )
    emit('update:open', false)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '沉淀评测用例失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="handleClose">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-lg">
      <DialogHeader>
        <div class="flex items-center gap-2">
          <FlaskConical class="size-4 text-muted-foreground" />
          <DialogTitle class="text-base">转入评测集作为回归用例</DialogTitle>
        </div>
        <DialogDescription class="text-xs">
          将线上追踪 <code>{{ trace?.id }}</code> 沉淀至评测中心，用于后续提示词与模型回归对比。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-1.5">
          <Label class="text-xs">目标评测集</Label>
          <Select :model-value="targetChoice" @update:model-value="handleTargetChange">
            <SelectTrigger class="h-9 text-xs">
              <SelectValue placeholder="选择评测集" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="ds in datasets" :key="ds.id" :value="ds.id" class="text-xs">
                {{ ds.name }}（{{ ds.case_count }} 条）
              </SelectItem>
              <SelectItem :value="NEW_DATASET_SENTINEL" class="text-xs"> + 新建评测集 </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div v-if="targetChoice === NEW_DATASET_SENTINEL" class="space-y-1.5">
          <Label for="new-ds-name" class="text-xs">新评测集名称 *</Label>
          <Input
            id="new-ds-name"
            v-model="newDatasetName"
            placeholder="例如：线上异常回归集"
            class="h-9 text-xs"
          />
        </div>

        <div class="space-y-1.5">
          <Label for="eval-case-cat" class="text-xs">用例分类</Label>
          <Input id="eval-case-cat" v-model="category" class="h-9 text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label for="eval-case-input" class="text-xs">输入问题 *</Label>
          <Textarea id="eval-case-input" v-model="caseInput" rows="3" class="text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label for="eval-case-expected" class="text-xs">期望参考答案</Label>
          <Textarea
            id="eval-case-expected"
            v-model="caseExpected"
            rows="3"
            placeholder="可留空或修改为标准期望答案"
            class="text-xs"
          />
        </div>

        <div class="space-y-1.5">
          <Label for="eval-case-hint" class="text-xs">背景说明 / 溯源备注</Label>
          <Input id="eval-case-hint" v-model="contextHint" class="h-9 text-xs" />
        </div>
      </div>

      <DialogFooter class="gap-2">
        <Button variant="ghost" size="sm" class="rounded-full text-xs" @click="goEvaluations">
          打开评测中心
        </Button>
        <Button variant="outline" size="sm" class="rounded-full" @click="handleClose">取消</Button>
        <Button size="sm" class="rounded-full px-5" :disabled="saving" @click="handleSubmit">
          {{ saving ? '保存中...' : '保存用例' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
