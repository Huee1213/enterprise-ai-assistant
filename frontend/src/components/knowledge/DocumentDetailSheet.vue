<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Pencil,
  Plus,
  RefreshCw,
  RotateCw,
  Search,
  Trash2,
  Upload,
  X,
} from '@lucide/vue'
import {
  createDocumentChunk,
  deleteDocumentChunk,
  fetchDocumentBlob,
  getDocumentDetail,
  listDocumentChunks,
  replaceDocumentFile,
  updateDocument,
  updateDocumentChunk,
} from '@/api/documents'
import { retryDocument } from '@/api/knowledge'
import { formatDateTime, formatFileSize } from '@/utils/format'
import { useAuthStore } from '@/stores/auth'
import type { DocumentChunk, DocumentDetail, DocumentInfo } from '@/types'
import { docStatusMeta, fileExt, KB_UPLOAD_ACCEPT_ATTR, sourceTypeLabel } from './kbMeta'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

const PAGE_SIZE = 20

const props = defineProps<{
  open: boolean
  doc: DocumentInfo | null
  currentEmbeddingModel?: string
  initialChunkIndex?: number | null
}>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  changed: []
}>()

const auth = useAuthStore()
const router = useRouter()

const activeTab = ref('chunks')
const loadingDetail = ref(false)
const detail = ref<DocumentDetail | null>(null)

const chunkSearch = ref('')
const chunkFilter = ref<'all' | 'enabled' | 'disabled' | 'edited'>('all')
const chunkPage = ref(1)
const chunkTotal = ref(0)
const chunks = ref<DocumentChunk[]>([])
const loadingChunks = ref(false)

const addingChunk = ref(false)
const newChunkContent = ref('')
const savingNewChunk = ref(false)

const editingChunkId = ref<string | null>(null)
const editingChunkContent = ref('')
const savingChunkId = ref<string | null>(null)
const deleteChunkTarget = ref<DocumentChunk | null>(null)
const deletingChunk = ref(false)

const editTags = ref<string[]>([])
const newTagInput = ref('')
const savingMeta = ref(false)
const replaceInputRef = useTemplateRef<HTMLInputElement>('replaceInputRef')
const replacing = ref(false)
const retrying = ref(false)
const copiedHash = ref(false)

const canUpload = computed(() => auth.hasPermission('knowledge.upload'))
const canDownload = computed(() => auth.hasPermission('knowledge.download'))
const totalPages = computed(() => Math.max(1, Math.ceil(chunkTotal.value / PAGE_SIZE)))

const displayDoc = computed<DocumentInfo | null>(() => detail.value ?? props.doc)
const statusInfo = computed(() => docStatusMeta(displayDoc.value?.status))
const hasModelDrift = computed(() => {
  const docModel = displayDoc.value?.embedding_model || ''
  const cur = props.currentEmbeddingModel || ''
  return Boolean(
    displayDoc.value?.status === 'ready' &&
    cur &&
    (!displayDoc.value?.embedding_dim || (docModel && docModel !== cur)),
  )
})

async function loadDetail(docId: string) {
  loadingDetail.value = true
  try {
    const res = await getDocumentDetail(docId)
    detail.value = res
    editTags.value = [...(res.tags ?? [])]
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载文档详情失败')
  } finally {
    loadingDetail.value = false
  }
}

async function loadChunks(docId: string) {
  loadingChunks.value = true
  try {
    const res = await listDocumentChunks(docId, {
      q: chunkSearch.value.trim() || undefined,
      enabled:
        chunkFilter.value === 'enabled'
          ? true
          : chunkFilter.value === 'disabled'
            ? false
            : undefined,
      edited: chunkFilter.value === 'edited' ? true : undefined,
      page: chunkPage.value,
      page_size: PAGE_SIZE,
    })
    chunkTotal.value = res.total
    chunks.value = res.items
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载切片列表失败')
  } finally {
    loadingChunks.value = false
  }
}

watch(
  () => [props.open, props.doc?.id, props.initialChunkIndex],
  async ([isOpen]) => {
    if (!isOpen || !props.doc) return
    activeTab.value = 'chunks'
    chunkSearch.value = ''
    chunkFilter.value = 'all'
    addingChunk.value = false
    newChunkContent.value = ''
    editingChunkId.value = null
    chunkPage.value =
      typeof props.initialChunkIndex === 'number' && props.initialChunkIndex >= 0
        ? Math.floor(props.initialChunkIndex / PAGE_SIZE) + 1
        : 1
    await Promise.all([loadDetail(props.doc.id), loadChunks(props.doc.id)])
  },
  { immediate: true },
)

