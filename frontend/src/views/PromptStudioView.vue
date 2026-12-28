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
import { useHealthQuery } from '@/queries/health'
import { useInvalidatePrompts } from '@/queries/prompts'
import type { PromptOptimizeResult, PromptTemplate } from '@/types'
import ComboboxInput from '@/components/common/ComboboxInput.vue'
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

interface RunMetaStats {
  latency_ms?: number
  ttft_ms?: number
  prompt_tokens?: number
  completion_tokens?: number
}

const STUDIO_MODEL_PRESETS = [
  'google/gemini-2.5-flash-lite',
  'openai/gpt-4o-mini',
  'google/gemini-3.1-flash-lite',
  'deepseek/deepseek-v3.2',
  'openai/gpt-4.1-mini',
]

const route = useRoute()
const router = useRouter()
const healthQuery = useHealthQuery({ poll: false })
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
const variableValues = ref<Record<string, string>>({})
const modelA = ref('google/gemini-2.5-flash-lite')
const modelB = ref('openai/gpt-4o-mini')
const outA = ref('')
const outB = ref('')
const errA = ref('')
const errB = ref('')
const metaA = ref<RunMetaStats | null>(null)
const metaB = ref<RunMetaStats | null>(null)
const running = ref(false)
const publishing = ref(false)
let activeController: AbortController | null = null

const liveDefaultModel = computed(() => {
  const services = healthQuery.data.value?.services ?? []
  const llmSvc = services.find((s) => s.name === 'llm' || s.name.toLowerCase().includes('llm'))
  const info = llmSvc?.info?.trim()
  if (info && !info.includes('未配置')) return info
  return 'google/gemini-2.5-flash-lite'
})

function pickCompareModel(primary: string): string {
  if (primary.includes('/')) {
    return primary.includes('gemini-2.5-flash-lite')
      ? 'openai/gpt-4o-mini'
      : 'google/gemini-2.5-flash-lite'
  }
  return primary === 'gpt-4o-mini' ? 'gpt-4.1-mini' : 'gpt-4o-mini'
}

const variableNames = computed(() => {
  const fromPrompt = prompt.value?.variables ?? []
  const matches = [...systemText.value.matchAll(/\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g)].map((m) => m[1])
  return Array.from(new Set([...fromPrompt, ...matches]))
})

watch(variableNames, (names) => {
  const next = { ...variableValues.value }
  for (const name of names) {
    if (next[name] === undefined) next[name] = ''
  }
  variableValues.value = next
})

function formatStats(meta: RunMetaStats | null): string {
  if (!meta) return ''
  const parts: string[] = []
  if (meta.latency_ms) parts.push(`${meta.latency_ms} ms`)
  if (meta.ttft_ms) parts.push(`TTFT ${meta.ttft_ms} ms`)
  const totalTok = (meta.prompt_tokens ?? 0) + (meta.completion_tokens ?? 0)
  if (totalTok > 0) parts.push(`${totalTok} tok`)
  return parts.join(' · ')
}

