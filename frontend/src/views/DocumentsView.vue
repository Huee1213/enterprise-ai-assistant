<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  AlertTriangle,
  Archive,
  ArrowRightLeft,
  Database,
  Download,
  Eye,
  FileText,
  FlaskConical,
  FolderOpen,
  HardDrive,
  MoreHorizontal,
  Pencil,
  Plus,
  RefreshCw,
  RotateCw,
  Scissors,
  Search,
  Settings2,
  SlidersHorizontal,
  Trash2,
  Upload,
  Users,
} from '@lucide/vue'
import {
  batchActionDocuments,
  deleteDocument,
  fetchDocumentBlob,
  updateDocument,
} from '@/api/documents'
import {
  cleanupOrphanFiles,
  deleteKnowledgeBase,
  getKbBindings,
  reindexKnowledgeBase,
  retryDocument,
  testRetrievalDetailed,
  updateKnowledgeBase,
} from '@/api/knowledge'
import {
  useDocumentsQuery,
  useInvalidateDocuments,
  useInvalidateKnowledgeBases,
  useInvalidateKnowledgeSummary,
  useInvalidateStorageDiagnostics,
  useKnowledgeBasesQuery,
  useKnowledgeSummaryQuery,
  useStorageDiagnosticsQuery,
} from '@/queries/documents'
import { useAuthStore } from '@/stores/auth'
import { formatFileSize, formatRelativeTime } from '@/utils/format'
import { extractFilesFromDataTransfer } from '@/utils/upload'
import type { DocumentInfo, KbBindings, KnowledgeBase, RetrievalHit } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import DocumentDetailSheet from '@/components/knowledge/DocumentDetailSheet.vue'
import DocumentUploadDialog from '@/components/knowledge/DocumentUploadDialog.vue'
import KbMembersDialog from '@/components/knowledge/KbMembersDialog.vue'
import KnowledgeBaseFormDialog from '@/components/knowledge/KnowledgeBaseFormDialog.vue'
import RetrieveToEvalDialog from '@/components/knowledge/RetrieveToEvalDialog.vue'
import {
  chunkStrategyLabel,
  docStatusMeta,
  fileExt,
  indexHealthMeta,
  isProcessingStatus,
  sourceTypeLabel,
  splitHighlightParts,
  visibilityLabel,
} from '@/components/knowledge/kbMeta'
import { Badge } from '@/components/ui/badge'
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
import { Progress } from '@/components/ui/progress'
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

const ALL_VALUE = '__all__'

const router = useRouter()
const auth = useAuthStore()

const canManageKb = computed(() => auth.hasPermission('knowledge.manage'))
const canUpload = computed(() => auth.hasPermission('knowledge.upload'))
const canDelete = computed(() => auth.hasPermission('knowledge.delete'))
const canDownload = computed(() => auth.hasPermission('knowledge.download'))
const canManageEvals = computed(() => auth.hasPermission('evals.manage'))

const activeTab = ref<'docs' | 'playground' | 'health'>('docs')
const kbFilterMode = ref<'active' | 'all' | 'archived'>('active')
const kbSearch = ref('')
const selectedKbId = ref('')

// Document table filters
const searchDoc = ref('')
const statusFilter = ref(ALL_VALUE)
const formatFilter = ref(ALL_VALUE)
const sortOption = ref('created_at:desc')
const selectedDocIds = ref<string[]>([])
const tableDragging = ref(false)

const docQueryParams = computed(() => {
  const [sort_by, sort_order] = sortOption.value.split(':')
  return {
    kb_id: selectedKbId.value || undefined,
    q: searchDoc.value.trim() || undefined,
    status: statusFilter.value === ALL_VALUE ? undefined : statusFilter.value,
    content_type: formatFilter.value === ALL_VALUE ? undefined : formatFilter.value,
    sort_by: sort_by || 'created_at',
    sort_order: (sort_order === 'asc' ? 'asc' : 'desc') as 'asc' | 'desc',
  }
})

const kbQuery = useKnowledgeBasesQuery(true, true, true)
const summaryQuery = useKnowledgeSummaryQuery(true)
const docsQuery = useDocumentsQuery(
  computed(() => Boolean(selectedKbId.value) || (kbQuery.data.value?.length ?? 0) === 0),
  docQueryParams,
)
const diagQuery = useStorageDiagnosticsQuery(
  computed(() => canManageKb.value && activeTab.value === 'health'),
)

const invalidateKbs = useInvalidateKnowledgeBases()
const invalidateDocs = useInvalidateDocuments()
const invalidateSummary = useInvalidateKnowledgeSummary()
const invalidateDiag = useInvalidateStorageDiagnostics()

// Dialogs & sheets
const kbFormOpen = ref(false)
const editingKb = ref<KnowledgeBase | null>(null)
const membersOpen = ref(false)
const membersKb = ref<KnowledgeBase | null>(null)
const uploadOpen = ref(false)
const uploadInitialTab = ref<'upload' | 'text'>('upload')
const uploadInitialFiles = ref<File[]>([])
const detailOpen = ref(false)
const detailDoc = ref<DocumentInfo | null>(null)
const detailInitialChunk = ref<number | null>(null)
const moveDialogOpen = ref(false)
const moveTargetKbId = ref('')
const evalDialogOpen = ref(false)

const deleteTarget = ref<{
  kind: 'kb' | 'doc' | 'batch_docs' | 'orphans'
  id?: string
  name: string
  force?: boolean
  extraNote?: string
} | null>(null)
const deleting = ref(false)

// Retrieval playground state
const playgroundQuery = ref('')
const playgroundKbIds = ref<string[]>([])
const playgroundMode = ref<'hybrid' | 'vector' | 'keyword'>('hybrid')
const playgroundTopK = ref(6)
const playgroundVecWeight = ref(1.0)
const playgroundLexWeight = ref(1.0)
const playgroundThreshold = ref(0)
const playgroundUseRerank = ref(true)
const playgroundHistory = ref<string[]>([])
const playgroundLatencyMs = ref<number | null>(null)
const playgroundActualMode = ref('hybrid')
const playgroundRan = ref(false)
const testing = ref(false)
const hits = ref<RetrievalHit[]>([])

let pollTimer: ReturnType<typeof setInterval> | null = null

const allKnowledgeBases = computed(() => kbQuery.data.value ?? [])
const visibleKnowledgeBases = computed(() => {
  const kw = kbSearch.value.trim().toLowerCase()
  return allKnowledgeBases.value.filter((kb) => {
    if (kbFilterMode.value === 'active' && kb.is_archived) return false
    if (kbFilterMode.value === 'archived' && !kb.is_archived) return false
    if (kw) {
      const hay = [kb.name, kb.description, ...(kb.tags ?? []), ...(kb.allowed_departments ?? [])]
        .join(' ')
        .toLowerCase()
      if (!hay.includes(kw)) return false
    }
    return true
  })
})

const selectedKb = computed(
  () => allKnowledgeBases.value.find((k) => k.id === selectedKbId.value) ?? null,
)
const moveTargetOptions = computed(() =>
  allKnowledgeBases.value.filter((k) => k.id !== selectedKbId.value && !k.is_archived),
)
const docs = computed(() => docsQuery.data.value ?? [])
const summary = computed(() => summaryQuery.data.value ?? null)
const diagnostics = computed(() => diagQuery.data.value ?? null)

