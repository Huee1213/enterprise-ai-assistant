<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  RotateCcw,
  UserCheck,
} from '@lucide/vue'
import { reviewEvalCase } from '@/api/evals'
import { handleMarkdownCopyClick, renderMarkdown } from '@/utils/markdown'
import type { EvalCaseResult, EvalRunItem } from '@/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Textarea } from '@/components/ui/textarea'

const props = defineProps<{
  open: boolean
  run: EvalRunItem | null
  evalCase: EvalCaseResult | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  updated: [run: EvalRunItem]
}>()

const scoreA = ref(0)
const scoreB = ref(0)
const winnerChoice = ref<'auto' | 'baseline' | 'candidate' | 'tie'>('auto')
const note = ref('')
const saving = ref(false)
const clearing = ref(false)
const sourcesAOpen = ref(false)
const sourcesBOpen = ref(false)

const AXIS_DEFS = [
  { key: 'accuracy', label: '准确率' },
  { key: 'citation', label: '引用溯源' },
  { key: 'boundary', label: '拒答边界' },
  { key: 'structure', label: '结构完整度' },
  { key: 'conciseness', label: '响应简洁度' },
]

watch(
  () => [props.open, props.evalCase?.id, props.evalCase?.human_review?.reviewed_at],
  () => {
    const c = props.evalCase
    if (!c) return
    scoreA.value = c.human_review?.score_a ?? c.score_a ?? 0
    scoreB.value = c.human_review?.score_b ?? c.score_b ?? 0
    if (
      c.human_review?.winner === 'baseline' ||
      c.human_review?.winner === 'candidate' ||
      c.human_review?.winner === 'tie'
    ) {
      winnerChoice.value = c.human_review.winner
    } else {
      winnerChoice.value = 'auto'
    }
    note.value = c.human_review?.note ?? ''
    sourcesAOpen.value = false
    sourcesBOpen.value = false
  },
  { immediate: true },
)

const isFailed = computed(() => props.evalCase?.status === 'failed')
const hasAxes = computed(() => {
  const axes = props.evalCase?.axes
  return Boolean(axes && Object.keys(axes).length > 0)
})

const axisRows = computed(() => {
  const axes = props.evalCase?.axes ?? {}
  return AXIS_DEFS.map((d) => ({
    label: d.label,
    a: Number(axes[`${d.key}_a`] ?? props.evalCase?.score_a ?? 0),
    b: Number(axes[`${d.key}_b`] ?? props.evalCase?.score_b ?? 0),
  }))
})

const renderedA = computed(() => renderMarkdown(props.evalCase?.output_a || ''))
const renderedB = computed(() => renderMarkdown(props.evalCase?.output_b || ''))

const winnerBadge = computed(() => {
  const w = props.evalCase?.winner
  if (w === 'candidate') {
    return {
      label: '候选胜',
      cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
    }
  }
  if (w === 'baseline') {
    return {
      label: '基线胜',
      cls: 'bg-destructive/10 text-destructive',
    }
  }
  if (w === 'error') {
    return {
      label: '执行失败',
      cls: 'bg-destructive/10 text-destructive',
    }
  }
  return {
    label: '平局',
    cls: 'bg-surface-pill text-muted-foreground',
  }
})

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function toggleSourcesA() {
  sourcesAOpen.value = !sourcesAOpen.value
}

function toggleSourcesB() {
  sourcesBOpen.value = !sourcesBOpen.value
}

function onMarkdownClick(e: MouseEvent) {
  void handleMarkdownCopyClick(e)
}

function clampInputScore(val: number): number {
  const num = Number.isFinite(val) ? Math.round(val) : 0
  return Math.max(0, Math.min(100, num))
}

