<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Archive,
  ArchiveRestore,
  ArrowLeft,
  BookmarkPlus,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Columns2,
  Copy,
  Database,
  Download,
  Eye,
  FlaskConical,
  GitCompare,
  History,
  Loader2,
  MessageSquare,
  MoreHorizontal,
  Play,
  Rocket,
  Save,
  Settings2,
  Sparkles,
  Square,
  Trash2,
  XCircle,
} from '@lucide/vue'
import {
  clonePrompt,
  exportPrompt,
  getPrompt,
  publishPrompt,
  renderPromptPreview,
  streamPromptCompare,
  streamPromptPlayground,
  updatePrompt,
  updatePromptStatus,
} from '@/api/prompts'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import { useInvalidatePrompts, usePromptsMetaQuery } from '@/queries/prompts'
import type {
  PromptPlaygroundSource,
  PromptRenderPreview,
  PromptTemplate,
  PromptTestCase,
  PromptValidationResult,
  PromptVariableSpec,
} from '@/types'
import { renderMarkdown } from '@/utils/markdown'
import {
  downloadPromptJson,
  estimateTokensClient,
  formatCostUsd,
  formatPromptVersion,
  JSON_SCHEMA_STARTER,
  resolvePromptStatusMeta,
  resolvePromptVisibilityMeta,
  RESPONSE_FORMAT_OPTIONS,
  VARIABLE_TYPE_OPTIONS,
} from '@/components/prompts/promptMeta'
import ComboboxInput from '@/components/common/ComboboxInput.vue'
import PromptCodeMirror from '@/components/editors/PromptCodeMirror.vue'
import PromptDetailSheet from '@/components/prompts/PromptDetailSheet.vue'
import PromptOptimizeSheet from '@/components/prompts/PromptOptimizeSheet.vue'
import PromptSettingsDialog from '@/components/prompts/PromptSettingsDialog.vue'
import PromptToEvalDialog from '@/components/prompts/PromptToEvalDialog.vue'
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Slider } from '@/components/ui/slider'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

type EditorTab = 'edit' | 'variables' | 'model'
type SandboxMode = 'single' | 'models' | 'versions'
type OutputViewMode = 'markdown' | 'raw' | 'json'

interface RunMetaStats {
  model?: string
  version?: string
  label?: string
  latency_ms?: number
  ttft_ms?: number
  prompt_tokens?: number
  completion_tokens?: number
  estimated_cost_usd?: number
  validation?: PromptValidationResult | null
}

interface ChatTurn {
  role: 'user' | 'assistant'
  content: string
}

const route = useRoute()
const router = useRouter()
const metaQuery = usePromptsMetaQuery(true)
const kbsQuery = useKnowledgeBasesQuery(true, true)
const invalidatePrompts = useInvalidatePrompts()

const meta = computed(() => metaQuery.data.value ?? null)
const allKbs = computed(() => kbsQuery.data.value ?? [])

// ── Core Loaded Prompt State ──────────────────────────────────────────────
const prompt = ref<PromptTemplate | null>(null)
const loading = ref(false)
const savingDraft = ref(false)
const publishing = ref(false)
const cloning = ref(false)

const editorTab = ref<EditorTab>('edit')
const sysEditorRef = ref<InstanceType<typeof PromptCodeMirror> | null>(null)
const userTplExpanded = ref(false)

// Draft fields
const systemText = ref('')
const userTemplate = ref('')
const variableSchema = ref<PromptVariableSpec[]>([])
const variableValues = ref<Record<string, string>>({})
const defaultKbIds = ref<string[]>([])
const testCases = ref<PromptTestCase[]>([])

// Model config draft
const modelA = ref('gpt-4.1')
const modelB = ref('claude-sonnet-4.5')
const tempSlider = ref<number[]>([0.7])
const tempASlider = ref<number[]>([0.7])
const tempBSlider = ref<number[]>([0.7])
const maxTokens = ref<number>(2048)
const topPSlider = ref<number[]>([1.0])
const presencePenalty = ref<number>(0.0)
const frequencyPenalty = ref<number>(0.0)
const responseFormat = ref<'text' | 'json_object' | 'json_schema'>('text')
const jsonSchemaText = ref('')
const jsonSchemaError = ref('')
const baselineSnapshot = ref('')

// Dialogs & Sheets
const settingsOpen = ref(false)
const optimizeOpen = ref(false)
const detailOpen = ref(false)
const detailInitialTab = ref<'versions' | 'metrics' | 'api'>('versions')
const publishDialogOpen = ref(false)
const publishNote = ref('')
const publishTag = ref('')

// To-eval dialog state
const toEvalOpen = ref(false)
const toEvalExpected = ref('')
const toEvalContext = ref('')

// Save test case dialog
const saveCaseOpen = ref(false)
const newCaseName = ref('')
const newCaseExpected = ref('')

// Render preview
const serverPreview = ref<PromptRenderPreview | null>(null)
const previewLoading = ref(false)

// ── Sandbox State ─────────────────────────────────────────────────────────
const sandboxMode = ref<SandboxMode>('models')
const versionASelect = ref<string>('draft')
const versionBSelect = ref<string>('draft')
const multiTurnEnabled = ref(true)
const chatHistory = ref<ChatTurn[]>([])
const sandboxKbIds = ref<string[]>([])
const testInput = ref('')
const outputView = ref<OutputViewMode>('markdown')
const sourcesOpen = ref(false)
const sources = ref<PromptPlaygroundSource[]>([])
const outA = ref('')
const outB = ref('')
const errA = ref('')
const errB = ref('')
const metaA = ref<RunMetaStats | null>(null)
const metaB = ref<RunMetaStats | null>(null)
const running = ref(false)
const copiedSide = ref('')
let activeController: AbortController | null = null

const canEdit = computed(() => Boolean(prompt.value?.can_edit ?? true))
const publishedVersions = computed(() => prompt.value?.versions ?? [])
const hasPublishedVersions = computed(() => publishedVersions.value.length > 0)

const modelOptions = computed(() => {
  const fromMeta = meta.value?.recommended_models ?? []
  if (fromMeta.length) return fromMeta.map((m) => m.id)
  return [
    'google/gemini-2.5-flash-lite',
    'openai/gpt-4o-mini',
    'openai/gpt-4.1-mini',
    'deepseek/deepseek-v3.2',
  ]
})

const modelPriceMap = computed(() => {
  const m = new Map<string, { inP: number; outP: number }>()
  for (const item of meta.value?.recommended_models ?? []) {
    m.set(item.id, { inP: item.input_price_per_m, outP: item.output_price_per_m })
  }
  return m
})

const activeModelPriceHint = computed(() => {
  const p = modelPriceMap.value.get(modelA.value.trim())
  if (!p) return ''
  return `输入 $${p.inP}/M · 输出 $${p.outP}/M`
})

function extractVarsFromText(text: string): string[] {
  const re = /\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}/g
  const out: string[] = []
  let m: RegExpExecArray | null = re.exec(text || '')
  while (m) {
    if (m[1] && !out.includes(m[1])) out.push(m[1])
    m = re.exec(text || '')
  }
  return out
}

const variableNames = computed(() => {
  const fromText = extractVarsFromText(`${systemText.value}\n${userTemplate.value}`)
  const fromSchema = variableSchema.value.map((s) => s.name)
  return Array.from(new Set([...fromText, ...fromSchema]))
})

const inlineInputVars = computed(() =>
  variableNames.value.filter((n) => n !== 'input' && n !== 'message'),
)

watch(variableNames, (names) => {
  const nextVals = { ...variableValues.value }
  for (const name of names) {
    if (nextVals[name] === undefined) {
      const spec = variableSchema.value.find((s) => s.name === name)
      nextVals[name] = spec?.default ?? ''
    }
  }
  variableValues.value = nextVals

  const existingMap = new Map(variableSchema.value.map((s) => [s.name, s]))
  const synced: PromptVariableSpec[] = names.map((name) => {
    const found = existingMap.get(name)
    if (found) return found
    return {
      name,
      label: '',
      type: 'string',
      required: false,
      default: '',
      description: '',
      options: [],
    }
  })
  if (
    synced.length !== variableSchema.value.length ||
    synced.some((s, i) => s.name !== variableSchema.value[i]?.name)
  ) {
    variableSchema.value = synced
  }
})

watch(jsonSchemaText, (raw) => {
  if (responseFormat.value !== 'json_schema') {
    jsonSchemaError.value = ''
    return
  }
  const trimmed = raw.trim()
  if (!trimmed) {
    jsonSchemaError.value = ''
    return
  }
  try {
    const parsed = JSON.parse(trimmed)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      jsonSchemaError.value = 'Schema 必须是 JSON 对象'
      return
    }
    jsonSchemaError.value = ''
  } catch (err) {
    jsonSchemaError.value = err instanceof Error ? err.message : 'JSON 语法错误'
  }
})

watch(tempSlider, (val) => {
  if (val && typeof val[0] === 'number') {
    tempASlider.value = [val[0]]
  }
})

const liveRenderedSystem = computed(() =>
  systemText.value.replace(/\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}/g, (match, key: string) => {
    const spec = variableSchema.value.find((s) => s.name === key)
    const val = variableValues.value[key] || spec?.default || ''
    return val ? val : match
  }),
)

