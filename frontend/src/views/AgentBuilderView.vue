<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Check,
  Copy,
  Database,
  Download,
  ExternalLink,
  History,
  Loader2,
  Lock,
  MoreHorizontal,
  Play,
  Plus,
  Power,
  PowerOff,
  Rocket,
  Save,
  Search,
  ShieldAlert,
  Sparkles,
  Star,
  Trash2,
  Upload,
  Wrench,
  X,
} from '@lucide/vue'
import {
  cloneAgentProfile,
  createAgentProfile,
  deleteAgentProfile,
  exportAgentProfile,
  publishAgentProfile,
  setAgentStatus,
  setDefaultAgent,
  updateAgentProfile,
  type AgentProfilePayload,
} from '@/api/agents'
import { getPrompt } from '@/api/prompts'
import {
  useAgentManageQuery,
  useAgentsMetaQuery,
  useInvalidateAgentProfiles,
} from '@/queries/agents'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import { useMcpServersQuery } from '@/queries/mcp'
import type {
  AgentBuiltinToolMeta,
  AgentColorKey,
  AgentIconKey,
  AgentListSummary,
  AgentProfile,
  AgentVisibility,
  KnowledgeBase,
  McpServer,
} from '@/types'
import {
  AGENT_COLOR_OPTIONS,
  AGENT_ICON_OPTIONS,
  AGENT_VISIBILITY_OPTIONS,
  DEFAULT_BUILTIN_TOOLS,
  normalizeAgentVisibility,
  normalizeToolIds,
  resolveAgentColorDot,
  resolveAgentIcon,
  resolveAgentStatusMeta,
  resolveAgentVisibilityLabel,
} from '@/components/agents/agentMeta'
import AgentCreateTemplateDialog from '@/components/agents/AgentCreateTemplateDialog.vue'
import AgentDetailSheet from '@/components/agents/AgentDetailSheet.vue'
import AgentPlaygroundSheet from '@/components/agents/AgentPlaygroundSheet.vue'
import AgentPromptImportDialog from '@/components/agents/AgentPromptImportDialog.vue'
import ComboboxInput from '@/components/common/ComboboxInput.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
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
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

const ALL_CATEGORY = '__all__'

type StatusFilter = 'all' | 'active' | 'draft' | 'disabled' | 'non_active' | 'hitl'

interface AgentDraft {
  name: string
  role_label: string
  description: string
  icon: AgentIconKey | string
  color: AgentColorKey | string
  category: string
  tags: string[]
  model: string
  temperature: number
  max_tokens: string
  max_rounds: number
  retrieval_mode: 'hybrid' | 'vector' | 'keyword'
  top_k: number
  vector_weight: number
  rrf_k: number
  score_threshold: number
  use_rerank: boolean
  rerank_model: string
  system_prompt: string
  strict_citation: boolean
  welcome_message: string
  starter_prompts: string[]
  prompt_template_id: string | null
  kb_ids: string[]
  mcp_ids: string[]
  tools: string[]
  hitl_tools: string[]
  require_hitl: boolean
  visibility: AgentVisibility
  allowed_departments: string[]
}

const route = useRoute()
const router = useRouter()
const manageQuery = useAgentManageQuery(true)
const metaQuery = useAgentsMetaQuery(true)
const kbQuery = useKnowledgeBasesQuery(true, true)
const mcpQuery = useMcpServersQuery(true)
const invalidateAgents = useInvalidateAgentProfiles()

const agents = computed<AgentProfile[]>(() => manageQuery.data.value?.items ?? [])
const meta = computed(() => metaQuery.data.value ?? null)
const knowledgeBases = computed<KnowledgeBase[]>(() => kbQuery.data.value ?? [])
const mcpServers = computed<McpServer[]>(() => mcpQuery.data.value ?? [])

const summary = computed<AgentListSummary>(() => {
  const srv = manageQuery.data.value?.summary
  if (srv) return srv
  const list = agents.value
  return {
    total: list.length,
    active: list.filter((a) => a.status === 'active').length,
    draft: list.filter((a) => a.status === 'draft').length,
    disabled: list.filter((a) => a.status === 'disabled').length,
    hitl_enabled: list.filter((a) => a.require_hitl || (a.hitl_tools?.length ?? 0) > 0).length,
    calls_7d: list.reduce((acc, a) => acc + Number(a.calls_7d ?? 0), 0),
    tokens_7d: list.reduce((acc, a) => acc + Number(a.tokens_7d ?? 0), 0),
  }
})

const builtinTools = computed<AgentBuiltinToolMeta[]>(
  () => meta.value?.builtin_tools ?? DEFAULT_BUILTIN_TOOLS,
)

const categoryOptions = computed<string[]>(() => {
  const set = new Set<string>(meta.value?.categories ?? [])
  for (const ag of agents.value) {
    if (ag.category?.trim()) set.add(ag.category.trim())
  }
  return Array.from(set)
})

const modelOptions = computed<string[]>(() => {
  const set = new Set<string>()
  if (meta.value?.default_model?.trim()) set.add(meta.value.default_model.trim())
  for (const ag of agents.value) {
    if (ag.model?.trim()) set.add(ag.model.trim())
  }
  if (draft.model.trim()) set.add(draft.model.trim())
  return Array.from(set)
})

const departmentOptions = computed<string[]>(() => {
  const set = new Set<string>(meta.value?.departments ?? [])
  for (const d of draft.allowed_departments) {
    if (d.trim()) set.add(d.trim())
  }
  return Array.from(set)
})

// ── Filters & Selection ───────────────────────────────────────────────────
const searchQuery = ref('')
const statusFilter = ref<StatusFilter>('all')
const categoryFilter = ref<string>(ALL_CATEGORY)
const selectedAgentId = ref<string | null>(null)
const activeTab = ref<'basic' | 'knowledge' | 'tools' | 'publish'>('basic')
const toolSearch = ref('')

// ── Draft & Dirty Tracking ────────────────────────────────────────────────
function emptyDraft(): AgentDraft {
  return {
    name: '',
    role_label: '',
    description: '',
    icon: 'bot',
    color: 'neutral',
    category: '通用助手',
    tags: [],
    model: '',
    temperature: 0.3,
    max_tokens: '',
    max_rounds: 6,
    retrieval_mode: 'hybrid',
    top_k: 5,
    vector_weight: 0.65,
    rrf_k: 60,
    score_threshold: 0,
    use_rerank: true,
    rerank_model: '',
    system_prompt: '',
    strict_citation: false,
    welcome_message: '',
    starter_prompts: [],
    prompt_template_id: null,
    kb_ids: [],
    mcp_ids: [],
    tools: ['knowledge_search', 'get_current_time'],
    hitl_tools: [],
    require_hitl: false,
    visibility: 'public',
    allowed_departments: [],
  }
}

const draft = reactive<AgentDraft>(emptyDraft())
const baselineJson = ref('')

function agentToDraft(ag: AgentProfile): AgentDraft {
  const rm = ag.retrieval_mode
  return {
    name: ag.name || '',
    role_label: ag.role_label || '',
    description: ag.description || '',
    icon: ag.icon || 'bot',
    color: ag.color || 'neutral',
    category: ag.category || '通用助手',
    tags: [...(ag.tags ?? [])],
    model: ag.model || meta.value?.default_model || '',
    temperature: typeof ag.temperature === 'number' ? ag.temperature : 0.3,
    max_tokens: ag.max_tokens ? String(ag.max_tokens) : '',
    max_rounds: typeof ag.max_rounds === 'number' ? ag.max_rounds : 6,
    retrieval_mode: rm === 'vector' || rm === 'keyword' ? rm : 'hybrid',
    top_k: typeof ag.top_k === 'number' ? ag.top_k : 5,
    vector_weight: typeof ag.vector_weight === 'number' ? ag.vector_weight : 0.65,
    rrf_k: typeof ag.rrf_k === 'number' ? ag.rrf_k : 60,
    score_threshold: typeof ag.score_threshold === 'number' ? ag.score_threshold : 0,
    use_rerank: Boolean(ag.use_rerank),
    rerank_model: ag.rerank_model || '',
    system_prompt: ag.system_prompt || '',
    strict_citation: Boolean(ag.strict_citation),
    welcome_message: ag.welcome_message || '',
    starter_prompts: [...(ag.starter_prompts ?? [])],
    prompt_template_id: ag.prompt_template_id ?? null,
    kb_ids: [...(ag.kb_ids ?? [])],
    mcp_ids: [...(ag.mcp_ids ?? [])],
    tools: normalizeToolIds(ag.tools),
    hitl_tools: normalizeToolIds(ag.hitl_tools),
    require_hitl: Boolean(ag.require_hitl),
    visibility: normalizeAgentVisibility(ag.visibility),
    allowed_departments: [...(ag.allowed_departments ?? [])],
  }
}