watch([chunkFilter], () => {
  if (!props.open || !props.doc) return
  chunkPage.value = 1
  void loadChunks(props.doc.id)
})

function setChunkFilter(next: 'all' | 'enabled' | 'disabled' | 'edited') {
  chunkFilter.value = next
}

function searchChunks() {
  if (!props.doc) return
  chunkPage.value = 1
  void loadChunks(props.doc.id)
}

function prevPage() {
  if (!props.doc || chunkPage.value <= 1) return
  chunkPage.value -= 1
  void loadChunks(props.doc.id)
}

function nextPage() {
  if (!props.doc || chunkPage.value >= totalPages.value) return
  chunkPage.value += 1
  void loadChunks(props.doc.id)
}

function openAddChunk() {
  addingChunk.value = true
  newChunkContent.value = ''
}

function cancelAddChunk() {
  addingChunk.value = false
  newChunkContent.value = ''
}

async function submitNewChunk() {
  if (!props.doc || !newChunkContent.value.trim() || savingNewChunk.value) return
  savingNewChunk.value = true
  try {
    await createDocumentChunk(props.doc.id, {
      content: newChunkContent.value.trim(),
      is_enabled: true,
    })
    addingChunk.value = false
    newChunkContent.value = ''
    await Promise.all([loadDetail(props.doc.id), loadChunks(props.doc.id)])
    emit('changed')
    toast.success('已新增切片并刷新索引')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '新增切片失败')
  } finally {
    savingNewChunk.value = false
  }
}

function startEditChunk(ch: DocumentChunk) {
  editingChunkId.value = ch.id || null
  editingChunkContent.value = ch.content
}

function cancelEditChunk() {
  editingChunkId.value = null
  editingChunkContent.value = ''
}

async function saveEditedChunk(ch: DocumentChunk) {
  if (!props.doc || !ch.id || !editingChunkContent.value.trim()) return
  savingChunkId.value = ch.id
  try {
    await updateDocumentChunk(props.doc.id, ch.id, {
      content: editingChunkContent.value.trim(),
    })
    editingChunkId.value = null
    await Promise.all([loadDetail(props.doc.id), loadChunks(props.doc.id)])
    emit('changed')
    toast.success('切片已更新并重新索引')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存切片失败')
  } finally {
    savingChunkId.value = null
  }
}

async function toggleChunkEnabled(ch: DocumentChunk, val: unknown) {
  if (!props.doc || !ch.id) return
  const nextEnabled = Boolean(val)
  try {
    await updateDocumentChunk(props.doc.id, ch.id, { is_enabled: nextEnabled })
    chunks.value = chunks.value.map((item) =>
      item.id === ch.id ? { ...item, is_enabled: nextEnabled } : item,
    )
    toast.success(nextEnabled ? '切片已启用' : '切片已停用')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新切片状态失败')
  }
}

function askDeleteChunk(ch: DocumentChunk) {
  deleteChunkTarget.value = ch
}

function cancelDeleteChunk() {
  deleteChunkTarget.value = null
}

async function confirmDeleteChunk() {
  if (!props.doc || !deleteChunkTarget.value?.id || deletingChunk.value) return
  deletingChunk.value = true
  try {
    await deleteDocumentChunk(props.doc.id, deleteChunkTarget.value.id)
    deleteChunkTarget.value = null
    await Promise.all([loadDetail(props.doc.id), loadChunks(props.doc.id)])
    emit('changed')
    toast.success('已删除切片')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除切片失败')
  } finally {
    deletingChunk.value = false
  }
}

function addTag() {
  const val = newTagInput.value.trim()
  if (!val) return
  if (!editTags.value.includes(val)) {
    editTags.value = [...editTags.value, val]
  }
  newTagInput.value = ''
}

function removeTag(tag: string) {
  editTags.value = editTags.value.filter((t) => t !== tag)
}

async function saveTags() {
  if (!props.doc || savingMeta.value) return
  savingMeta.value = true
  try {
    await updateDocument(props.doc.id, { tags: editTags.value })
    await loadDetail(props.doc.id)
    emit('changed')
    toast.success('文档标签已更新')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新标签失败')
  } finally {
    savingMeta.value = false
  }
}