async function saveReview() {
  if (!props.run || !props.evalCase || saving.value) return
  saving.value = true
  try {
    const updated = await reviewEvalCase(props.run.id, props.evalCase.id, {
      score_a: clampInputScore(scoreA.value),
      score_b: clampInputScore(scoreB.value),
      winner: winnerChoice.value === 'auto' ? undefined : winnerChoice.value,
      note: note.value.trim(),
    })
    emit('updated', updated)
    toast.success('已保存人工复核结果并重算汇总指标')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存复核失败')
  } finally {
    saving.value = false
  }
}

async function clearReview() {
  if (!props.run || !props.evalCase || clearing.value) return
  clearing.value = true
  try {
    const updated = await reviewEvalCase(props.run.id, props.evalCase.id, { clear: true })
    emit('updated', updated)
    toast.success('已清除人工复核，恢复 AI 裁判原始分')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '恢复原始评分失败')
  } finally {
    clearing.value = false
  }
}
</script>

<template>
  <Sheet :open="open" @update:open="handleOpenChange">
    <SheetContent side="right" class="w-[92vw] overflow-y-auto sm:max-w-2xl">
      <SheetHeader v-if="evalCase && run" class="border-b border-border/70 pb-4">
        <div class="flex flex-wrap items-center gap-2 pr-6">
          <span class="rounded-full bg-surface-pill px-2.5 py-0.5 text-[11px] font-medium">
            {{ evalCase.category }}
          </span>
          <span class="rounded-full px-2 py-0.5 text-[11px] font-medium" :class="winnerBadge.cls">
            {{ winnerBadge.label }}
          </span>
          <span
            v-if="evalCase.human_review"
            class="inline-flex items-center gap-1 rounded-full bg-sky-500/10 px-2 py-0.5 text-[11px] font-medium text-sky-700 dark:text-sky-400"
          >
            <UserCheck class="size-3" />
            已人工复核
          </span>
          <span
            v-if="evalCase.swapped_position"
            class="rounded-full border border-border px-2 py-0.5 font-mono text-[10px] text-muted-foreground"
          >
            位置去偏交换
          </span>
        </div>
        <SheetTitle class="pt-1 text-left text-base leading-snug">
          {{ evalCase.input }}
        </SheetTitle>
        <SheetDescription class="font-mono text-[11px]">
          样本 ID: {{ evalCase.id }}
          <template v-if="evalCase.prompt_tokens || evalCase.completion_tokens">
            · {{ (evalCase.prompt_tokens ?? 0) + (evalCase.completion_tokens ?? 0) }} tokens
          </template>
        </SheetDescription>
      </SheetHeader>

      <div v-if="evalCase && run" class="space-y-5 py-4 text-xs">
        <!-- Expected answer & rubric -->
        <div class="rounded-xl border border-border bg-surface-subtle p-3.5">
          <p class="mb-1 text-[11px] font-medium text-muted-foreground">期望参考答案</p>
          <p class="leading-relaxed text-foreground">
            {{ evalCase.expected || '（未填写参考答案）' }}
          </p>
          <p
            v-if="evalCase.context_hint"
            class="mt-2 border-t border-border/60 pt-2 text-[11px] text-muted-foreground"
          >
            判定要点：{{ evalCase.context_hint }}
          </p>
        </div>

        <!-- Error banner for failed case -->
        <div
          v-if="isFailed"
          class="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/5 p-3.5 text-destructive"
        >
          <AlertCircle class="mt-0.5 size-4 shrink-0" />
          <div>
            <p class="font-medium">样本执行失败（未计入均分与通过率）</p>
            <p class="mt-0.5 font-mono text-[11px]">{{ evalCase.error || evalCase.rationale }}</p>
          </div>
        </div>

        <!-- Outputs A & B -->
        <div v-if="!isFailed" class="grid gap-3 md:grid-cols-2">
          <div class="space-y-2 rounded-xl border border-border bg-card p-3.5">
            <div class="flex items-center justify-between gap-2 border-b border-border/60 pb-2">
              <span class="truncate font-medium">{{ run.baseline_label }}</span>
              <span class="shrink-0 font-mono text-xs font-semibold tabular-nums">
                {{ evalCase.score_a }} 分
                <span v-if="evalCase.latency_a" class="font-normal text-muted-foreground">
                  · {{ evalCase.latency_a }}ms
                </span>
              </span>
            </div>
            <div
              class="markdown-body max-h-72 overflow-y-auto text-[12.5px] leading-relaxed"
              @click="onMarkdownClick"
              v-html="renderedA"
            />
            <div v-if="evalCase.sources_a?.length" class="border-t border-border/60 pt-2">
              <button
                type="button"
                class="flex cursor-pointer items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                @click="toggleSourcesA"
              >
                <ChevronDown v-if="sourcesAOpen" class="size-3.5" />
                <ChevronRight v-else class="size-3.5" />
                <BookOpen class="size-3" />
                命中来源 {{ evalCase.sources_a.length }} 条
              </button>
              <div v-if="sourcesAOpen" class="mt-2 space-y-1.5">
                <div
                  v-for="(s, idx) in evalCase.sources_a"
                  :key="idx"
                  class="rounded-lg bg-surface-subtle p-2 text-[11px]"
                >
                  <div class="flex justify-between font-mono text-[10px] text-muted-foreground">
                    <span class="truncate font-medium text-foreground">{{ s.source }}</span>
                    <span>{{ s.score.toFixed(3) }}</span>
                  </div>
                  <p class="mt-1 line-clamp-3 text-muted-foreground">{{ s.snippet }}</p>
                </div>
              </div>
            </div>
          </div>

          <div
            class="space-y-2 rounded-xl border bg-card p-3.5"
            :class="
              evalCase.winner === 'candidate'
                ? 'border-emerald-500/40 bg-emerald-500/[0.03]'
                : evalCase.winner === 'baseline'
                  ? 'border-destructive/30 bg-destructive/[0.02]'
                  : 'border-border'
            "
          >
            <div class="flex items-center justify-between gap-2 border-b border-border/60 pb-2">
              <span class="truncate font-medium">{{ run.candidate_label }}</span>
              <span class="shrink-0 font-mono text-xs font-semibold tabular-nums">
                {{ evalCase.score_b }} 分
                <span v-if="evalCase.latency_b" class="font-normal text-muted-foreground">
                  · {{ evalCase.latency_b }}ms
                </span>
              </span>
            </div>
            <div
              class="markdown-body max-h-72 overflow-y-auto text-[12.5px] leading-relaxed"
              @click="onMarkdownClick"
              v-html="renderedB"
            />
            <div v-if="evalCase.sources_b?.length" class="border-t border-border/60 pt-2">
              <button
                type="button"
                class="flex cursor-pointer items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                @click="toggleSourcesB"
              >
                <ChevronDown v-if="sourcesBOpen" class="size-3.5" />
                <ChevronRight v-else class="size-3.5" />
                <BookOpen class="size-3" />
                命中来源 {{ evalCase.sources_b.length }} 条
              </button>
              <div v-if="sourcesBOpen" class="mt-2 space-y-1.5">
                <div
                  v-for="(s, idx) in evalCase.sources_b"
                  :key="idx"
                  class="rounded-lg bg-surface-subtle p-2 text-[11px]"
                >
                  <div class="flex justify-between font-mono text-[10px] text-muted-foreground">
                    <span class="truncate font-medium text-foreground">{{ s.source }}</span>
                    <span>{{ s.score.toFixed(3) }}</span>
                  </div>
                  <p class="mt-1 line-clamp-3 text-muted-foreground">{{ s.snippet }}</p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- 5-Axis Breakdown -->
        <div
          v-if="hasAxes && !isFailed"
          class="space-y-2.5 rounded-xl border border-border bg-card p-3.5"
        >
          <p class="text-[11px] font-semibold">五维细分得分对比</p>
          <div v-for="row in axisRows" :key="row.label" class="space-y-1">
            <div class="flex justify-between text-[11px]">
              <span class="text-muted-foreground">{{ row.label }}</span>
              <span class="font-mono tabular-nums">
                A {{ row.a }} / B {{ row.b }}
                <span
                  class="ml-1 font-semibold"
                  :class="
                    row.b > row.a
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : row.b < row.a
                        ? 'text-destructive'
                        : 'text-muted-foreground'
                  "
                >
                  ({{ row.b >= row.a ? '+' : '' }}{{ row.b - row.a }})
                </span>
              </span>
            </div>
            <div class="grid grid-cols-2 gap-1.5">
              <div class="h-1.5 overflow-hidden rounded-full bg-surface-pill">
                <div
                  class="h-full rounded-full bg-muted-foreground/60 transition-all duration-300"
                  :style="{ width: `${row.a}%` }"
                />
              </div>
              <div class="h-1.5 overflow-hidden rounded-full bg-surface-pill">
                <div
                  class="h-full rounded-full bg-foreground transition-all duration-300"
                  :style="{ width: `${row.b}%` }"
                />
              </div>
            </div>
          </div>
        </div>

        <!-- Judge rationale -->
        <div class="rounded-xl border border-border bg-surface-subtle p-3.5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="text-[11px] font-medium text-muted-foreground">AI 裁判评语</span>
            <span
              v-if="evalCase.judge_score_a !== undefined"
              class="font-mono text-[10.5px] text-muted-foreground tabular-nums"
            >
              原始分：A={{ evalCase.judge_score_a }} / B={{ evalCase.judge_score_b }}
            </span>
          </div>
          <p class="mt-1 leading-relaxed text-foreground/90">{{ evalCase.rationale || '—' }}</p>
        </div>

        <!-- Human review form -->
        <div v-if="!isFailed" class="space-y-3 rounded-xl border border-border bg-card p-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-1.5">
              <CheckCircle2 class="size-4 text-foreground" />
              <p class="font-semibold">人工复核修订</p>
            </div>
            <span v-if="evalCase.human_review" class="text-[11px] text-muted-foreground">
              复核人：{{ evalCase.human_review.reviewer }}
            </span>
          </div>
          <div class="grid gap-3 sm:grid-cols-3">
            <div class="space-y-1">
              <Label class="text-[11px]">基线得分 (0-100)</Label>
              <Input
                v-model.number="scoreA"
                type="number"
                min="0"
                max="100"
                class="h-8 text-xs tabular-nums"
              />
            </div>
            <div class="space-y-1">
              <Label class="text-[11px]">候选得分 (0-100)</Label>
              <Input
                v-model.number="scoreB"
                type="number"
                min="0"
                max="100"
                class="h-8 text-xs tabular-nums"
              />
            </div>
            <div class="space-y-1">
              <Label class="text-[11px]">胜负判定</Label>
              <Select v-model="winnerChoice">
                <SelectTrigger class="h-8 w-full text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="auto">按分差自动判定</SelectItem>
                  <SelectItem value="candidate">候选胜 (B)</SelectItem>
                  <SelectItem value="baseline">基线胜 (A)</SelectItem>
                  <SelectItem value="tie">平局</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
          <div class="space-y-1">
            <Label class="text-[11px]">复核备注</Label>
            <Textarea
              v-model="note"
              rows="2"
              placeholder="记录评分修订理由、引用偏差或边界说明..."
              class="text-xs"
            />
          </div>
          <div class="flex flex-wrap items-center justify-end gap-2">
            <Button
              v-if="evalCase.human_review"
              variant="outline"
              size="sm"
              class="rounded-full text-xs"
              :disabled="clearing || saving"
              @click="clearReview"
            >
              <RotateCcw class="size-3.5" />
              {{ clearing ? '恢复中...' : '恢复 AI 评分' }}
            </Button>
            <Button
              size="sm"
              class="rounded-full text-xs"
              :disabled="saving || clearing"
              @click="saveReview"
            >
              {{ saving ? '保存中...' : '保存人工复核' }}
            </Button>
          </div>
        </div>
      </div>
    </SheetContent>
  </Sheet>
</template>
