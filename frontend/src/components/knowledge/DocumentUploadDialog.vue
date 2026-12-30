<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'
import { toast } from 'vue-sonner'
import { FilePlus2, FileText, FolderUp, Plus, Trash2, Upload, X } from '@lucide/vue'
import { createTextDocument, uploadDocumentsBulk } from '@/api/documents'
import { formatFileSize } from '@/utils/format'
import { extractFilesFromDataTransfer } from '@/utils/upload'
import type { DuplicatePolicy, KnowledgeBase } from '@/types'
import {
  DUPLICATE_POLICY_OPTIONS,
  filterKbUploadFiles,
  KB_SUPPORTED_FORMAT_HINT,
  KB_UPLOAD_ACCEPT_ATTR,
} from './kbMeta'
import { Badge } from '@/components/ui/badge'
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
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

const props = defineProps<{
  open: boolean
  kb: KnowledgeBase | null
  initialTab?: 'upload' | 'text'
  initialFiles?: File[]
}>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  uploaded: []
}>()

const activeTab = ref<'upload' | 'text'>('upload')
const isDragging = ref(false)
const fileInputRef = useTemplateRef<HTMLInputElement>('fileInputRef')
const folderInputRef = useTemplateRef<HTMLInputElement>('folderInputRef')

const queuedFiles = ref<File[]>([])
const duplicatePolicy = ref<DuplicatePolicy>('skip')
const uploading = ref(false)
const uploadProgress = ref(0)
const uploadSummary = ref<{
  total: number
  success: number
  skipped: number
  failed: number
  results: Array<{ filename: string; status: string; message?: string }>
} | null>(null)

const docTitle = ref('')
const docFormat = ref<'md' | 'txt'>('md')
const docContent = ref('')
const tagInput = ref('')
const docTags = ref<string[]>([])
const creatingText = ref(false)

const charCount = computed(() => docContent.value.length)

watch(
  () => [props.open, props.initialTab, props.initialFiles],
  ([isOpen]) => {
    if (!isOpen) return
    activeTab.value = props.initialTab || 'upload'
    uploadSummary.value = null
    uploadProgress.value = 0
    isDragging.value = false
    if (props.initialFiles?.length) {
      queuedFiles.value = []
      enqueueFiles(props.initialFiles)
    } else if (!uploading.value) {
      queuedFiles.value = []
    }
    docTitle.value = ''
    docFormat.value = 'md'
    docContent.value = ''
    tagInput.value = ''
    docTags.value = []
  },
  { immediate: true },
)

function enqueueFiles(raw: File[]) {
  if (!raw.length) return
  const filtered = filterKbUploadFiles(raw)
  const existingKeys = new Set(
    queuedFiles.value.map((f) => `${f.name}:${f.size}:${f.lastModified}`),
  )
  const next = [...queuedFiles.value]
  for (const file of filtered.accepted) {
    const k = `${file.name}:${file.size}:${file.lastModified}`
    if (!existingKeys.has(k)) {
      existingKeys.add(k)
      next.push(file)
    }
  }
  queuedFiles.value = next
  if (filtered.skippedUnsupported.length) {
    toast.info(`已忽略 ${filtered.skippedUnsupported.length} 个不支持格式的文件（知识库不含图片）`)
  }
  if (filtered.skippedOversized.length) {
    toast.warning(`已忽略 ${filtered.skippedOversized.length} 个超过 100MB 上限的文件`)
  }
}

function triggerSelectFiles() {
  fileInputRef.value?.click()
}

function triggerSelectFolder() {
  folderInputRef.value?.click()
}

function onFilesPicked(ev: Event) {
  const input = ev.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  enqueueFiles(files)
}

function onDragOver(ev: DragEvent) {
  ev.preventDefault()
  isDragging.value = true
}

function onDragLeave() {
  isDragging.value = false
}

async function onDrop(ev: DragEvent) {
  ev.preventDefault()
  isDragging.value = false
  if (!ev.dataTransfer) return
  const files = await extractFilesFromDataTransfer(ev.dataTransfer)
  enqueueFiles(files)
}

function removeQueuedFile(index: number) {
  queuedFiles.value = queuedFiles.value.filter((_, idx) => idx !== index)
}

function clearQueue() {
  queuedFiles.value = []
  uploadSummary.value = null
}

function selectPolicy(val: DuplicatePolicy) {
  duplicatePolicy.value = val
}

