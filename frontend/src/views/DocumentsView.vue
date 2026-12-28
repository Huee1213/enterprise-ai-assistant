<script setup lang="ts">
import { computed, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Database, FileText, Plus, RotateCw, Search, Trash2, Upload } from '@lucide/vue'
import { deleteDocument, uploadDocument } from '@/api/documents'
import {
  createKnowledgeBase,
  deleteKnowledgeBase,
  retryDocument,
  testRetrieval,
} from '@/api/knowledge'
import {
  useDocumentsQuery,
  useInvalidateDocuments,
  useInvalidateKnowledgeBases,
  useKnowledgeBasesQuery,
} from '@/queries/documents'
import { formatFileSize, formatRelativeTime } from '@/utils/format'
import type { DocumentInfo, RetrievalHit } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const kbQuery = useKnowledgeBasesQuery(true)
const invalidateKbs = useInvalidateKnowledgeBases()
const selectedKbId = ref('')
const docsQuery = useDocumentsQuery(true, selectedKbId)
const invalidateDocs = useInvalidateDocuments()

const activeTab = ref('docs')
const searchDoc = ref('')
const uploading = ref(false)
const fileInputRef = useTemplateRef<HTMLInputElement>('fileInputRef')
let pollTimer: ReturnType<typeof setInterval> | null = null

const playgroundQuery = ref('')
const playgroundRan = ref(false)
const testing = ref(false)
const hits = ref<RetrievalHit[]>([])

const createKbOpen = ref(false)
const newKbName = ref('')
const newKbDesc = ref('')
const newKbVisibility = ref<'public' | 'department' | 'private'>('public')
const creatingKb = ref(false)

const deleteTarget = ref<{ kind: 'kb' | 'doc'; id: string; name: string } | null>(null)
const deleting = ref(false)

const knowledgeBases = computed(() => kbQuery.data.value ?? [])
const rawDocs = computed(() => docsQuery.data.value ?? [])
const docs = computed(() => {
  const kw = searchDoc.value.trim().toLowerCase()
  const list = rawDocs.value
  if (!kw) return list
  return list.filter((d) => d.filename.toLowerCase().includes(kw))
})
const hasProcessingDocs = computed(() =>
  rawDocs.value.some(
    (d) => d.status === 'pending' || d.status === 'parsing' || d.status === 'embedding',
  ),
)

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
      }, 2000)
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
  knowledgeBases,
  (list) => {
    if (!list.length) {
      selectedKbId.value = ''
      return
    }
    if (!selectedKbId.value || !list.some((k) => k.id === selectedKbId.value)) {
      selectedKbId.value = list[0].id
    }
  },
  { immediate: true },
)

function visibilityLabel(vis: string) {
  if (vis === 'public') return '公开'
  if (vis === 'department') return '部门'
  if (vis === 'private') return '私有'
  return '受限'
}

function fileExt(filename: string) {
  const idx = filename.lastIndexOf('.')
  return idx >= 0 ? filename.slice(idx + 1).toUpperCase() : 'FILE'
}

function triggerUpload() {
  if (!selectedKbId.value) {
    toast.info('请先创建并选择知识库')
    return
  }
  fileInputRef.value?.click()
}

async function onFileSelected(ev: Event) {
  const target = ev.target as HTMLInputElement
  const file = target.files?.[0]
  target.value = ''
  if (!file || !selectedKbId.value) return
  uploading.value = true
  try {
    await uploadDocument(file, undefined, selectedKbId.value)
    await Promise.all([invalidateDocs(), invalidateKbs()])
    toast.success(`已上传「${file.name}」，后台解析中`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '上传文档失败')
  } finally {
    uploading.value = false
  }
}