const liveRenderedUser = computed(() => {
  if (!userTemplate.value.trim()) return testInput.value.trim()
  const rendered = userTemplate.value.replace(
    /\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}/g,
    (match, key: string) => {
      if ((key === 'input' || key === 'message') && testInput.value.trim()) {
        return testInput.value.trim()
      }
      const spec = variableSchema.value.find((s) => s.name === key)
      const val = variableValues.value[key] || spec?.default || ''
      return val ? val : match
    },
  )
  const hasMsgVar = /\{\{\s*(input|message)\s*\}\}/.test(userTemplate.value)
  if (!hasMsgVar && testInput.value.trim()) {
    return `${rendered}\n\n${testInput.value.trim()}`
  }
  return rendered
})

const missingRequiredVars = computed(() =>
  variableSchema.value
    .filter((s) => s.required && s.name !== 'input' && s.name !== 'message')
    .filter((s) => !(variableValues.value[s.name] || s.default || '').trim())
    .map((s) => s.name),
)

const missingRequiredLabel = computed(() =>
  missingRequiredVars.value.map((v) => `{{${v}}}`).join('、'),
)

const systemTokenEst = computed(() => estimateTokensClient(systemText.value))
const renderedTotalTokenEst = computed(
  () =>
    estimateTokensClient(liveRenderedSystem.value) + estimateTokensClient(liveRenderedUser.value),
)

function buildSnapshotJson(): string {
  return JSON.stringify({
    system_message: systemText.value,
    user_template: userTemplate.value,
    variable_schema: variableSchema.value,
    variable_values: variableValues.value,
    default_kb_ids: defaultKbIds.value,
    test_cases: testCases.value,
    model: modelA.value,
    temperature: tempSlider.value[0] ?? 0.7,
    max_tokens: maxTokens.value,
    top_p: topPSlider.value[0] ?? 1.0,
    presence_penalty: presencePenalty.value,
    frequency_penalty: frequencyPenalty.value,
    format: responseFormat.value,
    json_schema_text: jsonSchemaText.value,
  })
}

const isDirty = computed(() => {
  if (!prompt.value || !baselineSnapshot.value) return false
  return buildSnapshotJson() !== baselineSnapshot.value
})

function pickCompareModel(primary: string): string {
  if (primary.includes('/')) {
    return primary.includes('gemini-2.5-flash-lite')
      ? 'openai/gpt-4o-mini'
      : 'google/gemini-2.5-flash-lite'
  }
  return primary === 'claude-sonnet-4.5' ? 'gpt-4.1-mini' : 'claude-sonnet-4.5'
}

function hydratePrompt(data: PromptTemplate) {
  prompt.value = data
  systemText.value = data.system_message || ''
  userTemplate.value = data.user_template || ''
  userTplExpanded.value = Boolean(data.user_template?.trim())
  variableSchema.value = Array.isArray(data.variable_schema)
    ? data.variable_schema.map((s) => ({ ...s, options: [...(s.options ?? [])] }))
    : []
  variableValues.value = { ...(data.variable_values ?? {}) }
  defaultKbIds.value = [...(data.default_kb_ids ?? [])]
  sandboxKbIds.value = [...(data.default_kb_ids ?? [])]
  testCases.value = Array.isArray(data.test_cases)
    ? data.test_cases.map((tc) => ({
        ...tc,
        variable_values: { ...(tc.variable_values ?? {}) },
        kb_ids: [...(tc.kb_ids ?? [])],
      }))
    : []

  const mc = data.model_config
  const resolvedA = mc?.model || meta.value?.default_model || 'gpt-4.1'
  modelA.value = resolvedA
  modelB.value = pickCompareModel(resolvedA)
  const t = typeof mc?.temperature === 'number' ? mc.temperature : 0.7
  tempSlider.value = [t]
  tempASlider.value = [t]
  tempBSlider.value = [t]
  maxTokens.value = typeof mc?.max_tokens === 'number' ? mc.max_tokens : 2048
  topPSlider.value = [typeof mc?.top_p === 'number' ? mc.top_p : 1.0]
  presencePenalty.value = typeof mc?.presence_penalty === 'number' ? mc.presence_penalty : 0.0
  frequencyPenalty.value = typeof mc?.frequency_penalty === 'number' ? mc.frequency_penalty : 0.0
  responseFormat.value =
    mc?.format === 'json_object' || mc?.format === 'json_schema' ? mc.format : 'text'
  jsonSchemaText.value = mc?.json_schema ? JSON.stringify(mc.json_schema, null, 2) : ''
  outputView.value = responseFormat.value !== 'text' ? 'json' : 'markdown'

  if (data.versions && data.versions.length > 0) {
    versionASelect.value = String(data.versions[0]!.version)
    versionBSelect.value = 'draft'
  } else {
    versionASelect.value = 'draft'
    versionBSelect.value = 'draft'
  }
  baselineSnapshot.value = buildSnapshotJson()
}

