<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { ChevronDown, ChevronRight, SlidersHorizontal } from '@lucide/vue'
import { createEvalRun } from '@/api/evals'
import { useAgentProfilesQuery } from '@/queries/agents'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import { useHealthQuery } from '@/queries/health'
import { usePromptsQuery } from '@/queries/prompts'
import type { EvalDataset, EvalRunItem, EvalSideConfig } from '@/types'
import ComboboxInput from '@/components/common/ComboboxInput.vue'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

const SENTINEL_DEFAULT = '__default__'
const SENTINEL_LATEST = '__latest__'
const MODEL_PRESETS = [
  'google/gemini-2.5-flash-lite',
  'openai/gpt-4o-mini',
  'openai/gpt-4.1-mini',
  'deepseek/deepseek-v3.2',
  'google/gemini-3.1-flash-lite',
]

const props = defineProps<{
  open: boolean
  datasets: EvalDataset[]
  initialDatasetId?: string
  initialAgentId?: string
  initialPromptId?: string
  initialPromptBaselineVersion?: string
  initialPromptCandidateVersion?: string
  initialRun?: EvalRunItem | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  created: [run: EvalRunItem]
}>()

const promptsQuery = usePromptsQuery(true)
const agentsQuery = useAgentProfilesQuery(true)
const kbsQuery = useKnowledgeBasesQuery(true, true)
const healthQuery = useHealthQuery({ poll: false })

const prompts = computed(() => promptsQuery.data.value ?? [])
const agents = computed(() => agentsQuery.data.value ?? [])
const kbs = computed(() => kbsQuery.data.value ?? [])

const modelOptions = computed(() => {
  const services = healthQuery.data.value?.services ?? []
  const llmSvc = services.find((s) => s.name === 'llm' || s.name.toLowerCase().includes('llm'))
  const live = llmSvc?.info?.trim()
  const list = live && !live.includes('未配置') ? [live, ...MODEL_PRESETS] : [...MODEL_PRESETS]
  return Array.from(new Set(list))
})

const llmConfigured = computed(() => Boolean(healthQuery.data.value?.llm_configured))

interface SideDraft {
  label: string
  target_type: 'prompt' | 'agent' | 'custom'
  prompt_id: string
  prompt_version: string
  agent_id: string
  system_prompt: string
  model: string
  temperature: string
  kb_ids: string[]
  retrieval_mode: 'none' | 'hybrid' | 'vector' | 'keyword'
  top_k: number
  use_rerank: boolean
}

function emptySide(label: string): SideDraft {
  return {
    label,
    target_type: 'custom',
    prompt_id: SENTINEL_DEFAULT,
    prompt_version: SENTINEL_LATEST,
    agent_id: SENTINEL_DEFAULT,
    system_prompt: '',
    model: '',
    temperature: '',
    kb_ids: [],
    retrieval_mode: 'none',
    top_k: 5,
    use_rerank: true,
  }
}

function fromSavedSide(label: string, cfg?: EvalSideConfig): SideDraft {
  const draft = emptySide(label)
  if (!cfg) return draft
  const t = cfg.target_type
  draft.target_type = t === 'prompt' || t === 'agent' ? t : 'custom'
  draft.prompt_id = cfg.prompt_id || SENTINEL_DEFAULT
  draft.prompt_version = cfg.prompt_version ? String(cfg.prompt_version) : SENTINEL_LATEST
  draft.agent_id = cfg.agent_id || SENTINEL_DEFAULT
  draft.system_prompt = cfg.system_prompt || ''
  draft.model = cfg.model || ''
  draft.temperature =
    cfg.temperature !== null && cfg.temperature !== undefined ? String(cfg.temperature) : ''
  draft.kb_ids = [...(cfg.kb_ids ?? [])]
  const rm = cfg.retrieval_mode
  draft.retrieval_mode = rm === 'hybrid' || rm === 'vector' || rm === 'keyword' ? rm : 'none'
  draft.top_k = cfg.top_k || 5
  draft.use_rerank = cfg.use_rerank ?? true
  return draft
}

