<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  Database,
  FileText,
  Lock,
  Pencil,
  Plus,
  Search,
  Trash2,
  Users,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { useTabDirection } from '@/composables/useTabDirection'
import { deleteKnowledgeBase, subscribeDocumentEvents } from '@/api/knowledge'
import {
  useDocumentsQuery,
  useEmbeddingStatusQuery,
  useInvalidateDocuments,
  useInvalidateKnowledgeBases,
  useKnowledgeBasesQuery,
} from '@/queries/documents'
import type { DocumentInfo, KnowledgeBase } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import DocumentUpload from '@/components/documents/DocumentUpload.vue'
import DocumentList from '@/components/documents/DocumentList.vue'
import DocumentDetailDialog from '@/components/documents/DocumentDetailDialog.vue'
import KnowledgeBaseDialog from '@/components/documents/KnowledgeBaseDialog.vue'
import RetrievalPlayground from '@/components/documents/RetrievalPlayground.vue'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

const auth = useAuthStore()
const canView = computed(() => auth.hasPermission('knowledge.view'))
const canUpload = computed(() => auth.hasPermission('knowledge.upload'))
const canManageKb = computed(() => auth.hasPermission('knowledge.manage'))

const activeTab = ref<'docs' | 'retrieve'>('docs')
const tabTransition = useTabDirection(activeTab, ['docs', 'retrieve'] as const)

const kbsQuery = useKnowledgeBasesQuery(true, canView)
const knowledgeBases = computed(() => kbsQuery.data.value ?? [])
const activeKbId = ref('')

watch(
  knowledgeBases,
  (list) => {
    if (!list.length) {
      activeKbId.value = ''
      return
    }
    if (!activeKbId.value || !list.some((k) => k.id === activeKbId.value)) {
      activeKbId.value = list[0].id
    }
  },
  { immediate: true },
)

const activeKb = computed(() => knowledgeBases.value.find((k) => k.id === activeKbId.value) ?? null)

const docsQuery = useDocumentsQuery(
  computed(() => canView.value && Boolean(activeKbId.value)),
  activeKbId,
)
const embedQuery = useEmbeddingStatusQuery(true)
const invalidateDocs = useInvalidateDocuments()
const invalidateKbs = useInvalidateKnowledgeBases()

const activeDocId = ref<string | null>(null)
const liveProgress = ref<Record<string, Partial<DocumentInfo>>>({})
const sseControllers = new Map<string, AbortController>()

const kbDialogOpen = ref(false)
const kbDialogTarget = ref<KnowledgeBase | null>(null)
const kbDialogTab = ref<'settings' | 'members'>('settings')
const confirmDeleteKb = ref<KnowledgeBase | null>(null)
const deletingKb = ref(false)

const documents = computed<DocumentInfo[]>(() =>
  (docsQuery.data.value ?? []).map((doc) => {
    const patch = liveProgress.value[doc.id]
    return patch ? { ...doc, ...patch } : doc
  }),
)

const totalChunks = computed(() =>
  documents.value.reduce((sum, d) => sum + (d.chunk_count || 0), 0),
)

const embedNotReady = computed(() => Boolean(embedQuery.data.value && !embedQuery.data.value.ready))

const embedNotReadyText = computed(() => {
  const s = embedQuery.data.value
  if (!s) return ''
  if (s.reason === 'no_api_key') {
    return '远程嵌入未配置 API Key，知识库检索与文档索引暂不可用。请前往 智能体配置 → 向量嵌入 配置。'
  }
  if (s.reason === 'empty_model') {
    return '未配置嵌入模型，知识库检索与文档索引暂不可用。请前往 智能体配置 → 向量嵌入 选择并下载模型。'
  }
  if (s.reason === 'unsupported_model') {
    return `嵌入模型 ${s.model} 不受支持，知识库检索暂不可用。请前往 智能体配置 → 向量嵌入 更换模型。`
  }
  return `本地嵌入模型（${s.model.replace(/^local\//, '')}）尚未下载，知识库检索与文档索引暂不可用。请前往 智能体配置 → 向量嵌入 下载模型或更换供应商。`
})

const docsError = computed(() =>
  docsQuery.error.value instanceof Error ? docsQuery.error.value.message : '',
)