function buildPayloadFromDraft(): AgentProfilePayload {
  const parsedMaxTokens = draft.max_tokens.trim() ? Number(draft.max_tokens.trim()) : null
  const maxTokens =
    parsedMaxTokens !== null && Number.isFinite(parsedMaxTokens) && parsedMaxTokens > 0
      ? Math.round(parsedMaxTokens)
      : null
  return {
    name: draft.name.trim(),
    role_label: draft.role_label.trim(),
    description: draft.description.trim(),
    icon: draft.icon,
    color: draft.color,
    category: draft.category.trim() || '通用助手',
    tags: draft.tags.map((t) => t.trim()).filter(Boolean),
    model: draft.model.trim(),
    temperature: Math.max(0, Math.min(2, Number(draft.temperature) || 0)),
    max_tokens: maxTokens,
    max_rounds: Math.max(1, Math.min(15, Math.round(Number(draft.max_rounds) || 6))),
    retrieval_mode: draft.retrieval_mode,
    top_k: Math.max(1, Math.min(20, Math.round(Number(draft.top_k) || 5))),
    vector_weight: Math.max(0, Math.min(1, Number(draft.vector_weight) || 0)),
    rrf_k: Math.max(1, Math.min(200, Math.round(Number(draft.rrf_k) || 60))),
    score_threshold: Math.max(0, Math.min(1, Number(draft.score_threshold) || 0)),
    use_rerank: draft.use_rerank,
    rerank_model: draft.rerank_model.trim(),
    system_prompt: draft.system_prompt,
    strict_citation: draft.strict_citation,
    welcome_message: draft.welcome_message.trim(),
    starter_prompts: draft.starter_prompts
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 6),
    prompt_template_id: draft.prompt_template_id,
    kb_ids: [...draft.kb_ids],
    mcp_ids: [...draft.mcp_ids],
    tools: [...draft.tools],
    hitl_tools: [...draft.hitl_tools],
    require_hitl: draft.require_hitl || draft.hitl_tools.length > 0,
    visibility: draft.visibility,
    allowed_departments: draft.visibility === 'department' ? [...draft.allowed_departments] : [],
  }
}

const currentPayloadJson = computed(() => JSON.stringify(buildPayloadFromDraft()))
const isDirty = computed(
  () =>
    Boolean(selectedAgent.value) &&
    baselineJson.value !== '' &&
    currentPayloadJson.value !== baselineJson.value,
)

const filteredAgents = computed<AgentProfile[]>(() => {
  const q = searchQuery.value.trim().toLowerCase()
  return agents.value.filter((ag) => {
    if (statusFilter.value === 'active' && ag.status !== 'active') return false
    if (statusFilter.value === 'draft' && ag.status !== 'draft') return false
    if (statusFilter.value === 'disabled' && ag.status !== 'disabled') return false
    if (statusFilter.value === 'non_active' && ag.status === 'active') return false
    if (statusFilter.value === 'hitl' && !ag.require_hitl && (ag.hitl_tools?.length ?? 0) === 0) {
      return false
    }
    if (
      categoryFilter.value !== ALL_CATEGORY &&
      (ag.category || '通用助手') !== categoryFilter.value
    ) {
      return false
    }
    if (!q) return true
    return (
      ag.name.toLowerCase().includes(q) ||
      (ag.role_label || '').toLowerCase().includes(q) ||
      (ag.description || '').toLowerCase().includes(q) ||
      (ag.model || '').toLowerCase().includes(q) ||
      (ag.tags ?? []).some((t) => t.toLowerCase().includes(q))
    )
  })
})

const selectedAgent = computed<AgentProfile | null>(
  () => agents.value.find((a) => a.id === selectedAgentId.value) ?? null,
)

function loadAgentIntoDraft(ag: AgentProfile) {
  selectedAgentId.value = ag.id
  Object.assign(draft, agentToDraft(ag))
  baselineJson.value = JSON.stringify(buildPayloadFromDraft())
}

watch(
  [agents, () => route.query.agent_id],
  ([list, qId]) => {
    if (!list.length) {
      selectedAgentId.value = null
      baselineJson.value = ''
      return
    }
    const targetFromQuery = typeof qId === 'string' && qId.trim() ? qId.trim() : ''
    if (targetFromQuery) {
      const found = list.find((a) => a.id === targetFromQuery)
      if (found && found.id !== selectedAgentId.value) {
        loadAgentIntoDraft(found)
        return
      }
    }
    if (!selectedAgentId.value || !list.some((a) => a.id === selectedAgentId.value)) {
      loadAgentIntoDraft(list[0])
    } else if (!isDirty.value) {
      const latest = list.find((a) => a.id === selectedAgentId.value)
      if (latest) loadAgentIntoDraft(latest)
    }
  },
  { immediate: true },
)

const importingFromPrompt = ref(false)

watch(
  () => route.query.from_prompt_id,
  async (rawPid) => {
    const pid = typeof rawPid === 'string' ? rawPid.trim() : ''
    if (!pid || importingFromPrompt.value) return
    importingFromPrompt.value = true
    const nextQuery = { ...route.query }
    delete nextQuery.from_prompt_id
    void router.replace({ query: nextQuery })
    try {
      const p = await getPrompt(pid)
      const created = await createAgentProfile({
        name: `${p.name.slice(0, 100)} 智能体`,
        description: p.description || '',
        category: p.category || '通用助手',
        system_prompt: p.system_message || '',
        model: p.model_config?.model || '',
        temperature:
          typeof p.model_config?.temperature === 'number' ? p.model_config.temperature : 0.4,
        max_tokens: p.model_config?.max_tokens ?? null,
        kb_ids: [...(p.default_kb_ids ?? [])],
        prompt_template_id: p.id,
        status: 'draft',
      })
      await handleAgentCreated(created)
      toast.success(`已基于提示词「${p.name}」创建智能体草稿`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '基于提示词创建智能体失败')
    } finally {
      importingFromPrompt.value = false
    }
  },
  { immediate: true },
)

// ── Dialog / Sheet State ──────────────────────────────────────────────────
const createDialogOpen = ref(false)
const createDialogTab = ref<'template' | 'blank' | 'import'>('template')
const promptImportOpen = ref(false)
const playgroundOpen = ref(false)
const detailOpen = ref(false)
const detailInitialTab = ref<'versions' | 'metrics' | 'api'>('versions')
const publishDialogOpen = ref(false)
const publishNote = ref('')
const deleteTarget = ref<AgentProfile | null>(null)
const savingDraft = ref(false)
const publishing = ref(false)
const deleting = ref(false)
const copiedModelId = ref(false)

// Helper inputs
const newStarterPrompt = ref('')
const newTag = ref('')
const newDept = ref('')

// ── Actions ───────────────────────────────────────────────────────────────
function openCreateDialog(tab: 'template' | 'blank' | 'import') {
  createDialogTab.value = tab
  createDialogOpen.value = true
}

function openPlayground() {
  if (!selectedAgent.value) return
  playgroundOpen.value = true
}

function openDetail(tab: 'versions' | 'metrics' | 'api' = 'versions') {
  if (!selectedAgent.value) return
  detailInitialTab.value = tab
  detailOpen.value = true
}

function openPromptImport() {
  promptImportOpen.value = true
}

function handlePromptImported(payload: {
  system_prompt: string
  model?: string
  temperature?: number
  prompt_name: string
  prompt_template_id: string
}) {
  draft.system_prompt = payload.system_prompt
  draft.prompt_template_id = payload.prompt_template_id
  if (payload.model) draft.model = payload.model
  if (typeof payload.temperature === 'number') draft.temperature = payload.temperature
  toast.success(`已从「${payload.prompt_name}」导入指令`)
}