async function handleRetryDoc(doc: DocumentInfo) {
  try {
    await retryDocument(doc.id)
    await invalidateDocs()
    toast.success(`已重新提交解析：${doc.filename}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重试失败')
  }
}

async function runTest() {
  const q = playgroundQuery.value.trim()
  if (!q || testing.value) return
  testing.value = true
  try {
    const res = await testRetrieval({
      query: q,
      kb_ids: selectedKbId.value ? [selectedKbId.value] : undefined,
      mode: 'hybrid',
      top_k: 5,
    })
    hits.value = Array.isArray(res) ? res : []
    playgroundRan.value = true
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '召回测试失败')
  } finally {
    testing.value = false
  }
}

async function submitCreateKb() {
  const name = newKbName.value.trim()
  if (!name || creatingKb.value) return
  creatingKb.value = true
  try {
    const created = await createKnowledgeBase({
      name,
      description: newKbDesc.value.trim(),
      visibility: newKbVisibility.value,
      chunk_size: 512,
      chunk_overlap: 64,
    })
    newKbName.value = ''
    newKbDesc.value = ''
    createKbOpen.value = false
    await invalidateKbs()
    selectedKbId.value = created.id
    toast.success(`已创建知识库「${created.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '创建知识库失败')
  } finally {
    creatingKb.value = false
  }
}

function askDeleteDoc(doc: DocumentInfo) {
  deleteTarget.value = { kind: 'doc', id: doc.id, name: doc.filename }
}

function askDeleteKb(ev: Event, id: string, name: string) {
  ev.stopPropagation()
  deleteTarget.value = { kind: 'kb', id, name }
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    if (deleteTarget.value.kind === 'kb') {
      await deleteKnowledgeBase(deleteTarget.value.id)
      if (selectedKbId.value === deleteTarget.value.id) selectedKbId.value = ''
      await Promise.all([invalidateKbs(), invalidateDocs()])
      toast.success('已删除知识库')
    } else {
      await deleteDocument(deleteTarget.value.id)
      await Promise.all([invalidateDocs(), invalidateKbs()])
      toast.success('已删除文档')
    }
    deleteTarget.value = null
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">知识库存储</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            多知识库隔离管理、文档切片状态与混合检索召回测试
          </p>
        </div>
        <div class="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            class="rounded-full px-3.5 text-xs"
            @click="createKbOpen = true"
          >
            <Plus class="size-3.5" />
            新建知识库
          </Button>
          <Button
            size="sm"
            class="rounded-full px-4 text-xs"
            :disabled="uploading"
            @click="triggerUpload"
          >
            <Upload class="size-3.5" />
            {{ uploading ? '上传中...' : '上传文档' }}
          </Button>
          <input ref="fileInputRef" type="file" class="hidden" @change="onFileSelected" />
        </div>
      </div>

      <!-- KB Cards -->
      <TransitionGroup name="list" tag="div" class="grid gap-3 md:grid-cols-3">
        <div
          v-for="kb in knowledgeBases"
          :key="kb.id"
          role="button"
          tabindex="0"
          class="group cursor-pointer rounded-2xl border p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xs active:scale-[0.99]"
          :class="
            selectedKbId === kb.id
              ? 'border-foreground/40 bg-surface-subtle'
              : 'border-border bg-card hover:bg-surface-subtle'
          "
          @click="selectedKbId = kb.id"
          @keydown.enter="selectedKbId = kb.id"
        >
          <div class="flex items-center justify-between">
            <Database class="size-4 text-muted-foreground" />
            <div class="flex items-center gap-1.5">
              <span
                class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] text-muted-foreground"
              >
                {{ visibilityLabel(kb.visibility) }}
              </span>
              <button
                class="rounded p-0.5 text-muted-foreground opacity-0 transition-all duration-150 hover:text-destructive active:scale-90 group-hover:opacity-100"
                title="删除知识库"
                aria-label="删除知识库"
                @click="askDeleteKb($event, kb.id, kb.name)"
              >
                <Trash2 class="size-3.5" />
              </button>
            </div>
          </div>
          <p class="mt-2.5 text-sm font-semibold">{{ kb.name }}</p>
          <p class="mt-1 line-clamp-2 text-xs text-muted-foreground">{{ kb.description }}</p>
          <p class="mt-3 text-[11px] tabular-nums text-muted-foreground">
            {{ kb.doc_count }} 文档 · {{ kb.chunk_count }} 切片
          </p>
        </div>
      </TransitionGroup>

      <Tabs v-model="activeTab">
        <TabsList>
          <TabsTrigger value="docs" class="text-xs">文档列表</TabsTrigger>
          <TabsTrigger value="playground" class="text-xs">召回测试</TabsTrigger>
        </TabsList>

        <TabsContent value="docs" class="mt-4 space-y-3">
          <Input v-model="searchDoc" placeholder="搜索文件名..." class="h-9 max-w-xs text-xs" />
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <table class="w-full text-left text-[13px]">
              <thead
                class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
              >
                <tr>
                  <th class="px-4 py-3">文件名</th>
                  <th class="px-4 py-3">格式 / 大小</th>
                  <th class="px-4 py-3">切片数</th>
                  <th class="px-4 py-3">状态</th>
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
                    <span class="flex items-center gap-2 font-medium">
                      <FileText class="size-3.5 text-muted-foreground" />
                      {{ d.filename }}
                    </span>
                  </td>
                  <td class="px-4 py-3 text-xs text-muted-foreground">
                    {{ fileExt(d.filename) }} · {{ formatFileSize(d.size) }}
                  </td>
                  <td class="px-4 py-3 font-mono text-xs tabular-nums">{{ d.chunk_count }}</td>
                  <td class="px-4 py-3">
                    <span
                      class="rounded-full px-2 py-0.5 text-[10.5px] font-medium transition-colors duration-200"
                      :title="d.status === 'failed' ? d.error_message || '解析失败' : undefined"
                      :class="
                        d.status === 'ready'
                          ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                          : d.status === 'failed'
                            ? 'bg-destructive/10 text-destructive'
                            : 'bg-amber-500/10 text-amber-700 dark:text-amber-400'
                      "
                    >
                      {{
                        d.status === 'ready'
                          ? '已就绪'
                          : d.status === 'failed'
                            ? '解析失败'
                            : d.status === 'parsing'
                              ? '解析中'
                              : '向量化中'
                      }}
                    </span>
                    <p
                      v-if="d.status === 'failed' && d.error_message"
                      class="mt-1 max-w-[220px] truncate text-[10.5px] text-destructive"
                      :title="d.error_message"
                    >
                      {{ d.error_message }}
                    </p>
                  </td>
                  <td class="px-4 py-3 text-right">
                    <div class="inline-flex items-center gap-1.5">
                      <span class="text-xs text-muted-foreground">
                        {{ formatRelativeTime(d.updated_at || d.uploaded_at) }}
                      </span>
                      <Button
                        v-if="d.status === 'failed'"
                        variant="ghost"
                        size="icon-xs"
                        aria-label="重试解析"
                        @click="handleRetryDoc(d)"
                      >
                        <RotateCw class="size-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon-xs"
                        class="text-muted-foreground hover:text-destructive"
                        aria-label="删除文档"
                        @click="askDeleteDoc(d)"
                      >
                        <Trash2 class="size-3.5" />
                      </Button>
                    </div>
                  </td>
                </tr>
                <tr v-if="!docs.length">
                  <td colspan="5" class="py-10 text-center text-xs text-muted-foreground">
                    当前知识库暂无文档
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </TabsContent>

        <TabsContent value="playground" class="mt-4 space-y-4">
          <div class="flex gap-2">
            <Input
              v-model="playgroundQuery"
              placeholder="输入问题测试混合检索召回效果..."
              class="h-9 flex-1 text-xs"
              @keydown.enter="runTest"
            />
            <Button
              size="sm"
              class="rounded-full px-4 text-xs"
              :disabled="testing"
              @click="runTest"
            >
              <Search class="size-3.5" />
              {{ testing ? '检索中...' : '测试召回' }}
            </Button>
          </div>
          <div v-if="playgroundRan" class="space-y-3">
            <TransitionGroup name="list" tag="div" class="space-y-3">
              <div
                v-for="hit in hits"
                :key="`${hit.doc_id}-${hit.chunk_index}`"
                class="rounded-2xl border border-border bg-card p-4 transition-all duration-200 hover:border-foreground/25"
              >
                <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span class="font-semibold">
                    {{ hit.source }}
                    <span class="font-mono text-muted-foreground">#{{ hit.chunk_index }}</span>
                  </span>
                  <div
                    class="flex items-center gap-2 font-mono text-[10.5px] text-muted-foreground"
                  >
                    <span class="rounded-full bg-surface-pill px-2 py-0.5 text-foreground">
                      RRF {{ Number(hit.rrf_score ?? hit.score ?? 0).toFixed(3) }}
                    </span>
                    <span
                      >向量 {{ Number(hit.vector_score ?? hit.vec_score ?? 0).toFixed(3) }}</span
                    >
                    <span>BM25 {{ Number(hit.bm25_score ?? hit.lex_score ?? 0).toFixed(2) }}</span>
                  </div>
                </div>
                <p class="mt-2 text-xs leading-relaxed text-foreground/85">{{ hit.content }}</p>
              </div>
            </TransitionGroup>
            <p
              v-if="!hits.length && !testing"
              class="rounded-2xl border border-dashed border-border py-10 text-center text-xs text-muted-foreground"
            >
              未命中相关切片，请尝试其他关键词或切换知识库。
            </p>
          </div>
        </TabsContent>
      </Tabs>
    </div>

    <Dialog v-model:open="createKbOpen">
      <DialogContent class="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle class="text-sm">新建知识库</DialogTitle>
          <DialogDescription class="text-xs">创建独立隔离的向量与全文检索空间。</DialogDescription>
        </DialogHeader>
        <div class="space-y-3 py-2">
          <Input v-model="newKbName" placeholder="知识库名称" class="h-9 text-sm" />
          <Input v-model="newKbDesc" placeholder="描述信息（可选）" class="h-9 text-xs" />
          <div class="flex gap-1.5">
            <button
              v-for="opt in [
                { id: 'public', label: '公开' },
                { id: 'department', label: '部门' },
                { id: 'private', label: '私有' },
              ]"
              :key="opt.id"
              class="cursor-pointer rounded-full border px-3 py-1 text-xs transition-all duration-150 active:scale-[0.97]"
              :class="
                newKbVisibility === opt.id
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border text-muted-foreground hover:bg-accent'
              "
              @click="newKbVisibility = opt.id as 'public' | 'department' | 'private'"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>
        <DialogFooter>
          <Button
            size="sm"
            class="rounded-full"
            :disabled="!newKbName.trim() || creatingKb"
            @click="submitCreateKb"
          >
            创建
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      :open="!!deleteTarget"
      :title="deleteTarget?.kind === 'kb' ? '删除知识库' : '删除文档'"
      :message="`确定删除「${deleteTarget?.name || ''}」？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
