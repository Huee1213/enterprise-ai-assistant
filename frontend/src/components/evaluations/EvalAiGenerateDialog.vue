<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Sparkles } from '@lucide/vue'
import { generateEvalDatasetCases } from '@/api/evals'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import type { EvalCaseSpec } from '@/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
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
  initialKbIds?: string[]
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  apply: [cases: EvalCaseSpec[]]
}>()

const kbQuery = useKnowledgeBasesQuery(true, true)
const kbs = computed(() => kbQuery.data.value ?? [])

const topic = ref('')
const selectedKbIds = ref<string[]>([])
const count = ref(5)
const categoriesInput = ref('事实问答, 流程阈值, 拒答边界')
const generating = ref(false)
const genMode = ref('')
const sourcesUsed = ref<string[]>([])
const candidates = ref<Array<EvalCaseSpec & { _selected: boolean }>>([])

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      selectedKbIds.value = [...(props.initialKbIds ?? [])]
      candidates.value = []
      genMode.value = ''
      sourcesUsed.value = []
    }
  },
)

const selectedCount = computed(() => candidates.value.filter((c) => c._selected).length)

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function toggleKb(kbId: string) {
  if (selectedKbIds.value.includes(kbId)) {
    selectedKbIds.value = selectedKbIds.value.filter((id) => id !== kbId)
  } else {
    selectedKbIds.value = [...selectedKbIds.value, kbId]
  }
}

function toggleCandidate(idx: number, val: boolean | 'indeterminate') {
  const item = candidates.value[idx]
  if (item) item._selected = val === true
}

function selectAllCandidates() {
  const target = selectedCount.value < candidates.value.length
  for (const c of candidates.value) c._selected = target
}

function closeDialog() {
  emit('update:open', false)
}

async function runGenerate() {
  if (generating.value) return
  if (!topic.value.trim() && !selectedKbIds.value.length) {
    toast.warning('请填写业务主题或至少选择一个参考知识库')
    return
  }
  generating.value = true
  try {
    const categories = categoriesInput.value
      .split(/[,，;；]+/)
      .map((s) => s.trim())
      .filter(Boolean)
    const res = await generateEvalDatasetCases({
      topic: topic.value.trim(),
      kb_ids: selectedKbIds.value,
      count: Math.max(1, Math.min(20, Number(count.value) || 5)),
      categories,
    })
    genMode.value = res.mode
    sourcesUsed.value = res.sources_used ?? []
    candidates.value = (res.cases ?? []).map((c) => ({ ...c, _selected: true }))
    toast.success(`已生成 ${candidates.value.length} 条候选评测样本`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'AI 生成评测样本失败')
  } finally {
    generating.value = false
  }
}

function applySelected() {
  const chosen = candidates.value
    .filter((c) => c._selected && c.input.trim())
    .map((c) => ({
      id: c.id,
      category: c.category.trim() || '通用',
      input: c.input.trim(),
      expected: c.expected.trim(),
      context_hint: (c.context_hint ?? '').trim(),
      tags: c.tags ?? [],
    }))
  if (!chosen.length) {
    toast.warning('请至少勾选一条有效样本')
    return
  }
  emit('apply', chosen)
  emit('update:open', false)
}
</script>

<template>
  <Dialog :open="open" @update:open="handleOpenChange">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle class="flex items-center gap-1.5 text-sm">
          <Sparkles class="size-4" />
          AI 辅助生成评测样本
        </DialogTitle>
        <DialogDescription class="text-xs">
          结合选定知识库切片与业务主题自动生成标准问答对（含拒答边界负例），勾选微调后写入评测集。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-3 py-2 text-xs">
        <div class="grid gap-3 sm:grid-cols-4">
          <div class="space-y-1 sm:col-span-3">
            <label class="font-medium">业务主题 / 场景描述</label>
            <Input
              v-model="topic"
              placeholder="如：差旅报销标准、账号采购审批流与海外出差例外"
              class="h-9 text-xs"
            />
          </div>
          <div class="space-y-1">
            <label class="font-medium">生成条数</label>
            <Input
              v-model.number="count"
              type="number"
              min="1"
              max="20"
              class="h-9 text-xs tabular-nums"
            />
          </div>
        </div>

        <div class="space-y-1">
          <label class="font-medium">期望分类（逗号分隔）</label>
          <Input v-model="categoriesInput" class="h-9 text-xs" />
        </div>

        <div v-if="kbs.length" class="space-y-1.5">
          <label class="font-medium">参考知识库（可选）</label>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="kb in kbs"
              :key="kb.id"
              type="button"
              class="cursor-pointer rounded-full border px-3 py-1 text-[11px] transition-colors"
              :class="
                selectedKbIds.includes(kb.id)
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border bg-background text-muted-foreground hover:bg-accent'
              "
              @click="toggleKb(kb.id)"
            >
              {{ kb.name }}
            </button>
          </div>
        </div>

        <div class="flex items-center justify-end">
          <Button
            size="sm"
            variant="outline"
            class="rounded-full text-xs"
            :disabled="generating"
            @click="runGenerate"
          >
            <Sparkles class="size-3.5" />
            {{ generating ? '生成中...' : '生成候选样本' }}
          </Button>
        </div>

        <div v-if="candidates.length" class="space-y-2.5 border-t border-border pt-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="font-medium"
                >已生成 {{ candidates.length }} 条，已选 {{ selectedCount }} 条</span
              >
              <span
                v-if="genMode === 'simulated'"
                class="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300"
              >
                演练样例
              </span>
            </div>
            <Button variant="ghost" size="xs" @click="selectAllCandidates">
              {{ selectedCount < candidates.length ? '全选' : '取消全选' }}
            </Button>
          </div>
          <p v-if="sourcesUsed.length" class="text-[11px] text-muted-foreground">
            已参考切片来源：{{ sourcesUsed.join('、') }}
          </p>
          <div class="max-h-72 space-y-2 overflow-y-auto pr-1">
            <div
              v-for="(item, idx) in candidates"
              :key="item.id || idx"
              class="space-y-2 rounded-xl border border-border bg-surface-subtle p-3"
            >
              <div class="flex items-center gap-2">
                <Checkbox
                  :model-value="item._selected"
                  @update:model-value="toggleCandidate(idx, $event)"
                />
                <Input v-model="item.category" class="h-7 w-28 bg-background text-[11px]" />
                <span class="text-[10.5px] text-muted-foreground">#{{ idx + 1 }}</span>
              </div>
              <Input v-model="item.input" placeholder="问题" class="h-8 bg-background text-xs" />
              <Textarea
                v-model="item.expected"
                rows="2"
                placeholder="期望答案"
                class="bg-background text-xs"
              />
            </div>
          </div>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" size="sm" @click="closeDialog">取消</Button>
        <Button size="sm" class="rounded-full" :disabled="!selectedCount" @click="applySelected">
          添加选中样本（{{ selectedCount }}）
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
