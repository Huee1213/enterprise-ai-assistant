<script setup lang="ts">
import { computed, ref } from 'vue'
import { AlertTriangle, FileText } from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import {
  useDocumentsQuery,
  useEmbeddingStatusQuery,
  useInvalidateDocuments,
} from '@/queries/documents'
import DocumentUpload from '@/components/documents/DocumentUpload.vue'
import DocumentList from '@/components/documents/DocumentList.vue'
import DocumentDetailDialog from '@/components/documents/DocumentDetailDialog.vue'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

const auth = useAuthStore()
const canView = computed(() => auth.hasPermission('documents.view'))
const canUpload = computed(() => auth.hasPermission('documents.upload'))

const docsQuery = useDocumentsQuery(canView)
const embedQuery = useEmbeddingStatusQuery(true)
const invalidateDocs = useInvalidateDocuments()

const activeDocId = ref<string | null>(null)

const documents = computed(() => docsQuery.data.value ?? [])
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
</script>

<template>
  <div class="mx-auto max-w-5xl space-y-5 px-4 py-5 md:px-8 md:py-6">
    <div class="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
      <div>
        <h1 class="text-xl font-bold tracking-tight md:text-2xl">文档管理</h1>
        <p class="mt-0.5 text-sm text-muted-foreground">上传企业文档以构建智能检索知识库</p>
      </div>
      <div v-if="canView" class="flex items-center gap-4 text-xs text-muted-foreground">
        <span>
          文档：<strong class="tabular-nums text-foreground">{{ documents.length }}</strong>
        </span>
        <span>
          文本块：<strong class="tabular-nums text-foreground">{{ totalChunks }}</strong>
        </span>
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

    <Card v-if="canUpload" class="gap-0 overflow-hidden py-0 shadow-xs">
      <CardHeader class="border-b border-border/60 bg-muted/30 px-5 py-3.5 [.border-b]:pb-3.5">
        <CardTitle class="text-sm font-semibold">上传文档</CardTitle>
      </CardHeader>
      <CardContent class="p-5">
        <DocumentUpload
          :disabled="embedNotReady"
          :disabled-reason="embedNotReadyText"
          @uploaded="invalidateDocs()"
        />
      </CardContent>
    </Card>

    <Card v-if="canView" class="gap-0 overflow-hidden py-0 shadow-xs">
      <CardContent class="p-4 md:p-5">
        <DocumentList
          :documents="documents"
          :loading="docsQuery.isPending.value"
          :error="docsError"
          @view-detail="activeDocId = $event"
          @deleted="invalidateDocs()"
        />
      </CardContent>
    </Card>

    <Card v-if="!canUpload && !canView" class="gap-0 py-0 shadow-xs">
      <CardContent class="p-10 text-center">
        <FileText class="mx-auto mb-3 size-8 text-muted-foreground/40" />
        <p class="text-sm text-muted-foreground">你没有知识库的相关权限</p>
        <p class="mt-1 text-xs text-muted-foreground/70">请联系系统管理员获取权限</p>
      </CardContent>
    </Card>

    <DocumentDetailDialog :doc-id="activeDocId" @close="activeDocId = null" />
  </div>
</template>