async function handleAgentCreated(created: AgentProfile) {
  await invalidateAgents()
  loadAgentIntoDraft(created)
  activeTab.value = 'basic'
}

async function handleRolledBack(updated: AgentProfile) {
  await invalidateAgents()
  loadAgentIntoDraft(updated)
}

function selectAgent(ag: AgentProfile) {
  loadAgentIntoDraft(ag)
}

function setStatusFilter(next: StatusFilter) {
  statusFilter.value = next
}

function handleCategoryChange(val: unknown) {
  categoryFilter.value = typeof val === 'string' && val ? val : ALL_CATEGORY
}

function setEditorTab(val: string | number) {
  if (val === 'basic' || val === 'knowledge' || val === 'tools' || val === 'publish') {
    activeTab.value = val
  }
}

async function handleSaveDraft() {
  if (!selectedAgent.value || savingDraft.value) return
  if (!draft.name.trim()) {
    toast.error('请填写智能体名称')
    return
  }
  savingDraft.value = true
  try {
    const updated = await updateAgentProfile(selectedAgent.value.id, buildPayloadFromDraft())
    await invalidateAgents()
    loadAgentIntoDraft(updated)
    toast.success('已保存草稿配置')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存草稿失败')
  } finally {
    savingDraft.value = false
  }
}

function openPublishDialog() {
  if (!selectedAgent.value) return
  if (!draft.name.trim()) {
    toast.error('请填写智能体名称')
    return
  }
  publishNote.value = ''
  publishDialogOpen.value = true
}

function cancelPublishDialog() {
  if (!publishing.value) publishDialogOpen.value = false
}

async function confirmPublish() {
  if (!selectedAgent.value || publishing.value) return
  publishing.value = true
  try {
    const res = await publishAgentProfile(selectedAgent.value.id, {
      note: publishNote.value.trim(),
      updates: buildPayloadFromDraft(),
    })
    await invalidateAgents()
    loadAgentIntoDraft(res.agent)
    publishDialogOpen.value = false
    toast.success(`已发布为版本 v${res.version.version}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '发布失败')
  } finally {
    publishing.value = false
  }
}

async function handleClone(ag: AgentProfile) {
  try {
    const cloned = await cloneAgentProfile(ag.id)
    await invalidateAgents()
    loadAgentIntoDraft(cloned)
    toast.success(`已克隆生成「${cloned.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '克隆失败')
  }
}

async function handleExport(ag: AgentProfile) {
  try {
    const data = await exportAgentProfile(ag.id)
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `agent-${ag.name.replace(/[^\w\u4e00-\u9fa5-]+/g, '_')}.json`
    a.click()
    URL.revokeObjectURL(url)
    toast.success('已导出 JSON 配置')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出失败')
  }
}

async function handleSetDefault(ag: AgentProfile) {
  try {
    const updated = await setDefaultAgent(ag.id)
    await invalidateAgents()
    if (selectedAgentId.value === updated.id) {
      loadAgentIntoDraft(updated)
    }
    toast.success(`已将「${updated.name}」设为空间默认智能体`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '设置默认失败')
  }
}

async function handleToggleStatus(ag: AgentProfile) {
  const nextStatus: 'active' | 'disabled' = ag.status === 'active' ? 'disabled' : 'active'
  try {
    const updated = await setAgentStatus(ag.id, nextStatus)
    await invalidateAgents()
    if (selectedAgentId.value === updated.id) {
      loadAgentIntoDraft(updated)
    }
    toast.success(nextStatus === 'active' ? '已启用智能体' : '已停用智能体')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '切换状态失败')
  }
}

function askDelete(ag: AgentProfile) {
  deleteTarget.value = ag
}

