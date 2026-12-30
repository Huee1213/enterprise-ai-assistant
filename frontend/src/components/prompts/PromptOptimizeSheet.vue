<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Loader2, RefreshCw, Sparkles } from '@lucide/vue'
import { optimizePrompt } from '@/api/prompts'
import type { PromptOptimizeGoal, PromptOptimizeResult } from '@/types'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Textarea } from '@/components/ui/textarea'

type GoalKey = 'guardrails' | 'concise' | 'structured' | 'few_shot' | 'rag_citation' | 'custom'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  promptId: string
  systemMessage: string
  userTemplate: string
  goals: PromptOptimizeGoal[]
}>()

const emit = defineEmits<{
  apply: [payload: { system_message: string; user_template?: string }]
}>()

const DEFAULT_GOALS: PromptOptimizeGoal[] = [
  { key: 'guardrails', label: '事实性护栏', description: '补充拒答边界、禁止臆测与变量自检' },
  { key: 'rag_citation', label: '引用溯源', description: '要求结论附带来源文档名与切片位置' },
  { key: 'structured', label: '结构化输出', description: '明确标题层级/表格或 JSON 字段约束' },
  { key: 'concise', label: '精简 Token', description: '移除冗余套话，降低调用开销' },
  { key: 'few_shot', label: '少样本示例', description: '追加标准输入输出锚点' },
]

const selectedGoal = ref<GoalKey>('guardrails')
const customInstruction = ref('')
const loading = ref(false)
const result = ref<PromptOptimizeResult | null>(null)

const availableGoals = computed<PromptOptimizeGoal[]>(() =>
  props.goals.length ? props.goals : DEFAULT_GOALS,
)

async function runOptimize() {
  if (!props.promptId || loading.value) return
  if (selectedGoal.value === 'custom' && !customInstruction.value.trim()) {
    toast.warning('请填写自定义优化要求')
    return
  }
  loading.value = true
  try {
    result.value = await optimizePrompt(props.promptId, {
      goal: selectedGoal.value,
      custom_instruction: customInstruction.value.trim(),
      system_message: props.systemMessage,
      user_template: props.userTemplate,
    })
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '获取优化建议失败')
  } finally {
    loading.value = false
  }
}

watch(open, (isOpen) => {
  if (isOpen) {
    result.value = null
    void runOptimize()
  }
})

function selectGoal(key: GoalKey) {
  selectedGoal.value = key
  if (key !== 'custom') {
    void runOptimize()
  }
}

function handleApply() {
  if (!result.value?.optimized_system_message) return
  emit('apply', {
    system_message: result.value.optimized_system_message,
    ...(result.value.optimized_user_template !== undefined
      ? { user_template: result.value.optimized_user_template }
      : {}),
  })
  open.value = false
  toast.success('已应用优化建议到编辑器草稿')
}

function lineClass(type: string): string {
  if (type === 'add') {
    return 'bg-emerald-500/10 text-emerald-800 dark:text-emerald-300'
  }
  if (type === 'remove') {
    return 'bg-destructive/10 text-destructive'
  }
  if (type === 'hunk') {
    return 'bg-muted/70 text-muted-foreground'
  }
  return 'text-foreground/80'
}

