<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { FlaskConical, Loader2 } from '@lucide/vue'
import { savePromptToEval } from '@/api/prompts'
import { useEvalDatasetsQuery, useInvalidateEvals } from '@/queries/evals'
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

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  promptId: string
  promptName: string
  query: string
  expected: string
  contextHint: string
  kbIds: string[]
}>()

const emit = defineEmits<{
  saved: []
}>()

const router = useRouter()
const datasetsQuery = useEvalDatasetsQuery(open)
const invalidateEvals = useInvalidateEvals()

const targetChoice = ref<string>(NEW_DATASET_SENTINEL)
const newDatasetName = ref('')
const category = ref('提示词回归')
const caseInput = ref('')
const caseExpected = ref('')
const contextHintInput = ref('')
const saving = ref(false)

const datasets = computed(() => datasetsQuery.data.value ?? [])

watch(open, (isOpen) => {
  if (!isOpen) return
  category.value = '提示词回归'
  caseInput.value = props.query.trim()
  caseExpected.value = props.expected.trim().slice(0, 1500)
  contextHintInput.value = props.contextHint.trim() || `来源提示词：${props.promptName}`
  targetChoice.value = datasets.value[0]?.id ?? NEW_DATASET_SENTINEL
  newDatasetName.value = ''
})

watch(datasets, (list) => {
  if (
    open.value &&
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

function handleCancel() {
  open.value = false
}

function goEvaluations() {
  open.value = false
  void router.push('/evaluations?tab=datasets')
}

async function handleSubmit() {
  if (saving.value) return
  if (!caseInput.value.trim()) {
    toast.warning('请填写测试输入')
    return
  }
  const isNew = targetChoice.value === NEW_DATASET_SENTINEL
  if (isNew && !newDatasetName.value.trim()) {
    toast.warning('请输入新评测集名称')
    return
  }
  saving.value = true
  try {
    const res = await savePromptToEval(props.promptId, {
      dataset_id: isNew ? null : targetChoice.value,
      new_dataset_name: isNew ? newDatasetName.value.trim() : '',
      category: category.value.trim() || '提示词回归',
      query: caseInput.value.trim(),
      expected: caseExpected.value.trim(),
      context_hint: contextHintInput.value.trim(),
      kb_ids: props.kbIds,
      tags: ['from-prompt'],
    })
    await invalidateEvals()
    emit('saved')
    toast.success(
      res.created_dataset
        ? `已新建评测集「${res.dataset_name}」并写入用例`
        : `已追加用例至评测集「${res.dataset_name}」`,
    )
    open.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '沉淀评测用例失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-lg">
      <DialogHeader>
        <DialogTitle class="flex items-center gap-2 text-sm font-semibold">
          <FlaskConical class="size-4 text-muted-foreground" />
          沉淀至评测集
        </DialogTitle>
        <DialogDescription class="text-xs">
          将当前提示词调试输入与选定输出保存为回归用例，便于后续版本与模型 A/B 评测。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-1.5">
          <Label class="text-xs">目标评测集</Label>
          <Select :model-value="targetChoice" @update:model-value="handleTargetChange">
            <SelectTrigger class="h-8 text-xs">
              <SelectValue placeholder="选择评测集" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="ds in datasets" :key="ds.id" :value="ds.id" class="text-xs">
                {{ ds.name }}（{{ ds.case_count }} 条）
              </SelectItem>
              <SelectItem :value="NEW_DATASET_SENTINEL" class="text-xs">+ 新建评测集</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div v-if="targetChoice === NEW_DATASET_SENTINEL" class="space-y-1.5">
          <Label for="pmt-eval-new-ds" class="text-xs">新评测集名称 *</Label>
          <Input
            id="pmt-eval-new-ds"
            v-model="newDatasetName"
            placeholder="例如：提示词回归测试集"
            class="h-8 text-xs"
          />
        </div>

        <div class="space-y-1.5">
          <Label for="pmt-eval-cat" class="text-xs">用例分类</Label>
          <Input id="pmt-eval-cat" v-model="category" class="h-8 text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label for="pmt-eval-in" class="text-xs">测试输入（Input） *</Label>
          <Textarea id="pmt-eval-in" v-model="caseInput" rows="3" class="text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label for="pmt-eval-exp" class="text-xs">参考答案 / 期望输出</Label>
          <Textarea id="pmt-eval-exp" v-model="caseExpected" rows="4" class="text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label for="pmt-eval-ctx" class="text-xs">变量与来源备注</Label>
          <Input id="pmt-eval-ctx" v-model="contextHintInput" class="h-8 text-xs" />
        </div>
      </div>

      <DialogFooter class="flex items-center justify-between gap-2 sm:justify-between">
        <Button variant="ghost" size="sm" class="rounded-full text-xs" @click="goEvaluations">
          打开评测中心
        </Button>
        <div class="flex items-center gap-2">
          <Button variant="outline" size="sm" class="rounded-full text-xs" @click="handleCancel">
            取消
          </Button>
          <Button size="sm" class="rounded-full text-xs" :disabled="saving" @click="handleSubmit">
            <Loader2 v-if="saving" class="size-3.5 animate-spin" />
            写入评测集
          </Button>
        </div>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
