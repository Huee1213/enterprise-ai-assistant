<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import * as mammoth from 'mammoth'
import { toast } from 'vue-sonner'
import { Download, FileText, Loader2 } from '@lucide/vue'
import { fetchDocumentArrayBuffer, fetchDocumentBlob, getDocumentDetail } from '@/api/documents'
import { useAuthStore } from '@/stores/auth'
import { useTabDirection } from '@/composables/useTabDirection'
import { parseCsvTable } from '@/utils/csv'
import { formatFileSize } from '@/utils/format'
import { renderMarkdown, sanitizeHtml } from '@/utils/markdown'
import type { DocumentDetail } from '@/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

interface Props {
  docId: string | null
}

const props = defineProps<Props>()
const emit = defineEmits<{
  close: []
}>()

const auth = useAuthStore()
const detailDoc = ref<DocumentDetail | null>(null)
const loadingDetail = ref(false)
const activeTab = ref<'original' | 'chunks'>('original')
const tabTransition = useTabDirection(activeTab, ['original', 'chunks'] as const)

const pdfBlobUrl = ref('')
const loadingPdf = ref(false)
const docxHtml = ref('')
const loadingDocx = ref(false)
const csvHeaders = ref<string[]>([])
const csvRows = ref<string[][]>([])

const isMarkdown = computed(() => detailDoc.value?.content_type?.toLowerCase() === 'md')
const isPdf = computed(() => detailDoc.value?.content_type?.toLowerCase() === 'pdf')
const isDocx = computed(() => detailDoc.value?.content_type?.toLowerCase() === 'docx')
const isCsv = computed(() => detailDoc.value?.content_type?.toLowerCase() === 'csv')

const renderedMd = computed(() =>
  isMarkdown.value && detailDoc.value?.original_content
    ? renderMarkdown(detailDoc.value.original_content)
    : '',
)

function cleanupPreviewResources() {
  if (pdfBlobUrl.value) {
    URL.revokeObjectURL(pdfBlobUrl.value)
    pdfBlobUrl.value = ''
  }
  docxHtml.value = ''
  csvHeaders.value = []
  csvRows.value = []
}

async function loadPdf(id: string) {
  loadingPdf.value = true
  try {
    const blob = await fetchDocumentBlob(id)
    if (props.docId === id) {
      pdfBlobUrl.value = URL.createObjectURL(blob)
    }
  } catch {
    pdfBlobUrl.value = ''
  } finally {
    loadingPdf.value = false
  }
}

async function loadDocx(id: string) {
  loadingDocx.value = true
  try {
    const buf = await fetchDocumentArrayBuffer(id)
    const result = await mammoth.convertToHtml({ arrayBuffer: buf })
    if (props.docId === id) {
      docxHtml.value = sanitizeHtml(result.value)
    }
  } catch {
    docxHtml.value = ''
  } finally {
    loadingDocx.value = false
  }
}