function trackDocProgress(docId: string) {
  if (sseControllers.has(docId)) return
  const controller = new AbortController()
  sseControllers.set(docId, controller)
  subscribeDocumentEvents(
    docId,
    (ev) => {
      const payload = ev.data
      if (!payload) return
      liveProgress.value = {
        ...liveProgress.value,
        [docId]: {
          status: payload.status,
          progress: payload.progress,
          error_message: payload.error_message || '',
          chunk_count: payload.chunk_count ?? liveProgress.value[docId]?.chunk_count,
        },
      }
      if (ev.event === 'done' || payload.status === 'ready' || payload.status === 'failed') {
        sseControllers.delete(docId)
        void invalidateDocs()
        void invalidateKbs()
      }
    },
    controller.signal,
  )
    .catch(() => {
      // ignore closed/aborted SSE stream
    })
    .finally(() => {
      sseControllers.delete(docId)
    })
}

watch(
  () => docsQuery.data.value,
  (list) => {
    for (const doc of list ?? []) {
      if (doc.status === 'pending' || doc.status === 'parsing' || doc.status === 'embedding') {
        trackDocProgress(doc.id)
      }
    }
  },
  { immediate: true },
)

onUnmounted(() => {
  for (const ctrl of sseControllers.values()) {
    ctrl.abort()
  }
  sseControllers.clear()
})

function onUploaded(docIds: string[]) {
  for (const id of docIds) {
    trackDocProgress(id)
  }
  void invalidateDocs()
  void invalidateKbs()
}

function onRetried(docId: string) {
  liveProgress.value = {
    ...liveProgress.value,
    [docId]: { status: 'pending', progress: 0, error_message: '' },
  }
  trackDocProgress(docId)
  void invalidateDocs()
}

function onDeleted() {
  void invalidateDocs()
  void invalidateKbs()
}

function openCreateKb() {
  kbDialogTarget.value = null
  kbDialogTab.value = 'settings'
  kbDialogOpen.value = true
}

function openEditKb(kb: KnowledgeBase, tab: 'settings' | 'members' = 'settings') {
  kbDialogTarget.value = kb
  kbDialogTab.value = tab
  kbDialogOpen.value = true
}

function onKbSaved(saved: KnowledgeBase) {
  activeKbId.value = saved.id
  void invalidateKbs()
  void invalidateDocs()
}

async function executeDeleteKb() {
  const target = confirmDeleteKb.value
  if (!target) return
  deletingKb.value = true
  try {
    await deleteKnowledgeBase(target.id)
    toast.success(`已删除知识库「${target.name}」`)
    confirmDeleteKb.value = null
    if (activeKbId.value === target.id) {
      activeKbId.value = ''
    }
    await invalidateKbs()
    await invalidateDocs()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除知识库失败')
  } finally {
    deletingKb.value = false
  }
}
</script>