const runName = ref('')
const datasetSelect = ref(SENTINEL_DEFAULT)
const sideA = reactive<SideDraft>(emptySide('v1 · 基线策略'))
const sideB = reactive<SideDraft>(emptySide('v2 · 候选策略'))

const advancedOpen = ref(false)
const judgeModel = ref('')
const passThreshold = ref(80)
const maxCases = ref(50)
const concurrency = ref(3)
const swapPositions = ref(true)
const customRubric = ref('')
const allowSimulated = ref(false)
const submitting = ref(false)

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) return
    submitting.value = false
    advancedOpen.value = false
    if (props.initialRun) {
      const r = props.initialRun
      runName.value = `${r.name.slice(0, 150)}（克隆）`
      datasetSelect.value = r.dataset_id || SENTINEL_DEFAULT
      Object.assign(sideA, fromSavedSide(r.baseline_label, r.baseline_config))
      Object.assign(sideB, fromSavedSide(r.candidate_label, r.candidate_config))
      const j = r.judge_config ?? {}
      judgeModel.value = j.model || ''
      passThreshold.value = j.pass_threshold ?? 80
      maxCases.value = j.max_cases ?? 50
      concurrency.value = j.concurrency ?? 3
      swapPositions.value = j.swap_positions ?? true
      customRubric.value = j.custom_rubric || ''
      allowSimulated.value = r.execution_mode === 'simulated'
      return
    }
    const preferredDs = props.initialDatasetId
      ? props.datasets.find((d) => d.id === props.initialDatasetId)
      : props.datasets[0]
    datasetSelect.value = preferredDs?.id ?? SENTINEL_DEFAULT
    runName.value = preferredDs ? `${preferredDs.name.slice(0, 18)} 回归评测` : '基准策略 A/B 评测'
    Object.assign(sideA, emptySide('v1 · 基线策略'))
    Object.assign(sideB, emptySide('v2 · 候选策略'))
    if (preferredDs?.default_kb_ids?.length) {
      sideB.kb_ids = [...preferredDs.default_kb_ids]
      sideB.retrieval_mode = 'hybrid'
    }
    if (props.initialAgentId) {
      sideB.target_type = 'agent'
      onAgentSelected(sideB, props.initialAgentId)
      const ag = agents.value.find((a) => a.id === props.initialAgentId)
      if (ag) {
        sideB.label = `候选 · ${ag.name}`
        runName.value = `${ag.name.slice(0, 18)} 回归评测`
      }
    } else if (props.initialPromptId) {
      const pmt = prompts.value.find((p) => p.id === props.initialPromptId)
      sideA.target_type = 'prompt'
      sideA.prompt_id = props.initialPromptId
      sideA.prompt_version = props.initialPromptBaselineVersion || SENTINEL_LATEST
      sideB.target_type = 'prompt'
      sideB.prompt_id = props.initialPromptId
      sideB.prompt_version = props.initialPromptCandidateVersion || SENTINEL_LATEST
      if (pmt) {
        const baseVerLabel =
          sideA.prompt_version !== SENTINEL_LATEST ? `v${sideA.prompt_version}` : '最新'
        const candVerLabel =
          sideB.prompt_version !== SENTINEL_LATEST ? `v${sideB.prompt_version}` : '草稿/最新'
        sideA.label = `${pmt.name.slice(0, 12)} · ${baseVerLabel}`
        sideB.label = `${pmt.name.slice(0, 12)} · ${candVerLabel}`
        runName.value = `${pmt.name.slice(0, 18)} 提示词回归`
        if (pmt.default_kb_ids?.length) {
          sideA.kb_ids = [...pmt.default_kb_ids]
          sideA.retrieval_mode = 'hybrid'
          sideB.kb_ids = [...pmt.default_kb_ids]
          sideB.retrieval_mode = 'hybrid'
        }
      }
    }
    judgeModel.value = ''
    passThreshold.value = 80
    maxCases.value = 50
    concurrency.value = 3
    swapPositions.value = true
    customRubric.value = ''
    allowSimulated.value = false
  },
)

