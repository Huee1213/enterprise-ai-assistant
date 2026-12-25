<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { ArrowLeft, Columns2, Play, Rocket, Sparkles } from '@lucide/vue'
import {
  getPrompt,
  optimizePrompt,
  publishPrompt,
  streamPromptCompare,
  streamPromptPlayground,
  updatePrompt,
} from '@/api/prompts'
import { useInvalidatePrompts } from '@/queries/prompts'
import type { PromptOptimizeResult, PromptTemplate } from '@/types'
import PromptCodeMirror from '@/components/editors/PromptCodeMirror.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Slider } from '@/components/ui/slider'

const route = useRoute()
const router = useRouter()
const invalidatePrompts = useInvalidatePrompts()

const prompt = ref<PromptTemplate | null>(null)
const loading = ref(false)
const systemText = ref('')
const tempSlider = ref<number[]>([0.2])
const compareMode = ref(true)
const optimizeOpen = ref(false)
const optimizing = ref(false)
const optimizeResult = ref<PromptOptimizeResult | null>(null)
const testInput = ref('')
const modelA = ref('gpt-4.1')
const modelB = ref('claude-sonnet-4.5')
const outA = ref('')
const outB = ref('')
const running = ref(false)
const publishing = ref(false)
let activeController: AbortController | null = null

const variableNames = computed(() => {
  const fromPrompt = prompt.value?.variables ?? []
  const matches = [...systemText.value.matchAll(/\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g)].map((m) => m[1])
  return Array.from(new Set([...fromPrompt, ...matches]))
})

async function loadPrompt(id: string) {
  loading.value = true
  try {
    const data = await getPrompt(id)
    prompt.value = data
    systemText.value = data.system_message || ''
    tempSlider.value = [data.model_config?.temperature ?? 0.2]
    modelA.value = data.model_config?.model || 'gpt-4.1'
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载提示词失败')
  } finally {
    loading.value = false
  }
}

watch(
  () => String(route.params.id || ''),
  (id) => {
    if (id) void loadPrompt(id)
  },
  { immediate: true },
)

onUnmounted(() => {
  activeController?.abort()
})

async function openOptimize() {
  if (!prompt.value) return
  optimizeOpen.value = true
  optimizing.value = true
  try {
    await updatePrompt(prompt.value.id, {
      system_message: systemText.value,
      variables: variableNames.value,
      model_config: {
        ...prompt.value.model_config,
        temperature: tempSlider.value[0] ?? 0.2,
      },
    })
    optimizeResult.value = await optimizePrompt(prompt.value.id)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '获取优化建议失败')
  } finally {
    optimizing.value = false
  }
}

function applyOptimize() {
  if (optimizeResult.value?.optimized_system_message) {
    systemText.value = optimizeResult.value.optimized_system_message
  }
  optimizeOpen.value = false
  toast.success('已应用优化建议')
}