async function loadDetail(id: string) {
  cleanupPreviewResources()
  detailDoc.value = null
  activeTab.value = 'original'
  loadingDetail.value = true
  try {
    const data = await getDocumentDetail(id)
    if (props.docId !== id) return
    detailDoc.value = data
    const type = data.content_type?.toLowerCase()
    if (type === 'pdf') void loadPdf(id)
    else if (type === 'docx') void loadDocx(id)
    else if (type === 'csv') {
      const parsed = parseCsvTable(data.original_content || '')
      csvHeaders.value = parsed.headers
      csvRows.value = parsed.rows
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载文档详情失败')
    emit('close')
  } finally {
    loadingDetail.value = false
  }
}

async function downloadFile() {
  if (!detailDoc.value) return
  try {
    const blob = await fetchDocumentBlob(detailDoc.value.id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = detailDoc.value.filename
    a.click()
    URL.revokeObjectURL(url)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '下载文件失败')
  }
}

watch(
  () => props.docId,
  (id) => {
    if (id) void loadDetail(id)
    else {
      cleanupPreviewResources()
      detailDoc.value = null
    }
  },
  { immediate: true },
)

onUnmounted(cleanupPreviewResources)
</script>

<template>
  <Dialog :open="Boolean(props.docId)" @update:open="(v) => !v && emit('close')">
    <DialogContent class="flex max-h-[88vh] max-w-3xl flex-col overflow-hidden">
      <DialogHeader class="pr-6">
        <DialogTitle class="truncate text-base">
          {{ detailDoc?.filename || '文档详情' }}
        </DialogTitle>
        <DialogDescription v-if="detailDoc" class="flex flex-wrap items-center gap-2 text-xs">
          <span>{{ formatFileSize(detailDoc.size) }}</span>
          <span>·</span>
          <span>{{ detailDoc.chunk_count }} 个文本块</span>
          <Badge variant="outline" class="text-[10px]">
            {{ detailDoc.content_type?.toUpperCase() }}
          </Badge>
          <Button
            v-if="auth.hasPermission('documents.download')"
            variant="link"
            size="xs"
            class="h-auto p-0 text-xs"
            @click="downloadFile"
          >
            <Download class="size-3" />
            下载原文件
          </Button>
        </DialogDescription>
      </DialogHeader>

      <div v-if="loadingDetail" class="flex items-center justify-center py-14">
        <Loader2 class="size-6 animate-spin text-primary" />
      </div>

      <Tabs
        v-else-if="detailDoc"
        v-model="activeTab"
        class="flex min-h-0 flex-1 flex-col overflow-hidden"
      >
        <TabsList class="w-fit shrink-0">
          <TabsTrigger value="original">原始内容</TabsTrigger>
          <TabsTrigger value="chunks">文本块 ({{ detailDoc.chunks?.length || 0 }})</TabsTrigger>
        </TabsList>

        <div
          class="mt-3 min-h-0 flex-1 overflow-y-auto overflow-x-clip pr-1 [scrollbar-gutter:stable]"
        >
          <Transition :name="tabTransition" mode="out-in">
            <div v-if="activeTab === 'original'" key="original" role="tabpanel">
              <div v-if="isMarkdown" class="markdown-content text-sm" v-html="renderedMd" />

              <div v-else-if="isPdf" class="space-y-2 text-center">
                <div v-if="loadingPdf" class="py-12 text-sm text-muted-foreground">
                  加载 PDF 中...
                </div>
                <iframe
                  v-else-if="pdfBlobUrl"
                  :src="pdfBlobUrl"
                  class="h-[58vh] w-full rounded-lg border border-border"
                />
                <div v-else class="py-12 text-sm text-muted-foreground">PDF 暂无法内联预览</div>
              </div>

              <div v-else-if="isCsv" class="space-y-2">
                <div class="overflow-x-auto rounded-lg border border-border">
                  <Table>
                    <TableHeader>
                      <TableRow class="bg-muted/40 hover:bg-muted/40">
                        <TableHead
                          v-for="(h, i) in csvHeaders"
                          :key="i"
                          class="whitespace-nowrap text-xs"
                        >
                          {{ h }}
                        </TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      <TableRow v-for="(row, ri) in csvRows" :key="ri">
                        <TableCell
                          v-for="(cell, ci) in row"
                          :key="ci"
                          class="whitespace-nowrap text-xs"
                        >
                          {{ cell }}
                        </TableCell>
                      </TableRow>
                    </TableBody>
                  </Table>
                </div>
                <p class="text-xs text-muted-foreground">共 {{ csvRows.length }} 行数据</p>
              </div>

              <div v-else-if="isDocx">
                <div v-if="loadingDocx" class="py-10 text-center text-sm text-muted-foreground">
                  转换 DOCX 预览中...
                </div>
                <div v-else-if="docxHtml" class="docx-preview text-sm" v-html="docxHtml" />
                <div
                  v-else
                  class="rounded-lg border border-border bg-muted/20 p-8 text-center space-y-2"
                >
                  <FileText class="mx-auto size-8 text-muted-foreground" />
                  <p class="text-sm font-medium">无法在线预览该 DOCX 文件</p>
                  <Button
                    v-if="auth.hasPermission('documents.download')"
                    size="sm"
                    @click="downloadFile"
                  >
                    <Download class="size-3.5" />
                    下载原文件
                  </Button>
                </div>
              </div>

              <pre
                v-else
                class="whitespace-pre-wrap font-sans text-xs leading-relaxed text-foreground/90"
                >{{ detailDoc.original_content }}</pre>
            </div>

            <div v-else key="chunks" role="tabpanel">
              <p
                v-if="!detailDoc.chunks || detailDoc.chunks.length === 0"
                class="py-10 text-center text-sm text-muted-foreground"
              >
                暂无文本块数据（重新上传文档后可查看）
              </p>
              <div v-else class="space-y-2.5">
                <div
                  v-for="chunk in detailDoc.chunks"
                  :key="chunk.index"
                  class="rounded-lg border border-border p-3"
                >
                  <div class="mb-1.5 flex items-center gap-2">
                    <Badge variant="secondary" class="font-mono text-[10px]">
                      #{{ chunk.index }}
                    </Badge>
                    <span class="text-[11px] text-muted-foreground">
                      {{ chunk.content?.length || 0 }} 字符
                    </span>
                  </div>
                  <p class="whitespace-pre-wrap text-xs leading-relaxed text-foreground/85">
                    {{ chunk.content || '(空)' }}
                  </p>
                </div>
              </div>
            </div>
          </Transition>
        </div>
      </Tabs>
    </DialogContent>
  </Dialog>
</template>