async function loadPrompt(id: string) {
  loading.value = true
  try {
    const data = await getPrompt(id)
    prompt.value = data
    systemText.value = data.system_message || ''
    tempSlider.value = [data.model_config?.temperature ?? 0.2]
    const resolvedA = data.model_config?.model || liveDefaultModel.value
    modelA.value = resolvedA
    modelB.value = pickCompareModel(resolvedA)
    variableValues.value = { ...(data.variable_values ?? {}) }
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

async function persistDraft() {
  if (!prompt.value) return
  const updated = await updatePrompt(prompt.value.id, {
    system_message: systemText.value,
    variables: variableNames.value,
    variable_values: { ...variableValues.value },
    model_config: {
      ...prompt.value.model_config,
      model: modelA.value.trim() || liveDefaultModel.value,
      temperature: tempSlider.value[0] ?? 0.2,
    },
  })
  prompt.value = updated
}

async function openOptimize() {
  if (!prompt.value) return
  optimizeOpen.value = true
  optimizing.value = true
  try {
    await persistDraft()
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
    await persistDraft()
    const published = await publishPrompt(prompt.value.id, '工作室调试后发布')
    prompt.value = published
    await invalidatePrompts()
    toast.success(`已发布版本 v${published.current_version}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '发布失败')
  } finally {
    publishing.value = false
  }
}

function extractErrorMsg(data: unknown, fallback: string): string {
  if (typeof data === 'string') return data
  if (data && typeof data === 'object' && 'message' in data) {
    const msg = (data as { message?: unknown }).message
    if (typeof msg === 'string' && msg) return msg
  }
  return fallback
}

async function runStream() {
  if (!prompt.value || running.value) return
  const message = testInput.value.trim()
  if (!message) {
    toast.warning('请先输入测试问题')
    return
  }

  activeController?.abort()
  running.value = true
  outA.value = ''
  outB.value = ''
  errA.value = ''
  errB.value = ''
  metaA.value = null
  metaB.value = null

  try {
    await persistDraft()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存草稿失败')
    running.value = false
    return
  }

  const varValues = { ...variableValues.value }
  if (compareMode.value) {
    activeController = streamPromptCompare(
      prompt.value.id,
      {
        message,
        variable_values: varValues,
        model_a: modelA.value.trim() || undefined,
        model_b: modelB.value.trim() || undefined,
      },
      (ev) => {
        if (ev.event === 'token_a') outA.value += String(ev.data ?? '')
        if (ev.event === 'token_b') outB.value += String(ev.data ?? '')
        if (ev.event === 'meta_a') metaA.value = ev.data as RunMetaStats
        if (ev.event === 'meta_b') metaB.value = ev.data as RunMetaStats
        if (ev.event === 'error_a') errA.value = extractErrorMsg(ev.data, '基线模型调用失败')
        if (ev.event === 'error_b') errB.value = extractErrorMsg(ev.data, '候选模型调用失败')
        if (ev.event === 'error') {
          toast.error(extractErrorMsg(ev.data, '流式对比失败'))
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
        message,
        variable_values: varValues,
        model_override: modelA.value.trim() || undefined,
      },
      (ev) => {
        if (ev.event === 'token') outA.value += String(ev.data ?? '')
        if (ev.event === 'usage') metaA.value = ev.data as RunMetaStats
        if (ev.event === 'error') {
          const msg = extractErrorMsg(ev.data, '调试运行失败')
          errA.value = msg
          toast.error(msg)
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
  <div class="h-full bg-background">
    <Transition name="fade" mode="out-in">
      <div v-if="prompt" key="loaded" class="flex h-full flex-col bg-background">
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
            <Button
              variant="outline"
              size="xs"
              class="rounded-full px-3 text-xs"
              @click="openOptimize"
            >
              <Sparkles class="size-3.5" />
              智能优化
            </Button>
            <Button
              variant="outline"
              size="xs"
              class="rounded-full px-3 text-xs"
              :class="compareMode ? 'bg-secondary font-medium' : ''"
              @click="compareMode = !compareMode"
            >
              <Columns2 class="size-3.5" />
              双模型对比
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
                系统提示词（支持 &#123;&#123;variable&#125;&#125; 变量高亮）
              </span>
              <span class="font-mono">{{ modelA }}</span>
            </div>
            <div
              class="min-h-[260px] flex-1 overflow-hidden rounded-2xl border border-border bg-card transition-colors duration-200 focus-within:border-foreground/25"
            >
              <PromptCodeMirror v-model="systemText" :variables="variableNames" />
            </div>

            <div class="mt-4 space-y-4 rounded-2xl border border-border bg-surface-subtle p-4">
              <div class="grid gap-3 sm:grid-cols-2">
                <div class="space-y-1.5">
                  <label class="text-xs text-muted-foreground">基线模型</label>
                  <ComboboxInput
                    v-model="modelA"
                    :options="STUDIO_MODEL_PRESETS"
                    placeholder="选择或输入基线模型"
                    input-class="h-8 bg-background text-xs"
                  />
                </div>
                <Transition name="panel-fade">
                  <div v-if="compareMode" class="space-y-1.5">
                    <label class="text-xs text-muted-foreground">对比候选模型</label>
                    <ComboboxInput
                      v-model="modelB"
                      :options="STUDIO_MODEL_PRESETS"
                      placeholder="选择或输入候选模型"
                      input-class="h-8 bg-background text-xs"
                    />
                  </div>
                </Transition>
              </div>

              <div class="space-y-2">
                <div class="flex justify-between text-xs">
                  <span class="text-muted-foreground">采样温度</span>
                  <span class="font-mono font-medium">{{ (tempSlider[0] ?? 0.2).toFixed(2) }}</span>
                </div>
                <Slider v-model="tempSlider" :min="0" :max="1.5" :step="0.05" />
              </div>

              <div class="space-y-2">
                <span class="text-xs text-muted-foreground">变量取值</span>
                <TransitionGroup
                  v-if="variableNames.length"
                  name="chip"
                  tag="div"
                  class="grid gap-2 sm:grid-cols-2"
                >
                  <div v-for="v in variableNames" :key="v" class="space-y-1">
                    <label class="font-mono text-[10.5px] text-muted-foreground">
                      &#123;&#123;{{ v }}&#125;&#125;
                    </label>
                    <Input
                      v-model="variableValues[v]"
                      :placeholder="`输入 ${v} 取值`"
                      class="h-8 bg-background text-xs"
                    />
                  </div>
                </TransitionGroup>
                <span v-else class="block text-[11px] text-muted-foreground">暂无绑定变量</span>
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
                  @keydown.enter="runStream"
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

            <div
              class="mt-4 grid flex-1 gap-3"
              :class="compareMode ? 'md:grid-cols-2' : 'grid-cols-1'"
            >
              <div
                class="flex flex-col rounded-2xl border border-border bg-card p-4 transition-all duration-200"
              >
                <div
                  class="mb-2 flex items-center justify-between gap-2 border-b border-border/60 pb-2 text-xs"
                >
                  <span class="truncate font-mono font-semibold">{{ modelA }}</span>
                  <span
                    class="shrink-0 rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
                  >
                    基线
                  </span>
                </div>
                <Transition name="slide-down">
                  <p
                    v-if="errA"
                    class="mb-2 rounded-lg border border-destructive/30 bg-destructive/5 px-2.5 py-1.5 text-[11.5px] text-destructive"
                  >
                    {{ errA }}
                  </p>
                </Transition>
                <pre
                  class="flex-1 whitespace-pre-wrap font-sans text-[12.5px] leading-relaxed text-foreground"
                  >{{ outA || '点击「运行对比」查看实时 SSE 流式输出...' }}</pre>
                <Transition name="slide-down">
                  <p
                    v-if="metaA"
                    class="mt-2 border-t border-border/60 pt-2 font-mono text-[10.5px] text-muted-foreground"
                  >
                    {{ formatStats(metaA) }}
                  </p>
                </Transition>
              </div>

              <Transition name="panel-fade">
                <div
                  v-if="compareMode"
                  class="flex flex-col rounded-2xl border border-border bg-card p-4 transition-all duration-200"
                >
                  <div
                    class="mb-2 flex items-center justify-between gap-2 border-b border-border/60 pb-2 text-xs"
                  >
                    <span class="truncate font-mono font-semibold">{{ modelB }}</span>
                    <span
                      class="shrink-0 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-700 dark:text-emerald-400"
                    >
                      候选
                    </span>
                  </div>
                  <Transition name="slide-down">
                    <p
                      v-if="errB"
                      class="mb-2 rounded-lg border border-destructive/30 bg-destructive/5 px-2.5 py-1.5 text-[11.5px] text-destructive"
                    >
                      {{ errB }}
                    </p>
                  </Transition>
                  <pre
                    class="flex-1 whitespace-pre-wrap font-sans text-[12.5px] leading-relaxed text-foreground"
                    >{{ outB || '点击「运行对比」并行流式对比...' }}</pre>
                  <Transition name="slide-down">
                    <p
                      v-if="metaB"
                      class="mt-2 border-t border-border/60 pt-2 font-mono text-[10.5px] text-muted-foreground"
                    >
                      {{ formatStats(metaB) }}
                    </p>
                  </Transition>
                </div>
              </Transition>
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
        key="loading"
        class="flex h-full items-center justify-center text-xs text-muted-foreground"
      >
        正在加载提示词模板...
      </div>
    </Transition>
  </div>
</template>