function linePrefix(type: string): string {
  if (type === 'add') return '+'
  if (type === 'remove') return '-'
  if (type === 'hunk') return ''
  return ' '
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent side="right" class="flex w-[92vw] flex-col gap-0 p-0 sm:max-w-lg">
      <SheetHeader class="border-b border-border px-5 py-4">
        <SheetTitle class="flex items-center gap-2 text-sm font-semibold">
          <Sparkles class="size-4 text-muted-foreground" />
          AI 定向提示词优化
        </SheetTitle>
        <SheetDescription class="text-xs">
          选择优化策略分析当前草稿，预览行级差异后一键应用。
        </SheetDescription>
      </SheetHeader>

      <div class="flex-1 space-y-4 overflow-y-auto px-5 py-4">
        <div class="space-y-2">
          <span class="text-[11.5px] font-medium text-muted-foreground">优化目标</span>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="g in availableGoals"
              :key="g.key"
              type="button"
              class="cursor-pointer rounded-full border px-3 py-1 text-xs transition-colors"
              :class="
                selectedGoal === g.key
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border bg-background text-muted-foreground hover:bg-accent hover:text-foreground'
              "
              @click="selectGoal(g.key)"
            >
              {{ g.label }}
            </button>
            <button
              type="button"
              class="cursor-pointer rounded-full border px-3 py-1 text-xs transition-colors"
              :class="
                selectedGoal === 'custom'
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border bg-background text-muted-foreground hover:bg-accent hover:text-foreground'
              "
              @click="selectGoal('custom')"
            >
              自定义指令
            </button>
          </div>
        </div>

        <div v-if="selectedGoal === 'custom'" class="space-y-2">
          <Textarea
            v-model="customInstruction"
            rows="2"
            placeholder="例如：增加对财务口径年份一致性的校验规则，并控制回答不超过 300 字"
            class="text-xs"
          />
          <Button
            size="xs"
            variant="outline"
            class="rounded-full text-xs"
            :disabled="loading"
            @click="runOptimize"
          >
            <RefreshCw class="size-3" :class="loading ? 'animate-spin' : ''" />
            生成自定义优化方案
          </Button>
        </div>

        <div
          v-if="loading"
          class="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground"
        >
          <Loader2 class="size-4 animate-spin" />
          正在分析提示词并生成 Diff...
        </div>

        <template v-else-if="result">
          <div class="flex flex-wrap items-center gap-2 text-[11px] font-mono tabular-nums">
            <span
              class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-emerald-700 dark:text-emerald-400"
            >
              +{{ result.added_lines ?? 0 }} 行
            </span>
            <span class="rounded-full bg-destructive/10 px-2 py-0.5 text-destructive">
              -{{ result.removed_lines ?? 0 }} 行
            </span>
            <span
              v-if="result.estimated_token_delta !== undefined"
              class="rounded-full bg-surface-pill px-2 py-0.5 text-muted-foreground"
            >
              Token {{ result.estimated_token_delta >= 0 ? '+' : ''
              }}{{ result.estimated_token_delta }}
            </span>
          </div>

          <div class="space-y-2">
            <div
              v-for="(s, idx) in result.suggestions"
              :key="idx"
              class="rounded-xl border border-emerald-500/30 bg-emerald-500/5 px-3 py-2.5 text-xs leading-relaxed text-foreground"
            >
              + {{ s }}
            </div>
          </div>

          <div class="overflow-hidden rounded-xl border border-border bg-surface-subtle">
            <div
              class="flex items-center justify-between border-b border-border px-3 py-1.5 text-[11px] text-muted-foreground"
            >
              <span>行级差异（Unified Diff）</span>
              <button
                type="button"
                class="inline-flex cursor-pointer items-center gap-1 hover:text-foreground"
                @click="runOptimize"
              >
                <RefreshCw class="size-3" />
                重新分析
              </button>
            </div>
            <div
              v-if="result.diff_lines && result.diff_lines.length"
              class="max-h-72 overflow-auto py-1 font-mono text-[11px] leading-5"
            >
              <div
                v-for="(line, lIdx) in result.diff_lines"
                :key="lIdx"
                class="flex px-3 whitespace-pre-wrap break-all"
                :class="lineClass(line.type)"
              >
                <span class="w-4 shrink-0 select-none opacity-70">{{ linePrefix(line.type) }}</span>
                <span class="min-w-0 flex-1">{{ line.text || ' ' }}</span>
              </div>
            </div>
            <pre
              v-else
              class="max-h-60 overflow-auto p-3 font-mono text-[11px] leading-relaxed text-muted-foreground"
              >{{ result.diff_preview || '（与当前内容一致，无差异）' }}</pre>
          </div>
        </template>
      </div>

      <div class="flex items-center justify-end gap-2 border-t border-border px-5 py-3">
        <Button variant="outline" size="sm" class="rounded-full text-xs" @click="open = false">
          关闭
        </Button>
        <Button
          size="sm"
          class="rounded-full text-xs"
          :disabled="!result || loading"
          @click="handleApply"
        >
          一键应用到编辑器
        </Button>
      </div>
    </SheetContent>
  </Sheet>
</template>