function cancelDelete() {
  if (!deleting.value) deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  const target = deleteTarget.value
  deleting.value = true
  try {
    await deleteAgentProfile(target.id)
    await invalidateAgents()
    toast.success(`已删除「${target.name}」`)
    deleteTarget.value = null
    if (selectedAgentId.value === target.id) {
      selectedAgentId.value = null
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}

// ── Field Helpers ─────────────────────────────────────────────────────────
function addStarterPrompt() {
  const clean = newStarterPrompt.value.trim()
  if (!clean || draft.starter_prompts.length >= 6) return
  if (!draft.starter_prompts.includes(clean)) {
    draft.starter_prompts.push(clean)
  }
  newStarterPrompt.value = ''
}

function removeStarterPrompt(idx: number) {
  draft.starter_prompts.splice(idx, 1)
}

function addTag() {
  const clean = newTag.value.trim()
  if (!clean) return
  if (!draft.tags.includes(clean)) draft.tags.push(clean)
  newTag.value = ''
}

function removeTag(tag: string) {
  draft.tags = draft.tags.filter((t) => t !== tag)
}

function toggleKb(kbId: string) {
  if (draft.kb_ids.includes(kbId)) {
    draft.kb_ids = draft.kb_ids.filter((id) => id !== kbId)
  } else {
    draft.kb_ids = [...draft.kb_ids, kbId]
  }
}

function setRetrievalMode(mode: 'hybrid' | 'vector' | 'keyword') {
  draft.retrieval_mode = mode
}

function toggleBuiltinTool(toolId: string) {
  if (draft.tools.includes(toolId)) {
    draft.tools = draft.tools.filter((id) => id !== toolId)
    draft.hitl_tools = draft.hitl_tools.filter((id) => id !== toolId)
  } else {
    draft.tools = [...draft.tools, toolId]
  }
}

function toggleHitlTool(toolId: string) {
  if (draft.hitl_tools.includes(toolId)) {
    draft.hitl_tools = draft.hitl_tools.filter((id) => id !== toolId)
  } else {
    draft.hitl_tools = [...draft.hitl_tools, toolId]
  }
}

function toggleMcpServer(serverId: string) {
  if (draft.mcp_ids.includes(serverId)) {
    draft.mcp_ids = draft.mcp_ids.filter((id) => id !== serverId)
  } else {
    draft.mcp_ids = [...draft.mcp_ids, serverId]
  }
}

function isMcpToolForcedHitl(server: McpServer, toolName: string): boolean {
  return Boolean(
    meta.value?.workspace_hitl_enforced ||
    server.require_approval ||
    (server.hitl_tools ?? []).includes(toolName),
  )
}

function visibleMcpTools(server: McpServer) {
  const disabled = new Set(server.disabled_tools ?? [])
  const q = toolSearch.value.trim().toLowerCase()
  return (server.cached_tools ?? []).filter((t) => {
    if (disabled.has(t.name)) return false
    if (!q) return true
    return t.name.toLowerCase().includes(q) || (t.description || '').toLowerCase().includes(q)
  })
}

function setVisibility(vis: AgentVisibility) {
  draft.visibility = vis
}

function toggleDepartment(dept: string) {
  if (draft.allowed_departments.includes(dept)) {
    draft.allowed_departments = draft.allowed_departments.filter((d) => d !== dept)
  } else {
    draft.allowed_departments = [...draft.allowed_departments, dept]
  }
}

function addCustomDepartment() {
  const clean = newDept.value.trim()
  if (!clean) return
  if (!draft.allowed_departments.includes(clean)) {
    draft.allowed_departments = [...draft.allowed_departments, clean]
  }
  newDept.value = ''
}

function selectIcon(key: AgentIconKey) {
  draft.icon = key
}

function selectColor(key: AgentColorKey) {
  draft.color = key
}

async function copyModelId() {
  if (!selectedAgent.value) return
  try {
    await navigator.clipboard.writeText(`agent:${selectedAgent.value.id}`)
    copiedModelId.value = true
    toast.success('已复制模型标识')
    window.setTimeout(() => {
      copiedModelId.value = false
    }, 1600)
  } catch {
    toast.error('复制失败')
  }
}

function goSettings() {
  void router.push('/settings')
}

function goLogsForSelected() {
  if (!selectedAgent.value) return
  void router.push({ path: '/logs', query: { agent_id: selectedAgent.value.id } })
}

function goEvalsForSelected() {
  if (!selectedAgent.value) return
  void router.push({ path: '/evaluations', query: { agent_id: selectedAgent.value.id } })
}

function canSetDefault(ag: AgentProfile): boolean {
  return (
    !ag.is_default && ag.status === 'active' && normalizeAgentVisibility(ag.visibility) === 'public'
  )
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <!-- Page Header -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">智能体编排</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            配置企业单智能体人设、混合检索、MCP 工具审批、版本快照与访问权限
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            class="h-8 rounded-full text-xs"
            @click="openCreateDialog('import')"
          >
            <Upload class="size-3.5" />
            导入 JSON
          </Button>
          <Button
            variant="outline"
            size="sm"
            class="h-8 rounded-full text-xs"
            @click="openCreateDialog('template')"
          >
            <Sparkles class="size-3.5" />
            从模板新建
          </Button>
          <Button size="sm" class="h-8 rounded-full text-xs" @click="openCreateDialog('blank')">
            <Plus class="size-3.5" />
            新建智能体
          </Button>
        </div>
      </div>

      <!-- 4 Clickable KPI Cards -->
      <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          :class="statusFilter === 'all' ? 'border-foreground/40' : 'border-border'"
          @click="setStatusFilter('all')"
        >
          <p class="text-[11.5px] text-muted-foreground">全部智能体</p>
          <p class="mt-1 font-mono text-2xl font-bold tracking-tight tabular-nums">
            {{ summary.total }}
          </p>
          <p class="mt-0.5 text-[10.5px] text-muted-foreground">点击查看全部配置</p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          :class="statusFilter === 'active' ? 'border-emerald-500/60' : 'border-border'"
          @click="setStatusFilter('active')"
        >
          <p class="text-[11.5px] text-muted-foreground">已发布</p>
          <p
            class="mt-1 font-mono text-2xl font-bold tracking-tight text-emerald-700 tabular-nums dark:text-emerald-400"
          >
            {{ summary.active }}
          </p>
          <p class="mt-0.5 text-[10.5px] text-muted-foreground">对话与 OpenAI API 可用</p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          :class="statusFilter === 'non_active' ? 'border-amber-500/60' : 'border-border'"
          @click="setStatusFilter('non_active')"
        >
          <p class="text-[11.5px] text-muted-foreground">草稿与停用</p>
          <p class="mt-1 font-mono text-2xl font-bold tracking-tight tabular-nums">
            {{ summary.draft + summary.disabled }}
          </p>
          <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
            草稿 {{ summary.draft }} · 停用 {{ summary.disabled }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          :class="statusFilter === 'hitl' ? 'border-foreground/40' : 'border-border'"
          @click="setStatusFilter('hitl')"
        >
          <p class="text-[11.5px] text-muted-foreground">近 7 天调用</p>
          <p class="mt-1 font-mono text-2xl font-bold tracking-tight tabular-nums">
            {{ summary.calls_7d.toLocaleString() }}
          </p>
          <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
            含审批拦截 {{ summary.hitl_enabled }} 个 · {{ summary.tokens_7d.toLocaleString() }} tok
          </p>
        </button>
      </div>

      <!-- Main Split Workspace -->
      <div class="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <!-- Left 4-col Agent List -->
        <div class="flex flex-col space-y-3 lg:col-span-4">
          <div class="space-y-2 rounded-2xl border border-border bg-card p-3">
            <div class="relative">
              <Search
                class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                v-model="searchQuery"
                placeholder="搜索名称、标签或模型..."
                class="h-8 pl-8 text-xs"
              />
            </div>

            <div class="flex flex-wrap items-center gap-1">
              <button
                v-for="pill in [
                  { id: 'all', label: '全部' },
                  { id: 'active', label: '已发布' },
                  { id: 'draft', label: '草稿' },
                  { id: 'disabled', label: '已停用' },
                ] as const"
                :key="pill.id"
                type="button"
                class="cursor-pointer rounded-full px-2.5 py-1 text-[11px] transition-colors"
                :class="
                  statusFilter === pill.id
                    ? 'bg-primary font-medium text-primary-foreground'
                    : 'bg-surface-pill text-muted-foreground hover:text-foreground'
                "
                @click="setStatusFilter(pill.id)"
              >
                {{ pill.label }}
              </button>
            </div>

            <Select :model-value="categoryFilter" @update:model-value="handleCategoryChange">
              <SelectTrigger class="h-8 text-xs">
                <SelectValue placeholder="全部分类" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="ALL_CATEGORY" class="text-xs">全部分类</SelectItem>
                <SelectItem v-for="cat in categoryOptions" :key="cat" :value="cat" class="text-xs">
                  {{ cat }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div class="max-h-[680px] space-y-2 overflow-y-auto pr-0.5">
            <div
              v-if="manageQuery.isLoading.value && !agents.length"
              class="flex items-center justify-center gap-2 rounded-2xl border border-border bg-card py-12 text-xs text-muted-foreground"
            >
              <Loader2 class="size-4 animate-spin" />
              正在加载智能体列表...
            </div>
            <div
              v-else-if="!filteredAgents.length"
              class="rounded-2xl border border-dashed border-border bg-surface-subtle py-12 text-center text-xs text-muted-foreground"
            >
              暂无符合筛选条件的智能体
            </div>

            <div
              v-for="ag in filteredAgents"
              :key="ag.id"
              class="group cursor-pointer rounded-2xl border p-3.5 transition-colors"
              :class="
                selectedAgentId === ag.id
                  ? 'border-foreground/45 bg-card shadow-xs'
                  : 'border-border bg-card hover:bg-surface-subtle'
              "
              @click="selectAgent(ag)"
            >
              <div class="flex items-start justify-between gap-2">
                <div class="flex min-w-0 items-start gap-2.5">
                  <div
                    class="flex size-8 shrink-0 items-center justify-center rounded-xl border border-border bg-surface-subtle"
                  >
                    <component :is="resolveAgentIcon(ag.icon)" class="size-4 text-foreground" />
                  </div>
                  <div class="min-w-0">
                    <div class="flex flex-wrap items-center gap-1.5">
                      <span
                        class="size-1.5 shrink-0 rounded-full"
                        :class="resolveAgentColorDot(ag.color)"
                      />
                      <span class="truncate text-[13px] font-semibold text-foreground">
                        {{ ag.name }}
                      </span>
                      <span
                        v-if="ag.is_default"
                        class="rounded-full bg-primary px-1.5 py-0 text-[10px] font-medium text-primary-foreground"
                      >
                        默认
                      </span>
                    </div>
                    <p class="mt-0.5 truncate text-[11px] text-muted-foreground">
                      {{ ag.role_label || ag.description || '未填写角色定位' }}
                    </p>
                  </div>
                </div>

                <DropdownMenu>
                  <DropdownMenuTrigger as-child>
                    <Button
                      variant="ghost"
                      size="icon-xs"
                      class="shrink-0 text-muted-foreground"
                      aria-label="更多操作"
                      @click.stop
                    >
                      <MoreHorizontal class="size-3.5" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" class="w-40">
                    <DropdownMenuItem
                      class="cursor-pointer gap-2 text-xs"
                      @select="handleClone(ag)"
                    >
                      <Copy class="size-3.5" />
                      克隆副本
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      class="cursor-pointer gap-2 text-xs"
                      @select="handleExport(ag)"
                    >
                      <Download class="size-3.5" />
                      导出 JSON
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      class="cursor-pointer gap-2 text-xs"
                      :disabled="!canSetDefault(ag)"
                      @select="handleSetDefault(ag)"
                    >
                      <Star class="size-3.5" />
                      设为默认
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      class="cursor-pointer gap-2 text-xs"
                      :disabled="ag.is_default && ag.status === 'active'"
                      @select="handleToggleStatus(ag)"
                    >
                      <PowerOff v-if="ag.status === 'active'" class="size-3.5" />
                      <Power v-else class="size-3.5" />
                      {{ ag.status === 'active' ? '停用' : '启用' }}
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      class="cursor-pointer gap-2 text-xs text-destructive focus:text-destructive"
                      :disabled="ag.is_default"
                      @select="askDelete(ag)"
                    >
                      <Trash2 class="size-3.5" />
                      删除
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>

              <div class="mt-2.5 flex flex-wrap items-center gap-1.5 text-[10.5px]">
                <span
                  class="rounded-full px-2 py-0 font-medium"
                  :class="resolveAgentStatusMeta(ag.status).badgeClass"
                >
                  {{ resolveAgentStatusMeta(ag.status).label }}
                </span>
                <span
                  class="rounded-full bg-surface-pill px-1.5 py-0 font-mono text-muted-foreground"
                >
                  v{{ ag.current_version ?? 1 }}
                </span>
                <span
                  class="max-w-[140px] truncate rounded-full bg-surface-pill px-2 py-0 font-mono text-muted-foreground"
                  :title="ag.model"
                >
                  {{ ag.model || '默认模型' }}
                </span>
              </div>

              <div
                class="mt-2 flex items-center justify-between border-t border-border/60 pt-2 text-[10.5px] text-muted-foreground tabular-nums"
              >
                <span class="flex items-center gap-2">
                  <span>{{ ag.kb_ids.length }} 库</span>
                  <span>{{ (ag.tools?.length ?? 0) + ag.mcp_ids.length }} 能力</span>
                  <span>{{ resolveAgentVisibilityLabel(ag.visibility) }}</span>
                </span>
                <span class="font-mono">{{ ag.calls_7d ?? 0 }} 次/7天</span>
              </div>
            </div>
          </div>
        </div>

        <!-- Right 8-col Editor Panel -->
        <div class="lg:col-span-8">
          <div
            v-if="!selectedAgent"
            class="flex min-h-[420px] flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-surface-subtle p-8 text-center"
          >
            <Sparkles class="mb-2 size-6 text-muted-foreground" />
            <p class="text-sm font-semibold text-foreground">请选择或新建智能体</p>
            <p class="mt-1 text-xs text-muted-foreground">
              从左侧选择智能体进行编排，或使用顶部「从模板新建」快速起步。
            </p>
          </div>

          <div v-else class="overflow-hidden rounded-2xl border border-border bg-card">
            <!-- Editor Top Bar -->
            <div
              class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4"
            >
              <div class="flex min-w-0 items-center gap-2.5">
                <div
                  class="flex size-9 shrink-0 items-center justify-center rounded-xl border border-border bg-surface-subtle"
                >
                  <component :is="resolveAgentIcon(draft.icon)" class="size-4 text-foreground" />
                </div>
                <div class="min-w-0">
                  <div class="flex flex-wrap items-center gap-2">
                    <h2 class="truncate text-sm font-semibold text-foreground">
                      {{ draft.name || selectedAgent.name }}
                    </h2>
                    <span
                      class="rounded-full px-2 py-0.5 text-[10px] font-medium"
                      :class="resolveAgentStatusMeta(selectedAgent.status).badgeClass"
                    >
                      {{ resolveAgentStatusMeta(selectedAgent.status).label }}
                    </span>
                    <span
                      class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10px] text-muted-foreground"
                    >
                      v{{ selectedAgent.current_version ?? 1 }}
                    </span>
                    <span
                      v-if="isDirty"
                      class="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300"
                    >
                      未保存变更
                    </span>
                  </div>
                  <p class="mt-0.5 font-mono text-[10.5px] text-muted-foreground">
                    agent:{{ selectedAgent.id }}
                  </p>
                </div>
              </div>

              <div class="flex flex-wrap items-center gap-1.5">
                <Button
                  variant="outline"
                  size="xs"
                  class="h-7 rounded-full text-xs"
                  @click="openPlayground"
                >
                  <Play class="size-3" />
                  调试试跑
                </Button>
                <Button
                  variant="outline"
                  size="xs"
                  class="h-7 rounded-full text-xs"
                  @click="openDetail('versions')"
                >
                  <History class="size-3" />
                  版本与观测
                </Button>
                <Button
                  variant="outline"
                  size="xs"
                  class="h-7 rounded-full text-xs"
                  :disabled="savingDraft || !isDirty"
                  @click="handleSaveDraft"
                >
                  <Loader2 v-if="savingDraft" class="size-3 animate-spin" />
                  <Save v-else class="size-3" />
                  保存草稿
                </Button>
                <Button
                  size="xs"
                  class="h-7 rounded-full text-xs"
                  :disabled="publishing"
                  @click="openPublishDialog"
                >
                  <Rocket class="size-3" />
                  保存并发布
                </Button>
              </div>
            </div>

            <!-- 4 Orchestration Tabs -->
            <Tabs :model-value="activeTab" class="p-5" @update:model-value="setEditorTab">
              <TabsList class="mb-4 grid w-full grid-cols-4 bg-surface-pill">
                <TabsTrigger value="basic" class="text-xs">基础与人设</TabsTrigger>
                <TabsTrigger value="knowledge" class="text-xs">
                  知识与检索 ({{ draft.kb_ids.length }})
                </TabsTrigger>
                <TabsTrigger value="tools" class="text-xs">
                  工具与审批 ({{ draft.tools.length + draft.mcp_ids.length }})
                </TabsTrigger>
                <TabsTrigger value="publish" class="text-xs">发布与权限</TabsTrigger>
              </TabsList>

              <!-- Tab 1: Basic & Persona -->
              <TabsContent value="basic" class="space-y-4">
                <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div class="space-y-1.5">
                    <Label for="agent-name-input" class="text-xs">名称</Label>
                    <Input
                      id="agent-name-input"
                      v-model="draft.name"
                      placeholder="例如：制度合规问答助手"
                      class="h-9 text-xs"
                    />
                  </div>
                  <div class="space-y-1.5">
                    <Label for="agent-category-input" class="text-xs">分类</Label>
                    <ComboboxInput
                      v-model="draft.category"
                      input-id="agent-category-input"
                      :options="categoryOptions"
                      placeholder="选择或输入分类"
                      input-class="h-9 text-xs"
                    />
                  </div>
                </div>

                <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div class="space-y-1.5">
                    <Label for="agent-role-input" class="text-xs">角色标签</Label>
                    <Input
                      id="agent-role-input"
                      v-model="draft.role_label"
                      placeholder="例如：HR 政策顾问"
                      class="h-9 text-xs"
                    />
                  </div>
                  <div class="space-y-1.5">
                    <Label for="agent-desc-input" class="text-xs">简介说明</Label>
                    <Input
                      id="agent-desc-input"
                      v-model="draft.description"
                      placeholder="面向成员展示的使用场景说明"
                      class="h-9 text-xs"
                    />
                  </div>
                </div>

                <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div class="space-y-1.5">
                    <Label class="text-xs text-muted-foreground">图标</Label>
                    <div class="grid grid-cols-6 gap-1.5">
                      <button
                        v-for="item in AGENT_ICON_OPTIONS"
                        :key="item.key"
                        type="button"
                        :title="item.label"
                        :aria-label="item.label"
                        class="flex h-8 cursor-pointer items-center justify-center rounded-lg border transition-colors"
                        :class="
                          draft.icon === item.key
                            ? 'border-foreground bg-accent text-foreground'
                            : 'border-border bg-background text-muted-foreground hover:text-foreground'
                        "
                        @click="selectIcon(item.key)"
                      >
                        <component :is="item.component" class="size-3.5" />
                      </button>
                    </div>
                  </div>
                  <div class="space-y-1.5">
                    <Label class="text-xs text-muted-foreground">微色点</Label>
                    <div class="flex flex-wrap items-center gap-2 pt-1">
                      <button
                        v-for="item in AGENT_COLOR_OPTIONS"
                        :key="item.key"
                        type="button"
                        :title="item.label"
                        :aria-label="item.label"
                        class="flex size-7 cursor-pointer items-center justify-center rounded-full border transition-colors"
                        :class="
                          draft.color === item.key
                            ? 'border-foreground bg-accent'
                            : 'border-transparent hover:border-border'
                        "
                        @click="selectColor(item.key)"
                      >
                        <span class="size-3 rounded-full" :class="item.dotClass" />
                      </button>
                    </div>
                  </div>
                </div>

                <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div class="col-span-2 space-y-1.5">
                    <Label for="agent-model-input" class="text-xs">主模型</Label>
                    <ComboboxInput
                      v-model="draft.model"
                      input-id="agent-model-input"
                      :options="modelOptions"
                      placeholder="留空沿用系统默认"
                      mono
                      input-class="h-9 text-xs"
                    />
                  </div>
                  <div class="space-y-1.5">
                    <Label for="agent-temp-input" class="text-xs">温度 (0–2)</Label>
                    <Input
                      id="agent-temp-input"
                      v-model.number="draft.temperature"
                      type="number"
                      step="0.1"
                      min="0"
                      max="2"
                      class="h-9 font-mono text-xs tabular-nums"
                    />
                  </div>
                  <div class="space-y-1.5">
                    <Label for="agent-rounds-input" class="text-xs">最大步数</Label>
                    <Input
                      id="agent-rounds-input"
                      v-model.number="draft.max_rounds"
                      type="number"
                      min="1"
                      max="15"
                      class="h-9 font-mono text-xs tabular-nums"
                    />
                  </div>
                </div>

                <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div class="space-y-1.5">
                    <Label for="agent-max-tokens-input" class="text-xs"
                      >最大输出 Tokens（可选）</Label
                    >
                    <Input
                      id="agent-max-tokens-input"
                      v-model="draft.max_tokens"
                      type="number"
                      min="64"
                      placeholder="留空沿用全局默认"
                      class="h-9 font-mono text-xs tabular-nums"
                    />
                  </div>
                  <div
                    class="flex items-center justify-between rounded-xl border border-border/80 bg-surface-subtle px-3.5 py-2.5"
                  >
                    <div>
                      <Label for="agent-strict-citation" class="text-xs font-medium">
                        严格引用护栏
                      </Label>
                      <p class="text-[11px] text-muted-foreground">
                        强制模型标注来源并拒答未命中切片的问题
                      </p>
                    </div>
                    <Switch id="agent-strict-citation" v-model="draft.strict_citation" />
                  </div>
                </div>

                <div class="space-y-1.5">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <Label for="agent-system-prompt" class="text-xs"
                      >系统提示词（System Prompt）</Label
                    >
                    <Button
                      variant="outline"
                      size="xs"
                      class="h-6 rounded-full text-[11px]"
                      @click="openPromptImport"
                    >
                      <Sparkles class="size-3" />
                      从提示词库导入
                    </Button>
                  </div>
                  <Textarea
                    id="agent-system-prompt"
                    v-model="draft.system_prompt"
                    rows="7"
                    placeholder="定义智能体的角色边界、回答结构、引用要求与拒答准则..."
                    class="font-mono text-xs leading-relaxed"
                  />
                </div>

                <div class="space-y-1.5">
                  <Label for="agent-welcome-input" class="text-xs">开场白（可选）</Label>
                  <Input
                    id="agent-welcome-input"
                    v-model="draft.welcome_message"
                    placeholder="在智能问答空状态与调试沙盒中展示给成员的欢迎语"
                    class="h-9 text-xs"
                  />
                </div>

                <div class="space-y-2">
                  <div class="flex items-center justify-between">
                    <Label class="text-xs">推荐追问 / 快捷开场（最多 6 条）</Label>
                    <span class="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                      {{ draft.starter_prompts.length }} / 6
                    </span>
                  </div>
                  <div class="flex gap-2">
                    <Input
                      v-model="newStarterPrompt"
                      placeholder="输入快捷示例问题后点击添加..."
                      class="h-8 text-xs"
                      :disabled="draft.starter_prompts.length >= 6"
                      @keydown.enter.prevent="addStarterPrompt"
                    />
                    <Button
                      variant="outline"
                      size="sm"
                      class="h-8 shrink-0 rounded-full text-xs"
                      :disabled="!newStarterPrompt.trim() || draft.starter_prompts.length >= 6"
                      @click="addStarterPrompt"
                    >
                      添加
                    </Button>
                  </div>
                  <div v-if="draft.starter_prompts.length" class="flex flex-wrap gap-1.5">
                    <span
                      v-for="(item, idx) in draft.starter_prompts"
                      :key="idx"
                      class="inline-flex items-center gap-1 rounded-full border border-border bg-surface-pill px-2.5 py-1 text-[11px]"
                    >
                      <span class="max-w-[260px] truncate">{{ item }}</span>
                      <button
                        type="button"
                        class="cursor-pointer text-muted-foreground hover:text-foreground"
                        aria-label="删除快捷问题"
                        @click="removeStarterPrompt(idx)"
                      >
                        <X class="size-3" />
                      </button>
                    </span>
                  </div>
                </div>
              </TabsContent>

              <!-- Tab 2: Knowledge & Retrieval -->
              <TabsContent value="knowledge" class="space-y-5">
                <div class="space-y-2">
                  <div class="flex items-center justify-between">
                    <Label class="flex items-center gap-1.5 text-xs font-medium">
                      <Database class="size-3.5 text-muted-foreground" />
                      绑定知识库（运行时与当前成员 ACL 取交集）
                    </Label>
                    <span class="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                      已绑定 {{ draft.kb_ids.length }} 个
                    </span>
                  </div>
                  <div
                    v-if="!knowledgeBases.length"
                    class="rounded-xl border border-dashed border-border bg-surface-subtle py-8 text-center text-xs text-muted-foreground"
                  >
                    暂无可选知识库，请先前往「知识库存储」创建。
                  </div>
                  <div v-else class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    <label
                      v-for="kb in knowledgeBases"
                      :key="kb.id"
                      class="flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 transition-colors"
                      :class="
                        draft.kb_ids.includes(kb.id)
                          ? 'border-foreground/45 bg-surface-subtle'
                          : 'border-border bg-background hover:bg-surface-subtle/60'
                      "
                    >
                      <Checkbox
                        :model-value="draft.kb_ids.includes(kb.id)"
                        class="mt-0.5"
                        @update:model-value="toggleKb(kb.id)"
                      />
                      <div class="min-w-0 flex-1">
                        <div class="flex items-center justify-between gap-2">
                          <span class="truncate text-xs font-medium text-foreground">
                            {{ kb.name }}
                          </span>
                          <span
                            class="shrink-0 font-mono text-[10px] text-muted-foreground tabular-nums"
                          >
                            {{ kb.doc_count }} 篇
                          </span>
                        </div>
                        <p class="mt-0.5 truncate text-[11px] text-muted-foreground">
                          {{ kb.description || '无描述' }}
                        </p>
                      </div>
                    </label>
                  </div>
                </div>

                <div class="space-y-4 rounded-xl border border-border bg-surface-subtle p-4">
                  <div class="space-y-1.5">
                    <Label class="text-xs">检索模式</Label>
                    <div
                      class="grid grid-cols-3 gap-1 rounded-full border border-border bg-background p-0.5"
                    >
                      <button
                        v-for="opt in [
                          { id: 'hybrid', label: '混合检索 (推荐)' },
                          { id: 'vector', label: '纯向量检索' },
                          { id: 'keyword', label: 'BM25 全文' },
                        ] as const"
                        :key="opt.id"
                        type="button"
                        class="cursor-pointer rounded-full px-2 py-1.5 text-[11.5px] transition-colors"
                        :class="
                          draft.retrieval_mode === opt.id
                            ? 'bg-primary font-medium text-primary-foreground'
                            : 'text-muted-foreground hover:text-foreground'
                        "
                        @click="setRetrievalMode(opt.id)"
                      >
                        {{ opt.label }}
                      </button>
                    </div>
                  </div>

                  <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div class="space-y-1.5">
                      <Label for="agent-topk-input" class="text-xs">Top-K (1–20)</Label>
                      <Input
                        id="agent-topk-input"
                        v-model.number="draft.top_k"
                        type="number"
                        min="1"
                        max="20"
                        class="h-8 bg-background font-mono text-xs tabular-nums"
                      />
                    </div>
                    <div class="space-y-1.5">
                      <Label for="agent-vec-weight" class="text-xs">向量权重 α</Label>
                      <Input
                        id="agent-vec-weight"
                        v-model.number="draft.vector_weight"
                        type="number"
                        step="0.05"
                        min="0"
                        max="1"
                        class="h-8 bg-background font-mono text-xs tabular-nums"
                      />
                    </div>
                    <div class="space-y-1.5">
                      <Label for="agent-rrf-k" class="text-xs">RRF k</Label>
                      <Input
                        id="agent-rrf-k"
                        v-model.number="draft.rrf_k"
                        type="number"
                        min="1"
                        max="200"
                        class="h-8 bg-background font-mono text-xs tabular-nums"
                      />
                    </div>
                    <div class="space-y-1.5">
                      <Label for="agent-score-thresh" class="text-xs">最低得分阈值</Label>
                      <Input
                        id="agent-score-thresh"
                        v-model.number="draft.score_threshold"
                        type="number"
                        step="0.05"
                        min="0"
                        max="1"
                        class="h-8 bg-background font-mono text-xs tabular-nums"
                      />
                    </div>
                  </div>

                  <div
                    class="flex flex-wrap items-center justify-between gap-3 border-t border-border/70 pt-3"
                  >
                    <div class="flex items-center gap-2.5">
                      <Switch id="agent-use-rerank" v-model="draft.use_rerank" />
                      <Label for="agent-use-rerank" class="text-xs">启用 Rerank 重排</Label>
                    </div>
                    <Input
                      v-model="draft.rerank_model"
                      :disabled="!draft.use_rerank"
                      placeholder="重排模型（留空沿用全局）"
                      class="h-8 max-w-xs bg-background font-mono text-xs"
                    />
                  </div>
                </div>
              </TabsContent>

              <!-- Tab 3: Tools & HITL -->
              <TabsContent value="tools" class="space-y-5">
                <div class="space-y-2.5">
                  <div class="flex items-center justify-between">
                    <Label class="flex items-center gap-1.5 text-xs font-medium">
                      <Wrench class="size-3.5 text-muted-foreground" />
                      内置工具（受系统设置全局开关硬上限约束）
                    </Label>
                    <button
                      type="button"
                      class="inline-flex cursor-pointer items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                      @click="goSettings"
                    >
                      前往系统设置
                      <ExternalLink class="size-3" />
                    </button>
                  </div>

                  <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    <div
                      v-for="tool in builtinTools"
                      :key="tool.id"
                      class="rounded-xl border p-3 transition-colors"
                      :class="
                        draft.tools.includes(tool.id)
                          ? 'border-foreground/40 bg-surface-subtle'
                          : 'border-border bg-background'
                      "
                    >
                      <div class="flex items-start justify-between gap-2">
                        <label class="flex min-w-0 cursor-pointer items-start gap-2">
                          <Checkbox
                            :model-value="draft.tools.includes(tool.id)"
                            class="mt-0.5"
                            @update:model-value="toggleBuiltinTool(tool.id)"
                          />
                          <div class="min-w-0">
                            <div class="flex flex-wrap items-center gap-1.5">
                              <span class="text-xs font-medium text-foreground">{{
                                tool.name
                              }}</span>
                              <span class="font-mono text-[10px] text-muted-foreground">
                                {{ tool.id }}
                              </span>
                            </div>
                            <p class="mt-0.5 text-[11px] leading-relaxed text-muted-foreground">
                              {{ tool.description }}
                            </p>
                          </div>
                        </label>
                      </div>

                      <div
                        class="mt-2.5 flex items-center justify-between border-t border-border/60 pt-2"
                      >
                        <span
                          v-if="!tool.globally_enabled"
                          class="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300"
                        >
                          <Lock class="size-2.5" />
                          全局已关闭
                        </span>
                        <span v-else class="text-[10.5px] text-muted-foreground">
                          {{ draft.hitl_tools.includes(tool.id) ? '执行前需人工审批' : '自动执行' }}
                        </span>

                        <div class="flex items-center gap-1.5">
                          <Label class="text-[10.5px] text-muted-foreground">HITL</Label>
                          <Switch
                            :model-value="draft.hitl_tools.includes(tool.id)"
                            :disabled="!draft.tools.includes(tool.id)"
                            @update:model-value="toggleHitlTool(tool.id)"
                          />
                        </div>
                      </div>
                    </div>
                  </div>
                </div>

                <!-- MCP Connectors -->
                <div class="space-y-2.5 border-t border-border pt-4">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <Label class="flex items-center gap-1.5 text-xs font-medium">
                      <ShieldAlert class="size-3.5 text-muted-foreground" />
                      MCP 连接器与工具级审批
                    </Label>
                    <div class="relative w-52">
                      <Search
                        class="pointer-events-none absolute top-1/2 left-2.5 size-3 -translate-y-1/2 text-muted-foreground"
                      />
                      <Input
                        v-model="toolSearch"
                        placeholder="搜索 MCP 工具..."
                        class="h-7 pl-7 text-[11px]"
                      />
                    </div>
                  </div>

                  <div
                    v-if="meta?.workspace_hitl_enforced"
                    class="rounded-xl border border-amber-500/35 bg-amber-500/5 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-300"
                  >
                    当前工作空间已开启强制审批策略（workspace HITL
                    enforced），高危工具不可关闭审批。
                  </div>

                  <div
                    v-if="!mcpServers.length"
                    class="rounded-xl border border-dashed border-border bg-surface-subtle py-6 text-center text-xs text-muted-foreground"
                  >
                    暂无可用 MCP 连接器
                  </div>

                  <div v-else class="space-y-2.5">
                    <div
                      v-for="srv in mcpServers"
                      :key="srv.id"
                      class="rounded-xl border p-3"
                      :class="
                        draft.mcp_ids.includes(srv.id)
                          ? 'border-foreground/40 bg-surface-subtle'
                          : 'border-border bg-background'
                      "
                    >
                      <div class="flex items-center justify-between gap-2">
                        <label class="flex cursor-pointer items-center gap-2">
                          <Checkbox
                            :model-value="draft.mcp_ids.includes(srv.id)"
                            @update:model-value="toggleMcpServer(srv.id)"
                          />
                          <span class="text-xs font-semibold text-foreground">{{ srv.name }}</span>
                          <span
                            class="rounded-full bg-surface-pill px-2 py-0 text-[10px] text-muted-foreground"
                          >
                            {{ srv.transport }}
                          </span>
                          <span
                            v-if="!srv.enabled"
                            class="rounded-full bg-muted px-2 py-0 text-[10px] text-muted-foreground"
                          >
                            已停用
                          </span>
                        </label>
                        <span class="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                          {{ visibleMcpTools(srv).length }} 个工具
                        </span>
                      </div>

                      <div
                        v-if="draft.mcp_ids.includes(srv.id) && visibleMcpTools(srv).length"
                        class="mt-2.5 grid grid-cols-1 gap-1.5 border-t border-border/60 pt-2.5 sm:grid-cols-2"
                      >
                        <div
                          v-for="t in visibleMcpTools(srv)"
                          :key="t.name"
                          class="flex items-center justify-between gap-2 rounded-lg border border-border/70 bg-background px-2.5 py-1.5"
                        >
                          <div class="min-w-0">
                            <p class="truncate font-mono text-[11px] text-foreground">
                              {{ t.name }}
                            </p>
                            <p
                              v-if="t.description"
                              class="truncate text-[10px] text-muted-foreground"
                            >
                              {{ t.description }}
                            </p>
                          </div>
                          <span
                            v-if="isMcpToolForcedHitl(srv, t.name)"
                            class="inline-flex shrink-0 items-center gap-1 rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[9.5px] text-amber-700 dark:text-amber-300"
                          >
                            <Lock class="size-2.5" />
                            锁定审批
                          </span>
                          <div v-else class="flex shrink-0 items-center gap-1.5">
                            <span class="text-[10px] text-muted-foreground">审批</span>
                            <Switch
                              :model-value="draft.hitl_tools.includes(t.name)"
                              @update:model-value="toggleHitlTool(t.name)"
                            />
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </TabsContent>

              <!-- Tab 4: Publish & ACL -->
              <TabsContent value="publish" class="space-y-5">
                <div class="space-y-2">
                  <Label class="text-xs font-medium">可见范围与访问控制（ACL）</Label>
                  <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                    <button
                      v-for="opt in AGENT_VISIBILITY_OPTIONS"
                      :key="opt.key"
                      type="button"
                      class="cursor-pointer rounded-xl border p-3 text-left transition-colors"
                      :class="
                        draft.visibility === opt.key
                          ? 'border-foreground bg-surface-subtle'
                          : 'border-border bg-background hover:bg-surface-subtle/60'
                      "
                      @click="setVisibility(opt.key)"
                    >
                      <p class="text-xs font-semibold text-foreground">{{ opt.label }}</p>
                      <p class="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                        {{ opt.description }}
                      </p>
                    </button>
                  </div>

                  <div
                    v-if="draft.visibility === 'department'"
                    class="space-y-2.5 rounded-xl border border-border bg-surface-subtle p-3.5"
                  >
                    <Label class="text-[11.5px] text-muted-foreground">允许访问的部门</Label>
                    <div class="flex flex-wrap gap-1.5">
                      <button
                        v-for="dept in departmentOptions"
                        :key="dept"
                        type="button"
                        class="cursor-pointer rounded-full border px-2.5 py-1 text-[11px] transition-colors"
                        :class="
                          draft.allowed_departments.includes(dept)
                            ? 'border-primary bg-primary text-primary-foreground'
                            : 'border-border bg-background text-muted-foreground hover:text-foreground'
                        "
                        @click="toggleDepartment(dept)"
                      >
                        {{ dept }}
                      </button>
                    </div>
                    <div class="flex gap-2">
                      <Input
                        v-model="newDept"
                        placeholder="添加自定义部门名称..."
                        class="h-8 bg-background text-xs"
                        @keydown.enter.prevent="addCustomDepartment"
                      />
                      <Button
                        variant="outline"
                        size="sm"
                        class="h-8 rounded-full text-xs"
                        @click="addCustomDepartment"
                      >
                        添加
                      </Button>
                    </div>
                  </div>
                </div>

                <!-- Governance & Default Agent -->
                <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div class="rounded-xl border border-border bg-surface-subtle p-3.5">
                    <div class="flex items-center justify-between gap-2">
                      <div>
                        <p class="text-xs font-semibold text-foreground">空间默认智能体</p>
                        <p class="mt-0.5 text-[11px] text-muted-foreground">
                          默认智能体须保持「已发布」且「全员公开」，不可直接删除或停用。
                        </p>
                      </div>
                      <span
                        v-if="selectedAgent.is_default"
                        class="shrink-0 rounded-full bg-primary px-2 py-0.5 text-[10px] font-medium text-primary-foreground"
                      >
                        当前默认
                      </span>
                    </div>
                    <Button
                      v-if="!selectedAgent.is_default"
                      variant="outline"
                      size="xs"
                      class="mt-3 rounded-full text-xs"
                      :disabled="!canSetDefault(selectedAgent)"
                      @click="handleSetDefault(selectedAgent)"
                    >
                      <Star class="size-3" />
                      设为默认智能体
                    </Button>
                  </div>

                  <div class="rounded-xl border border-border bg-surface-subtle p-3.5">
                    <div class="flex items-center justify-between gap-2">
                      <div>
                        <p class="text-xs font-semibold text-foreground">运行状态</p>
                        <p class="mt-0.5 text-[11px] text-muted-foreground">
                          停用后将从对话选择器与 OpenAI 兼容 /models 列表中移除。
                        </p>
                      </div>
                      <span
                        class="rounded-full px-2 py-0.5 text-[10px] font-medium"
                        :class="resolveAgentStatusMeta(selectedAgent.status).badgeClass"
                      >
                        {{ resolveAgentStatusMeta(selectedAgent.status).label }}
                      </span>
                    </div>
                    <Button
                      variant="outline"
                      size="xs"
                      class="mt-3 rounded-full text-xs"
                      :disabled="selectedAgent.is_default && selectedAgent.status === 'active'"
                      @click="handleToggleStatus(selectedAgent)"
                    >
                      <PowerOff v-if="selectedAgent.status === 'active'" class="size-3" />
                      <Power v-else class="size-3" />
                      {{ selectedAgent.status === 'active' ? '停用此智能体' : '启用并上线' }}
                    </Button>
                  </div>
                </div>

                <!-- Tags -->
                <div class="space-y-2">
                  <Label class="text-xs">标签</Label>
                  <div class="flex gap-2">
                    <Input
                      v-model="newTag"
                      placeholder="添加标签（如：法务、RAG、对外）..."
                      class="h-8 text-xs"
                      @keydown.enter.prevent="addTag"
                    />
                    <Button
                      variant="outline"
                      size="sm"
                      class="h-8 rounded-full text-xs"
                      @click="addTag"
                    >
                      添加
                    </Button>
                  </div>
                  <div v-if="draft.tags.length" class="flex flex-wrap gap-1.5">
                    <span
                      v-for="tag in draft.tags"
                      :key="tag"
                      class="inline-flex items-center gap-1 rounded-full border border-border bg-surface-pill px-2.5 py-0.5 text-[11px]"
                    >
                      {{ tag }}
                      <button
                        type="button"
                        class="cursor-pointer text-muted-foreground hover:text-foreground"
                        aria-label="移除标签"
                        @click="removeTag(tag)"
                      >
                        <X class="size-3" />
                      </button>
                    </span>
                  </div>
                </div>

                <!-- API Model ID & Deep links -->
                <div class="rounded-xl border border-border bg-surface-subtle p-3.5">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p class="text-xs font-semibold text-foreground">OpenAI 兼容模型标识</p>
                      <p class="mt-0.5 font-mono text-[11.5px] text-muted-foreground">
                        agent:{{ selectedAgent.id }}
                      </p>
                    </div>
                    <Button
                      variant="outline"
                      size="xs"
                      class="rounded-full text-xs"
                      @click="copyModelId"
                    >
                      <Check v-if="copiedModelId" class="size-3 text-emerald-600" />
                      <Copy v-else class="size-3" />
                      复制
                    </Button>
                  </div>
                  <div
                    class="mt-3 flex flex-wrap items-center gap-2 border-t border-border/60 pt-2.5"
                  >
                    <Button
                      variant="ghost"
                      size="xs"
                      class="rounded-full text-[11px]"
                      @click="goLogsForSelected"
                    >
                      <ExternalLink class="size-3" />
                      查看运行追踪
                    </Button>
                    <Button
                      variant="ghost"
                      size="xs"
                      class="rounded-full text-[11px]"
                      @click="goEvalsForSelected"
                    >
                      <ExternalLink class="size-3" />
                      发起 A/B 评测
                    </Button>
                  </div>
                </div>
              </TabsContent>
            </Tabs>
          </div>
        </div>
      </div>
    </div>

    <!-- Create / Template / Import Dialog -->
    <AgentCreateTemplateDialog
      v-model:open="createDialogOpen"
      :templates="meta?.templates ?? []"
      :default-model="meta?.default_model ?? ''"
      :initial-tab="createDialogTab"
      @created="handleAgentCreated"
    />

    <!-- Prompt Hub Import Dialog -->
    <AgentPromptImportDialog v-model:open="promptImportOpen" @imported="handlePromptImported" />

    <!-- Live SSE Playground Sheet -->
    <AgentPlaygroundSheet
      v-model:open="playgroundOpen"
      :agent="selectedAgent"
      :draft-override="buildPayloadFromDraft()"
      :is-dirty="isDirty"
    />

    <!-- Version History / Metrics / API Sheet -->
    <AgentDetailSheet
      v-model:open="detailOpen"
      :agent="selectedAgent"
      :initial-tab="detailInitialTab"
      @rolled-back="handleRolledBack"
    />

    <!-- Publish Note Dialog -->
    <Dialog v-model:open="publishDialogOpen">
      <DialogContent class="sm:max-w-md">
        <DialogHeader>
          <DialogTitle class="text-sm font-semibold">发布新版本快照</DialogTitle>
          <DialogDescription class="text-xs">
            将保存当前编辑内容并发布为新的线上版本（v{{
              (selectedAgent?.current_version ?? 0) + 1
            }}）。
          </DialogDescription>
        </DialogHeader>
        <div class="space-y-1.5 py-2">
          <Label for="publish-note-input" class="text-xs">版本变更说明（可选）</Label>
          <Textarea
            id="publish-note-input"
            v-model="publishNote"
            rows="3"
            placeholder="例如：优化制度引用护栏并绑定 HR 知识库..."
            class="text-xs"
          />
        </div>
        <DialogFooter>
          <Button
            variant="outline"
            size="sm"
            class="rounded-full text-xs"
            :disabled="publishing"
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
            确认发布
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- Delete Confirm Dialog -->
    <ConfirmDialog
      :open="Boolean(deleteTarget)"
      title="删除智能体"
      :message="`确定永久删除「${deleteTarget?.name ?? ''}」吗？\n历史对话与追踪记录将保留，仅解除绑定关联。`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @cancel="cancelDelete"
      @confirm="confirmDelete"
    />
  </div>
</template>
