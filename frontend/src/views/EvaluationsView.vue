<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Play, Plus } from '@lucide/vue'
import { consumeEvalRunEvents } from '@/api/evals'
import { useEvalDatasetsQuery, useEvalRunsQuery, useInvalidateEvals } from '@/queries/evals'
import type {
  EvalCaseResult,
  EvalCaseSpec,
  EvalDataset,
  EvalProgressPayload,
  EvalRunItem,
} from '@/types'
import EvalAiGenerateDialog from '@/components/evaluations/EvalAiGenerateDialog.vue'
import EvalCaseDetailSheet from '@/components/evaluations/EvalCaseDetailSheet.vue'
import EvalDatasetEditorDialog from '@/components/evaluations/EvalDatasetEditorDialog.vue'
import EvalDatasetImportDialog from '@/components/evaluations/EvalDatasetImportDialog.vue'
import EvalDatasetsTab from '@/components/evaluations/EvalDatasetsTab.vue'
import EvalRunCreateDialog from '@/components/evaluations/EvalRunCreateDialog.vue'
import EvalRunReportPanel from '@/components/evaluations/EvalRunReportPanel.vue'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const route = useRoute()
const router = useRouter()

const runsQuery = useEvalRunsQuery(true)
const datasetsQuery = useEvalDatasetsQuery(true)
const invalidateEvals = useInvalidateEvals()

const activeTab = ref<'reports' | 'datasets'>(
  route.query.tab === 'datasets' ? 'datasets' : 'reports',
)
const selectedRunId = ref(typeof route.query.run === 'string' ? route.query.run : '')

// Live SSE progress overlay merged onto active run list
const liveOverlay = ref<Record<string, Partial<EvalRunItem>>>({})
let sseAbort: AbortController | null = null
let sseRunId = ''
let pollTimer: number | null = null

const runs = computed<EvalRunItem[]>(() => {
  const base = runsQuery.data.value ?? []
  return base.map((r) => {
    const patch = liveOverlay.value[r.id]
    return patch ? { ...r, ...patch } : r
  })
})
const datasets = computed(() => datasetsQuery.data.value ?? [])
const activeRun = computed(
  () => runs.value.find((r) => r.id === selectedRunId.value) ?? runs.value[0],
)

// Dialogs & Sheet state
const datasetEditorRef = ref<InstanceType<typeof EvalDatasetEditorDialog> | null>(null)
const datasetEditorOpen = ref(false)
const editingDataset = ref<EvalDataset | null>(null)

const importDialogOpen = ref(false)
const importTargetDataset = ref<EvalDataset | null>(null)

const aiGenOpen = ref(false)
const aiGenKbIds = ref<string[]>([])

const runDialogOpen = ref(false)
const runInitialDatasetId = ref('')
const runInitialAgentId = ref('')
const runInitialPromptId = ref('')
const runInitialPromptBaselineVersion = ref('')
const runInitialPromptCandidateVersion = ref('')
const runCloneSource = ref<EvalRunItem | null>(null)

const detailSheetOpen = ref(false)
const detailCase = ref<EvalCaseResult | null>(null)

watch(
  () => route.query.agent_id,
  (val) => {
    if (typeof val === 'string' && val.trim()) {
      runCloneSource.value = null
      runInitialPromptId.value = ''
      runInitialPromptBaselineVersion.value = ''
      runInitialPromptCandidateVersion.value = ''
      runInitialDatasetId.value = datasets.value[0]?.id ?? ''
      runInitialAgentId.value = val.trim()
      runDialogOpen.value = true
      const nextQuery = { ...route.query }
      delete nextQuery.agent_id
      void router.replace({ query: nextQuery })
    }
  },
  { immediate: true },
)

watch(
  () => route.query.prompt_id,
  (val) => {
    if (typeof val === 'string' && val.trim()) {
      runCloneSource.value = null
      runInitialAgentId.value = ''
      runInitialDatasetId.value = datasets.value[0]?.id ?? ''
      runInitialPromptId.value = val.trim()
      runInitialPromptBaselineVersion.value =
        typeof route.query.baseline_version === 'string' ? route.query.baseline_version.trim() : ''
      runInitialPromptCandidateVersion.value =
        typeof route.query.candidate_version === 'string'
          ? route.query.candidate_version.trim()
          : ''
      runDialogOpen.value = true
      const nextQuery = { ...route.query }
      delete nextQuery.prompt_id
      delete nextQuery.baseline_version
      delete nextQuery.candidate_version
      void router.replace({ query: nextQuery })
    }
  },
  { immediate: true },
)