function selectFormat(fmt: 'md' | 'txt') {
  docFormat.value = fmt
}

function addTag() {
  const val = tagInput.value.trim()
  if (!val) return
  if (!docTags.value.includes(val)) {
    docTags.value = [...docTags.value, val]
  }
  tagInput.value = ''
}

function removeTag(tag: string) {
  docTags.value = docTags.value.filter((t) => t !== tag)
}

function closeDialog() {
  emit('update:open', false)
}

function formatResultLabel(status: string): string {
  if (status === 'skipped') return '已跳过'
  if (status === 'overwritten') return '已更新版本'
  if (status === 'failed') return '失败'
  return '已入队'
}

async function submitUpload() {
  if (!props.kb || !queuedFiles.value.length || uploading.value) return
  uploading.value = true
  uploadProgress.value = 0
  uploadSummary.value = null
  const allResults: Array<{ filename: string; status: string; message?: string }> = []
  let totalSuccess = 0
  let totalSkipped = 0
  let totalFailed = 0
  const batchSize = 20
  const totalFiles = queuedFiles.value.length

  try {
    for (let i = 0; i < totalFiles; i += batchSize) {
      const slice = queuedFiles.value.slice(i, i + batchSize)
      const res = await uploadDocumentsBulk(
        slice,
        (pct) => {
          const overall = ((i + (slice.length * pct) / 100) / totalFiles) * 100
          uploadProgress.value = Math.min(100, Math.round(overall))
        },
        props.kb.id,
        duplicatePolicy.value,
      )
      totalSuccess += res.success || 0
      totalSkipped += res.skipped || 0
      totalFailed += res.failed || 0
      for (const r of res.results || []) {
        allResults.push({ filename: r.filename, status: r.status, message: r.message })
      }
    }
    uploadProgress.value = 100
    uploadSummary.value = {
      total: totalFiles,
      success: totalSuccess,
      skipped: totalSkipped,
      failed: totalFailed,
      results: allResults,
    }
    queuedFiles.value = []
    emit('uploaded')
    if (totalFailed === 0) {
      toast.success(`批量处理完成：入队 ${totalSuccess}，跳过 ${totalSkipped}`)
    } else {
      toast.warning(`上传完成：成功 ${totalSuccess}，跳过 ${totalSkipped}，失败 ${totalFailed}`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量上传失败')
  } finally {
    uploading.value = false
  }
}

async function submitTextDoc() {
  if (!props.kb || !docTitle.value.trim() || !docContent.value.trim() || creatingText.value) return
  creatingText.value = true
  try {
    const created = await createTextDocument(props.kb.id, {
      title: docTitle.value.trim(),
      content: docContent.value,
      format: docFormat.value,
      tags: docTags.value,
    })
    toast.success(`已创建知识条目「${created.filename}」`)
    emit('uploaded')
    emit('update:open', false)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '在线创建知识失败')
  } finally {
    creatingText.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="closeDialog">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <div class="flex items-center gap-2">
          <Upload class="size-4 text-muted-foreground" />
          <DialogTitle class="text-base">导入知识文档</DialogTitle>
        </div>
        <DialogDescription class="text-xs">
          目标知识库：<span class="font-medium text-foreground">{{ kb?.name || '未选择' }}</span>
        </DialogDescription>
      </DialogHeader>

      <Tabs v-model="activeTab" class="pt-1">
        <TabsList class="grid w-full grid-cols-2">
          <TabsTrigger value="upload" class="text-xs">
            <Upload class="size-3.5" />
            文件与文件夹上传
          </TabsTrigger>
          <TabsTrigger value="text" class="text-xs">
            <FilePlus2 class="size-3.5" />
            在线文本录入
          </TabsTrigger>
        </TabsList>

        <TabsContent value="upload" class="mt-4 space-y-4">
          <div
            class="flex flex-col items-center justify-center rounded-2xl border border-dashed px-6 py-8 text-center transition-colors"
            :class="
              isDragging
                ? 'border-foreground bg-surface-subtle'
                : 'border-border bg-surface-subtle/50 hover:border-foreground/30'
            "
            @dragover="onDragOver"
            @dragleave="onDragLeave"
            @drop="onDrop"
          >
            <Upload class="size-6 text-muted-foreground" />
            <p class="mt-2 text-xs font-medium">拖拽文件或文件夹到此处</p>
            <p class="mt-1 max-w-md text-[11px] text-muted-foreground">
              支持 {{ KB_SUPPORTED_FORMAT_HINT }}
            </p>
            <div class="mt-3 flex flex-wrap justify-center gap-2">
              <Button
                variant="outline"
                size="sm"
                class="h-8 rounded-full px-3.5 text-xs"
                @click="triggerSelectFiles"
              >
                <FileText class="size-3.5" />
                选择文件
              </Button>
              <Button
                variant="outline"
                size="sm"
                class="h-8 rounded-full px-3.5 text-xs"
                @click="triggerSelectFolder"
              >
                <FolderUp class="size-3.5" />
                选择文件夹
              </Button>
            </div>
            <input
              ref="fileInputRef"
              type="file"
              multiple
              :accept="KB_UPLOAD_ACCEPT_ATTR"
              class="hidden"
              @change="onFilesPicked"
            />
            <input
              ref="folderInputRef"
              type="file"
              webkitdirectory
              multiple
              class="hidden"
              @change="onFilesPicked"
            />
          </div>

          <div class="space-y-2">
            <Label class="text-xs">重复内容去重策略（SHA-256）</Label>
            <div class="grid gap-2 sm:grid-cols-3">
              <button
                v-for="opt in DUPLICATE_POLICY_OPTIONS"
                :key="opt.value"
                type="button"
                class="cursor-pointer rounded-xl border px-3 py-2 text-left transition-all duration-150"
                :class="
                  duplicatePolicy === opt.value
                    ? 'border-foreground bg-foreground text-background'
                    : 'border-border bg-card hover:bg-surface-subtle'
                "
                @click="selectPolicy(opt.value)"
              >
                <p class="text-xs font-medium">{{ opt.label }}</p>
                <p
                  class="mt-0.5 text-[10px]"
                  :class="
                    duplicatePolicy === opt.value ? 'text-background/75' : 'text-muted-foreground'
                  "
                >
                  {{ opt.description }}
                </p>
              </button>
            </div>
          </div>

          <div v-if="queuedFiles.length" class="space-y-2">
            <div class="flex items-center justify-between text-xs">
              <span class="font-medium">待上传队列（{{ queuedFiles.length }}）</span>
              <button
                type="button"
                class="cursor-pointer text-[11px] text-muted-foreground hover:text-foreground"
                @click="clearQueue"
              >
                清空队列
              </button>
            </div>
            <div
              class="max-h-40 divide-y divide-border/70 overflow-y-auto rounded-xl border border-border"
            >
              <div
                v-for="(file, idx) in queuedFiles"
                :key="`${file.name}-${idx}`"
                class="flex items-center justify-between gap-2 px-3 py-2 text-xs"
              >
                <div class="min-w-0">
                  <p class="truncate font-medium">{{ file.webkitRelativePath || file.name }}</p>
                  <p class="text-[10.5px] tabular-nums text-muted-foreground">
                    {{ formatFileSize(file.size) }}
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="移除文件"
                  @click="removeQueuedFile(idx)"
                >
                  <Trash2 class="size-3.5 text-muted-foreground" />
                </Button>
              </div>
            </div>
          </div>

          <div v-if="uploading" class="space-y-1.5">
            <div class="flex items-center justify-between text-[11px] text-muted-foreground">
              <span>正在上传并提交解析...</span>
              <span class="font-mono tabular-nums">{{ uploadProgress }}%</span>
            </div>
            <Progress :model-value="uploadProgress" class="h-1.5" />
          </div>

          <div
            v-if="uploadSummary"
            class="space-y-2 rounded-xl border border-border bg-surface-subtle p-3 text-xs"
          >
            <p class="font-medium">
              上传结果：共 {{ uploadSummary.total }} · 入队 {{ uploadSummary.success }} · 跳过
              {{ uploadSummary.skipped }} · 失败 {{ uploadSummary.failed }}
            </p>
            <div class="max-h-32 space-y-1 overflow-y-auto">
              <div
                v-for="(r, idx) in uploadSummary.results"
                :key="`${r.filename}-${idx}`"
                class="flex items-center justify-between gap-2 text-[11px]"
              >
                <span class="truncate">{{ r.filename }}</span>
                <span
                  class="shrink-0 rounded-full px-2 py-0.5 text-[10px]"
                  :class="
                    r.status === 'failed'
                      ? 'bg-destructive/10 text-destructive'
                      : r.status === 'skipped'
                        ? 'bg-muted text-muted-foreground'
                        : 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  "
                >
                  {{ formatResultLabel(r.status) }}
                  <template v-if="r.message"> · {{ r.message }}</template>
                </span>
              </div>
            </div>
          </div>

          <DialogFooter class="gap-2 pt-1">
            <Button variant="outline" size="sm" class="rounded-full" @click="closeDialog">
              关闭
            </Button>
            <Button
              size="sm"
              class="rounded-full px-5"
              :disabled="!kb || !queuedFiles.length || uploading"
              @click="submitUpload"
            >
              {{ uploading ? '上传中...' : `开始上传（${queuedFiles.length}）` }}
            </Button>
          </DialogFooter>
        </TabsContent>

        <TabsContent value="text" class="mt-4 space-y-3.5">
          <div class="grid gap-3 sm:grid-cols-3">
            <div class="space-y-1.5 sm:col-span-2">
              <Label for="kb-text-title" class="text-xs">条目标题 *</Label>
              <Input
                id="kb-text-title"
                v-model="docTitle"
                placeholder="例如：2026年Q1值班排班规则"
                class="h-9 text-xs"
              />
            </div>
            <div class="space-y-1.5">
              <Label class="text-xs">格式</Label>
              <div class="flex gap-1.5 pt-0.5">
                <button
                  type="button"
                  class="flex-1 cursor-pointer rounded-full border py-1.5 text-xs transition-colors"
                  :class="
                    docFormat === 'md'
                      ? 'border-foreground bg-foreground text-background'
                      : 'border-border text-muted-foreground hover:text-foreground'
                  "
                  @click="selectFormat('md')"
                >
                  Markdown
                </button>
                <button
                  type="button"
                  class="flex-1 cursor-pointer rounded-full border py-1.5 text-xs transition-colors"
                  :class="
                    docFormat === 'txt'
                      ? 'border-foreground bg-foreground text-background'
                      : 'border-border text-muted-foreground hover:text-foreground'
                  "
                  @click="selectFormat('txt')"
                >
                  纯文本
                </button>
              </div>
            </div>
          </div>

          <div class="space-y-1.5">
            <div class="flex items-center justify-between">
              <Label for="kb-text-content" class="text-xs">正文内容 *</Label>
              <span class="font-mono text-[10.5px] tabular-nums text-muted-foreground">
                {{ charCount }} 字符
              </span>
            </div>
            <Textarea
              id="kb-text-content"
              v-model="docContent"
              rows="9"
              placeholder="输入规章制度、FAQ 问答对或技术说明..."
              class="font-mono text-xs"
            />
          </div>

          <div class="space-y-1.5">
            <Label class="text-xs">文档标签</Label>
            <div class="flex gap-1.5">
              <Input
                v-model="tagInput"
                placeholder="输入标签回车添加..."
                class="h-8 text-xs"
                @keydown.enter.prevent="addTag"
              />
              <Button
                variant="outline"
                size="sm"
                class="h-8 rounded-full px-3 text-xs"
                @click="addTag"
              >
                <Plus class="size-3.5" />
                添加
              </Button>
            </div>
            <div v-if="docTags.length" class="flex flex-wrap gap-1 pt-0.5">
              <Badge
                v-for="tag in docTags"
                :key="tag"
                variant="secondary"
                class="gap-1 rounded-full text-[10.5px]"
              >
                {{ tag }}
                <button
                  type="button"
                  class="cursor-pointer hover:text-destructive"
                  :aria-label="`移除标签 ${tag}`"
                  @click="removeTag(tag)"
                >
                  <X class="size-2.5" />
                </button>
              </Badge>
            </div>
          </div>

          <DialogFooter class="gap-2 pt-1">
            <Button variant="outline" size="sm" class="rounded-full" @click="closeDialog">
              取消
            </Button>
            <Button
              size="sm"
              class="rounded-full px-5"
              :disabled="!kb || !docTitle.trim() || !docContent.trim() || creatingText"
              @click="submitTextDoc"
            >
              {{ creatingText ? '创建中...' : '创建并索引' }}
            </Button>
          </DialogFooter>
        </TabsContent>
      </Tabs>
    </DialogContent>
  </Dialog>
</template>