function onDatasetChange(val: unknown) {
  const nextId = String(val ?? SENTINEL_DEFAULT)
  datasetSelect.value = nextId
  const ds = props.datasets.find((d) => d.id === nextId)
  if (ds?.default_kb_ids?.length && !sideB.kb_ids.length) {
    sideB.kb_ids = [...ds.default_kb_ids]
    if (sideB.retrieval_mode === 'none') sideB.retrieval_mode = 'hybrid'
  }
}

function getPromptVersions(promptId: string) {
  if (!promptId || promptId === SENTINEL_DEFAULT) return []
  return prompts.value.find((p) => p.id === promptId)?.versions ?? []
}

function toggleSideKb(side: SideDraft, kbId: string) {
  if (side.kb_ids.includes(kbId)) {
    side.kb_ids = side.kb_ids.filter((id) => id !== kbId)
    if (!side.kb_ids.length) side.retrieval_mode = 'none'
  } else {
    side.kb_ids = [...side.kb_ids, kbId]
    if (side.retrieval_mode === 'none') side.retrieval_mode = 'hybrid'
  }
}

function onAgentSelected(side: SideDraft, val: unknown) {
  const nextId = String(val ?? SENTINEL_DEFAULT)
  side.agent_id = nextId
  const ag = agents.value.find((a) => a.id === nextId)
  if (ag) {
    if (!side.model && ag.model) side.model = ag.model
    if (ag.kb_ids?.length && !side.kb_ids.length) {
      side.kb_ids = [...ag.kb_ids]
      side.retrieval_mode =
        ag.retrieval_mode === 'vector' || ag.retrieval_mode === 'keyword'
          ? ag.retrieval_mode
          : 'hybrid'
      side.top_k = ag.top_k || 5
      side.use_rerank = ag.use_rerank ?? true
    }
  }
}

function onPromptSelected(side: SideDraft, val: unknown) {
  side.prompt_id = String(val ?? SENTINEL_DEFAULT)
  side.prompt_version = SENTINEL_LATEST
}

function buildSidePayload(side: SideDraft): EvalSideConfig {
  const parsedTemp = side.temperature.trim() !== '' ? Number(side.temperature) : null
  const temp =
    parsedTemp !== null && Number.isFinite(parsedTemp) ? Math.max(0, Math.min(2, parsedTemp)) : null
  return {
    target_type: side.target_type,
    prompt_id:
      side.target_type === 'prompt' && side.prompt_id !== SENTINEL_DEFAULT ? side.prompt_id : null,
    prompt_version:
      side.target_type === 'prompt' &&
      side.prompt_id !== SENTINEL_DEFAULT &&
      side.prompt_version !== SENTINEL_LATEST
        ? Number(side.prompt_version)
        : null,
    agent_id:
      side.target_type === 'agent' && side.agent_id !== SENTINEL_DEFAULT ? side.agent_id : null,
    system_prompt: side.system_prompt.trim(),
    model: side.model.trim(),
    temperature: temp,
    kb_ids: side.kb_ids,
    retrieval_mode: side.kb_ids.length ? side.retrieval_mode : 'none',
    top_k: Math.max(1, Math.min(20, Number(side.top_k) || 5)),
    use_rerank: side.use_rerank,
  }
}

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function closeDialog() {
  emit('update:open', false)
}

function toggleAdvanced() {
  advancedOpen.value = !advancedOpen.value
}

