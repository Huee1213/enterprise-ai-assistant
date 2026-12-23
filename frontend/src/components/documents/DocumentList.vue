<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { Eye, FileText, Loader2, RotateCcw, Search, Trash2, X } from '@lucide/vue'
import { batchDeleteDocuments, deleteDocument } from '@/api/documents'
import { retryDocument } from '@/api/knowledge'
import type { DocumentInfo } from '@/types'
import { useAuthStore } from '@/stores/auth'
import { formatFileSize } from '@/utils/format'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface Props {
  documents: DocumentInfo[]
  loading?: boolean
  error?: string
}

const props = withDefaults(defineProps<Props>(), {
  loading: false,
  error: '',
})

const emit = defineEmits<{
  viewDetail: [docId: string]
  deleted: []
  retried: [docId: string]
}>()

const auth = useAuthStore()
const searchQuery = ref('')
const selectedIds = ref<Set<string>>(new Set())
const confirmDeleteIds = ref<string[] | null>(null)
const deleting = ref(false)
const retryingId = ref<string | null>(null)

const filteredDocuments = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return props.documents
  return props.documents.filter(
    (d) => d.filename.toLowerCase().includes(q) || (d.content_type || '').toLowerCase().includes(q),
  )
})

const hasQuery = computed(() => searchQuery.value.trim().length > 0)

// Check subset inclusion accurately against currently visible filtered documents
const selectedVisibleCount = computed(
  () => filteredDocuments.value.filter((d) => selectedIds.value.has(d.id)).length,
)

const allSelected = computed(
  () =>
    filteredDocuments.value.length > 0 &&
    selectedVisibleCount.value === filteredDocuments.value.length,
)

const someSelected = computed(
  () =>
    selectedVisibleCount.value > 0 && selectedVisibleCount.value < filteredDocuments.value.length,
)

function statusMeta(doc: DocumentInfo): { label: string; className: string; spinning: boolean } {
  const st = doc.status || 'ready'
  if (st === 'ready') {
    return {
      label: '已就绪',
      className: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
      spinning: false,
    }
  }
  if (st === 'pending') {
    return {
      label: '排队中',
      className: 'border-border bg-muted text-muted-foreground',
      spinning: true,
    }
  }
  if (st === 'parsing') {
    return {
      label: `解析中 ${doc.progress ?? 0}%`,
      className: 'border-primary/40 bg-primary/10 text-primary',
      spinning: true,
    }
  }
  if (st === 'embedding') {
    return {
      label: `向量化 ${doc.progress ?? 0}%`,
      className: 'border-primary/40 bg-primary/10 text-primary',
      spinning: true,
    }
  }
  return {
    label: '失败',
    className: 'border-destructive/40 bg-destructive/10 text-destructive',
    spinning: false,
  }
}

function toggleSelect(id: string) {
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedIds.value = next
}

function toggleSelectAll() {
  const next = new Set(selectedIds.value)
  if (allSelected.value) {
    for (const d of filteredDocuments.value) next.delete(d.id)
  } else {
    for (const d of filteredDocuments.value) next.add(d.id)
  }
  selectedIds.value = next
}

async function handleRetry(docId: string) {
  if (retryingId.value) return
  retryingId.value = docId
  try {
    await retryDocument(docId)
    toast.success('已重新加入解析队列')
    emit('retried', docId)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重试失败')
  } finally {
    retryingId.value = null
  }
}

