<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { FileText, Plus, Search, Sparkles, X } from '@lucide/vue'
import { createEvalDataset, getEvalSampleTemplate, updateEvalDataset } from '@/api/evals'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import type { EvalCaseSpec, EvalDataset } from '@/types'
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
import { Textarea } from '@/components/ui/textarea'

const props = defineProps<{
  open: boolean
  dataset: EvalDataset | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  saved: [dataset: EvalDataset]
  openAiGenerate: [kbIds: string[]]
}>()

const kbQuery = useKnowledgeBasesQuery(true, true)
const kbs = computed(() => kbQuery.data.value ?? [])

const name = ref('')
const description = ref('')
const tagsText = ref('')
const defaultKbIds = ref<string[]>([])
const cases = ref<EvalCaseSpec[]>([])
const caseSearch = ref('')
const saving = ref(false)
const loadingTpl = ref(false)

function emptyCase(): EvalCaseSpec {
  return { category: '', input: '', expected: '', context_hint: '', tags: [] }
}

watch(
  () => [props.open, props.dataset?.id],
  () => {
    if (!props.open) return
    caseSearch.value = ''
    if (props.dataset) {
      name.value = props.dataset.name
      description.value = props.dataset.description || ''
      tagsText.value = (props.dataset.tags ?? []).join(', ')
      defaultKbIds.value = [...(props.dataset.default_kb_ids ?? [])]
      cases.value = (props.dataset.cases ?? []).map((c) => ({
        id: c.id,
        category: c.category || '',
        input: c.input || '',
        expected: c.expected || '',
        context_hint: c.context_hint || '',
        tags: [...(c.tags ?? [])],
      }))
      if (!cases.value.length) cases.value = [emptyCase()]
    } else {
      name.value = ''
      description.value = ''
      tagsText.value = ''
      defaultKbIds.value = []
      cases.value = [emptyCase()]
    }
  },
  { immediate: true },
)

const isEditing = computed(() => Boolean(props.dataset))

const filteredIndices = computed(() => {
  const q = caseSearch.value.trim().toLowerCase()
  const out: number[] = []
  cases.value.forEach((c, idx) => {
    if (!q) {
      out.push(idx)
      return
    }
    const hay = `${c.category} ${c.input} ${c.expected} ${c.context_hint ?? ''}`.toLowerCase()
    if (hay.includes(q)) out.push(idx)
  })
  return out
})

function appendGeneratedCases(newCases: EvalCaseSpec[]) {
  const existing = cases.value.filter((c) => c.input.trim() || c.expected.trim())
  cases.value = [...existing, ...newCases]
}

defineExpose({ appendGeneratedCases })

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function closeDialog() {
  emit('update:open', false)
}

function addCaseRow() {
  cases.value.push(emptyCase())
}

function removeCaseRow(idx: number) {
  cases.value.splice(idx, 1)
}

function toggleKb(kbId: string) {
  if (defaultKbIds.value.includes(kbId)) {
    defaultKbIds.value = defaultKbIds.value.filter((id) => id !== kbId)
  } else {
    defaultKbIds.value = [...defaultKbIds.value, kbId]
  }
}

function triggerAiGenerate() {
  emit('openAiGenerate', [...defaultKbIds.value])
}

async function loadSampleTemplate() {
  loadingTpl.value = true
  try {
    const tpl = await getEvalSampleTemplate()
    if (!name.value.trim()) name.value = tpl.name
    if (!description.value.trim()) description.value = tpl.description
    if (!tagsText.value.trim()) tagsText.value = (tpl.tags ?? []).join(', ')
    const existing = cases.value.filter((c) => c.input.trim())
    cases.value = [...existing, ...(tpl.cases ?? []).map((c) => ({ ...c, id: undefined }))]
    toast.success(`已载入 ${tpl.cases?.length ?? 0} 条示例样本`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '载入示例模板失败')
  } finally {
    loadingTpl.value = false
  }
}