const hasProcessingDocs = computed(() => docs.value.some((d) => isProcessingStatus(d.status)))
const allVisibleSelected = computed(
  () => docs.value.length > 0 && docs.value.every((d) => selectedDocIds.value.includes(d.id)),
)
const showHealthBanner = computed(() => {
  if (!summary.value) return false
  return !summary.value.embedding_status.ready || summary.value.drifted_kb_count > 0
})

async function refreshAll() {
  await Promise.all([
    invalidateKbs(),
    invalidateDocs(),
    invalidateSummary(),
    canManageKb.value && activeTab.value === 'health' ? invalidateDiag() : Promise.resolve(),
  ])
}

function stopDocPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

watch(
  hasProcessingDocs,
  (active) => {
    if (active && !pollTimer) {
      pollTimer = setInterval(() => {
        void invalidateDocs()
        void invalidateKbs()
        void invalidateSummary()
      }, 2500)
    } else if (!active) {
      stopDocPolling()
    }
  },
  { immediate: true },
)

onUnmounted(() => {
  stopDocPolling()
})

watch(
  allKnowledgeBases,
  (list) => {
    if (!list.length) {
      selectedKbId.value = ''
      playgroundKbIds.value = []
      return
    }
    if (!selectedKbId.value || !list.some((k) => k.id === selectedKbId.value)) {
      const firstActive = list.find((k) => !k.is_archived) ?? list[0]!
      selectedKbId.value = firstActive.id
    }
    if (!playgroundKbIds.value.length && selectedKbId.value) {
      playgroundKbIds.value = [selectedKbId.value]
    }
  },
  { immediate: true },
)

watch(selectedKbId, () => {
  selectedDocIds.value = []
})

function selectKb(id: string) {
  selectedKbId.value = id
}

function setKbFilterMode(mode: 'active' | 'all' | 'archived') {
  kbFilterMode.value = mode
}

function openCreateKb() {
  editingKb.value = null
  kbFormOpen.value = true
}

function openEditKb(kb: KnowledgeBase) {
  editingKb.value = kb
  kbFormOpen.value = true
}

function openKbMembers(kb: KnowledgeBase) {
  membersKb.value = kb
  membersOpen.value = true
}

async function onKbSaved(kb: KnowledgeBase) {
  selectedKbId.value = kb.id
  await refreshAll()
}

function openUploadDialog(tab: 'upload' | 'text' = 'upload', files: File[] = []) {
  if (!selectedKbId.value) {
    toast.info('请先创建并选择知识库')
    return
  }
  uploadInitialTab.value = tab
  uploadInitialFiles.value = files
  uploadOpen.value = true
}

async function onDocumentsUploaded() {
  await refreshAll()
}

async function handleTableDrop(ev: DragEvent) {
  ev.preventDefault()
  tableDragging.value = false
  if (!canUpload.value || !ev.dataTransfer) return
  const files = await extractFilesFromDataTransfer(ev.dataTransfer)
  if (files.length) {
    openUploadDialog('upload', files)
  }
}

function handleTableDragOver(ev: DragEvent) {
  if (!canUpload.value) return
  ev.preventDefault()
  tableDragging.value = true
}

function handleTableDragLeave() {
  tableDragging.value = false
}

function openDocDetail(doc: DocumentInfo, chunkIndex: number | null = null) {
  detailDoc.value = doc
  detailInitialChunk.value = chunkIndex
  detailOpen.value = true
}

function locateHitChunk(hit: RetrievalHit) {
  const existing = docs.value.find((d) => d.id === hit.doc_id)
  if (existing) {
    openDocDetail(existing, hit.chunk_index)
    return
  }
  openDocDetail(
    {
      id: hit.doc_id,
      kb_id: hit.kb_id,
      kb_name: hit.kb_name,
      filename: hit.source,
      size: 0,
      content_type: fileExt(hit.source).toLowerCase(),
      status: 'ready',
      uploaded_at: '',
      chunk_count: 0,
    },
    hit.chunk_index,
  )
}

