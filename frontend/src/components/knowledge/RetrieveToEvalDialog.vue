<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { FlaskConical } from '@lucide/vue'
import { saveRetrievalToEval } from '@/api/knowledge'
import { useEvalDatasetsQuery, useInvalidateEvals } from '@/queries/evals'
import type { RetrievalHit } from '@/types'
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

const props = defineProps<{
  open: boolean
  query: string
  kbIds: string[]
  hits: RetrievalHit[]
}>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  saved: []
}>()

const router = useRouter()
const datasetsQuery = useEvalDatasetsQuery(computed(() => props.open))
const invalidateEvals = useInvalidateEvals()

const targetChoice = ref<string>(NEW_DATASET_SENTINEL)
const newDatasetName = ref('')
const category = ref('召回回归')
const caseInput = ref('')
const caseExpected = ref('')
const contextHint = ref('')
const saving = ref(false)

const datasets = computed(() => datasetsQuery.data.value ?? [])

watch(
  () => [props.open, props.query],
  ([isOpen]) => {
    if (!isOpen) return
    category.value = '召回回归'
    caseInput.value = props.query.trim()
    const topHits = props.hits.slice(0, 2)
    caseExpected.value = topHits
      .map((h) => h.content.trim().slice(0, 240))
      .filter(Boolean)
      .join('\n\n')
    const sources = Array.from(
      new Set(props.hits.map((h) => `${h.source}#${h.chunk_index}`).slice(0, 5)),
    ).join(', ')
    contextHint.value = sources ? `来源召回测试 · 命中切片：${sources}` : '来源召回测试'
    targetChoice.value = datasets.value[0]?.id ?? NEW_DATASET_SENTINEL
    newDatasetName.value = ''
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
  if (saving.value) return
  if (!caseInput.value.trim()) {
    toast.error('请填写测试问题')
    return
  }
  const isNew = targetChoice.value === NEW_DATASET_SENTINEL
  if (isNew && !newDatasetName.value.trim()) {
    toast.error('请输入新评测集名称')
    return
  }

  saving.value = true
  try {
    const res = await saveRetrievalToEval({
      dataset_id: isNew ? null : targetChoice.value,
      new_dataset_name: isNew ? newDatasetName.value.trim() : '',
      category: category.value.trim() || '召回回归',
      query: caseInput.value.trim(),
      expected: caseExpected.value.trim(),
      context_hint: contextHint.value.trim(),
      kb_ids: props.kbIds,
      tags: ['from-retrieval'],
    })
    await invalidateEvals()
    emit('saved')
    toast.success(
      res.created_dataset
        ? `已新建评测集「${res.dataset_name}」并写入用例`
        : `已追加用例至评测集「${res.dataset_name}」`,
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
          <DialogTitle class="text-base">沉淀至评测集</DialogTitle>
        </div>
        <DialogDescription class="text-xs">
          将当前召回测试问题与命中切片上下文保存至评测中心，用于持续评估 RAG 召回与回答质量。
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
              <SelectItem :value="NEW_DATASET_SENTINEL" class="text-xs">+ 新建评测集</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div v-if="targetChoice === NEW_DATASET_SENTINEL" class="space-y-1.5">
          <Label for="kb-eval-new-name" class="text-xs">新评测集名称 *</Label>
          <Input
            id="kb-eval-new-name"
            v-model="newDatasetName"
            placeholder="例如：知识库召回回归集"
            class="h-9 text-xs"
          />
        </div>

        <div class="space-y-1.5">
          <Label for="kb-eval-cat" class="text-xs">用例分类</Label>
          <Input id="kb-eval-cat" v-model="category" class="h-9 text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label for="kb-eval-query" class="text-xs">输入问题 *</Label>
          <Textarea id="kb-eval-query" v-model="caseInput" rows="2" class="text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label for="kb-eval-expected" class="text-xs">参考上下文 / 期望答案</Label>
          <Textarea
            id="kb-eval-expected"
            v-model="caseExpected"
            rows="4"
            placeholder="已预填前两条命中切片摘要，可按需修改"
            class="text-xs"
          />
        </div>

        <div class="space-y-1.5">
          <Label for="kb-eval-hint" class="text-xs">溯源备注</Label>
          <Input id="kb-eval-hint" v-model="contextHint" class="h-9 text-xs" />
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