async function downloadOriginal() {
  if (!displayDoc.value) return
  try {
    const blob = await fetchDocumentBlob(displayDoc.value.id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = displayDoc.value.filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '下载原文件失败')
  }
}

function triggerReplaceFile() {
  replaceInputRef.value?.click()
}

async function onReplaceFilePicked(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !props.doc) return
  replacing.value = true
  try {
    await replaceDocumentFile(props.doc.id, file)
    await Promise.all([loadDetail(props.doc.id), loadChunks(props.doc.id)])
    emit('changed')
    toast.success(`已替换新版本文件「${file.name}」，重新解析中`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '替换文档失败')
  } finally {
    replacing.value = false
  }
}

async function handleRetry() {
  if (!props.doc || retrying.value) return
  retrying.value = true
  try {
    await retryDocument(props.doc.id)
    await Promise.all([loadDetail(props.doc.id), loadChunks(props.doc.id)])
    emit('changed')
    toast.success('已重新提交解析任务')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重试解析失败')
  } finally {
    retrying.value = false
  }
}

async function copyHash() {
  const h = displayDoc.value?.file_hash
  if (!h) return
  try {
    await navigator.clipboard.writeText(h)
    copiedHash.value = true
    setTimeout(() => {
      copiedHash.value = false
    }, 1500)
    toast.success('已复制 SHA-256 摘要')
  } catch {
    toast.error('复制失败')
  }
}

function openBatchesPage() {
  emit('update:open', false)
  void router.push('/batches')
}

function closeSheet(val: boolean) {
  emit('update:open', val)
}
</script>