async function executeDelete() {
  const ids = confirmDeleteIds.value
  if (!ids || ids.length === 0) return
  deleting.value = true
  try {
    if (ids.length === 1) {
      await deleteDocument(ids[0])
    } else {
      await batchDeleteDocuments(ids)
    }
    toast.success(ids.length === 1 ? '文档已删除' : `已删除 ${ids.length} 个文档`)
    selectedIds.value = new Set()
    confirmDeleteIds.value = null
    emit('deleted')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除文档失败')
    confirmDeleteIds.value = null
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div>
    <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
      <h3 class="text-sm font-semibold">已上传文档</h3>
      <div class="flex items-center gap-2">
        <div class="relative">
          <Search
            class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground/60"
          />
          <Input
            v-model="searchQuery"
            placeholder="搜索文件名..."
            class="h-8 w-44 sm:w-56 pl-8 pr-7 text-xs"
          />
          <button
            v-if="hasQuery"
            type="button"
            class="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            aria-label="清除搜索"
            @click="searchQuery = ''"
          >
            <X class="size-3.5" />
          </button>
        </div>

        <Button
          v-if="auth.hasPermission('documents.delete') && selectedIds.size > 0"
          variant="destructive"
          size="xs"
          @click="confirmDeleteIds = Array.from(selectedIds)"
        >
          <Trash2 class="size-3.5" />
          删除 ({{ selectedIds.size }})
        </Button>
      </div>
    </div>

    <div v-if="props.loading" class="flex justify-center py-8">
      <Loader2 class="size-6 animate-spin text-primary" />
    </div>

    <p v-else-if="props.error" class="py-4 text-sm text-destructive">{{ props.error }}</p>

    <p
      v-else-if="props.documents.length === 0"
      class="py-8 text-center text-sm text-muted-foreground"
    >
      暂无上传文档
    </p>

    <p
      v-else-if="hasQuery && filteredDocuments.length === 0"
      class="py-8 text-center text-sm text-muted-foreground"
    >
      未找到匹配的文档
    </p>

    <div v-else class="space-y-2">
      <div
        v-if="auth.hasPermission('documents.delete')"
        class="flex items-center gap-2 border-b border-border pb-2 text-xs text-muted-foreground"
      >
        <label class="flex cursor-pointer select-none items-center gap-2">
          <Checkbox
            :model-value="allSelected ? true : someSelected ? 'indeterminate' : false"
            @update:model-value="toggleSelectAll"
          />
          <span>
            {{ selectedIds.size > 0 ? `已选 ${selectedIds.size} 项` : '全选当前列表' }}
          </span>
        </label>
      </div>

      <div
        v-for="doc in filteredDocuments"
        :key="doc.id"
        class="flex items-center justify-between gap-2 rounded-lg border border-border p-3 transition-colors hover:bg-muted/30"
        :class="selectedIds.has(doc.id) ? 'border-primary/40 bg-primary/5' : ''"
      >
        <div class="flex min-w-0 flex-1 items-center gap-3">
          <Checkbox
            v-if="auth.hasPermission('documents.delete')"
            :model-value="selectedIds.has(doc.id)"
            @update:model-value="toggleSelect(doc.id)"
          />
          <div
            class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
          >
            <FileText class="size-4" />
          </div>
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center gap-2">
              <p class="truncate text-sm font-medium">{{ doc.filename }}</p>
              <Tooltip v-if="doc.status === 'failed' && doc.error_message">
                <TooltipTrigger as-child>
                  <Badge variant="outline" class="text-[10px]" :class="statusMeta(doc).className">
                    {{ statusMeta(doc).label }}
                  </Badge>
                </TooltipTrigger>
                <TooltipContent side="top" class="max-w-xs text-xs">
                  {{ doc.error_message }}
                </TooltipContent>
              </Tooltip>
              <Badge
                v-else
                variant="outline"
                class="gap-1 text-[10px] tabular-nums"
                :class="statusMeta(doc).className"
              >
                <Loader2 v-if="statusMeta(doc).spinning" class="size-2.5 animate-spin" />
                {{ statusMeta(doc).label }}
              </Badge>
            </div>
            <p class="text-xs text-muted-foreground">
              {{ doc.chunk_count }} 个文本块
              <span v-if="doc.size"> · {{ formatFileSize(doc.size) }}</span>
              <span
                v-if="doc.status === 'failed' && doc.error_message"
                class="ml-1 text-destructive"
              >
                · {{ doc.error_message }}
              </span>
            </p>
          </div>
        </div>

        <div class="flex shrink-0 items-center gap-1">
          <Button
            v-if="doc.status === 'failed' && auth.hasPermission('documents.upload')"
            variant="ghost"
            size="xs"
            :disabled="retryingId === doc.id"
            @click="handleRetry(doc.id)"
          >
            <Loader2 v-if="retryingId === doc.id" class="size-3.5 animate-spin" />
            <RotateCcw v-else class="size-3.5" />
            重试
          </Button>
          <Button variant="ghost" size="xs" @click="emit('viewDetail', doc.id)">
            <Eye class="size-3.5" />
            查看
          </Button>
          <Button
            v-if="auth.hasPermission('documents.delete')"
            variant="ghost"
            size="xs"
            class="text-muted-foreground hover:text-destructive hover:bg-destructive/10"
            @click="confirmDeleteIds = [doc.id]"
          >
            <Trash2 class="size-3.5" />
            删除
          </Button>
        </div>
      </div>
    </div>

    <ConfirmDialog
      v-if="confirmDeleteIds"
      title="删除文档"
      :message="
        confirmDeleteIds.length === 1
          ? '确定删除此文档？删除后文本块将从知识库中移除，不可恢复。'
          : `确定删除选中的 ${confirmDeleteIds.length} 个文档？删除后文本块将从知识库中移除，不可恢复。`
      "
      destructive
      :loading="deleting"
      @confirm="executeDelete"
      @cancel="confirmDeleteIds = null"
    />
  </div>
</template>