async function handlePublish() {
  if (!prompt.value || publishing.value) return
  publishing.value = true
  try {
    await updatePrompt(prompt.value.id, {
      system_message: systemText.value,
      variables: variableNames.value,
      model_config: {
        ...prompt.value.model_config,
        model: modelA.value,
        temperature: tempSlider.value[0] ?? 0.2,
      },
    })
    const published = await publishPrompt(prompt.value.id, 'Studio 调试后发布')
    prompt.value = published
    await invalidatePrompts()
    toast.success(`已发布版本 v${published.current_version}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '发布失败')
  } finally {
    publishing.value = false
  }
}

function runStream() {
  if (!prompt.value || running.value) return
  activeController?.abort()
  running.value = true
  outA.value = ''
  outB.value = ''

  const varValues = prompt.value.variable_values ?? {}
  if (compareMode.value) {
    activeController = streamPromptCompare(
      prompt.value.id,
      {
        message: testInput.value,
        variable_values: varValues,
        model_a: modelA.value,
        model_b: modelB.value,
      },
      (ev) => {
        if (ev.event === 'token_a') outA.value += String(ev.data ?? '')
        if (ev.event === 'token_b') outB.value += String(ev.data ?? '')
        if (ev.event === 'error') {
          toast.error(typeof ev.data === 'string' ? ev.data : '流式对比失败')
          running.value = false
        }
        if (ev.event === 'done') {
          running.value = false
        }
      },
      (err) => {
        toast.error(err.message)
        running.value = false
      },
      () => {
        running.value = false
      },
    )
  } else {
    activeController = streamPromptPlayground(
      prompt.value.id,
      {
        message: testInput.value,
        variable_values: varValues,
        model_override: modelA.value,
      },
      (ev) => {
        if (ev.event === 'token') outA.value += String(ev.data ?? '')
        if (ev.event === 'error') {
          toast.error(typeof ev.data === 'string' ? ev.data : '调试运行失败')
          running.value = false
        }
        if (ev.event === 'done') {
          running.value = false
        }
      },
      (err) => {
        toast.error(err.message)
        running.value = false
      },
      () => {
        running.value = false
      },
    )
  }
}

function goBack() {
  void router.push('/prompts')
}
</script>

<template>
  <div v-if="prompt" class="flex h-full flex-col bg-background">
    <div class="flex h-12 shrink-0 items-center justify-between border-b border-border px-5">
      <div class="flex min-w-0 items-center gap-2.5">
        <Button variant="ghost" size="icon-xs" aria-label="返回模板中心" @click="goBack">
          <ArrowLeft class="size-4" />
        </Button>
        <h1 class="truncate text-sm font-semibold">{{ prompt.name }}</h1>
        <span
          class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
        >
          v{{ prompt.current_version || 1 }}
        </span>
      </div>

      <div class="flex items-center gap-2">
        <Button variant="outline" size="xs" class="rounded-full px-3 text-xs" @click="openOptimize">
          <Sparkles class="size-3.5" />
          Optimize
        </Button>
        <Button
          variant="outline"
          size="xs"
          class="rounded-full px-3 text-xs"
          :class="compareMode ? 'bg-secondary font-medium' : ''"
          @click="compareMode = !compareMode"
        >
          <Columns2 class="size-3.5" />
          Compare
        </Button>
        <Button
          size="xs"
          class="rounded-full px-3.5 text-xs"
          :disabled="publishing"
          @click="handlePublish"
        >
          <Rocket class="size-3.5" />
          发布新版本
        </Button>
      </div>
    </div>

    <div
      class="grid min-h-0 flex-1 grid-cols-1 divide-y divide-border lg:grid-cols-12 lg:divide-x lg:divide-y-0"
    >
      <!-- Editor -->
      <div class="flex flex-col overflow-y-auto p-5 lg:col-span-6">
        <div class="mb-2 flex items-center justify-between text-xs text-muted-foreground">
          <span class="font-medium text-foreground">
            System Prompt (CodeMirror 6 · 支持 &#123;&#123;variable&#125;&#125; 高亮)
          </span>
          <span class="font-mono">{{ modelA }}</span>
        </div>
        <div class="flex-1 overflow-hidden rounded-2xl border border-border bg-card">
          <PromptCodeMirror v-model="systemText" :variables="variableNames" />
        </div>

        <div
          class="mt-4 grid gap-4 rounded-2xl border border-border bg-surface-subtle p-4 sm:grid-cols-2"
        >
          <div class="space-y-2">
            <div class="flex justify-between text-xs">
              <span class="text-muted-foreground">Temperature</span>
              <span class="font-mono font-medium">{{ (tempSlider[0] ?? 0.2).toFixed(2) }}</span>
            </div>
            <Slider v-model="tempSlider" :min="0" :max="1.5" :step="0.05" />
          </div>
          <div class="space-y-1.5">
            <span class="text-xs text-muted-foreground">绑定变量</span>
            <div class="flex flex-wrap gap-1.5">
              <span
                v-for="v in variableNames"
                :key="v"
                class="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10.5px]"
              >
                &#123;&#123;{{ v }}&#125;&#125;
              </span>
              <span v-if="!variableNames.length" class="text-[11px] text-muted-foreground">
                暂无变量
              </span>
            </div>
          </div>
        </div>
      </div>

      <!-- Run / Compare Pane -->
      <div class="flex flex-col overflow-y-auto bg-surface-canvas p-5 lg:col-span-6">
        <div class="space-y-3">
          <label class="text-xs font-medium text-foreground">测试输入</label>
          <div class="flex gap-2">
            <Input
              v-model="testInput"
              placeholder="输入测试问题，点击运行查看实时 SSE 流式输出..."
              class="h-9 bg-background text-xs"
            />
            <Button
              size="sm"
              class="shrink-0 rounded-full px-4 text-xs"
              :disabled="running"
              @click="runStream"
            >
              <Play class="size-3.5" />
              {{ running ? '流式生成...' : compareMode ? '运行对比' : '运行测试' }}
            </Button>
          </div>
        </div>

        <div class="mt-4 grid flex-1 gap-3" :class="compareMode ? 'md:grid-cols-2' : 'grid-cols-1'">
          <div class="flex flex-col rounded-2xl border border-border bg-card p-4">
            <div
              class="mb-2 flex items-center justify-between border-b border-border/60 pb-2 text-xs"
            >
              <span class="font-mono font-semibold">{{ modelA }}</span>
              <span
                class="rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
              >
                基线
              </span>
            </div>
            <pre
              class="flex-1 whitespace-pre-wrap font-sans text-[12.5px] leading-relaxed text-foreground"
              >{{ outA || '点击「运行对比」查看实时 SSE 流式输出...' }}</pre>
          </div>

          <div
            v-if="compareMode"
            class="flex flex-col rounded-2xl border border-border bg-card p-4"
          >
            <div
              class="mb-2 flex items-center justify-between border-b border-border/60 pb-2 text-xs"
            >
              <span class="font-mono font-semibold">{{ modelB }}</span>
              <span
                class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-700 dark:text-emerald-400"
              >
                候选
              </span>
            </div>
            <pre
              class="flex-1 whitespace-pre-wrap font-sans text-[12.5px] leading-relaxed text-foreground"
              >{{ outB || '点击「运行对比」并行流式对比...' }}</pre>
          </div>
        </div>
      </div>
    </div>

    <Sheet v-model:open="optimizeOpen">
      <SheetContent side="right" class="w-[90vw] sm:max-w-md">
        <SheetHeader>
          <SheetTitle class="text-sm">AI 提示词优化建议</SheetTitle>
          <SheetDescription class="text-xs">
            基于后端分析生成拒答边界与引文约束改进项。
          </SheetDescription>
        </SheetHeader>
        <div class="mt-5 space-y-4">
          <p v-if="optimizing" class="py-8 text-center text-xs text-muted-foreground">
            正在分析提示词...
          </p>
          <template v-else-if="optimizeResult">
            <div class="space-y-2">
              <div
                v-for="(s, idx) in optimizeResult.suggestions"
                :key="idx"
                class="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-3.5 text-xs leading-relaxed text-foreground"
              >
                + {{ s }}
              </div>
            </div>
            <pre
              v-if="optimizeResult.diff_preview"
              class="max-h-60 overflow-auto rounded-xl border border-border bg-surface-subtle p-3 font-mono text-[11px] leading-relaxed"
              >{{ optimizeResult.diff_preview }}</pre>
            <Button class="w-full rounded-full text-xs" @click="applyOptimize">
              一键应用到编辑器
            </Button>
          </template>
        </div>
      </SheetContent>
    </Sheet>
  </div>
  <div
    v-else-if="loading"
    class="flex h-full items-center justify-center text-xs text-muted-foreground"
  >
    正在加载提示词模板...
  </div>
</template>