async function submitRun() {
  const name = runName.value.trim()
  if (!name || submitting.value) return
  submitting.value = true
  const selectedDs = props.datasets.find((d) => d.id === datasetSelect.value)
  try {
    const created = await createEvalRun({
      name,
      dataset_id: selectedDs?.id || null,
      dataset_name: selectedDs?.name || '内置基准样本',
      baseline_label: sideA.label.trim() || 'v1 · 基线策略',
      candidate_label: sideB.label.trim() || 'v2 · 候选策略',
      baseline_config: buildSidePayload(sideA),
      candidate_config: buildSidePayload(sideB),
      judge_config: {
        model: judgeModel.value.trim(),
        pass_threshold: Math.max(0, Math.min(100, Number(passThreshold.value) || 80)),
        max_cases: Math.max(1, Math.min(100, Number(maxCases.value) || 50)),
        concurrency: Math.max(1, Math.min(5, Number(concurrency.value) || 3)),
        swap_positions: swapPositions.value,
        custom_rubric: customRubric.value.trim(),
      },
      allow_simulated: allowSimulated.value,
    })
    emit('created', created)
    emit('update:open', false)
    if (created.status === 'queued' || created.status === 'running') {
      toast.info(`评测任务「${created.name}」已入队执行`)
    } else if (created.status === 'partial_failed' || created.status === 'failed') {
      toast.warning(`评测任务「${created.name}」结束，但存在失败样本`)
    } else {
      toast.success(`已完成评测「${created.name}」`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '发起评测失败')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="handleOpenChange">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
      <DialogHeader>
        <DialogTitle class="text-sm">发起多维 A/B 评测</DialogTitle>
        <DialogDescription class="text-xs">
          支持基线与候选双侧独立配置提示词版本、智能体、模型与知识库 RAG
          检索策略，由独立裁判完成去偏打分。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-2 text-xs">
        <div
          v-if="!llmConfigured"
          class="rounded-xl border border-amber-500/35 bg-amber-500/5 px-3.5 py-2.5 text-[11.5px] text-amber-800 dark:text-amber-300"
        >
          当前系统未检测到已配置的在线
          LLM，本次评测将显式以「离线演练模式」运行（可在系统设置配置模型后执行真实实测）。
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1">
            <label class="font-medium">评测任务名称</label>
            <Input v-model="runName" placeholder="如：制度问答 RAG v2 对比" class="h-9 text-xs" />
          </div>
          <div class="space-y-1">
            <label class="font-medium">评测集</label>
            <Select :model-value="datasetSelect" @update:model-value="onDatasetChange">
              <SelectTrigger class="h-9 w-full bg-background text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="SENTINEL_DEFAULT">内置基准样本（3 条示例）</SelectItem>
                <SelectItem v-for="ds in datasets" :key="ds.id" :value="ds.id">
                  {{ ds.name }}（{{ ds.case_count }} 条）
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <!-- Dual side strategy config -->
        <div class="grid gap-4 lg:grid-cols-2">
          <div
            v-for="panel in [
              { title: '基线策略（A）', side: sideA, accent: 'border-border bg-surface-subtle/60' },
              { title: '候选策略（B）', side: sideB, accent: 'border-foreground/25 bg-card' },
            ]"
            :key="panel.title"
            class="space-y-3 rounded-2xl border p-4"
            :class="panel.accent"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold">{{ panel.title }}</span>
              <span class="font-mono text-[10.5px] text-muted-foreground">
                {{ panel.side.kb_ids.length ? `RAG · ${panel.side.kb_ids.length} 库` : '无 RAG' }}
              </span>
            </div>

            <div class="grid gap-2.5 sm:grid-cols-2">
              <div class="space-y-1">
                <label class="text-[11px] text-muted-foreground">展示标签</label>
                <Input v-model="panel.side.label" class="h-8 bg-background text-xs" />
              </div>
              <div class="space-y-1">
                <label class="text-[11px] text-muted-foreground">策略类型</label>
                <Select v-model="panel.side.target_type">
                  <SelectTrigger class="h-8 w-full bg-background text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="custom">自定义指令</SelectItem>
                    <SelectItem value="prompt">提示词模板</SelectItem>
                    <SelectItem value="agent">智能体配置</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <!-- Prompt selection + version -->
            <div v-if="panel.side.target_type === 'prompt'" class="grid gap-2.5 sm:grid-cols-3">
              <div class="space-y-1 sm:col-span-2">
                <label class="text-[11px] text-muted-foreground">选择提示词</label>
                <Select
                  :model-value="panel.side.prompt_id"
                  @update:model-value="onPromptSelected(panel.side, $event)"
                >
                  <SelectTrigger class="h-8 w-full bg-background text-xs">
                    <SelectValue placeholder="请选择提示词" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem :value="SENTINEL_DEFAULT">默认系统策略</SelectItem>
                    <SelectItem v-for="p in prompts" :key="p.id" :value="p.id">
                      {{ p.name }}
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div class="space-y-1">
                <label class="text-[11px] text-muted-foreground">版本</label>
                <Select v-model="panel.side.prompt_version">
                  <SelectTrigger class="h-8 w-full bg-background text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem :value="SENTINEL_LATEST">当前草稿</SelectItem>
                    <SelectItem
                      v-for="v in getPromptVersions(panel.side.prompt_id)"
                      :key="v.version"
                      :value="String(v.version)"
                    >
                      v{{ v.version }}
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <!-- Agent selection -->
            <div v-else-if="panel.side.target_type === 'agent'" class="space-y-1">
              <label class="text-[11px] text-muted-foreground">选择智能体配置</label>
              <Select
                :model-value="panel.side.agent_id"
                @update:model-value="onAgentSelected(panel.side, $event)"
              >
                <SelectTrigger class="h-8 w-full bg-background text-xs">
                  <SelectValue placeholder="请选择智能体" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="SENTINEL_DEFAULT">默认系统策略</SelectItem>
                  <SelectItem v-for="ag in agents" :key="ag.id" :value="ag.id">
                    {{ ag.name }}（{{ ag.model }}）
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>

            <!-- Custom prompt override -->
            <div class="space-y-1">
              <label class="text-[11px] text-muted-foreground">
                {{
                  panel.side.target_type === 'custom'
                    ? '系统指令（留空使用默认）'
                    : '额外覆盖系统指令（可选）'
                }}
              </label>
              <Textarea
                v-model="panel.side.system_prompt"
                rows="2"
                placeholder="可填写系统约束、引用要求与拒答口径..."
                class="bg-background text-[11.5px]"
              />
            </div>

            <div class="grid gap-2.5 sm:grid-cols-3">
              <div class="space-y-1 sm:col-span-2">
                <label class="text-[11px] text-muted-foreground">模型覆盖（留空沿用默认）</label>
                <ComboboxInput
                  v-model="panel.side.model"
                  :options="modelOptions"
                  placeholder="默认在线模型"
                  input-class="h-8 bg-background text-xs"
                />
              </div>
              <div class="space-y-1">
                <label class="text-[11px] text-muted-foreground">温度</label>
                <Input
                  v-model="panel.side.temperature"
                  type="number"
                  step="0.1"
                  min="0"
                  max="2"
                  placeholder="默认"
                  class="h-8 bg-background text-xs tabular-nums"
                />
              </div>
            </div>

            <!-- RAG KB config -->
            <div class="space-y-2 border-t border-border/60 pt-2.5">
              <div class="flex items-center justify-between gap-2">
                <label class="text-[11px] font-medium">知识库 RAG 检索</label>
                <Select v-model="panel.side.retrieval_mode">
                  <SelectTrigger class="h-7 w-28 bg-background text-[11px]">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">关闭检索</SelectItem>
                    <SelectItem value="hybrid">混合检索</SelectItem>
                    <SelectItem value="vector">纯向量</SelectItem>
                    <SelectItem value="keyword">关键词</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div v-if="kbs.length" class="flex flex-wrap gap-1.5">
                <button
                  v-for="kb in kbs"
                  :key="kb.id"
                  type="button"
                  class="cursor-pointer rounded-full border px-2.5 py-0.5 text-[10.5px] transition-colors"
                  :class="
                    panel.side.kb_ids.includes(kb.id)
                      ? 'border-foreground bg-foreground text-background'
                      : 'border-border bg-background text-muted-foreground hover:bg-accent'
                  "
                  @click="toggleSideKb(panel.side, kb.id)"
                >
                  {{ kb.name }}
                </button>
              </div>
              <p v-else class="text-[10.5px] text-muted-foreground">暂无可用知识库</p>
              <div
                v-if="panel.side.kb_ids.length && panel.side.retrieval_mode !== 'none'"
                class="flex flex-wrap items-center gap-4 pt-1 text-[11px]"
              >
                <label class="flex items-center gap-1.5 text-muted-foreground">
                  Top-K
                  <Input
                    v-model.number="panel.side.top_k"
                    type="number"
                    min="1"
                    max="20"
                    class="h-7 w-16 bg-background text-[11px] tabular-nums"
                  />
                </label>
                <label class="flex items-center gap-2 text-muted-foreground">
                  <Switch v-model="panel.side.use_rerank" />
                  启用重排 Rerank
                </label>
              </div>
            </div>
          </div>
        </div>

        <!-- Collapsible Judge & Execution Settings -->
        <div class="rounded-2xl border border-border bg-surface-subtle/60">
          <button
            type="button"
            class="flex w-full cursor-pointer items-center justify-between px-4 py-3 text-left text-xs font-medium"
            @click="toggleAdvanced"
          >
            <span class="flex items-center gap-1.5">
              <SlidersHorizontal class="size-3.5 text-muted-foreground" />
              裁判模型与执行高级设置
            </span>
            <ChevronDown v-if="advancedOpen" class="size-4 text-muted-foreground" />
            <ChevronRight v-else class="size-4 text-muted-foreground" />
          </button>
          <div v-if="advancedOpen" class="space-y-3 border-t border-border/60 p-4">
            <div class="grid gap-3 sm:grid-cols-4">
              <div class="space-y-1 sm:col-span-2">
                <label class="text-[11px] text-muted-foreground"
                  >独立裁判模型（留空沿用系统默认）</label
                >
                <ComboboxInput
                  v-model="judgeModel"
                  :options="modelOptions"
                  placeholder="默认在线模型"
                  input-class="h-8 bg-background text-xs"
                />
              </div>
              <div class="space-y-1">
                <label class="text-[11px] text-muted-foreground">通过阈值 (分)</label>
                <Input
                  v-model.number="passThreshold"
                  type="number"
                  min="0"
                  max="100"
                  class="h-8 bg-background text-xs tabular-nums"
                />
              </div>
              <div class="space-y-1">
                <label class="text-[11px] text-muted-foreground">样本上限 / 并发</label>
                <div class="flex gap-1.5">
                  <Input
                    v-model.number="maxCases"
                    type="number"
                    min="1"
                    max="100"
                    class="h-8 bg-background text-xs tabular-nums"
                    title="最多执行样本条数"
                  />
                  <Input
                    v-model.number="concurrency"
                    type="number"
                    min="1"
                    max="5"
                    class="h-8 w-16 bg-background text-xs tabular-nums"
                    title="并发度 1-5"
                  />
                </div>
              </div>
            </div>
            <div class="space-y-1">
              <label class="text-[11px] text-muted-foreground">附加裁判评分标准（可选）</label>
              <Textarea
                v-model="customRubric"
                rows="2"
                placeholder="例如：答案必须包含精确条款编号，未注明依据时最高不超过 60 分..."
                class="bg-background text-[11.5px]"
              />
            </div>
            <div class="flex flex-wrap items-center gap-6 pt-1 text-[11.5px]">
              <label class="flex items-center gap-2">
                <Switch v-model="swapPositions" />
                启用 A/B 位置交换去偏
              </label>
              <label v-if="llmConfigured" class="flex items-center gap-2 text-muted-foreground">
                <Switch v-model="allowSimulated" />
                强制离线演练模式（不消耗 Token）
              </label>
            </div>
          </div>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" size="sm" @click="closeDialog">取消</Button>
        <Button
          size="sm"
          class="rounded-full px-5"
          :disabled="!runName.trim() || submitting"
          @click="submitRun"
        >
          {{ submitting ? '正在启动评测...' : '开始 A/B 评测' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