async function loadPrompt(id: string) {
  loading.value = true
  try {
    const data = await getPrompt(id)
    hydratePrompt(data)
    chatHistory.value = []
    outA.value = ''
    outB.value = ''
    metaA.value = null
    metaB.value = null
    sources.value = []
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

function parseJsonSchemaOrNull(): Record<string, unknown> | null {
  if (responseFormat.value !== 'json_schema') return null
  const trimmed = jsonSchemaText.value.trim()
  if (!trimmed) return null
  try {
    const parsed = JSON.parse(trimmed)
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null
  } catch {
    return null
  }
}

function buildUpdatePayload() {
  return {
    system_message: systemText.value,
    user_template: userTemplate.value,
    variables: variableNames.value,
    variable_schema: variableSchema.value,
    variable_values: { ...variableValues.value },
    default_kb_ids: [...defaultKbIds.value],
    test_cases: testCases.value,
    model_config: {
      ...(prompt.value?.model_config ?? {}),
      model: modelA.value.trim() || meta.value?.default_model || 'gpt-4.1',
      temperature: tempSlider.value[0] ?? 0.7,
      max_tokens: Number(maxTokens.value) || 2048,
      top_p: topPSlider.value[0] ?? 1.0,
      presence_penalty: Number(presencePenalty.value) || 0,
      frequency_penalty: Number(frequencyPenalty.value) || 0,
      format: responseFormat.value,
      json_schema: parseJsonSchemaOrNull(),
    },
  }
}

async function persistDraft(showToast = false): Promise<PromptTemplate | null> {
  if (!prompt.value || !canEdit.value) return prompt.value
  if (responseFormat.value === 'json_schema' && jsonSchemaError.value) {
    toast.error(`JSON Schema 语法错误：${jsonSchemaError.value}`)
    return null
  }
  savingDraft.value = true
  try {
    const updated = await updatePrompt(prompt.value.id, buildUpdatePayload())
    prompt.value = updated
    baselineSnapshot.value = buildSnapshotJson()
    await invalidatePrompts()
    if (showToast) toast.success('已保存草稿')
    return updated
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存草稿失败')
    return null
  } finally {
    savingDraft.value = false
  }
}

function setEditorTab(val: string | number) {
  if (val === 'edit' || val === 'variables' || val === 'model') {
    editorTab.value = val
  }
}

function setSandboxMode(next: SandboxMode) {
  if (next === 'versions' && !hasPublishedVersions.value) {
    toast.info('请先发布至少一个版本后再进行版本 A/B 对比')
    return
  }
  sandboxMode.value = next
}

function insertVarIntoSystem(name: string) {
  if (!canEdit.value) return
  sysEditorRef.value?.insertText(`{{${name}}}`)
}

function updateVarType(spec: PromptVariableSpec, val: unknown) {
  if (
    val === 'string' ||
    val === 'text' ||
    val === 'number' ||
    val === 'enum' ||
    val === 'boolean' ||
    val === 'json'
  ) {
    spec.type = val
  }
}

function updateVarOptions(spec: PromptVariableSpec, raw: string) {
  spec.options = raw
    .split(/[,，]/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function updateVarBool(spec: PromptVariableSpec, checked: boolean | 'indeterminate') {
  spec.required = checked === true
}

function handleFormatChange(val: unknown) {
  if (val === 'text' || val === 'json_object' || val === 'json_schema') {
    responseFormat.value = val
    if (val === 'json_schema' && !jsonSchemaText.value.trim()) {
      jsonSchemaText.value = JSON.stringify(JSON_SCHEMA_STARTER, null, 2)
    }
    outputView.value = val === 'text' ? 'markdown' : 'json'
  }
}

function applySchemaStarter() {
  jsonSchemaText.value = JSON.stringify(JSON_SCHEMA_STARTER, null, 2)
  toast.success('已填充标准 JSON Schema 示例')
}

function toggleDefaultKb(id: string) {
  if (defaultKbIds.value.includes(id)) {
    defaultKbIds.value = defaultKbIds.value.filter((k) => k !== id)
  } else {
    defaultKbIds.value = [...defaultKbIds.value, id]
  }
  if (!sandboxKbIds.value.includes(id) && defaultKbIds.value.includes(id)) {
    sandboxKbIds.value = [...sandboxKbIds.value, id]
  }
}

function toggleSandboxKb(id: string) {
  if (sandboxKbIds.value.includes(id)) {
    sandboxKbIds.value = sandboxKbIds.value.filter((k) => k !== id)
  } else {
    sandboxKbIds.value = [...sandboxKbIds.value, id]
  }
}

async function runServerPreview() {
  if (!prompt.value || previewLoading.value) return
  previewLoading.value = true
  try {
    serverPreview.value = await renderPromptPreview(prompt.value.id, {
      system_message: systemText.value,
      user_template: userTemplate.value,
      message: testInput.value.trim(),
      variable_values: { ...variableValues.value },
    })
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '渲染预览失败')
  } finally {
    previewLoading.value = false
  }
}

// ── Optimize / Publish / Detail / Actions ─────────────────────────────────
function openOptimize() {
  optimizeOpen.value = true
}

function applyOptimized(payload: { system_message: string; user_template?: string }) {
  systemText.value = payload.system_message
  if (payload.user_template !== undefined) {
    userTemplate.value = payload.user_template
    if (payload.user_template.trim()) userTplExpanded.value = true
  }
}

function openPublishDialog() {
  publishNote.value = ''
  publishTag.value = ''
  publishDialogOpen.value = true
}

function cancelPublishDialog() {
  publishDialogOpen.value = false
}

async function confirmPublish() {
  if (!prompt.value || publishing.value) return
  if (responseFormat.value === 'json_schema' && jsonSchemaError.value) {
    toast.error(`JSON Schema 语法错误：${jsonSchemaError.value}`)
    return
  }
  publishing.value = true
  try {
    const published = await publishPrompt(
      prompt.value.id,
      publishNote.value.trim() || '工作室调试后发布',
      publishTag.value.trim(),
      buildUpdatePayload(),
    )
    publishDialogOpen.value = false
    hydratePrompt(published)
    await invalidatePrompts()
    toast.success(`已发布版本 v${published.current_version}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '发布失败')
  } finally {
    publishing.value = false
  }
}

function openDetail(tab: 'versions' | 'metrics' | 'api' = 'versions') {
  detailInitialTab.value = tab
  detailOpen.value = true
}

function handleSettingsSaved(updated: PromptTemplate) {
  prompt.value = updated
  void invalidatePrompts()
}

function handleRolledBack(updated: PromptTemplate) {
  hydratePrompt(updated)
  void invalidatePrompts()
}

async function handleCloneSelf() {
  if (!prompt.value || cloning.value) return
  cloning.value = true
  try {
    const cloned = await clonePrompt(prompt.value.id)
    await invalidatePrompts()
    toast.success(`已克隆为「${cloned.name}」`)
    void router.push(`/prompts/${cloned.id}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '克隆失败')
  } finally {
    cloning.value = false
  }
}

async function handleExport() {
  if (!prompt.value) return
  try {
    const data = await exportPrompt(prompt.value.id)
    downloadPromptJson(
      `prompt-${prompt.value.name.replace(/[^\w\u4e00-\u9fa5-]+/g, '_')}.json`,
      data,
    )
    toast.success('已导出 JSON')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出失败')
  }
}

async function handleToggleArchive() {
  if (!prompt.value) return
  try {
    const nextStatus =
      prompt.value.status === 'archived'
        ? (prompt.value.current_version || 0) > 0
          ? 'published'
          : 'draft'
        : 'archived'
    const updated = await updatePromptStatus(prompt.value.id, nextStatus)
    prompt.value = updated
    await invalidatePrompts()
    toast.success(nextStatus === 'archived' ? '已归档模板' : '已恢复模板')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '切换状态失败')
  }
}

function goChat() {
  if (!prompt.value) return
  void router.push(`/?prompt_id=${encodeURIComponent(prompt.value.id)}`)
}

function goCreateAgent() {
  if (!prompt.value) return
  void router.push(`/agents?from_prompt_id=${encodeURIComponent(prompt.value.id)}`)
}

function goEvaluations() {
  if (!prompt.value) return
  const q = new URLSearchParams({ prompt_id: prompt.value.id })
  if (publishedVersions.value.length > 0) {
    q.set('baseline_version', String(publishedVersions.value[0]!.version))
  }
  void router.push(`/evaluations?${q.toString()}`)
}

function goBack() {
  void router.push('/prompts')
}

// ── Test Cases ────────────────────────────────────────────────────────────
function loadTestCase(tc: PromptTestCase) {
  testInput.value = tc.message || ''
  if (tc.variable_values && Object.keys(tc.variable_values).length) {
    variableValues.value = { ...variableValues.value, ...tc.variable_values }
  }
  if (tc.kb_ids?.length) {
    sandboxKbIds.value = [...tc.kb_ids]
  }
  toast.info(`已载入测试用例「${tc.name}」`)
}

function openSaveCase() {
  if (!testInput.value.trim()) {
    toast.warning('请先输入测试问题')
    return
  }
  newCaseName.value = testInput.value.trim().slice(0, 18)
  newCaseExpected.value = outA.value.slice(0, 300)
  saveCaseOpen.value = true
}

function cancelSaveCase() {
  saveCaseOpen.value = false
}

async function confirmSaveCase() {
  const newCase: PromptTestCase = {
    id: `tc-${Date.now().toString(36)}`,
    name: newCaseName.value.trim() || '新建用例',
    message: testInput.value.trim(),
    variable_values: { ...variableValues.value },
    expected: newCaseExpected.value.trim(),
    kb_ids: [...sandboxKbIds.value],
  }
  testCases.value = [...testCases.value, newCase]
  saveCaseOpen.value = false
  if (canEdit.value) {
    await persistDraft(false)
  }
  toast.success(`已保存测试用例「${newCase.name}」`)
}

async function removeTestCase(id: string) {
  testCases.value = testCases.value.filter((t) => t.id !== id)
  if (canEdit.value) {
    await persistDraft(false)
  }
}

// ── Streaming Execution ───────────────────────────────────────────────────
function extractErrorMsg(data: unknown, fallback: string): string {
  if (typeof data === 'string') return data
  if (data && typeof data === 'object' && 'message' in data) {
    const msg = (data as { message?: unknown }).message
    if (typeof msg === 'string' && msg) return msg
  }
  return fallback
}

function stopStream() {
  activeController?.abort()
  activeController = null
  running.value = false
}

function handleInputKeydown(ev: KeyboardEvent) {
  if (ev.isComposing || ev.keyCode === 229) return
  if (ev.key === 'Enter' && !ev.shiftKey) {
    ev.preventDefault()
    void runStream()
  }
}

function clearHistory() {
  chatHistory.value = []
  outA.value = ''
  metaA.value = null
  errA.value = ''
  sources.value = []
}

function formatStats(metaInfo: RunMetaStats | null): string {
  if (!metaInfo) return ''
  const parts: string[] = []
  if (metaInfo.latency_ms) parts.push(`${metaInfo.latency_ms}ms`)
  if (metaInfo.ttft_ms) parts.push(`TTFT ${metaInfo.ttft_ms}ms`)
  const totalTok = (metaInfo.prompt_tokens ?? 0) + (metaInfo.completion_tokens ?? 0)
  if (totalTok > 0) parts.push(`${totalTok} tok`)
  if (metaInfo.estimated_cost_usd) parts.push(formatCostUsd(metaInfo.estimated_cost_usd))
  return parts.join(' · ')
}

const compareDeltaText = computed(() => {
  if (!metaA.value || !metaB.value || sandboxMode.value === 'single') return ''
  const latDelta = (metaB.value.latency_ms ?? 0) - (metaA.value.latency_ms ?? 0)
  const tokA = (metaA.value.prompt_tokens ?? 0) + (metaA.value.completion_tokens ?? 0)
  const tokB = (metaB.value.prompt_tokens ?? 0) + (metaB.value.completion_tokens ?? 0)
  const tokDelta = tokB - tokA
  const costDelta = (metaB.value.estimated_cost_usd ?? 0) - (metaA.value.estimated_cost_usd ?? 0)
  return `候选相对基线：耗时 ${latDelta >= 0 ? '+' : ''}${latDelta}ms · Token ${tokDelta >= 0 ? '+' : ''}${tokDelta} · 费用 ${costDelta >= 0 ? '+' : '-'}${formatCostUsd(Math.abs(costDelta))}`
})

function formatPrettyJson(raw: string): string {
  const cleaned = raw.trim().replace(/^```(?:json)?\s*|\s*```$/gim, '')
  try {
    return JSON.stringify(JSON.parse(cleaned), null, 2)
  } catch {
    return raw
  }
}

async function copyOutput(side: 'a' | 'b', text: string) {
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    copiedSide.value = side
    toast.success('已复制输出')
    setTimeout(() => {
      if (copiedSide.value === side) copiedSide.value = ''
    }, 1500)
  } catch {
    toast.error('复制失败')
  }
}

function openToEval(text: string, label: string) {
  if (!prompt.value) return
  toEvalExpected.value = text
  toEvalContext.value = `提示词：${prompt.value.name} · ${label} · 变量：${JSON.stringify(variableValues.value)}`
  toEvalOpen.value = true
}

function handleVersionAChange(val: unknown) {
  if (typeof val === 'string' && val) versionASelect.value = val
}

function handleVersionBChange(val: unknown) {
  if (typeof val === 'string' && val) versionBSelect.value = val
}

async function runStream() {
  if (!prompt.value || running.value) return
  const message = testInput.value.trim()
  if (!message && !userTemplate.value.trim()) {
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
  sources.value = []

  const draftOverride = {
    system_message: systemText.value,
    user_template: userTemplate.value,
    model: modelA.value.trim() || meta.value?.default_model || 'gpt-4.1',
    temperature: tempSlider.value[0] ?? 0.7,
    max_tokens: Number(maxTokens.value) || 2048,
    top_p: topPSlider.value[0] ?? 1.0,
    presence_penalty: Number(presencePenalty.value) || 0,
    frequency_penalty: Number(frequencyPenalty.value) || 0,
    format: responseFormat.value,
    json_schema: parseJsonSchemaOrNull(),
  }

  const varValues = { ...variableValues.value }
  const kbList = [...sandboxKbIds.value]

  if (sandboxMode.value === 'single') {
    const historyToSend = multiTurnEnabled.value ? [...chatHistory.value] : []
    activeController = streamPromptPlayground(
      prompt.value.id,
      {
        message,
        variable_values: varValues,
        history: historyToSend,
        model_override: draftOverride.model,
        draft_override: draftOverride,
        kb_ids: kbList,
      },
      (ev) => {
        if (ev.event === 'sources' && Array.isArray(ev.data)) {
          sources.value = ev.data as PromptPlaygroundSource[]
        }
        if (ev.event === 'token') outA.value += String(ev.data ?? '')
        if (ev.event === 'usage') metaA.value = ev.data as RunMetaStats
        if (ev.event === 'error') {
          const msg = extractErrorMsg(ev.data, '调试运行失败')
          errA.value = msg
          toast.error(msg)
          running.value = false
        }
        if (ev.event === 'done') {
          if (multiTurnEnabled.value && message && outA.value.trim()) {
            chatHistory.value = [
              ...chatHistory.value,
              { role: 'user', content: message },
              { role: 'assistant', content: outA.value },
            ]
          }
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
    return
  }

  const isVersionMode = sandboxMode.value === 'versions'
  const sideA = isVersionMode
    ? {
        version: versionASelect.value,
        label: versionASelect.value === 'draft' ? '当前草稿' : `v${versionASelect.value}`,
        ...(versionASelect.value === 'draft' ? draftOverride : {}),
      }
    : {
        ...draftOverride,
        model: modelA.value.trim() || draftOverride.model,
        temperature: tempASlider.value[0] ?? draftOverride.temperature,
        label: '基线模型',
      }

  const sideB = isVersionMode
    ? {
        version: versionBSelect.value,
        label: versionBSelect.value === 'draft' ? '当前草稿' : `v${versionBSelect.value}`,
        ...(versionBSelect.value === 'draft' ? draftOverride : {}),
      }
    : {
        ...draftOverride,
        model: modelB.value.trim() || pickCompareModel(draftOverride.model),
        temperature: tempBSlider.value[0] ?? draftOverride.temperature,
        label: '候选模型',
      }

  activeController = streamPromptCompare(
    prompt.value.id,
    {
      message,
      variable_values: varValues,
      compare_mode: isVersionMode ? 'versions' : 'models',
      model_a: isVersionMode ? undefined : sideA.model,
      model_b: isVersionMode ? undefined : sideB.model,
      side_a: sideA,
      side_b: sideB,
      kb_ids: kbList,
    },
    (ev) => {
      if (ev.event === 'sources' && Array.isArray(ev.data)) {
        sources.value = ev.data as PromptPlaygroundSource[]
      }
      if (ev.event === 'token_a') outA.value += String(ev.data ?? '')
      if (ev.event === 'token_b') outB.value += String(ev.data ?? '')
      if (ev.event === 'meta_a') metaA.value = ev.data as RunMetaStats
      if (ev.event === 'meta_b') metaB.value = ev.data as RunMetaStats
      if (ev.event === 'error_a') errA.value = extractErrorMsg(ev.data, '基线调用失败')
      if (ev.event === 'error_b') errB.value = extractErrorMsg(ev.data, '候选调用失败')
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
}
</script>

<template>
  <div class="h-full bg-background">
    <Transition name="fade" mode="out-in">
      <div v-if="prompt" key="loaded" class="flex h-full flex-col bg-background">
        <!-- Studio Top Bar -->
        <div
          class="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-border px-4 sm:px-5"
        >
          <div class="flex min-w-0 items-center gap-2">
            <Button variant="ghost" size="icon-xs" aria-label="返回模板中心" @click="goBack">
              <ArrowLeft class="size-4" />
            </Button>
            <h1 class="truncate text-sm font-semibold">{{ prompt.name }}</h1>
            <span
              class="hidden rounded-full px-2 py-0.5 text-[10.5px] font-medium sm:inline-flex"
              :class="resolvePromptStatusMeta(prompt.status).badgeClass"
            >
              {{ resolvePromptStatusMeta(prompt.status).label }}
            </span>
            <span
              class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground tabular-nums"
            >
              {{ formatPromptVersion(prompt.current_version) }}
            </span>
            <span
              class="hidden rounded-full bg-surface-subtle px-2 py-0.5 text-[10.5px] text-muted-foreground md:inline-flex"
            >
              {{ resolvePromptVisibilityMeta(prompt.visibility).shortLabel }}
            </span>
            <span
              v-if="isDirty && canEdit"
              class="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300"
            >
              <span class="size-1.5 rounded-full bg-amber-500" />
              未保存
            </span>
          </div>

          <div class="flex shrink-0 items-center gap-1.5">
            <Button
              v-if="canEdit"
              variant="outline"
              size="xs"
              class="rounded-full px-3 text-xs"
              :disabled="savingDraft"
              @click="persistDraft(true)"
            >
              <Save class="size-3.5" />
              <span class="hidden sm:inline">{{ savingDraft ? '保存中...' : '保存' }}</span>
            </Button>
            <Button
              v-if="canEdit"
              variant="outline"
              size="xs"
              class="rounded-full px-3 text-xs"
              @click="openOptimize"
            >
              <Sparkles class="size-3.5" />
              <span class="hidden md:inline">智能优化</span>
            </Button>
            <Button
              variant="outline"
              size="xs"
              class="rounded-full px-3 text-xs"
              @click="openDetail('versions')"
            >
              <History class="size-3.5" />
              <span class="hidden md:inline">版本与观测</span>
            </Button>

            <DropdownMenu>
              <DropdownMenuTrigger as-child>
                <Button variant="outline" size="icon-xs" class="rounded-full" aria-label="更多操作">
                  <MoreHorizontal class="size-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" class="w-44 text-xs">
                <DropdownMenuItem v-if="canEdit" @click="settingsOpen = true">
                  <Settings2 class="mr-2 size-3.5" />
                  基础设置与权限
                </DropdownMenuItem>
                <DropdownMenuItem @click="handleCloneSelf">
                  <Copy class="mr-2 size-3.5" />
                  克隆副本
                </DropdownMenuItem>
                <DropdownMenuItem @click="goChat">
                  <MessageSquare class="mr-2 size-3.5" />
                  在对话中使用
                </DropdownMenuItem>
                <DropdownMenuItem @click="goCreateAgent">
                  <Bot class="mr-2 size-3.5" />
                  转为智能体
                </DropdownMenuItem>
                <DropdownMenuItem @click="goEvaluations">
                  <FlaskConical class="mr-2 size-3.5" />
                  发起评测回归
                </DropdownMenuItem>
                <DropdownMenuItem @click="handleExport">
                  <Download class="mr-2 size-3.5" />
                  导出 JSON
                </DropdownMenuItem>
                <template v-if="canEdit">
                  <DropdownMenuSeparator />
                  <DropdownMenuItem @click="handleToggleArchive">
                    <ArchiveRestore v-if="prompt.status === 'archived'" class="mr-2 size-3.5" />
                    <Archive v-else class="mr-2 size-3.5" />
                    {{ prompt.status === 'archived' ? '恢复模板' : '归档模板' }}
                  </DropdownMenuItem>
                </template>
              </DropdownMenuContent>
            </DropdownMenu>

            <Button
              v-if="canEdit"
              size="xs"
              class="rounded-full px-3.5 text-xs"
              :disabled="publishing"
              @click="openPublishDialog"
            >
              <Rocket class="size-3.5" />
              发布版本
            </Button>
            <Button
              v-else
              size="xs"
              class="rounded-full px-3.5 text-xs"
              :disabled="cloning"
              @click="handleCloneSelf"
            >
              <Copy class="size-3.5" />
              克隆为我的私有模板
            </Button>
          </div>
        </div>

        <!-- Read-only Banner -->
        <div
          v-if="!canEdit"
          class="flex shrink-0 items-center justify-between border-b border-border bg-surface-subtle px-5 py-2 text-xs text-muted-foreground"
        >
          <span
            >当前为只读共享模板（编辑/发布需 prompts.manage
            权限），你可以直接调试或克隆为个人私有副本。</span
          >
        </div>

        <!-- 6/6 Split Workbench -->
        <div
          class="grid min-h-0 flex-1 grid-cols-1 divide-y divide-border lg:grid-cols-12 lg:divide-x lg:divide-y-0"
        >
          <!-- Left 6 cols: Structured 3-Tab Editor -->
          <div class="flex min-h-0 flex-col overflow-y-auto p-4 sm:p-5 lg:col-span-6">
            <Tabs
              :model-value="editorTab"
              class="flex min-h-0 flex-1 flex-col"
              @update:model-value="setEditorTab"
            >
              <TabsList class="grid w-full shrink-0 grid-cols-3">
                <TabsTrigger value="edit" class="text-xs">提示词编辑</TabsTrigger>
                <TabsTrigger value="variables" class="text-xs">
                  变量与预览
                  <span
                    v-if="missingRequiredVars.length"
                    class="ml-1 size-1.5 rounded-full bg-destructive"
                  />
                </TabsTrigger>
                <TabsTrigger value="model" class="text-xs">模型与上下文</TabsTrigger>
              </TabsList>

              <!-- Tab 1: Prompt Editor -->
              <TabsContent value="edit" class="mt-4 flex flex-1 flex-col space-y-4">
                <div class="space-y-2">
                  <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span class="font-medium text-foreground"> 系统提示词（System Prompt） </span>
                    <span class="font-mono text-[11px] text-muted-foreground tabular-nums">
                      {{ systemText.length }} 字符 · ≈{{ systemTokenEst }} tok
                    </span>
                  </div>

                  <div
                    class="overflow-hidden rounded-2xl border border-border bg-card transition-colors duration-200 focus-within:border-foreground/25"
                  >
                    <PromptCodeMirror
                      ref="sysEditorRef"
                      v-model="systemText"
                      :variables="variableNames"
                      :readonly="!canEdit"
                      min-height="250px"
                    />
                  </div>

                  <div
                    v-if="variableNames.length && canEdit"
                    class="flex flex-wrap items-center gap-1.5"
                  >
                    <span class="text-[11px] text-muted-foreground">快捷插入：</span>
                    <button
                      v-for="v in variableNames"
                      :key="`ins-${v}`"
                      type="button"
                      class="cursor-pointer rounded-full border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[10.5px] text-foreground transition-colors hover:bg-accent"
                      @click="insertVarIntoSystem(v)"
                    >
                      &#123;&#123;{{ v }}&#125;&#125;
                    </button>
                  </div>
                </div>

                <!-- Optional User Template -->
                <div class="rounded-2xl border border-border bg-surface-subtle p-3.5">
                  <button
                    type="button"
                    class="flex w-full cursor-pointer items-center justify-between text-xs font-medium text-foreground"
                    @click="userTplExpanded = !userTplExpanded"
                  >
                    <span
                      >用户模板（User Template · 可选，支持 &#123;&#123;input&#125;&#125;）</span
                    >
                    <ChevronUp v-if="userTplExpanded" class="size-4 text-muted-foreground" />
                    <ChevronDown v-else class="size-4 text-muted-foreground" />
                  </button>
                  <div v-if="userTplExpanded" class="mt-3">
                    <div class="overflow-hidden rounded-xl border border-border bg-card">
                      <PromptCodeMirror
                        v-model="userTemplate"
                        :variables="variableNames"
                        :readonly="!canEdit"
                        placeholder="可选：例如「请结合以下材料回答：\n{{input}}」"
                        min-height="120px"
                      />
                    </div>
                  </div>
                </div>

                <!-- Quick Inline Variable Values -->
                <div class="space-y-2.5 rounded-2xl border border-border bg-surface-subtle p-4">
                  <div class="flex items-center justify-between">
                    <span class="text-xs font-medium text-foreground">快速变量调试值</span>
                    <span class="text-[11px] text-muted-foreground">
                      {{ inlineInputVars.length }} 个变量
                    </span>
                  </div>
                  <div v-if="inlineInputVars.length" class="grid gap-2.5 sm:grid-cols-2">
                    <div v-for="v in inlineInputVars" :key="`qv-${v}`" class="space-y-1">
                      <label class="font-mono text-[10.5px] text-muted-foreground">
                        &#123;&#123;{{ v }}&#125;&#125;
                      </label>
                      <Input
                        v-model="variableValues[v]"
                        :placeholder="`输入 ${v} 取值`"
                        class="h-8 bg-background text-xs"
                      />
                    </div>
                  </div>
                  <p v-else class="text-[11px] text-muted-foreground">
                    在正文中输入
                    <code class="font-mono">&#123;&#123;变量名&#125;&#125;</code>
                    即可自动识别并生成表单。
                  </p>
                </div>
              </TabsContent>

              <!-- Tab 2: Variables Schema & Rendered Preview -->
              <TabsContent value="variables" class="mt-4 space-y-4">
                <div class="space-y-2.5 rounded-2xl border border-border bg-surface-subtle p-4">
                  <div class="flex items-center justify-between">
                    <span class="text-xs font-semibold">变量 Schema 定义</span>
                    <span class="text-[11px] text-muted-foreground">与模板占位符双向同步</span>
                  </div>
                  <div v-if="variableSchema.length" class="space-y-2.5">
                    <div
                      v-for="spec in variableSchema"
                      :key="spec.name"
                      class="space-y-2 rounded-xl border border-border bg-card p-3"
                    >
                      <div class="flex flex-wrap items-center justify-between gap-2">
                        <span class="font-mono text-xs font-semibold"
                          >&#123;&#123;{{ spec.name }}&#125;&#125;</span
                        >
                        <label
                          class="flex cursor-pointer items-center gap-1.5 text-[11px] text-muted-foreground"
                        >
                          <Checkbox
                            :model-value="spec.required"
                            :disabled="!canEdit"
                            @update:model-value="updateVarBool(spec, $event)"
                          />
                          必填
                        </label>
                      </div>
                      <div class="grid gap-2 sm:grid-cols-3">
                        <Input
                          v-model="spec.label"
                          :disabled="!canEdit"
                          placeholder="显示名称"
                          class="h-7 text-xs"
                        />
                        <Select
                          :model-value="spec.type"
                          :disabled="!canEdit"
                          @update:model-value="updateVarType(spec, $event)"
                        >
                          <SelectTrigger class="h-7 text-xs">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem
                              v-for="vt in VARIABLE_TYPE_OPTIONS"
                              :key="vt.key"
                              :value="vt.key"
                              class="text-xs"
                            >
                              {{ vt.label }}
                            </SelectItem>
                          </SelectContent>
                        </Select>
                        <Input
                          v-model="spec.default"
                          :disabled="!canEdit"
                          placeholder="默认值"
                          class="h-7 text-xs"
                        />
                      </div>
                      <Input
                        v-if="spec.type === 'enum'"
                        :model-value="spec.options.join(', ')"
                        :disabled="!canEdit"
                        placeholder="枚举选项，用逗号分隔"
                        class="h-7 text-xs"
                        @update:model-value="updateVarOptions(spec, String($event ?? ''))"
                      />
                      <Input
                        v-model="spec.description"
                        :disabled="!canEdit"
                        placeholder="变量说明（可选）"
                        class="h-7 text-xs"
                      />
                    </div>
                  </div>
                  <p v-else class="py-4 text-center text-xs text-muted-foreground">
                    当前模板尚未声明变量。
                  </p>
                </div>

                <!-- Live Render Preview -->
                <div class="space-y-3 rounded-2xl border border-border bg-card p-4">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <div class="flex items-center gap-1.5 text-xs font-semibold">
                      <Eye class="size-3.5 text-muted-foreground" />
                      最终渲染预览
                    </div>
                    <div class="flex items-center gap-2">
                      <span class="font-mono text-[11px] text-muted-foreground tabular-nums">
                        预估输入 ≈{{ serverPreview?.estimated_tokens ?? renderedTotalTokenEst }} tok
                      </span>
                      <Button
                        variant="outline"
                        size="xs"
                        class="rounded-full text-[11px]"
                        :disabled="previewLoading"
                        @click="runServerPreview"
                      >
                        <Loader2 v-if="previewLoading" class="size-3 animate-spin" />
                        服务端核验
                      </Button>
                    </div>
                  </div>

                  <div
                    v-if="missingRequiredVars.length"
                    class="rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2 text-[11.5px] text-destructive"
                  >
                    缺失必填变量：{{ missingRequiredLabel }}
                  </div>

                  <div class="space-y-1">
                    <p class="text-[11px] font-medium text-muted-foreground">System Message</p>
                    <pre
                      class="max-h-48 overflow-auto rounded-xl border border-border bg-surface-subtle p-3 font-sans text-xs leading-relaxed whitespace-pre-wrap"
                      >{{ serverPreview?.rendered_system ?? liveRenderedSystem }}</pre>
                  </div>
                  <div v-if="userTemplate.trim() || testInput.trim()" class="space-y-1">
                    <p class="text-[11px] font-medium text-muted-foreground">
                      Effective User Message
                    </p>
                    <pre
                      class="max-h-32 overflow-auto rounded-xl border border-border bg-surface-subtle p-3 font-sans text-xs leading-relaxed whitespace-pre-wrap"
                      >{{ serverPreview?.effective_user_message ?? liveRenderedUser }}</pre>
                  </div>
                </div>
              </TabsContent>

              <!-- Tab 3: Model Params, Structured Output & Default KBs -->
              <TabsContent value="model" class="mt-4 space-y-4">
                <div class="space-y-4 rounded-2xl border border-border bg-surface-subtle p-4">
                  <div class="space-y-1.5">
                    <div class="flex items-center justify-between text-xs">
                      <label class="font-medium text-foreground">默认模型</label>
                      <span
                        v-if="activeModelPriceHint"
                        class="font-mono text-[10.5px] text-muted-foreground"
                      >
                        {{ activeModelPriceHint }}
                      </span>
                    </div>
                    <ComboboxInput
                      v-model="modelA"
                      :options="modelOptions"
                      :disabled="!canEdit"
                      placeholder="选择或输入模型 ID"
                      input-class="h-8 bg-background text-xs font-mono"
                    />
                  </div>

                  <div class="grid gap-4 sm:grid-cols-2">
                    <div class="space-y-2">
                      <div class="flex justify-between text-xs">
                        <span class="text-muted-foreground">采样温度 (temperature)</span>
                        <span class="font-mono tabular-nums">{{
                          (tempSlider[0] ?? 0.7).toFixed(2)
                        }}</span>
                      </div>
                      <Slider
                        v-model="tempSlider"
                        :disabled="!canEdit"
                        :min="0"
                        :max="2"
                        :step="0.05"
                      />
                    </div>
                    <div class="space-y-2">
                      <div class="flex justify-between text-xs">
                        <span class="text-muted-foreground">Top P</span>
                        <span class="font-mono tabular-nums">{{
                          (topPSlider[0] ?? 1).toFixed(2)
                        }}</span>
                      </div>
                      <Slider
                        v-model="topPSlider"
                        :disabled="!canEdit"
                        :min="0.05"
                        :max="1"
                        :step="0.05"
                      />
                    </div>
                  </div>

                  <div class="grid gap-3 sm:grid-cols-3">
                    <div class="space-y-1">
                      <Label class="text-[11px] text-muted-foreground">最大输出 Token</Label>
                      <Input
                        v-model.number="maxTokens"
                        :disabled="!canEdit"
                        type="number"
                        :min="64"
                        :max="128000"
                        class="h-8 bg-background font-mono text-xs tabular-nums"
                      />
                    </div>
                    <div class="space-y-1">
                      <Label class="text-[11px] text-muted-foreground">存在惩罚 (presence)</Label>
                      <Input
                        v-model.number="presencePenalty"
                        :disabled="!canEdit"
                        type="number"
                        step="0.1"
                        :min="-2"
                        :max="2"
                        class="h-8 bg-background font-mono text-xs tabular-nums"
                      />
                    </div>
                    <div class="space-y-1">
                      <Label class="text-[11px] text-muted-foreground">频率惩罚 (frequency)</Label>
                      <Input
                        v-model.number="frequencyPenalty"
                        :disabled="!canEdit"
                        type="number"
                        step="0.1"
                        :min="-2"
                        :max="2"
                        class="h-8 bg-background font-mono text-xs tabular-nums"
                      />
                    </div>
                  </div>
                </div>

                <!-- Structured Output Format -->
                <div class="space-y-3 rounded-2xl border border-border bg-card p-4">
                  <div class="flex items-center justify-between">
                    <span class="text-xs font-semibold">输出格式与校验</span>
                    <Button
                      v-if="responseFormat === 'json_schema' && canEdit"
                      variant="ghost"
                      size="xs"
                      class="rounded-full text-[11px]"
                      @click="applySchemaStarter"
                    >
                      填充 Schema 示例
                    </Button>
                  </div>
                  <Select
                    :model-value="responseFormat"
                    :disabled="!canEdit"
                    @update:model-value="handleFormatChange"
                  >
                    <SelectTrigger class="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem
                        v-for="opt in RESPONSE_FORMAT_OPTIONS"
                        :key="opt.key"
                        :value="opt.key"
                        class="text-xs"
                      >
                        {{ opt.label }} — {{ opt.hint }}
                      </SelectItem>
                    </SelectContent>
                  </Select>

                  <div v-if="responseFormat === 'json_schema'" class="space-y-1.5">
                    <Textarea
                      v-model="jsonSchemaText"
                      :disabled="!canEdit"
                      rows="8"
                      placeholder='{"type": "object", "properties": {...}, "required": [...]}'
                      class="font-mono text-[11px]"
                    />
                    <p v-if="jsonSchemaError" class="text-[11px] text-destructive">
                      {{ jsonSchemaError }}
                    </p>
                  </div>
                </div>

                <!-- Default KB Bindings -->
                <div class="space-y-2.5 rounded-2xl border border-border bg-card p-4">
                  <div class="flex items-center gap-1.5 text-xs font-semibold">
                    <Database class="size-3.5 text-muted-foreground" />
                    默认挂载知识库（{{ defaultKbIds.length }}）
                  </div>
                  <p class="text-[11px] text-muted-foreground">
                    调试沙盒、对话绑定及评测回归将默认继承所选知识库。
                  </p>
                  <div v-if="allKbs.length" class="flex flex-wrap gap-1.5">
                    <button
                      v-for="kb in allKbs"
                      :key="`def-kb-${kb.id}`"
                      type="button"
                      :disabled="!canEdit"
                      class="cursor-pointer rounded-full border px-2.5 py-1 text-[11px] transition-colors disabled:opacity-60"
                      :class="
                        defaultKbIds.includes(kb.id)
                          ? 'border-foreground bg-foreground text-background'
                          : 'border-border bg-background text-muted-foreground hover:bg-accent hover:text-foreground'
                      "
                      @click="toggleDefaultKb(kb.id)"
                    >
                      {{ kb.name }}
                    </button>
                  </div>
                  <p v-else class="text-[11px] text-muted-foreground">暂无可用知识库</p>
                </div>
              </TabsContent>
            </Tabs>
          </div>

          <!-- Right 6 cols: 3-Mode Debug & A/B Sandbox -->
          <div
            class="flex min-h-0 flex-col overflow-y-auto bg-surface-canvas p-4 sm:p-5 lg:col-span-6"
          >
            <!-- Sandbox Mode Switcher -->
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="inline-flex rounded-full border border-border bg-background p-0.5">
                <button
                  type="button"
                  class="cursor-pointer rounded-full px-3 py-1 text-[11.5px] transition-colors"
                  :class="
                    sandboxMode === 'single'
                      ? 'bg-foreground font-medium text-background'
                      : 'text-muted-foreground hover:text-foreground'
                  "
                  @click="setSandboxMode('single')"
                >
                  单模型调试
                </button>
                <button
                  type="button"
                  class="inline-flex cursor-pointer items-center gap-1 rounded-full px-3 py-1 text-[11.5px] transition-colors"
                  :class="
                    sandboxMode === 'models'
                      ? 'bg-foreground font-medium text-background'
                      : 'text-muted-foreground hover:text-foreground'
                  "
                  @click="setSandboxMode('models')"
                >
                  <Columns2 class="size-3" />
                  双模型对比
                </button>
                <button
                  type="button"
                  class="inline-flex cursor-pointer items-center gap-1 rounded-full px-3 py-1 text-[11.5px] transition-colors"
                  :class="
                    sandboxMode === 'versions'
                      ? 'bg-foreground font-medium text-background'
                      : 'text-muted-foreground hover:text-foreground'
                  "
                  @click="setSandboxMode('versions')"
                >
                  <GitCompare class="size-3" />
                  版本 A/B
                </button>
              </div>

              <!-- Output Render Mode Toggle -->
              <div
                class="inline-flex rounded-full border border-border bg-background p-0.5 text-[11px]"
              >
                <button
                  v-for="m in ['markdown', 'raw', 'json'] as OutputViewMode[]"
                  :key="m"
                  type="button"
                  class="cursor-pointer rounded-full px-2 py-0.5 transition-colors"
                  :class="
                    outputView === m
                      ? 'bg-secondary font-medium text-foreground'
                      : 'text-muted-foreground hover:text-foreground'
                  "
                  @click="outputView = m"
                >
                  {{ m === 'markdown' ? 'MD' : m === 'raw' ? '原文' : 'JSON' }}
                </button>
              </div>
            </div>

            <!-- Mode-specific controls -->
            <div
              v-if="sandboxMode === 'models'"
              class="mt-3 grid gap-2.5 rounded-2xl border border-border bg-card p-3 sm:grid-cols-2"
            >
              <div class="space-y-1.5">
                <div class="flex items-center justify-between text-[11px] text-muted-foreground">
                  <span>基线模型 A</span>
                  <span class="font-mono tabular-nums"
                    >T={{ (tempASlider[0] ?? 0.7).toFixed(2) }}</span
                  >
                </div>
                <ComboboxInput
                  v-model="modelA"
                  :options="modelOptions"
                  input-class="h-7 bg-background font-mono text-[11px]"
                />
                <Slider v-model="tempASlider" :min="0" :max="2" :step="0.05" />
              </div>
              <div class="space-y-1.5">
                <div class="flex items-center justify-between text-[11px] text-muted-foreground">
                  <span>候选模型 B</span>
                  <span class="font-mono tabular-nums"
                    >T={{ (tempBSlider[0] ?? 0.7).toFixed(2) }}</span
                  >
                </div>
                <ComboboxInput
                  v-model="modelB"
                  :options="modelOptions"
                  input-class="h-7 bg-background font-mono text-[11px]"
                />
                <Slider v-model="tempBSlider" :min="0" :max="2" :step="0.05" />
              </div>
            </div>

            <div
              v-else-if="sandboxMode === 'versions'"
              class="mt-3 grid gap-2.5 rounded-2xl border border-border bg-card p-3 sm:grid-cols-2"
            >
              <div class="space-y-1">
                <span class="text-[11px] text-muted-foreground">基线版本 A</span>
                <Select :model-value="versionASelect" @update:model-value="handleVersionAChange">
                  <SelectTrigger class="h-8 font-mono text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="draft" class="text-xs">当前草稿</SelectItem>
                    <SelectItem
                      v-for="v in publishedVersions"
                      :key="`va-${v.version}`"
                      :value="String(v.version)"
                      class="font-mono text-xs"
                    >
                      v{{ v.version }}{{ v.version_tag ? ` · ${v.version_tag}` : '' }}
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div class="space-y-1">
                <span class="text-[11px] text-muted-foreground">候选版本 B</span>
                <Select :model-value="versionBSelect" @update:model-value="handleVersionBChange">
                  <SelectTrigger class="h-8 font-mono text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="draft" class="text-xs">当前草稿</SelectItem>
                    <SelectItem
                      v-for="v in publishedVersions"
                      :key="`vb-${v.version}`"
                      :value="String(v.version)"
                      class="font-mono text-xs"
                    >
                      v{{ v.version }}{{ v.version_tag ? ` · ${v.version_tag}` : '' }}
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div
              v-else
              class="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-card px-3.5 py-2 text-xs"
            >
              <div class="flex items-center gap-2">
                <Switch v-model="multiTurnEnabled" />
                <span class="text-muted-foreground">
                  多轮上下文（已累计 {{ Math.floor(chatHistory.length / 2) }} 轮）
                </span>
              </div>
              <Button
                v-if="chatHistory.length"
                variant="ghost"
                size="xs"
                class="rounded-full text-[11px]"
                @click="clearHistory"
              >
                清空历史
              </Button>
            </div>

            <!-- Saved Test Case Presets Bar -->
            <div class="mt-3 flex flex-wrap items-center gap-1.5">
              <span class="text-[11px] text-muted-foreground">用例预设：</span>
              <div
                v-for="tc in testCases"
                :key="tc.id"
                class="inline-flex items-center gap-1 rounded-full border border-border bg-background px-2.5 py-0.5 text-[11px]"
              >
                <button
                  type="button"
                  class="cursor-pointer hover:text-foreground"
                  @click="loadTestCase(tc)"
                >
                  {{ tc.name }}
                </button>
                <button
                  v-if="canEdit"
                  type="button"
                  class="cursor-pointer text-muted-foreground hover:text-destructive"
                  aria-label="删除测试用例"
                  @click="removeTestCase(tc.id)"
                >
                  <Trash2 class="size-2.5" />
                </button>
              </div>
              <button
                type="button"
                class="inline-flex cursor-pointer items-center gap-1 rounded-full border border-dashed border-border px-2.5 py-0.5 text-[11px] text-muted-foreground hover:border-foreground/40 hover:text-foreground"
                @click="openSaveCase"
              >
                <BookmarkPlus class="size-3" />
                存为用例
              </button>
            </div>

            <!-- Sandbox KB Chips -->
            <div v-if="allKbs.length" class="mt-2.5 flex flex-wrap items-center gap-1.5">
              <Database class="size-3 text-muted-foreground" />
              <button
                v-for="kb in allKbs"
                :key="`sb-kb-${kb.id}`"
                type="button"
                class="cursor-pointer rounded-full border px-2 py-0.5 text-[10.5px] transition-colors"
                :class="
                  sandboxKbIds.includes(kb.id)
                    ? 'border-foreground/60 bg-foreground text-background'
                    : 'border-border bg-background text-muted-foreground hover:text-foreground'
                "
                @click="toggleSandboxKb(kb.id)"
              >
                {{ kb.name }}
              </button>
            </div>

            <!-- Test Input Box (IME guarded) -->
            <div class="mt-3 space-y-2 rounded-2xl border border-border bg-background p-3">
              <Textarea
                v-model="testInput"
                rows="2"
                placeholder="输入测试问题（Enter 运行，Shift+Enter 换行）..."
                class="resize-none border-0 bg-transparent p-0 text-xs shadow-none focus-visible:ring-0"
                @keydown="handleInputKeydown"
              />
              <div class="flex items-center justify-between">
                <span class="text-[10.5px] text-muted-foreground">
                  {{
                    sandboxMode === 'single'
                      ? '单模型实时 SSE'
                      : sandboxMode === 'models'
                        ? '双模型并行流式对比'
                        : '版本 A/B 并行对比'
                  }}
                </span>
                <div class="flex items-center gap-2">
                  <Button
                    v-if="running"
                    variant="destructive"
                    size="xs"
                    class="rounded-full px-3.5 text-xs"
                    aria-label="停止响应"
                    @click="stopStream"
                  >
                    <Square class="size-3 fill-current" />
                    停止
                  </Button>
                  <Button v-else size="xs" class="rounded-full px-4 text-xs" @click="runStream">
                    <Play class="size-3" />
                    {{ sandboxMode === 'single' ? '运行测试' : '运行对比' }}
                  </Button>
                </div>
              </div>
            </div>

            <!-- Comparison Delta Summary Bar -->
            <div
              v-if="compareDeltaText"
              class="mt-3 rounded-xl border border-border bg-card px-3 py-1.5 font-mono text-[11px] text-muted-foreground tabular-nums"
            >
              {{ compareDeltaText }}
            </div>

            <!-- Retrieved KB Sources Bar -->
            <div
              v-if="sources.length"
              class="mt-3 rounded-xl border border-border bg-card px-3 py-2 text-[11px]"
            >
              <button
                type="button"
                class="flex w-full cursor-pointer items-center justify-between font-medium text-foreground"
                @click="sourcesOpen = !sourcesOpen"
              >
                <span>已命中 {{ sources.length }} 条知识库切片</span>
                <ChevronUp v-if="sourcesOpen" class="size-3.5 text-muted-foreground" />
                <ChevronDown v-else class="size-3.5 text-muted-foreground" />
              </button>
              <div v-if="sourcesOpen" class="mt-2 space-y-1.5">
                <div
                  v-for="src in sources"
                  :key="`${src.source}-${src.chunk_index}`"
                  class="rounded-lg bg-surface-subtle p-2 text-[10.5px]"
                >
                  <div class="flex items-center justify-between font-mono text-muted-foreground">
                    <span>[{{ src.index }}] {{ src.source }} #{{ src.chunk_index }}</span>
                    <span>score {{ src.score }}</span>
                  </div>
                  <p class="mt-1 line-clamp-2 text-foreground/85">{{ src.content }}</p>
                </div>
              </div>
            </div>

            <!-- Multi-turn history transcript (single mode) -->
            <div
              v-if="sandboxMode === 'single' && chatHistory.length > 0 && !running && !outA"
              class="mt-3 space-y-2"
            >
              <div
                v-for="(turn, idx) in chatHistory"
                :key="`h-${idx}`"
                class="rounded-xl border border-border px-3 py-2 text-xs"
                :class="turn.role === 'user' ? 'bg-surface-pill' : 'bg-card'"
              >
                <p class="mb-1 text-[10px] font-medium text-muted-foreground">
                  {{ turn.role === 'user' ? '测试输入' : '历史回复' }}
                </p>
                <p class="whitespace-pre-wrap">{{ turn.content }}</p>
              </div>
            </div>

            <!-- Output Cards Grid -->
            <div
              class="mt-3 grid flex-1 gap-3"
              :class="sandboxMode === 'single' ? 'grid-cols-1' : 'md:grid-cols-2'"
            >
              <!-- Card A -->
              <div class="flex flex-col rounded-2xl border border-border bg-card p-4">
                <div
                  class="mb-2 flex items-center justify-between gap-2 border-b border-border/60 pb-2 text-xs"
                >
                  <span class="truncate font-mono font-semibold">
                    {{
                      sandboxMode === 'versions'
                        ? versionASelect === 'draft'
                          ? '当前草稿'
                          : `v${versionASelect}`
                        : modelA
                    }}
                  </span>
                  <div class="flex shrink-0 items-center gap-1">
                    <span
                      v-if="metaA?.validation"
                      class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px]"
                      :class="
                        metaA.validation.valid
                          ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                          : 'bg-destructive/10 text-destructive'
                      "
                    >
                      <CheckCircle2 v-if="metaA.validation.valid" class="size-2.5" />
                      <XCircle v-else class="size-2.5" />
                      {{ metaA.validation.valid ? 'Schema 通过' : '校验失败' }}
                    </span>
                    <span
                      class="rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
                    >
                      基线
                    </span>
                  </div>
                </div>

                <p
                  v-if="errA"
                  class="mb-2 rounded-lg border border-destructive/30 bg-destructive/5 px-2.5 py-1.5 text-[11.5px] text-destructive"
                >
                  {{ errA }}
                </p>

                <div
                  v-if="outA"
                  class="flex-1 overflow-auto text-[12.5px] leading-relaxed text-foreground"
                >
                  <!-- eslint-disable-next-line vue/no-v-html -->
                  <div
                    v-if="outputView === 'markdown'"
                    class="prose prose-sm max-w-none dark:prose-invert"
                    v-html="renderMarkdown(outA)"
                  />
                  <pre
                    v-else-if="outputView === 'json'"
                    class="whitespace-pre-wrap font-mono text-[11.5px]"
                    >{{ formatPrettyJson(outA) }}</pre>
                  <pre v-else class="whitespace-pre-wrap font-sans">{{ outA }}</pre>
                </div>
                <p v-else class="flex-1 text-xs text-muted-foreground">
                  点击「{{ sandboxMode === 'single' ? '运行测试' : '运行对比' }}」查看实时 SSE
                  流式输出...
                </p>

                <div
                  v-if="
                    metaA?.validation && !metaA.validation.valid && metaA.validation.errors.length
                  "
                  class="mt-2 rounded-lg border border-destructive/25 bg-destructive/5 p-2 font-mono text-[10.5px] text-destructive"
                >
                  <p v-for="(e, i) in metaA.validation.errors.slice(0, 3)" :key="i">{{ e }}</p>
                </div>

                <div
                  v-if="metaA || outA"
                  class="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2"
                >
                  <span class="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                    {{ formatStats(metaA) }}
                  </span>
                  <div v-if="outA" class="flex items-center gap-1">
                    <Button
                      variant="ghost"
                      size="xs"
                      class="h-6 rounded-full px-2 text-[10.5px]"
                      @click="copyOutput('a', outA)"
                    >
                      <Check v-if="copiedSide === 'a'" class="size-3 text-emerald-600" />
                      <Copy v-else class="size-3" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="xs"
                      class="h-6 rounded-full px-2 text-[10.5px]"
                      @click="openToEval(outA, metaA?.label || '基线输出')"
                    >
                      <FlaskConical class="size-3" />
                      沉淀评测
                    </Button>
                  </div>
                </div>
              </div>

              <!-- Card B (compare modes) -->
              <div
                v-if="sandboxMode !== 'single'"
                class="flex flex-col rounded-2xl border border-border bg-card p-4"
              >
                <div
                  class="mb-2 flex items-center justify-between gap-2 border-b border-border/60 pb-2 text-xs"
                >
                  <span class="truncate font-mono font-semibold">
                    {{
                      sandboxMode === 'versions'
                        ? versionBSelect === 'draft'
                          ? '当前草稿'
                          : `v${versionBSelect}`
                        : modelB
                    }}
                  </span>
                  <div class="flex shrink-0 items-center gap-1">
                    <span
                      v-if="metaB?.validation"
                      class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px]"
                      :class="
                        metaB.validation.valid
                          ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                          : 'bg-destructive/10 text-destructive'
                      "
                    >
                      <CheckCircle2 v-if="metaB.validation.valid" class="size-2.5" />
                      <XCircle v-else class="size-2.5" />
                      {{ metaB.validation.valid ? 'Schema 通过' : '校验失败' }}
                    </span>
                    <span
                      class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-700 dark:text-emerald-400"
                    >
                      候选
                    </span>
                  </div>
                </div>

                <p
                  v-if="errB"
                  class="mb-2 rounded-lg border border-destructive/30 bg-destructive/5 px-2.5 py-1.5 text-[11.5px] text-destructive"
                >
                  {{ errB }}
                </p>

                <div
                  v-if="outB"
                  class="flex-1 overflow-auto text-[12.5px] leading-relaxed text-foreground"
                >
                  <!-- eslint-disable-next-line vue/no-v-html -->
                  <div
                    v-if="outputView === 'markdown'"
                    class="prose prose-sm max-w-none dark:prose-invert"
                    v-html="renderMarkdown(outB)"
                  />
                  <pre
                    v-else-if="outputView === 'json'"
                    class="whitespace-pre-wrap font-mono text-[11.5px]"
                    >{{ formatPrettyJson(outB) }}</pre>
                  <pre v-else class="whitespace-pre-wrap font-sans">{{ outB }}</pre>
                </div>
                <p v-else class="flex-1 text-xs text-muted-foreground">
                  点击「运行对比」并行流式对比...
                </p>

                <div
                  v-if="
                    metaB?.validation && !metaB.validation.valid && metaB.validation.errors.length
                  "
                  class="mt-2 rounded-lg border border-destructive/25 bg-destructive/5 p-2 font-mono text-[10.5px] text-destructive"
                >
                  <p v-for="(e, i) in metaB.validation.errors.slice(0, 3)" :key="i">{{ e }}</p>
                </div>

                <div
                  v-if="metaB || outB"
                  class="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2"
                >
                  <span class="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                    {{ formatStats(metaB) }}
                  </span>
                  <div v-if="outB" class="flex items-center gap-1">
                    <Button
                      variant="ghost"
                      size="xs"
                      class="h-6 rounded-full px-2 text-[10.5px]"
                      @click="copyOutput('b', outB)"
                    >
                      <Check v-if="copiedSide === 'b'" class="size-3 text-emerald-600" />
                      <Copy v-else class="size-3" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="xs"
                      class="h-6 rounded-full px-2 text-[10.5px]"
                      @click="openToEval(outB, metaB?.label || '候选输出')"
                    >
                      <FlaskConical class="size-3" />
                      沉淀评测
                    </Button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Drawers & Dialogs -->
        <PromptSettingsDialog
          v-model:open="settingsOpen"
          :prompt="prompt"
          :meta="meta"
          @saved="handleSettingsSaved"
        />

        <PromptOptimizeSheet
          v-model:open="optimizeOpen"
          :prompt-id="prompt.id"
          :system-message="systemText"
          :user-template="userTemplate"
          :goals="meta?.optimize_goals ?? []"
          @apply="applyOptimized"
        />

        <PromptDetailSheet
          v-model:open="detailOpen"
          :prompt="prompt"
          :initial-tab="detailInitialTab"
          @rolled-back="handleRolledBack"
        />

        <PromptToEvalDialog
          v-model:open="toEvalOpen"
          :prompt-id="prompt.id"
          :prompt-name="prompt.name"
          :query="testInput"
          :expected="toEvalExpected"
          :context-hint="toEvalContext"
          :kb-ids="sandboxKbIds"
        />

        <!-- Publish Dialog -->
        <Dialog v-model:open="publishDialogOpen">
          <DialogContent class="sm:max-w-sm">
            <DialogHeader>
              <DialogTitle class="text-sm font-semibold">发布提示词新版本</DialogTitle>
              <DialogDescription class="text-xs">
                将自动保存当前草稿并创建不可变的 v{{ (prompt.current_version || 0) + 1 }} 版本快照。
              </DialogDescription>
            </DialogHeader>
            <div class="space-y-3 py-1">
              <div class="space-y-1.5">
                <Label for="pub-tag" class="text-xs">版本标签（可选）</Label>
                <Input
                  id="pub-tag"
                  v-model="publishTag"
                  placeholder="例如：prod / stable / exp-a"
                  class="h-8 font-mono text-xs"
                />
              </div>
              <div class="space-y-1.5">
                <Label for="pub-note" class="text-xs">变更说明</Label>
                <Textarea
                  id="pub-note"
                  v-model="publishNote"
                  rows="3"
                  placeholder="记录本次修改重点，便于 Diff 回溯..."
                  class="text-xs"
                />
              </div>
            </div>
            <DialogFooter>
              <Button
                variant="outline"
                size="sm"
                class="rounded-full text-xs"
                @click="cancelPublishDialog"
              >
                取消
              </Button>
              <Button
                size="sm"
                class="rounded-full text-xs"
                :disabled="publishing"
                @click="confirmPublish"
              >
                <Loader2 v-if="publishing" class="size-3.5 animate-spin" />
                保存并发布
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        <!-- Save Test Case Dialog -->
        <Dialog v-model:open="saveCaseOpen">
          <DialogContent class="sm:max-w-sm">
            <DialogHeader>
              <DialogTitle class="text-sm font-semibold">保存为测试用例预设</DialogTitle>
              <DialogDescription class="text-xs">
                保存当前测试输入、变量取值与知识库挂载配置，方便反复回归调试。
              </DialogDescription>
            </DialogHeader>
            <div class="space-y-3 py-1">
              <div class="space-y-1.5">
                <Label for="tc-name" class="text-xs">用例名称 *</Label>
                <Input id="tc-name" v-model="newCaseName" class="h-8 text-xs" />
              </div>
              <div class="space-y-1.5">
                <Label for="tc-exp" class="text-xs">预期要点（可选）</Label>
                <Textarea id="tc-exp" v-model="newCaseExpected" rows="3" class="text-xs" />
              </div>
            </div>
            <DialogFooter>
              <Button
                variant="outline"
                size="sm"
                class="rounded-full text-xs"
                @click="cancelSaveCase"
              >
                取消
              </Button>
              <Button size="sm" class="rounded-full text-xs" @click="confirmSaveCase">
                保存预设
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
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