async function submitDataset() {
  const cleanName = name.value.trim()
  if (!cleanName || saving.value) return
  const validCases = cases.value
    .filter((c) => c.input.trim())
    .map((c) => ({
      ...(c.id ? { id: c.id } : {}),
      category: c.category.trim() || '通用',
      input: c.input.trim(),
      expected: c.expected.trim(),
      context_hint: (c.context_hint ?? '').trim(),
      tags: c.tags ?? [],
    }))

  if (!validCases.length) {
    toast.warning('请至少填写一条包含测试问题的有效样本')
    return
  }

  const tags = tagsText.value
    .split(/[,，;；]+/)
    .map((t) => t.trim())
    .filter(Boolean)

  saving.value = true
  try {
    const saved = props.dataset
      ? await updateEvalDataset(props.dataset.id, {
          name: cleanName,
          description: description.value.trim(),
          tags,
          default_kb_ids: defaultKbIds.value,
          cases: validCases,
        })
      : await createEvalDataset({
          name: cleanName,
          description: description.value.trim(),
          tags,
          default_kb_ids: defaultKbIds.value,
          cases: validCases,
        })
    emit('saved', saved)
    emit('update:open', false)
    toast.success(
      isEditing.value ? `已更新评测集「${saved.name}」` : `已创建评测集「${saved.name}」`,
    )
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存评测集失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="handleOpenChange">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle class="text-sm">{{ isEditing ? '编辑评测集' : '新建评测集' }}</DialogTitle>
        <DialogDescription class="text-xs">
          维护标准问答样本、判定要点与关联知识库，支持随时回归对比。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-3 py-2 text-xs">
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1">
            <label class="font-medium">评测集名称</label>
            <Input v-model="name" placeholder="输入评测集名称" class="h-9 text-xs" />
          </div>
          <div class="space-y-1">
            <label class="font-medium">标签（逗号分隔，可选）</label>
            <Input v-model="tagsText" placeholder="如：制度, 回归, RAG" class="h-9 text-xs" />
          </div>
        </div>

        <Input v-model="description" placeholder="评测集用途说明（可选）" class="h-9 text-xs" />

        <div v-if="kbs.length" class="space-y-1.5">
          <label class="font-medium text-muted-foreground"
            >默认关联知识库（发起评测时自动带出）</label
          >
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="kb in kbs"
              :key="kb.id"
              type="button"
              class="cursor-pointer rounded-full border px-2.5 py-1 text-[11px] transition-colors"
              :class="
                defaultKbIds.includes(kb.id)
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border bg-background text-muted-foreground hover:bg-accent'
              "
              @click="toggleKb(kb.id)"
            >
              {{ kb.name }}
            </button>
          </div>
        </div>

        <div class="space-y-2.5 border-t border-border pt-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="font-medium">评测样本（{{ cases.length }} 条）</span>
            <div class="flex flex-wrap items-center gap-1.5">
              <Button variant="ghost" size="xs" :disabled="loadingTpl" @click="loadSampleTemplate">
                <FileText class="size-3.5" />
                载入示例模板
              </Button>
              <Button variant="ghost" size="xs" @click="triggerAiGenerate">
                <Sparkles class="size-3.5" />
                AI 生成样本
              </Button>
              <Button variant="outline" size="xs" class="rounded-full" @click="addCaseRow">
                <Plus class="size-3.5" />
                添加样本
              </Button>
            </div>
          </div>

          <div v-if="cases.length > 3" class="relative">
            <Search
              class="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground"
            />
            <Input
              v-model="caseSearch"
              placeholder="搜索分类、问题或参考答案..."
              class="h-8 pl-8 text-xs"
            />
          </div>

          <div class="max-h-80 space-y-2.5 overflow-y-auto pr-1">
            <div
              v-for="idx in filteredIndices"
              :key="cases[idx]?.id || `row-${idx}`"
              class="space-y-2 rounded-xl border border-border bg-surface-subtle p-3"
            >
              <div class="flex items-center gap-2">
                <Input
                  v-model="cases[idx].category"
                  placeholder="分类（如：事实问答）"
                  class="h-8 w-32 bg-background text-xs"
                />
                <span class="flex-1 text-[11px] text-muted-foreground tabular-nums"
                  >样本 #{{ idx + 1 }}</span
                >
                <Button
                  v-if="cases.length > 1"
                  variant="ghost"
                  size="icon-xs"
                  aria-label="移除样本"
                  title="移除样本"
                  @click="removeCaseRow(idx)"
                >
                  <X class="size-3.5" />
                </Button>
              </div>
              <Input
                v-model="cases[idx].input"
                placeholder="测试问题输入（必填）"
                class="h-8 bg-background text-xs"
              />
              <Textarea
                v-model="cases[idx].expected"
                rows="2"
                placeholder="期望参考答案（可选）"
                class="bg-background text-xs"
              />
              <Input
                v-model="cases[idx].context_hint"
                placeholder="判定要点 / 评分细则（可选，供裁判模型参考）"
                class="h-8 bg-background text-[11.5px]"
              />
            </div>
          </div>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" size="sm" @click="closeDialog">取消</Button>
        <Button
          size="sm"
          class="rounded-full"
          :disabled="!name.trim() || saving"
          @click="submitDataset"
        >
          {{ saving ? '保存中...' : '保存评测集' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