<template>
  <div class="mx-auto max-w-5xl space-y-5 px-4 py-5 md:px-8 md:py-6">
    <div class="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
      <div>
        <h1 class="text-xl font-bold tracking-tight md:text-2xl">知识库管理</h1>
        <p class="mt-0.5 text-sm text-muted-foreground">
          管理多知识库权限、上传企业文档并测试混合检索效果
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-3">
        <div v-if="canView" class="flex items-center gap-3 text-xs text-muted-foreground">
          <span>
            知识库：<strong class="tabular-nums text-foreground">{{
              knowledgeBases.length
            }}</strong>
          </span>
          <span>
            文档：<strong class="tabular-nums text-foreground">{{ documents.length }}</strong>
          </span>
          <span>
            文本块：<strong class="tabular-nums text-foreground">{{ totalChunks }}</strong>
          </span>
        </div>
        <Button v-if="canManageKb" size="sm" @click="openCreateKb">
          <Plus class="size-4" />
          新建知识库
        </Button>
      </div>
    </div>

    <!-- Knowledge Base Selector Strip -->
    <div v-if="canView" class="flex flex-wrap items-center gap-2">
      <button
        v-for="kb in knowledgeBases"
        :key="kb.id"
        type="button"
        class="inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors"
        :class="
          kb.id === activeKbId
            ? 'border-primary/50 bg-primary/10 text-primary'
            : 'border-border bg-card text-muted-foreground hover:bg-muted/40 hover:text-foreground'
        "
        @click="activeKbId = kb.id"
      >
        <Lock v-if="kb.visibility === 'restricted'" class="size-3 shrink-0" />
        <Database v-else class="size-3 shrink-0" />
        <span>{{ kb.name }}</span>
        <Badge variant="secondary" class="px-1.5 py-0 text-[10px]">
          {{ kb.visibility === 'restricted' ? '受限' : '公开' }}
        </Badge>
        <span class="tabular-nums text-[10px] opacity-75">{{ kb.doc_count }}</span>
      </button>

      <div v-if="canManageKb && activeKb" class="ml-auto flex items-center gap-1">
        <Button
          v-if="activeKb.visibility === 'restricted'"
          variant="outline"
          size="xs"
          @click="openEditKb(activeKb, 'members')"
        >
          <Users class="size-3" />
          成员
        </Button>
        <Button variant="outline" size="xs" @click="openEditKb(activeKb, 'settings')">
          <Pencil class="size-3" />
          编辑
        </Button>
        <Button
          variant="outline"
          size="xs"
          class="text-muted-foreground hover:border-destructive/40 hover:bg-destructive/10 hover:text-destructive"
          @click="confirmDeleteKb = activeKb"
        >
          <Trash2 class="size-3" />
          删除
        </Button>
      </div>
    </div>

    <Transition name="slide-down">
      <Alert
        v-if="embedNotReady"
        class="border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300"
      >
        <AlertTriangle class="size-4 text-amber-600 dark:text-amber-400" />
        <AlertDescription
          class="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"
        >
          <span class="text-xs">{{ embedNotReadyText }}</span>
          <Button
            v-if="auth.hasPermission('agent.config')"
            as-child
            variant="outline"
            size="xs"
            class="shrink-0 border-amber-500/40 hover:bg-amber-500/10"
          >
            <router-link to="/admin/agent">前往配置</router-link>
          </Button>
        </AlertDescription>
      </Alert>
    </Transition>

    <Tabs v-if="canView || canUpload" v-model="activeTab" class="space-y-4">
      <TabsList class="w-fit">
        <TabsTrigger value="docs">
          <FileText class="size-3.5" />
          文档管理
        </TabsTrigger>
        <TabsTrigger v-if="canView" value="retrieve">
          <Search class="size-3.5" />
          检索测试
        </TabsTrigger>
      </TabsList>

      <Transition :name="tabTransition" mode="out-in">
        <div v-if="activeTab === 'docs'" key="docs" class="space-y-5">
          <Card v-if="canUpload" class="gap-0 overflow-hidden py-0 shadow-xs">
            <CardHeader
              class="border-b border-border/60 bg-muted/30 px-5 py-3.5 [.border-b]:pb-3.5"
            >
              <CardTitle class="text-sm font-semibold">
                上传文档{{ activeKb ? ` — ${activeKb.name}` : '' }}
              </CardTitle>
            </CardHeader>
            <CardContent class="p-5">
              <DocumentUpload
                :kb-id="activeKbId"
                :disabled="embedNotReady"
                :disabled-reason="embedNotReadyText"
                @uploaded="onUploaded"
              />
            </CardContent>
          </Card>

          <Card v-if="canView" class="gap-0 overflow-hidden py-0 shadow-xs">
            <CardContent class="p-4 md:p-5">
              <DocumentList
                :documents="documents"
                :loading="docsQuery.isPending.value && Boolean(activeKbId)"
                :error="docsError"
                @view-detail="activeDocId = $event"
                @deleted="onDeleted"
                @retried="onRetried"
              />
            </CardContent>
          </Card>
        </div>

        <div v-else key="retrieve">
          <RetrievalPlayground :knowledge-bases="knowledgeBases" :active-kb-id="activeKbId" />
        </div>
      </Transition>
    </Tabs>

    <Card v-if="!canUpload && !canView" class="gap-0 py-0 shadow-xs">
      <CardContent class="p-10 text-center">
        <FileText class="mx-auto mb-3 size-8 text-muted-foreground/40" />
        <p class="text-sm text-muted-foreground">你没有知识库的相关权限</p>
        <p class="mt-1 text-xs text-muted-foreground/70">请联系系统管理员获取权限</p>
      </CardContent>
    </Card>

    <DocumentDetailDialog :doc-id="activeDocId" @close="activeDocId = null" />

    <KnowledgeBaseDialog
      v-model:open="kbDialogOpen"
      :kb="kbDialogTarget"
      :initial-tab="kbDialogTab"
      @saved="onKbSaved"
    />

    <ConfirmDialog
      v-if="confirmDeleteKb"
      title="删除知识库"
      :message="`确定删除知识库「${confirmDeleteKb.name}」？其下所有文档与向量索引将被永久删除，不可恢复。`"
      destructive
      :loading="deletingKb"
      @confirm="executeDeleteKb"
      @cancel="confirmDeleteKb = null"
    />
  </div>
</template>