<template>
  <Sheet :open="open" @update:open="closeSheet">
    <SheetContent class="flex w-[92vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-2xl">
      <SheetHeader class="border-b border-border px-6 py-4">
        <div class="flex items-start justify-between gap-3 pr-6">
          <div class="min-w-0">
            <SheetTitle class="flex items-center gap-2 truncate text-base">
              <FileText class="size-4 shrink-0 text-muted-foreground" />
              <span class="truncate">{{ displayDoc?.filename || '文档详情' }}</span>
            </SheetTitle>
            <SheetDescription class="mt-1 flex flex-wrap items-center gap-2 text-xs">
              <span
                class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                :class="statusInfo.badgeClass"
              >
                {{ statusInfo.label }}
              </span>
              <span class="font-mono tabular-nums text-muted-foreground">
                v{{ displayDoc?.version ?? 1 }}
              </span>
              <span>{{ fileExt(displayDoc?.filename || '') }}</span>
              <span class="tabular-nums">{{ formatFileSize(displayDoc?.size ?? 0) }}</span>
              <span class="tabular-nums">{{ displayDoc?.chunk_count ?? 0 }} 切片</span>
            </SheetDescription>
          </div>
        </div>
      </SheetHeader>

      <Tabs v-model="activeTab" class="flex min-h-0 flex-1 flex-col">
        <div class="border-b border-border px-6 py-2">
          <TabsList class="h-8">
            <TabsTrigger value="chunks" class="text-xs">切片治理</TabsTrigger>
            <TabsTrigger value="meta" class="text-xs">原文与元数据</TabsTrigger>
            <TabsTrigger value="diag" class="text-xs">索引诊断</TabsTrigger>
          </TabsList>
        </div>

        <TabsContent value="chunks" class="mt-0 flex min-h-0 flex-1 flex-col overflow-hidden">
          <div
            class="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 px-6 py-3"
          >
            <div class="flex flex-1 flex-wrap items-center gap-2">
              <div class="relative min-w-[160px] flex-1">
                <Search
                  class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
                />
                <Input
                  v-model="chunkSearch"
                  placeholder="搜索切片正文..."
                  class="h-8 pl-8 text-xs"
                  @keydown.enter="searchChunks"
                />
              </div>
              <div class="flex gap-1">
                <button
                  v-for="opt in [
                    { id: 'all', label: '全部' },
                    { id: 'enabled', label: '启用' },
                    { id: 'disabled', label: '停用' },
                    { id: 'edited', label: '手工修订' },
                  ]"
                  :key="opt.id"
                  type="button"
                  class="cursor-pointer rounded-full border px-2.5 py-1 text-[11px] transition-colors"
                  :class="
                    chunkFilter === opt.id
                      ? 'border-foreground bg-foreground text-background'
                      : 'border-border text-muted-foreground hover:text-foreground'
                  "
                  @click="setChunkFilter(opt.id as 'all' | 'enabled' | 'disabled' | 'edited')"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>
            <Button
              v-if="canUpload"
              size="sm"
              class="h-8 rounded-full px-3 text-xs"
              @click="openAddChunk"
            >
              <Plus class="size-3.5" />
              新增切片
            </Button>
          </div>

          <div class="flex-1 space-y-3 overflow-y-auto px-6 py-4">
            <div
              v-if="addingChunk"
              class="space-y-2 rounded-2xl border border-foreground/30 bg-surface-subtle p-3.5"
            >
              <p class="text-xs font-medium">手工新增切片（保存后自动分词与向量化）</p>
              <Textarea
                v-model="newChunkContent"
                rows="4"
                placeholder="输入补充知识内容或 FAQ 问答对..."
                class="bg-card text-xs"
              />
              <div class="flex justify-end gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  class="h-7 rounded-full text-xs"
                  @click="cancelAddChunk"
                >
                  取消
                </Button>
                <Button
                  size="sm"
                  class="h-7 rounded-full px-4 text-xs"
                  :disabled="!newChunkContent.trim() || savingNewChunk"
                  @click="submitNewChunk"
                >
                  {{ savingNewChunk ? '保存中...' : '保存切片' }}
                </Button>
              </div>
            </div>

            <div v-if="loadingChunks" class="py-12 text-center text-xs text-muted-foreground">
              切片加载中...
            </div>
            <div
              v-else-if="!chunks.length"
              class="rounded-2xl border border-dashed border-border py-12 text-center text-xs text-muted-foreground"
            >
              暂无符合条件的切片记录
            </div>
            <div v-else class="space-y-3">
              <div
                v-for="ch in chunks"
                :key="ch.id || ch.index"
                class="rounded-2xl border p-3.5 transition-all"
                :class="
                  initialChunkIndex === ch.index
                    ? 'border-foreground bg-surface-subtle ring-1 ring-foreground/20'
                    : ch.is_enabled === false
                      ? 'border-border/70 bg-muted/30 opacity-75'
                      : 'border-border bg-card'
                "
              >
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <div class="flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span class="rounded-full bg-surface-pill px-2 py-0.5 font-mono font-medium">
                      #{{ ch.index }}
                    </span>
                    <span class="font-mono tabular-nums text-muted-foreground">
                      {{ ch.token_count ?? 0 }} tokens
                    </span>
                    <span
                      v-if="ch.metadata?.h1 || ch.metadata?.h2"
                      class="max-w-[160px] truncate rounded-full bg-secondary px-2 py-0.5 text-[10px] text-muted-foreground"
                    >
                      {{ ch.metadata?.h2 || ch.metadata?.h1 }}
                    </span>
                    <span
                      v-if="ch.is_edited"
                      class="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-700 dark:text-amber-300"
                    >
                      已手工修订
                    </span>
                    <span
                      v-if="ch.has_vector"
                      class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] text-emerald-700 dark:text-emerald-400"
                    >
                      已向量化
                    </span>
                  </div>
                  <div v-if="canUpload && ch.id" class="flex items-center gap-1.5">
                    <Switch
                      :model-value="ch.is_enabled !== false"
                      @update:model-value="(v) => toggleChunkEnabled(ch, v)"
                    />
                    <Button
                      variant="ghost"
                      size="icon-xs"
                      aria-label="编辑切片"
                      @click="startEditChunk(ch)"
                    >
                      <Pencil class="size-3.5" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon-xs"
                      class="text-muted-foreground hover:text-destructive"
                      aria-label="删除切片"
                      @click="askDeleteChunk(ch)"
                    >
                      <Trash2 class="size-3.5" />
                    </Button>
                  </div>
                </div>

                <div v-if="editingChunkId === ch.id" class="mt-2.5 space-y-2">
                  <Textarea v-model="editingChunkContent" rows="5" class="text-xs" />
                  <div class="flex justify-end gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      class="h-7 rounded-full text-xs"
                      @click="cancelEditChunk"
                    >
                      取消
                    </Button>
                    <Button
                      size="sm"
                      class="h-7 rounded-full px-4 text-xs"
                      :disabled="savingChunkId === ch.id || !editingChunkContent.trim()"
                      @click="saveEditedChunk(ch)"
                    >
                      {{ savingChunkId === ch.id ? '重索引中...' : '保存并重算' }}
                    </Button>
                  </div>
                </div>
                <p
                  v-else
                  class="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-foreground/85"
                >
                  {{ ch.content }}
                </p>
              </div>
            </div>
          </div>

          <div class="flex items-center justify-between border-t border-border px-6 py-2.5 text-xs">
            <span class="tabular-nums text-muted-foreground">
              共 {{ chunkTotal }} 片 · 第 {{ chunkPage }} / {{ totalPages }} 页
            </span>
            <div class="flex items-center gap-1.5">
              <Button
                variant="outline"
                size="sm"
                class="h-7 rounded-full px-3 text-xs"
                :disabled="chunkPage <= 1"
                @click="prevPage"
              >
                上一页
              </Button>
              <Button
                variant="outline"
                size="sm"
                class="h-7 rounded-full px-3 text-xs"
                :disabled="chunkPage >= totalPages"
                @click="nextPage"
              >
                下一页
              </Button>
            </div>
          </div>
        </TabsContent>

        <TabsContent value="meta" class="mt-0 flex-1 space-y-4 overflow-y-auto px-6 py-4">
          <div class="flex flex-wrap gap-2">
            <Button
              v-if="canDownload"
              variant="outline"
              size="sm"
              class="rounded-full px-3.5 text-xs"
              @click="downloadOriginal"
            >
              <Download class="size-3.5" />
              下载原文件
            </Button>
            <Button
              v-if="canUpload"
              variant="outline"
              size="sm"
              class="rounded-full px-3.5 text-xs"
              :disabled="replacing"
              @click="triggerReplaceFile"
            >
              <Upload class="size-3.5" />
              {{ replacing ? '替换中...' : '替换新版本文件' }}
            </Button>
            <input
              ref="replaceInputRef"
              type="file"
              :accept="KB_UPLOAD_ACCEPT_ATTR"
              class="hidden"
              @change="onReplaceFilePicked"
            />
          </div>

          <dl
            class="grid grid-cols-2 gap-3 rounded-2xl border border-border bg-surface-subtle p-4 text-xs"
          >
            <div>
              <dt class="text-[11px] text-muted-foreground">来源类型</dt>
              <dd class="mt-0.5 font-medium">{{ sourceTypeLabel(displayDoc?.source_type) }}</dd>
            </div>
            <div>
              <dt class="text-[11px] text-muted-foreground">版本 / 上传人</dt>
              <dd class="mt-0.5 font-medium">
                v{{ displayDoc?.version ?? 1 }} · {{ displayDoc?.uploader_name || '系统' }}
              </dd>
            </div>
            <div>
              <dt class="text-[11px] text-muted-foreground">字符 / Token</dt>
              <dd class="mt-0.5 font-mono tabular-nums">
                {{ displayDoc?.char_count ?? 0 }} / {{ displayDoc?.token_count ?? 0 }}
              </dd>
            </div>
            <div>
              <dt class="text-[11px] text-muted-foreground">最近索引时间</dt>
              <dd class="mt-0.5 tabular-nums">
                {{ displayDoc?.last_indexed_at ? formatDateTime(displayDoc.last_indexed_at) : '-' }}
              </dd>
            </div>
            <div class="col-span-2">
              <dt class="text-[11px] text-muted-foreground">SHA-256 摘要</dt>
              <dd class="mt-0.5 flex items-center gap-2 font-mono text-[11px]">
                <span class="truncate">{{ displayDoc?.file_hash || '-' }}</span>
                <button
                  v-if="displayDoc?.file_hash"
                  type="button"
                  class="cursor-pointer rounded p-0.5 text-muted-foreground hover:text-foreground"
                  aria-label="复制 SHA-256"
                  @click="copyHash"
                >
                  <Check v-if="copiedHash" class="size-3.5 text-emerald-500" />
                  <Copy v-else class="size-3.5" />
                </button>
              </dd>
            </div>
          </dl>

          <div class="space-y-2">
            <Label class="text-xs">文档标签</Label>
            <div v-if="canUpload" class="flex gap-1.5">
              <Input
                v-model="newTagInput"
                placeholder="添加标签..."
                class="h-8 text-xs"
                @keydown.enter.prevent="addTag"
              />
              <Button
                variant="outline"
                size="sm"
                class="h-8 rounded-full px-3 text-xs"
                @click="addTag"
              >
                添加
              </Button>
              <Button
                size="sm"
                class="h-8 rounded-full px-3.5 text-xs"
                :disabled="savingMeta"
                @click="saveTags"
              >
                保存标签
              </Button>
            </div>
            <div class="flex flex-wrap gap-1.5">
              <Badge
                v-for="tag in editTags"
                :key="tag"
                variant="secondary"
                class="gap-1 rounded-full text-[11px]"
              >
                {{ tag }}
                <button
                  v-if="canUpload"
                  type="button"
                  class="cursor-pointer hover:text-destructive"
                  :aria-label="`移除标签 ${tag}`"
                  @click="removeTag(tag)"
                >
                  <X class="size-2.5" />
                </button>
              </Badge>
              <span v-if="!editTags.length" class="text-[11px] text-muted-foreground"
                >暂无标签</span
              >
            </div>
          </div>

          <div class="space-y-2">
            <p class="text-xs font-medium">原始文本预览</p>
            <div v-if="loadingDetail" class="py-8 text-center text-xs text-muted-foreground">
              加载中...
            </div>
            <pre
              v-else-if="detail?.original_content"
              class="max-h-72 overflow-auto whitespace-pre-wrap rounded-2xl border border-border bg-surface-subtle p-4 font-mono text-[11.5px] leading-relaxed"
              >{{ detail.original_content }}</pre>
            <p
              v-else
              class="rounded-2xl border border-dashed border-border py-8 text-center text-xs text-muted-foreground"
            >
              该文件格式暂不支持在线原文预览，请下载原文件或在「切片治理」页签查看解析结果。
            </p>
          </div>
        </TabsContent>

        <TabsContent value="diag" class="mt-0 flex-1 space-y-4 overflow-y-auto px-6 py-4">
          <div class="space-y-2 rounded-2xl border border-border bg-surface-subtle p-4">
            <div class="flex items-center justify-between text-xs">
              <span class="font-medium">入库与索引状态</span>
              <span
                class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                :class="statusInfo.badgeClass"
              >
                {{ statusInfo.label }}
              </span>
            </div>
            <Progress :model-value="displayDoc?.progress ?? 0" class="h-1.5" />
            <p class="text-[11px] text-muted-foreground">
              当前进度 {{ displayDoc?.progress ?? 0 }}% · 嵌入模型：
              <span class="font-mono">{{ displayDoc?.embedding_model || '未向量化' }}</span>
              <template v-if="displayDoc?.embedding_dim">
                （{{ displayDoc.embedding_dim }} 维）
              </template>
            </p>
          </div>

          <div
            v-if="hasModelDrift"
            class="flex items-start gap-2.5 rounded-2xl border border-amber-500/35 bg-amber-500/5 p-3.5 text-xs text-amber-800 dark:text-amber-300"
          >
            <AlertTriangle class="mt-0.5 size-4 shrink-0" />
            <div>
              <p class="font-medium">检测到嵌入模型漂移或尚未向量化</p>
              <p class="mt-0.5 text-[11px] opacity-90">
                当前全局模型为
                <code>{{ currentEmbeddingModel }}</code>，建议在知识库操作菜单执行「重算向量」。
              </p>
            </div>
          </div>

          <div
            v-if="displayDoc?.error_message"
            class="rounded-2xl border border-destructive/30 bg-destructive/5 p-4 text-xs text-destructive"
          >
            <p class="font-medium">最近错误信息</p>
            <p class="mt-1 whitespace-pre-wrap font-mono text-[11px]">
              {{ displayDoc.error_message }}
            </p>
          </div>

          <div class="flex flex-wrap gap-2">
            <Button
              v-if="canUpload"
              size="sm"
              class="rounded-full px-4 text-xs"
              :disabled="retrying"
              @click="handleRetry"
            >
              <RotateCw v-if="!retrying" class="size-3.5" />
              <RefreshCw v-else class="size-3.5 animate-spin" />
              {{ retrying ? '提交中...' : '重新解析并索引' }}
            </Button>
            <Button
              variant="outline"
              size="sm"
              class="rounded-full px-4 text-xs"
              @click="openBatchesPage"
            >
              <ExternalLink class="size-3.5" />
              查看异步任务中心
            </Button>
          </div>
        </TabsContent>
      </Tabs>
    </SheetContent>
  </Sheet>

  <ConfirmDialog
    :open="!!deleteChunkTarget"
    title="删除切片"
    :message="`确定删除切片 #${deleteChunkTarget?.index ?? ''}？此操作不可撤销。`"
    confirm-text="删除"
    destructive
    :loading="deletingChunk"
    @confirm="confirmDeleteChunk"
    @cancel="cancelDeleteChunk"
  />
</template>