watch(
  () => route.query.run,
  (val) => {
    if (typeof val === 'string' && val && val !== selectedRunId.value) {
      selectedRunId.value = val
      activeTab.value = 'reports'
    }
  },
)

watch(
  () => route.query.tab,
  (val) => {
    if (val === 'datasets') activeTab.value = 'datasets'
    else if (val === 'reports') activeTab.value = 'reports'
  },
)

watch(
  runs,
  (list) => {
    if (list.length && (!selectedRunId.value || !list.some((r) => r.id === selectedRunId.value))) {
      selectedRunId.value = list[0].id
    } else if (!list.length) {
      selectedRunId.value = ''
    }
  },
  { immediate: true },
)

function stopStream() {
  if (sseAbort) {
    sseAbort.abort()
    sseAbort = null
  }
  sseRunId = ''
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

function applyProgressPayload(payload: EvalProgressPayload) {
  liveOverlay.value = {
    ...liveOverlay.value,
    [payload.run_id]: {
      status: payload.status,
      execution_mode: payload.execution_mode,
      progress: payload.progress,
      processed_cases: payload.processed_cases,
      total_cases: payload.total_cases,
      pass_rate_a: payload.pass_rate_a,
      pass_rate_b: payload.pass_rate_b,
      avg_score_a: payload.avg_score_a,
      avg_score_b: payload.avg_score_b,
      error_message: payload.error_message,
    },
  }
}

function clearOverlay(runId: string) {
  const next = { ...liveOverlay.value }
  delete next[runId]
  liveOverlay.value = next
}

function ensureProgressStream(run: EvalRunItem | undefined) {
  if (!run || (run.status !== 'queued' && run.status !== 'running')) {
    stopStream()
    return
  }
  if (sseRunId === run.id && sseAbort) return
  stopStream()
  sseRunId = run.id
  sseAbort = new AbortController()
  const targetId = run.id

  void consumeEvalRunEvents(
    targetId,
    (ev) => {
      if (!ev?.data) return
      applyProgressPayload(ev.data)
      if (ev.event === 'done' || ev.data.done) {
        stopStream()
        clearOverlay(targetId)
        void invalidateEvals()
      }
    },
    sseAbort.signal,
  ).catch(() => {
    // Fallback poll keeps progress synced if SSE connection drops
  })

  pollTimer = window.setInterval(() => {
    void invalidateEvals()
  }, 4000)
}

watch(
  () => [activeRun.value?.id, activeRun.value?.status],
  () => {
    ensureProgressStream(activeRun.value)
  },
  { immediate: true },
)

onUnmounted(() => {
  stopStream()
})

function onTabChange(val: string | number) {
  const next = val === 'datasets' ? 'datasets' : 'reports'
  activeTab.value = next
  void router.replace({
    query: {
      ...route.query,
      tab: next === 'datasets' ? 'datasets' : undefined,
    },
  })
}

function onSelectRunId(id: string) {
  selectedRunId.value = id
  void router.replace({
    query: {
      ...route.query,
      run: id || undefined,
      tab: undefined,
    },
  })
}

function openCreateDataset() {
  editingDataset.value = null
  datasetEditorOpen.value = true
}

function openEditDataset(ds: EvalDataset) {
  editingDataset.value = ds
  datasetEditorOpen.value = true
}

function openImportCases(ds: EvalDataset) {
  importTargetDataset.value = ds
  importDialogOpen.value = true
}

function openAiGenerateFromEditor(kbIds: string[]) {
  aiGenKbIds.value = kbIds
  aiGenOpen.value = true
}

function handleAiCasesApplied(cases: EvalCaseSpec[]) {
  datasetEditorRef.value?.appendGeneratedCases(cases)
}

async function onDatasetSaved(ds: EvalDataset) {
  runInitialDatasetId.value = ds.id
  await invalidateEvals()
}

async function onDatasetChanged() {
  await invalidateEvals()
}

function openCreateRun() {
  runCloneSource.value = null
  runInitialAgentId.value = ''
  runInitialDatasetId.value = datasets.value[0]?.id ?? ''
  runDialogOpen.value = true
}

function openRunFromDataset(ds: EvalDataset) {
  runCloneSource.value = null
  runInitialAgentId.value = ''
  runInitialDatasetId.value = ds.id
  runDialogOpen.value = true
}

function openCloneRun(run: EvalRunItem) {
  runCloneSource.value = run
  runInitialAgentId.value = ''
  runInitialDatasetId.value = run.dataset_id ?? ''
  runDialogOpen.value = true
}

async function onRunCreated(run: EvalRunItem) {
  await invalidateEvals()
  selectedRunId.value = run.id
  activeTab.value = 'reports'
  void router.replace({ query: { run: run.id } })
  ensureProgressStream(run)
}

function openInspectCase(evalCase: EvalCaseResult) {
  detailCase.value = evalCase
  detailSheetOpen.value = true
}

async function onCaseReviewed(updatedRun: EvalRunItem) {
  clearOverlay(updatedRun.id)
  const freshCase = updatedRun.cases.find((c) => c.id === detailCase.value?.id)
  if (freshCase) detailCase.value = freshCase
  await invalidateEvals()
}

async function onRunsChanged() {
  if (selectedRunId.value) clearOverlay(selectedRunId.value)
  await invalidateEvals()
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <!-- Page Header -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">评测中心</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            管理黄金评测集，量化对比提示词版本、智能体与知识库检索策略
          </p>
        </div>
        <div class="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            class="rounded-full px-3.5 text-xs"
            @click="openCreateDataset"
          >
            <Plus class="size-3.5" />
            新建评测集
          </Button>
          <Button size="sm" class="rounded-full px-4 text-xs" @click="openCreateRun">
            <Play class="size-3.5" />
            发起 A/B 评测
          </Button>
        </div>
      </div>

      <!-- Dual Tab Workspace -->
      <Tabs :model-value="activeTab" @update:model-value="onTabChange">
        <TabsList class="bg-surface-pill">
          <TabsTrigger value="reports" class="text-xs"> 评测报告（{{ runs.length }}） </TabsTrigger>
          <TabsTrigger value="datasets" class="text-xs">
            评测集管理（{{ datasets.length }}）
          </TabsTrigger>
        </TabsList>

        <TabsContent value="reports" class="mt-5">
          <EvalRunReportPanel
            :runs="runs"
            :datasets="datasets"
            :selected-id="selectedRunId"
            @update:selected-id="onSelectRunId"
            @open-create-run="openCreateRun"
            @clone-run="openCloneRun"
            @open-create-dataset="openCreateDataset"
            @inspect-case="openInspectCase"
            @changed="onRunsChanged"
          />
        </TabsContent>

        <TabsContent value="datasets" class="mt-5">
          <EvalDatasetsTab
            :datasets="datasets"
            @create="openCreateDataset"
            @edit="openEditDataset"
            @import-cases="openImportCases"
            @launch-run="openRunFromDataset"
            @changed="onDatasetChanged"
          />
        </TabsContent>
      </Tabs>
    </div>

    <!-- Dialogs & Sheets -->
    <EvalDatasetEditorDialog
      ref="datasetEditorRef"
      v-model:open="datasetEditorOpen"
      :dataset="editingDataset"
      @saved="onDatasetSaved"
      @open-ai-generate="openAiGenerateFromEditor"
    />

    <EvalDatasetImportDialog
      v-model:open="importDialogOpen"
      :dataset="importTargetDataset"
      @imported="onDatasetChanged"
    />

    <EvalAiGenerateDialog
      v-model:open="aiGenOpen"
      :initial-kb-ids="aiGenKbIds"
      @apply="handleAiCasesApplied"
    />

    <EvalRunCreateDialog
      v-model:open="runDialogOpen"
      :datasets="datasets"
      :initial-dataset-id="runInitialDatasetId"
      :initial-agent-id="runInitialAgentId"
      :initial-prompt-id="runInitialPromptId"
      :initial-prompt-baseline-version="runInitialPromptBaselineVersion"
      :initial-prompt-candidate-version="runInitialPromptCandidateVersion"
      :initial-run="runCloneSource"
      @created="onRunCreated"
    />

    <EvalCaseDetailSheet
      v-model:open="detailSheetOpen"
      :run="activeRun ?? null"
      :eval-case="detailCase"
      @updated="onCaseReviewed"
    />
  </div>
</template>