async function toggleKbArchive(kb: KnowledgeBase) {
  try {
    const next = !kb.is_archived
    await updateKnowledgeBase(kb.id, { is_archived: next })
    await refreshAll()
    toast.success(next ? `已归档知识库「${kb.name}」` : `已恢复知识库「${kb.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '操作失败')
  }
}

async function triggerKbReindex(kb: KnowledgeBase, mode: 'reembed' | 'rechunk') {
  try {
    await reindexKnowledgeBase(kb.id, { mode, preserve_manual_chunks: true })
    await refreshAll()
    toast.success(
      mode === 'rechunk'
        ? `已提交「${kb.name}」重新切分任务（可在异步任务中心追踪）`
        : `已提交「${kb.name}」重算向量任务`,
    )
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '触发重索引失败')
  }
}

async function askDeleteKb(kb: KnowledgeBase) {
  let bindings: KbBindings | null = null
  try {
    bindings = await getKbBindings(kb.id)
  } catch {
    bindings = null
  }
  const count = bindings?.total_bindings ?? 0
  const noteParts: string[] = []
  if (bindings?.agents.length) noteParts.push(`${bindings.agents.length} 个智能体`)
  if (bindings?.api_keys.length) noteParts.push(`${bindings.api_keys.length} 个 API 密钥`)
  if (bindings?.eval_datasets.length) noteParts.push(`${bindings.eval_datasets.length} 个评测集`)
  deleteTarget.value = {
    kind: 'kb',
    id: kb.id,
    name: kb.name,
    force: count > 0,
    extraNote:
      count > 0
        ? `当前被 ${noteParts.join('、')} 绑定引用。确认删除将自动解绑相关引用并清空库内全部文档与切片。`
        : '删除后库内全部文档与切片将被永久清理。',
  }
}

function askDeleteDoc(doc: DocumentInfo) {
  deleteTarget.value = { kind: 'doc', id: doc.id, name: doc.filename }
}

function askBatchDelete() {
  if (!selectedDocIds.value.length) return
  deleteTarget.value = {
    kind: 'batch_docs',
    name: `选中的 ${selectedDocIds.value.length} 篇文档`,
  }
}

function askCleanupOrphans() {
  const cnt = diagnostics.value?.orphan_count ?? 0
  const bytes = diagnostics.value?.orphan_total_bytes ?? 0
  if (!cnt) return
  deleteTarget.value = {
    kind: 'orphans',
    name: `${cnt} 个孤儿磁盘文件（${formatFileSize(bytes)}）`,
    extraNote: '仅删除未被数据库记录引用的磁盘残留文件，不会影响正常知识库文档。',
  }
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  const target = deleteTarget.value
  if (!target || deleting.value) return
  deleting.value = true
  try {
    if (target.kind === 'kb' && target.id) {
      await deleteKnowledgeBase(target.id, Boolean(target.force))
      if (selectedKbId.value === target.id) selectedKbId.value = ''
      playgroundKbIds.value = playgroundKbIds.value.filter((kid) => kid !== target.id)
      toast.success('已删除知识库')
    } else if (target.kind === 'doc' && target.id) {
      await deleteDocument(target.id)
      selectedDocIds.value = selectedDocIds.value.filter((id) => id !== target.id)
      toast.success('已删除文档')
    } else if (target.kind === 'batch_docs') {
      const res = await batchActionDocuments({ ids: selectedDocIds.value, action: 'delete' })
      selectedDocIds.value = []
      toast.success(`已批量删除 ${res.affected} 篇文档`)
    } else if (target.kind === 'orphans') {
      const res = await cleanupOrphanFiles()
      toast.success(
        `已清理 ${res.deleted_count} 个孤儿文件，释放 ${formatFileSize(res.freed_bytes)}`,
      )
    }
    deleteTarget.value = null
    await refreshAll()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '执行删除失败')
  } finally {
    deleting.value = false
  }
}

async function toggleDocEnabled(doc: DocumentInfo, val: unknown) {
  const next = Boolean(val)
  try {
    await updateDocument(doc.id, { is_enabled: next })
    await Promise.all([invalidateDocs(), invalidateKbs(), invalidateSummary()])
    toast.success(next ? `已启用「${doc.filename}」` : `已停用「${doc.filename}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新状态失败')
  }
}

async function handleRetryDoc(doc: DocumentInfo) {
  try {
    await retryDocument(doc.id)
    await refreshAll()
    toast.success(`已重新提交解析：${doc.filename}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重试失败')
  }
}

async function handleDownloadDoc(doc: DocumentInfo) {
  try {
    const blob = await fetchDocumentBlob(doc.id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = doc.filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '下载失败')
  }
}

function toggleSelectAll(val: unknown) {
  if (val) {
    selectedDocIds.value = docs.value.map((d) => d.id)
  } else {
    selectedDocIds.value = []
  }
}

function toggleDocSelection(docId: string, val: unknown) {
  if (val) {
    if (!selectedDocIds.value.includes(docId)) {
      selectedDocIds.value = [...selectedDocIds.value, docId]
    }
  } else {
    selectedDocIds.value = selectedDocIds.value.filter((id) => id !== docId)
  }
}

function clearDocSelection() {
  selectedDocIds.value = []
}

async function runBatchAction(action: 'enable' | 'disable' | 'retry') {
  if (!selectedDocIds.value.length) return
  try {
    const res = await batchActionDocuments({ ids: selectedDocIds.value, action })
    selectedDocIds.value = []
    await refreshAll()
    const label = action === 'enable' ? '启用' : action === 'disable' ? '停用' : '重试解析'
    toast.success(`批量${label}完成（影响 ${res.affected} 篇）`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量操作失败')
  }
}

function openMoveDialog() {
  if (!moveTargetOptions.value.length) {
    toast.info('暂无其他可用目标知识库')
    return
  }
  moveTargetKbId.value = moveTargetOptions.value[0]?.id ?? ''
  moveDialogOpen.value = true
}

function closeMoveDialog() {
  moveDialogOpen.value = false
}

async function confirmMoveDocs() {
  if (!selectedDocIds.value.length || !moveTargetKbId.value) return
  try {
    const res = await batchActionDocuments({
      ids: selectedDocIds.value,
      action: 'move',
      target_kb_id: moveTargetKbId.value,
    })
    selectedDocIds.value = []
    moveDialogOpen.value = false
    await refreshAll()
    toast.success(`已移动 ${res.affected} 篇文档至目标知识库`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '跨库移动失败')
  }
}

function handleStatusFilterChange(val: unknown) {
  statusFilter.value = typeof val === 'string' ? val : ALL_VALUE
}

function handleFormatFilterChange(val: unknown) {
  formatFilter.value = typeof val === 'string' ? val : ALL_VALUE
}

function handleSortChange(val: unknown) {
  sortOption.value = typeof val === 'string' ? val : 'created_at:desc'
}

function handleMoveTargetChange(val: unknown) {
  moveTargetKbId.value = typeof val === 'string' ? val : ''
}

function clickKpiDocs(filterStatus: string) {
  activeTab.value = 'docs'
  statusFilter.value = filterStatus
}

function goHealthTab() {
  activeTab.value = 'health'
}

function goModelsSettings() {
  void router.push({ path: '/settings', query: { tab: 'models' } })
}

// Playground actions
function togglePlaygroundKb(kbId: string) {
  if (playgroundKbIds.value.includes(kbId)) {
    playgroundKbIds.value = playgroundKbIds.value.filter((id) => id !== kbId)
  } else {
    playgroundKbIds.value = [...playgroundKbIds.value, kbId]
  }
}

function setPlaygroundMode(mode: 'hybrid' | 'vector' | 'keyword') {
  playgroundMode.value = mode
}

function updateTopK(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) playgroundTopK.value = vals[0]
}

function updateVecWeight(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) playgroundVecWeight.value = vals[0]
}

function updateLexWeight(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) playgroundLexWeight.value = vals[0]
}

function updateThreshold(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) playgroundThreshold.value = vals[0]
}

function applyHistoryQuery(q: string) {
  playgroundQuery.value = q
  void runTest()
}

function openEvalDialog() {
  if (!playgroundQuery.value.trim()) return
  evalDialogOpen.value = true
}

function quotaUsagePct(kb: KnowledgeBase): number {
  if (!kb.storage_quota_mb || kb.storage_quota_mb <= 0) return 0
  return Math.min(100, Math.round((kb.storage_bytes / (kb.storage_quota_mb * 1024 * 1024)) * 100))
}

async function runTest() {
  const q = playgroundQuery.value.trim()
  if (!q || testing.value) return
  testing.value = true
  try {
    const targetIds = playgroundKbIds.value.length
      ? playgroundKbIds.value
      : selectedKbId.value
        ? [selectedKbId.value]
        : undefined
    const res = await testRetrievalDetailed({
      query: q,
      kb_ids: targetIds,
      mode: playgroundMode.value,
      top_k: playgroundTopK.value,
      use_rerank: playgroundUseRerank.value,
      score_threshold: playgroundThreshold.value,
      rrf_vector_weight: playgroundVecWeight.value,
      rrf_keyword_weight: playgroundLexWeight.value,
    })
    hits.value = res.hits
    playgroundLatencyMs.value = res.latencyMs
    playgroundActualMode.value = res.mode
    playgroundRan.value = true
    playgroundHistory.value = [q, ...playgroundHistory.value.filter((item) => item !== q)].slice(
      0,
      5,
    )
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '召回测试失败')
  } finally {
    testing.value = false
  }
}

const kbDeleteMessage = computed(() => {
  if (!deleteTarget.value) return ''
  const base = `确定删除「${deleteTarget.value.name}」？`
  return deleteTarget.value.extraNote ? `${base} ${deleteTarget.value.extraNote}` : base
})

const deleteConfirmTitle = computed(() => {
  const k = deleteTarget.value?.kind
  if (k === 'kb') return deleteTarget.value?.force ? '确认强制删除知识库' : '删除知识库'
  if (k === 'batch_docs') return '批量删除文档'
  if (k === 'orphans') return '清理孤儿磁盘文件'
  return '删除文档'
})
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <!-- Header -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">知识库存储</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            多知识库隔离治理、文档与切片生命周期、存储健康诊断与检索调优工坊
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Button
            variant="ghost"
            size="icon-sm"
            class="rounded-full"
            aria-label="刷新数据"
            title="刷新数据"
            @click="refreshAll"
          >
            <RefreshCw class="size-3.5" />
          </Button>
          <Button
            v-if="canManageKb"
            variant="outline"
            size="sm"
            class="rounded-full px-3.5 text-xs"
            @click="openCreateKb"
          >
            <Plus class="size-3.5" />
            新建知识库
          </Button>
          <Button
            v-if="canUpload"
            size="sm"
            class="rounded-full px-4 text-xs"
            @click="openUploadDialog('upload')"
          >
            <Upload class="size-3.5" />
            导入文档
          </Button>
        </div>
      </div>

      <!-- Embedding Readiness / Model Drift Banner -->
      <div
        v-if="showHealthBanner && summary"
        class="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/35 bg-amber-500/5 px-4 py-3 text-xs text-amber-800 dark:text-amber-300"
      >
        <div class="flex items-start gap-2.5">
          <AlertTriangle class="mt-0.5 size-4 shrink-0" />
          <div>
            <p v-if="!summary.embedding_status.ready" class="font-medium">
              嵌入引擎当前未就绪，新上传文档仅构建全文索引（暂不生成向量）
            </p>
            <p v-else class="font-medium">
              检测到
              {{ summary.drifted_kb_count }} 个知识库与当前全局嵌入模型不一致或存在未向量化切片
            </p>
            <p class="mt-0.5 text-[11px] opacity-85">
              当前配置模型：<code>{{ summary.current_embedding_model || '未配置' }}</code>
            </p>
          </div>
        </div>
        <div class="flex items-center gap-2">
          <Button
            v-if="!summary.embedding_status.ready"
            variant="outline"
            size="sm"
            class="h-7 rounded-full border-amber-500/40 bg-card px-3 text-[11px]"
            @click="goModelsSettings"
          >
            <Settings2 class="size-3" />
            前往配置
          </Button>
          <Button
            v-else-if="canManageKb"
            variant="outline"
            size="sm"
            class="h-7 rounded-full border-amber-500/40 bg-card px-3 text-[11px]"
            @click="goHealthTab"
          >
            查看索引健康
          </Button>
        </div>
      </div>

      <!-- KPI Cards -->
      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          @click="setKbFilterMode('active')"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span>知识库总数</span>
            <Database class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
            {{ summary?.total_kbs ?? allKnowledgeBases.length }}
          </p>
          <p class="mt-1 text-[11px] tabular-nums text-muted-foreground">
            活跃 {{ summary?.active_kbs ?? 0 }} · 归档 {{ summary?.archived_kbs ?? 0 }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          @click="clickKpiDocs(summary?.failed_docs ? 'failed' : ALL_VALUE)"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span>托管文档</span>
            <FileText class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
            {{ summary?.total_docs ?? 0 }}
          </p>
          <p class="mt-1 text-[11px] tabular-nums text-muted-foreground">
            就绪 {{ summary?.ready_docs ?? 0 }} · 处理中 {{ summary?.processing_docs ?? 0 }} ·
            <span :class="(summary?.failed_docs ?? 0) > 0 ? 'text-destructive' : ''">
              失败 {{ summary?.failed_docs ?? 0 }}
            </span>
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          @click="goHealthTab"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span>切片与向量覆盖率</span>
            <Activity class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
            {{ summary?.total_chunks ?? 0 }}
          </p>
          <p class="mt-1 text-[11px] tabular-nums text-muted-foreground">
            向量覆盖 {{ summary?.vector_coverage_pct ?? 0 }}%（{{ summary?.vectorized_chunks ?? 0 }}
            片）
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          @click="goHealthTab"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span>存储占用</span>
            <HardDrive class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
            {{ formatFileSize(summary?.total_storage_bytes ?? 0) }}
          </p>
          <p class="mt-1 text-[11px] tabular-nums text-muted-foreground">
            {{ summary?.storage_backend || 'local' }} · 可用
            {{ formatFileSize(summary?.disk_free_bytes ?? 0) }}
          </p>
        </button>
      </div>

      <!-- KB Toolbar & Cards -->
      <div class="space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-1.5">
            <button
              v-for="opt in [
                { id: 'active', label: '活跃知识库' },
                { id: 'all', label: '全部' },
                { id: 'archived', label: '已归档' },
              ]"
              :key="opt.id"
              type="button"
              class="cursor-pointer rounded-full border px-3 py-1 text-[11.5px] transition-colors"
              :class="
                kbFilterMode === opt.id
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border text-muted-foreground hover:text-foreground'
              "
              @click="setKbFilterMode(opt.id as 'active' | 'all' | 'archived')"
            >
              {{ opt.label }}
            </button>
          </div>
          <div class="relative w-full sm:w-56">
            <Search
              class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
            />
            <Input v-model="kbSearch" placeholder="筛选知识库..." class="h-8 pl-8 text-xs" />
          </div>
        </div>

        <TransitionGroup name="list" tag="div" class="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          <div
            v-for="kb in visibleKnowledgeBases"
            :key="kb.id"
            role="button"
            tabindex="0"
            class="group cursor-pointer rounded-2xl border p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xs"
            :class="
              selectedKbId === kb.id
                ? 'border-foreground/50 bg-surface-subtle'
                : 'border-border bg-card hover:bg-surface-subtle'
            "
            @click="selectKb(kb.id)"
            @keydown.enter="selectKb(kb.id)"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="flex min-w-0 items-center gap-2">
                <span
                  class="size-2 shrink-0 rounded-full"
                  :class="indexHealthMeta(kb.index_health).dotClass"
                  :title="indexHealthMeta(kb.index_health).label"
                />
                <span class="truncate text-sm font-semibold">{{ kb.name }}</span>
              </div>
              <div class="flex shrink-0 items-center gap-1">
                <span
                  class="rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
                >
                  {{ visibilityLabel(kb.visibility) }}
                </span>
                <span
                  v-if="kb.is_archived"
                  class="rounded-full bg-muted px-2 py-0.5 text-[10px] text-muted-foreground"
                >
                  已归档
                </span>
                <DropdownMenu v-if="canManageKb">
                  <DropdownMenuTrigger as-child>
                    <button
                      type="button"
                      class="rounded p-1 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                      aria-label="知识库操作菜单"
                      @click.stop
                    >
                      <MoreHorizontal class="size-3.5" />
                    </button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" class="w-40">
                    <DropdownMenuItem class="text-xs" @click.stop="openEditKb(kb)">
                      <Pencil class="size-3.5" />
                      编辑配置
                    </DropdownMenuItem>
                    <DropdownMenuItem class="text-xs" @click.stop="openKbMembers(kb)">
                      <Users class="size-3.5" />
                      成员权限
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem class="text-xs" @click.stop="triggerKbReindex(kb, 'reembed')">
                      <RefreshCw class="size-3.5" />
                      重算向量
                    </DropdownMenuItem>
                    <DropdownMenuItem class="text-xs" @click.stop="triggerKbReindex(kb, 'rechunk')">
                      <Scissors class="size-3.5" />
                      重新切分
                    </DropdownMenuItem>
                    <DropdownMenuItem class="text-xs" @click.stop="toggleKbArchive(kb)">
                      <Archive class="size-3.5" />
                      {{ kb.is_archived ? '恢复活跃' : '归档知识库' }}
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      class="text-xs text-destructive focus:text-destructive"
                      @click.stop="askDeleteKb(kb)"
                    >
                      <Trash2 class="size-3.5" />
                      删除知识库
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
            </div>

            <p class="mt-1.5 line-clamp-2 min-h-[2rem] text-xs text-muted-foreground">
              {{ kb.description || '暂无描述说明' }}
            </p>

            <div
              v-if="kb.visibility === 'department' && kb.allowed_departments?.length"
              class="mt-2 flex flex-wrap gap-1"
            >
              <Badge
                v-for="dept in kb.allowed_departments.slice(0, 3)"
                :key="dept"
                variant="outline"
                class="rounded-full px-1.5 py-0 text-[9.5px]"
              >
                {{ dept }}
              </Badge>
            </div>

            <div class="mt-3 space-y-1.5">
              <div
                class="flex items-center justify-between text-[11px] tabular-nums text-muted-foreground"
              >
                <span>
                  {{ kb.doc_count }} 文档 · {{ kb.chunk_count }} 切片 ·
                  {{ formatFileSize(kb.storage_bytes) }}
                </span>
                <span
                  v-if="kb.bound_agent_count + kb.bound_api_key_count > 0"
                  class="font-mono text-[10px]"
                  :title="`绑定 ${kb.bound_agent_count} 智能体 / ${kb.bound_api_key_count} 密钥`"
                >
                  绑定 {{ kb.bound_agent_count + kb.bound_api_key_count }}
                </span>
              </div>
              <Progress v-if="kb.storage_quota_mb" :model-value="quotaUsagePct(kb)" class="h-1" />
            </div>
          </div>
        </TransitionGroup>

        <div
          v-if="!visibleKnowledgeBases.length"
          class="rounded-2xl border border-dashed border-border py-10 text-center text-xs text-muted-foreground"
        >
          未找到符合条件的知识库
        </div>
      </div>

      <!-- Main Tabs -->
      <Tabs v-model="activeTab">
        <TabsList>
          <TabsTrigger value="docs" class="text-xs">文档列表</TabsTrigger>
          <TabsTrigger value="playground" class="text-xs">召回测试工坊</TabsTrigger>
          <TabsTrigger v-if="canManageKb" value="health" class="text-xs"
            >存储与索引健康</TabsTrigger
          >
        </TabsList>

        <!-- Tab 1: Documents List -->
        <TabsContent value="docs" class="mt-4 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex flex-1 flex-wrap items-center gap-2">
              <div class="relative min-w-[200px] flex-1 sm:max-w-xs">
                <Search
                  class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
                />
                <Input
                  v-model="searchDoc"
                  placeholder="搜索文件名、标签或 Hash..."
                  class="h-9 pl-8 text-xs"
                />
              </div>
              <Select :model-value="statusFilter" @update:model-value="handleStatusFilterChange">
                <SelectTrigger class="h-9 w-28 text-xs">
                  <SelectValue placeholder="全部状态" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="ALL_VALUE">全部状态</SelectItem>
                  <SelectItem value="ready">已就绪</SelectItem>
                  <SelectItem value="processing">处理中</SelectItem>
                  <SelectItem value="failed">解析失败</SelectItem>
                </SelectContent>
              </Select>
              <Select :model-value="formatFilter" @update:model-value="handleFormatFilterChange">
                <SelectTrigger class="h-9 w-28 text-xs">
                  <SelectValue placeholder="全部格式" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="ALL_VALUE">全部格式</SelectItem>
                  <SelectItem value="pdf">PDF</SelectItem>
                  <SelectItem value="docx">DOCX</SelectItem>
                  <SelectItem value="md">Markdown</SelectItem>
                  <SelectItem value="txt">TXT</SelectItem>
                  <SelectItem value="xlsx">XLSX</SelectItem>
                  <SelectItem value="pptx">PPTX</SelectItem>
                  <SelectItem value="csv">CSV</SelectItem>
                </SelectContent>
              </Select>
              <Select :model-value="sortOption" @update:model-value="handleSortChange">
                <SelectTrigger class="h-9 w-36 text-xs">
                  <SelectValue placeholder="排序方式" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="created_at:desc">最新上传</SelectItem>
                  <SelectItem value="updated_at:desc">最近更新</SelectItem>
                  <SelectItem value="size:desc">体积从大到小</SelectItem>
                  <SelectItem value="chunk_count:desc">切片数最多</SelectItem>
                  <SelectItem value="filename:asc">文件名 A-Z</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <Button
              v-if="canUpload"
              variant="outline"
              size="sm"
              class="h-9 rounded-full px-3.5 text-xs"
              @click="openUploadDialog('text')"
            >
              <Plus class="size-3.5" />
              在线录入文本
            </Button>
          </div>

          <!-- Batch Action Bar -->
          <div
            v-if="selectedDocIds.length"
            class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-foreground/20 bg-surface-subtle px-4 py-2 text-xs"
          >
            <span class="font-medium tabular-nums">已选择 {{ selectedDocIds.length }} 篇文档</span>
            <div class="flex flex-wrap items-center gap-1.5">
              <Button
                v-if="canUpload"
                variant="outline"
                size="sm"
                class="h-7 rounded-full text-xs"
                @click="runBatchAction('enable')"
              >
                批量启用
              </Button>
              <Button
                v-if="canUpload"
                variant="outline"
                size="sm"
                class="h-7 rounded-full text-xs"
                @click="runBatchAction('disable')"
              >
                批量停用
              </Button>
              <Button
                v-if="canUpload"
                variant="outline"
                size="sm"
                class="h-7 rounded-full text-xs"
                @click="runBatchAction('retry')"
              >
                <RotateCw class="size-3" />
                重试解析
              </Button>
              <Button
                v-if="canUpload"
                variant="outline"
                size="sm"
                class="h-7 rounded-full text-xs"
                @click="openMoveDialog"
              >
                <ArrowRightLeft class="size-3" />
                移动至库
              </Button>
              <Button
                v-if="canDelete"
                variant="outline"
                size="sm"
                class="h-7 rounded-full text-xs text-destructive hover:text-destructive"
                @click="askBatchDelete"
              >
                <Trash2 class="size-3" />
                批量删除
              </Button>
              <Button
                variant="ghost"
                size="sm"
                class="h-7 rounded-full text-xs"
                @click="clearDocSelection"
              >
                取消
              </Button>
            </div>
          </div>

          <!-- Table with drag-drop zone -->
          <div
            class="overflow-hidden rounded-2xl border bg-card transition-colors"
            :class="tableDragging ? 'border-foreground ring-2 ring-foreground/15' : 'border-border'"
            @dragover="handleTableDragOver"
            @dragleave="handleTableDragLeave"
            @drop="handleTableDrop"
          >
            <div class="overflow-x-auto">
              <table class="w-full text-left text-[13px]">
                <thead
                  class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
                >
                  <tr>
                    <th class="w-10 px-4 py-3">
                      <Checkbox
                        :model-value="allVisibleSelected"
                        aria-label="全选文档"
                        @update:model-value="toggleSelectAll"
                      />
                    </th>
                    <th class="px-3 py-3">文档名称</th>
                    <th class="px-3 py-3">格式 / 大小</th>
                    <th class="px-3 py-3">切片 / Token</th>
                    <th class="px-3 py-3">状态</th>
                    <th class="px-3 py-3">参与检索</th>
                    <th class="px-4 py-3 text-right">更新时间 / 操作</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-border/70">
                  <tr
                    v-for="d in docs"
                    :key="d.id"
                    class="transition-colors duration-150 hover:bg-surface-subtle"
                  >
                    <td class="px-4 py-3">
                      <Checkbox
                        :model-value="selectedDocIds.includes(d.id)"
                        :aria-label="`选择 ${d.filename}`"
                        @update:model-value="(val) => toggleDocSelection(d.id, val)"
                      />
                    </td>
                    <td class="px-3 py-3">
                      <button
                        type="button"
                        class="flex cursor-pointer items-center gap-2 text-left font-medium hover:underline"
                        @click="openDocDetail(d)"
                      >
                        <FileText class="size-3.5 shrink-0 text-muted-foreground" />
                        <span class="max-w-[240px] truncate">{{ d.filename }}</span>
                        <span
                          class="rounded bg-surface-pill px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                        >
                          v{{ d.version ?? 1 }}
                        </span>
                      </button>
                      <div
                        class="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10.5px] text-muted-foreground"
                      >
                        <span>{{ sourceTypeLabel(d.source_type) }}</span>
                        <span
                          v-for="t in (d.tags ?? []).slice(0, 2)"
                          :key="t"
                          class="rounded-full bg-secondary px-1.5 py-0 text-[9.5px]"
                        >
                          {{ t }}
                        </span>
                      </div>
                    </td>
                    <td class="px-3 py-3 text-xs tabular-nums text-muted-foreground">
                      {{ fileExt(d.filename) }} · {{ formatFileSize(d.size) }}
                    </td>
                    <td class="px-3 py-3 font-mono text-xs tabular-nums">
                      <span>{{ d.chunk_count }}</span>
                      <span v-if="d.token_count" class="ml-1 text-[10.5px] text-muted-foreground">
                        / {{ d.token_count }}t
                      </span>
                    </td>
                    <td class="px-3 py-3">
                      <span
                        class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                        :class="docStatusMeta(d.status).badgeClass"
                      >
                        {{ docStatusMeta(d.status).label }}
                      </span>
                      <div v-if="isProcessingStatus(d.status)" class="mt-1 w-24">
                        <Progress :model-value="d.progress ?? 0" class="h-1" />
                      </div>
                      <p
                        v-if="d.status === 'failed' && d.error_message"
                        class="mt-1 max-w-[200px] truncate text-[10.5px] text-destructive"
                        :title="d.error_message"
                      >
                        {{ d.error_message }}
                      </p>
                    </td>
                    <td class="px-3 py-3">
                      <Switch
                        :model-value="d.is_enabled !== false"
                        :disabled="!canUpload"
                        @update:model-value="(val) => toggleDocEnabled(d, val)"
                      />
                    </td>
                    <td class="px-4 py-3 text-right">
                      <div class="inline-flex items-center gap-1">
                        <span class="mr-1 text-[11.5px] tabular-nums text-muted-foreground">
                          {{ formatRelativeTime(d.updated_at || d.uploaded_at) }}
                        </span>
                        <Button
                          variant="ghost"
                          size="icon-xs"
                          aria-label="查看详情与切片"
                          title="查看详情与切片"
                          @click="openDocDetail(d)"
                        >
                          <Eye class="size-3.5" />
                        </Button>
                        <Button
                          v-if="canDownload"
                          variant="ghost"
                          size="icon-xs"
                          aria-label="下载原文件"
                          title="下载原文件"
                          @click="handleDownloadDoc(d)"
                        >
                          <Download class="size-3.5" />
                        </Button>
                        <Button
                          v-if="canUpload && d.status === 'failed'"
                          variant="ghost"
                          size="icon-xs"
                          aria-label="重试解析"
                          title="重试解析"
                          @click="handleRetryDoc(d)"
                        >
                          <RotateCw class="size-3.5" />
                        </Button>
                        <Button
                          v-if="canDelete"
                          variant="ghost"
                          size="icon-xs"
                          class="text-muted-foreground hover:text-destructive"
                          aria-label="删除文档"
                          title="删除文档"
                          @click="askDeleteDoc(d)"
                        >
                          <Trash2 class="size-3.5" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                  <tr v-if="!docs.length">
                    <td colspan="7" class="py-12 text-center text-xs text-muted-foreground">
                      <FolderOpen class="mx-auto mb-2 size-6 opacity-40" />
                      当前筛选条件下暂无文档，可直接拖拽文件至表格区域快速导入
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </TabsContent>

        <!-- Tab 2: Enhanced Retrieval Playground -->
        <TabsContent value="playground" class="mt-4 space-y-4">
          <div class="space-y-4 rounded-2xl border border-border bg-card p-4">
            <div class="flex flex-wrap gap-2">
              <Input
                v-model="playgroundQuery"
                placeholder="输入问题测试混合检索与重排召回效果..."
                class="h-9 flex-1 text-xs"
                @keydown.enter="runTest"
              />
              <Button
                size="sm"
                class="rounded-full px-4 text-xs"
                :disabled="testing || !playgroundQuery.trim()"
                @click="runTest"
              >
                <Search class="size-3.5" />
                {{ testing ? '检索中...' : '测试召回' }}
              </Button>
              <Button
                v-if="canManageEvals && playgroundRan && hits.length"
                variant="outline"
                size="sm"
                class="rounded-full px-3.5 text-xs"
                @click="openEvalDialog"
              >
                <FlaskConical class="size-3.5" />
                沉淀至评测集
              </Button>
            </div>

            <div class="space-y-2">
              <p class="text-[11px] font-medium text-muted-foreground">
                目标知识库（支持跨库联合召回，留空默认当前选中库）
              </p>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="kb in allKnowledgeBases.filter((k) => !k.is_archived)"
                  :key="kb.id"
                  type="button"
                  class="cursor-pointer rounded-full border px-2.5 py-1 text-[11px] transition-colors"
                  :class="
                    playgroundKbIds.includes(kb.id)
                      ? 'border-foreground bg-foreground text-background'
                      : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
                  "
                  @click="togglePlaygroundKb(kb.id)"
                >
                  {{ kb.name }}
                </button>
              </div>
            </div>

            <div class="grid gap-4 border-t border-border/70 pt-3 sm:grid-cols-2 lg:grid-cols-5">
              <div class="space-y-1.5">
                <span class="flex items-center gap-1 text-[11px] text-muted-foreground">
                  <SlidersHorizontal class="size-3" />
                  检索模式
                </span>
                <div class="flex gap-1">
                  <button
                    v-for="opt in [
                      { id: 'hybrid', label: '混合' },
                      { id: 'vector', label: '向量' },
                      { id: 'keyword', label: '全文' },
                    ]"
                    :key="opt.id"
                    type="button"
                    class="flex-1 cursor-pointer rounded-full border py-1 text-[11px]"
                    :class="
                      playgroundMode === opt.id
                        ? 'border-foreground bg-foreground text-background'
                        : 'border-border text-muted-foreground hover:text-foreground'
                    "
                    @click="setPlaygroundMode(opt.id as 'hybrid' | 'vector' | 'keyword')"
                  >
                    {{ opt.label }}
                  </button>
                </div>
              </div>
              <div class="space-y-1.5">
                <div class="flex justify-between text-[11px] text-muted-foreground">
                  <span>Top-K</span>
                  <span class="font-mono tabular-nums">{{ playgroundTopK }}</span>
                </div>
                <Slider
                  :model-value="[playgroundTopK]"
                  :min="1"
                  :max="20"
                  :step="1"
                  @update:model-value="updateTopK"
                />
              </div>
              <div class="space-y-1.5">
                <div class="flex justify-between text-[11px] text-muted-foreground">
                  <span>向量权重</span>
                  <span class="font-mono tabular-nums">{{ playgroundVecWeight.toFixed(1) }}</span>
                </div>
                <Slider
                  :model-value="[playgroundVecWeight]"
                  :min="0"
                  :max="3"
                  :step="0.1"
                  @update:model-value="updateVecWeight"
                />
              </div>
              <div class="space-y-1.5">
                <div class="flex justify-between text-[11px] text-muted-foreground">
                  <span>关键词权重</span>
                  <span class="font-mono tabular-nums">{{ playgroundLexWeight.toFixed(1) }}</span>
                </div>
                <Slider
                  :model-value="[playgroundLexWeight]"
                  :min="0"
                  :max="3"
                  :step="0.1"
                  @update:model-value="updateLexWeight"
                />
              </div>
              <div class="space-y-1.5">
                <div class="flex items-center justify-between text-[11px] text-muted-foreground">
                  <span>阈值 {{ playgroundThreshold.toFixed(2) }}</span>
                  <label class="flex cursor-pointer items-center gap-1.5">
                    <span>重排</span>
                    <Switch
                      :model-value="playgroundUseRerank"
                      @update:model-value="(v) => (playgroundUseRerank = Boolean(v))"
                    />
                  </label>
                </div>
                <Slider
                  :model-value="[playgroundThreshold]"
                  :min="0"
                  :max="1"
                  :step="0.05"
                  @update:model-value="updateThreshold"
                />
              </div>
            </div>

            <div
              v-if="playgroundHistory.length"
              class="flex flex-wrap items-center gap-1.5 pt-1 text-[11px]"
            >
              <span class="text-muted-foreground">最近测试：</span>
              <button
                v-for="item in playgroundHistory"
                :key="item"
                type="button"
                class="cursor-pointer rounded-full bg-surface-pill px-2.5 py-0.5 text-muted-foreground hover:text-foreground"
                @click="applyHistoryQuery(item)"
              >
                {{ item }}
              </button>
            </div>
          </div>

          <div v-if="playgroundRan" class="space-y-3">
            <div
              class="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground"
            >
              <span class="tabular-nums">
                命中 {{ hits.length }} 条切片 · 模式 {{ playgroundActualMode }}
                <template v-if="playgroundLatencyMs !== null">
                  · 服务端耗时 {{ playgroundLatencyMs }}ms
                </template>
              </span>
            </div>

            <TransitionGroup name="list" tag="div" class="space-y-3">
              <div
                v-for="hit in hits"
                :key="`${hit.doc_id}-${hit.chunk_index}`"
                class="rounded-2xl border border-border bg-card p-4 transition-all duration-200 hover:border-foreground/25"
              >
                <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="font-semibold">
                      {{ hit.source }}
                      <span class="font-mono text-muted-foreground">#{{ hit.chunk_index }}</span>
                    </span>
                    <span
                      class="rounded-full bg-secondary px-2 py-0.5 text-[10px] text-muted-foreground"
                    >
                      {{ hit.kb_name }}
                    </span>
                    <span
                      v-if="hit.metadata?.h2 || hit.metadata?.h1"
                      class="rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
                    >
                      {{ hit.metadata?.h2 || hit.metadata?.h1 }}
                    </span>
                  </div>
                  <div
                    class="flex flex-wrap items-center gap-2 font-mono text-[10.5px] tabular-nums text-muted-foreground"
                  >
                    <span class="rounded-full bg-surface-pill px-2 py-0.5 text-foreground">
                      RRF {{ Number(hit.rrf_score ?? hit.score ?? 0).toFixed(4) }}
                    </span>
                    <span
                      >向量 {{ Number(hit.vector_score ?? hit.vec_score ?? 0).toFixed(3) }}</span
                    >
                    <span>全文 {{ Number(hit.bm25_score ?? hit.lex_score ?? 0).toFixed(2) }}</span>
                    <span v-if="hit.rerank_score !== null && hit.rerank_score !== undefined">
                      重排 {{ Number(hit.rerank_score).toFixed(3) }}
                    </span>
                    <Button
                      variant="ghost"
                      size="sm"
                      class="h-6 rounded-full px-2 text-[11px]"
                      @click="locateHitChunk(hit)"
                    >
                      定位切片
                    </Button>
                  </div>
                </div>
                <p class="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-foreground/85">
                  <template
                    v-for="(part, idx) in splitHighlightParts(hit.content, playgroundQuery)"
                    :key="idx"
                  >
                    <mark
                      v-if="part.match"
                      class="rounded bg-amber-500/20 px-0.5 text-foreground"
                      >{{ part.text }}</mark
                    >
                    <template v-else>{{ part.text }}</template>
                  </template>
                </p>
              </div>
            </TransitionGroup>

            <p
              v-if="!hits.length && !testing"
              class="rounded-2xl border border-dashed border-border py-10 text-center text-xs text-muted-foreground"
            >
              未命中相关切片，请尝试调整检索模式、降低阈值或切换目标知识库。
            </p>
          </div>
        </TabsContent>

        <!-- Tab 3: Storage & Index Health -->
        <TabsContent v-if="canManageKb" value="health" class="mt-4 space-y-5">
          <div class="grid gap-3 md:grid-cols-3">
            <div class="rounded-2xl border border-border bg-card p-4">
              <p class="text-xs text-muted-foreground">存储后端与磁盘</p>
              <p class="mt-1.5 text-lg font-semibold">
                {{ diagnostics?.storage.backend || 'local' }}
              </p>
              <p class="mt-1 font-mono text-[11px] tabular-nums text-muted-foreground">
                托管 {{ diagnostics?.storage.object_count ?? 0 }} 文件 ·
                {{ formatFileSize(diagnostics?.storage.objects_total_bytes ?? 0) }}
              </p>
              <p class="mt-0.5 font-mono text-[11px] tabular-nums text-muted-foreground">
                可用 {{ formatFileSize(diagnostics?.storage.disk_free_bytes ?? 0) }} / 总
                {{ formatFileSize(diagnostics?.storage.disk_total_bytes ?? 0) }}
              </p>
            </div>

            <div class="rounded-2xl border border-border bg-card p-4">
              <p class="text-xs text-muted-foreground">孤儿磁盘文件</p>
              <p class="mt-1.5 text-lg font-semibold tabular-nums">
                {{ diagnostics?.orphan_count ?? 0 }}
              </p>
              <p class="mt-1 text-[11px] tabular-nums text-muted-foreground">
                可释放 {{ formatFileSize(diagnostics?.orphan_total_bytes ?? 0) }}
              </p>
              <Button
                v-if="(diagnostics?.orphan_count ?? 0) > 0"
                variant="outline"
                size="sm"
                class="mt-2 h-7 rounded-full px-3 text-[11px] text-destructive hover:text-destructive"
                @click="askCleanupOrphans"
              >
                <Trash2 class="size-3" />
                清理孤儿文件
              </Button>
            </div>

            <div class="rounded-2xl border border-border bg-card p-4">
              <p class="text-xs text-muted-foreground">缺失原文件记录</p>
              <p
                class="mt-1.5 text-lg font-semibold tabular-nums"
                :class="(diagnostics?.missing_count ?? 0) > 0 ? 'text-destructive' : ''"
              >
                {{ diagnostics?.missing_count ?? 0 }}
              </p>
              <p class="mt-1 text-[11px] text-muted-foreground">数据库存在记录但磁盘缺失的原文件</p>
            </div>
          </div>

          <!-- Embedding Distribution -->
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <div class="border-b border-border bg-surface-subtle px-4 py-3 text-xs font-semibold">
              嵌入模型与维度分布
            </div>
            <table class="w-full text-left text-xs">
              <thead class="border-b border-border/70 text-[11px] text-muted-foreground">
                <tr>
                  <th class="px-4 py-2.5">模型标识</th>
                  <th class="px-4 py-2.5">向量维度</th>
                  <th class="px-4 py-2.5">切片数量</th>
                  <th class="px-4 py-2.5 text-right">一致性</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/70">
                <tr
                  v-for="row in diagnostics?.embedding_distribution ?? []"
                  :key="`${row.model}-${row.dim}`"
                >
                  <td class="px-4 py-2.5 font-mono">{{ row.model }}</td>
                  <td class="px-4 py-2.5 font-mono tabular-nums">{{ row.dim || '-' }}</td>
                  <td class="px-4 py-2.5 font-mono tabular-nums">{{ row.chunk_count }}</td>
                  <td class="px-4 py-2.5 text-right">
                    <span
                      class="rounded-full px-2 py-0.5 text-[10px]"
                      :class="
                        row.is_current
                          ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                          : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                      "
                    >
                      {{ row.is_current ? '当前模型' : '待重算' }}
                    </span>
                  </td>
                </tr>
                <tr v-if="!diagnostics?.embedding_distribution?.length">
                  <td colspan="4" class="py-6 text-center text-muted-foreground">暂无切片数据</td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- Per-KB Breakdown -->
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <div class="border-b border-border bg-surface-subtle px-4 py-3 text-xs font-semibold">
              各知识库容量配额与索引维护
            </div>
            <div class="overflow-x-auto">
              <table class="w-full text-left text-xs">
                <thead class="border-b border-border/70 text-[11px] text-muted-foreground">
                  <tr>
                    <th class="px-4 py-2.5">知识库</th>
                    <th class="px-3 py-2.5">切分策略</th>
                    <th class="px-3 py-2.5">存储 / 配额</th>
                    <th class="px-3 py-2.5">向量覆盖率</th>
                    <th class="px-3 py-2.5">健康状态</th>
                    <th class="px-4 py-2.5 text-right">维护操作</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-border/70">
                  <tr v-for="kb in diagnostics?.per_kb_breakdown ?? []" :key="kb.id">
                    <td class="px-4 py-2.5 font-medium">{{ kb.name }}</td>
                    <td class="px-3 py-2.5 text-muted-foreground">
                      {{ chunkStrategyLabel(kb.chunk_strategy) }}
                    </td>
                    <td class="px-3 py-2.5 font-mono tabular-nums">
                      {{ formatFileSize(kb.storage_bytes) }}
                      <span class="text-muted-foreground">
                        / {{ kb.storage_quota_mb ? `${kb.storage_quota_mb} MB` : '不限' }}
                      </span>
                    </td>
                    <td class="px-3 py-2.5 font-mono tabular-nums">
                      {{ kb.vector_coverage_pct }}%
                    </td>
                    <td class="px-3 py-2.5">
                      <span
                        class="rounded-full px-2 py-0.5 text-[10px]"
                        :class="indexHealthMeta(kb.index_health).badgeClass"
                      >
                        {{ indexHealthMeta(kb.index_health).label }}
                      </span>
                    </td>
                    <td class="px-4 py-2.5 text-right">
                      <div class="inline-flex items-center gap-1.5">
                        <Button
                          variant="outline"
                          size="sm"
                          class="h-7 rounded-full px-2.5 text-[11px]"
                          @click="triggerKbReindex(kb, 'reembed')"
                        >
                          重算向量
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          class="h-7 rounded-full px-2.5 text-[11px]"
                          @click="triggerKbReindex(kb, 'rechunk')"
                        >
                          重新切分
                        </Button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- Orphan / Missing File Details -->
          <div
            v-if="(diagnostics?.orphan_count ?? 0) > 0"
            class="overflow-hidden rounded-2xl border border-border bg-card"
          >
            <div
              class="flex items-center justify-between border-b border-border bg-surface-subtle px-4 py-3 text-xs font-semibold"
            >
              <span>孤儿文件清单（{{ diagnostics?.orphan_count }}）</span>
              <Button
                variant="outline"
                size="sm"
                class="h-7 rounded-full px-3 text-[11px] text-destructive"
                @click="askCleanupOrphans"
              >
                全部清理
              </Button>
            </div>
            <div class="max-h-48 divide-y divide-border/70 overflow-y-auto text-xs">
              <div
                v-for="item in diagnostics?.orphan_files ?? []"
                :key="item.key"
                class="flex items-center justify-between gap-2 px-4 py-2 font-mono text-[11px]"
              >
                <span class="truncate">{{ item.key }}</span>
                <span class="shrink-0 tabular-nums text-muted-foreground">
                  {{ formatFileSize(item.size_bytes) }}
                </span>
              </div>
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>

    <!-- Dialogs & Sheets -->
    <KnowledgeBaseFormDialog v-model:open="kbFormOpen" :editing-kb="editingKb" @saved="onKbSaved" />
    <KbMembersDialog v-model:open="membersOpen" :kb="membersKb" @saved="refreshAll" />
    <DocumentUploadDialog
      v-model:open="uploadOpen"
      :kb="selectedKb"
      :initial-tab="uploadInitialTab"
      :initial-files="uploadInitialFiles"
      @uploaded="onDocumentsUploaded"
    />
    <DocumentDetailSheet
      v-model:open="detailOpen"
      :doc="detailDoc"
      :current-embedding-model="summary?.current_embedding_model"
      :initial-chunk-index="detailInitialChunk"
      @changed="refreshAll"
    />
    <RetrieveToEvalDialog
      v-model:open="evalDialogOpen"
      :query="playgroundQuery"
      :kb-ids="playgroundKbIds.length ? playgroundKbIds : selectedKbId ? [selectedKbId] : []"
      :hits="hits"
    />

    <!-- Move Documents Dialog -->
    <Dialog v-model:open="moveDialogOpen">
      <DialogContent class="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle class="text-sm">跨库移动文档</DialogTitle>
          <DialogDescription class="text-xs">
            将选中的 {{ selectedDocIds.length }} 篇文档及切片迁移至目标知识库。
          </DialogDescription>
        </DialogHeader>
        <div class="py-2">
          <Select :model-value="moveTargetKbId" @update:model-value="handleMoveTargetChange">
            <SelectTrigger class="h-9 text-xs">
              <SelectValue placeholder="选择目标知识库" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem
                v-for="kb in moveTargetOptions"
                :key="kb.id"
                :value="kb.id"
                class="text-xs"
              >
                {{ kb.name }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>
        <DialogFooter class="gap-2">
          <Button variant="outline" size="sm" class="rounded-full" @click="closeMoveDialog">
            取消
          </Button>
          <Button
            size="sm"
            class="rounded-full px-4"
            :disabled="!moveTargetKbId"
            @click="confirmMoveDocs"
          >
            确认移动
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      :open="!!deleteTarget"
      :title="deleteConfirmTitle"
      :message="kbDeleteMessage"
      :confirm-text="deleteTarget?.force ? '强制删除' : '删除'"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
