<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import { toast } from 'vue-sonner'
import { AlertTriangle, CheckCircle2, Loader2, ShieldAlert, Upload } from '@lucide/vue'
import { uploadDocument, uploadDocumentsBulk } from '@/api/documents'
import { useAuthStore } from '@/stores/auth'
import { Progress } from '@/components/ui/progress'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'

interface Props {
  kbId?: string
  disabled?: boolean
  disabledReason?: string
}

const props = withDefaults(defineProps<Props>(), {
  kbId: '',
  disabled: false,
  disabledReason: '',
})

const emit = defineEmits<{
  uploaded: [docIds: string[]]
}>()

const auth = useAuthStore()
const ACCEPTED_TYPES = '.txt,.md,.pdf,.docx,.xlsx,.csv,.html,.htm'
const ACCEPTED_EXTS = new Set(['.txt', '.md', '.pdf', '.docx', '.xlsx', '.csv', '.html', '.htm'])
const ACCEPTED_STATUSES = new Set([
  'success',
  'accepted',
  'pending',
  'parsing',
  'embedding',
  'ready',
])
const MAX_SIZE = 500 * 1024 * 1024

const dragDepth = ref(0)
const isDragging = computed(() => dragDepth.value > 0)
const isUploading = ref(false)
const uploadPercent = ref(0)
const error = ref('')
const progressText = ref('')
const lastSummary = ref<{ success: number; failed: number; details: string[] } | null>(null)
const fileInput = useTemplateRef<HTMLInputElement>('fileInput')

const effectiveDisabled = computed(() => props.disabled || !props.kbId)

function onDragEnter(e: DragEvent) {
  if (effectiveDisabled.value) return
  e.preventDefault()
  dragDepth.value++
}

function onDragOver(e: DragEvent) {
  if (effectiveDisabled.value) return
  e.preventDefault()
}

function onDragLeave() {
  if (dragDepth.value > 0) dragDepth.value--
}

async function onDrop(e: DragEvent) {
  e.preventDefault()
  dragDepth.value = 0
  if (effectiveDisabled.value) return
  const files = e.dataTransfer?.files
  if (files?.length) {
    await handleFiles(Array.from(files))
  }
}

async function onFileSelect(e: Event) {
  const input = e.target as HTMLInputElement
  const files = input.files ? Array.from(input.files) : []
  input.value = ''
  if (files.length) {
    await handleFiles(files)
  }
}

function validateFiles(files: File[]): { valid: File[]; rejected: string[] } {
  const valid: File[] = []
  const rejected: string[] = []
  for (const f of files) {
    const dotIdx = f.name.lastIndexOf('.')
    const ext = dotIdx >= 0 ? f.name.slice(dotIdx).toLowerCase() : ''
    if (!ACCEPTED_EXTS.has(ext)) {
      rejected.push(`${f.name}（不支持的格式: ${ext || '无扩展名'}）`)
      continue
    }
    if (f.size > MAX_SIZE) {
      rejected.push(`${f.name}（超过 500MB 上限）`)
      continue
    }
    valid.push(f)
  }
  return { valid, rejected }
}

async function handleFiles(files: File[]) {
  if (effectiveDisabled.value) {
    error.value = !props.kbId ? '请先选择目标知识库' : props.disabledReason || '当前无法上传文档'
    return
  }

  error.value = ''
  lastSummary.value = null

  const { valid, rejected } = validateFiles(files)
  if (rejected.length > 0) {
    error.value = `以下文件已跳过：${rejected.join('；')}`
  }
  if (valid.length === 0) return

  isUploading.value = true
  uploadPercent.value = 0
  let ok = 0
  let fail = 0
  const failedDetails: string[] = []
  const uploadedIds: string[] = []

  try {
    if (valid.length === 1) {
      progressText.value = `正在上传 ${valid[0].name}...`
      const r = await uploadDocument(
        valid[0],
        (pct) => {
          uploadPercent.value = pct
        },
        props.kbId,
      )
      if (ACCEPTED_STATUSES.has(r.status)) {
        ok = 1
        if (r.id) uploadedIds.push(r.id)
        toast.success(`已提交「${r.filename}」，后台正在解析索引`)
      } else {
        fail = 1
        failedDetails.push(`${r.filename}: ${r.message || r.status}`)
        toast.error(`上传失败：${r.message || r.status}`)
      }
    } else {
      progressText.value = `正在上传 ${valid.length} 个文件...`
      const r = await uploadDocumentsBulk(
        valid,
        (pct) => {
          uploadPercent.value = pct
        },
        props.kbId,
      )
      ok = r.success
      fail = r.failed
      for (const item of r.results || []) {
        if (ACCEPTED_STATUSES.has(item.status)) {
          if (item.id) uploadedIds.push(item.id)
        } else {
          failedDetails.push(`${item.filename}: ${item.message || item.status}`)
        }
      }
      if (fail === 0) {
        toast.success(`批量上传已受理：${ok} 个文档正在处理`)
      } else {
        toast.warning(`批量上传完成：${ok} 个成功，${fail} 个失败`)
      }
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : '上传失败'
    fail = valid.length
    error.value = msg
    toast.error(msg)
  } finally {
    isUploading.value = false
    progressText.value = ''
    uploadPercent.value = 0
  }

  if (valid.length > 1 || fail > 0) {
    lastSummary.value = { success: ok, failed: fail, details: failedDetails }
  }
  if (ok > 0) {
    emit('uploaded', uploadedIds)
  }
}
</script>

<template>
  <div class="space-y-3">
    <div
      v-if="auth.hasPermission('documents.upload')"
      role="button"
      tabindex="0"
      class="rounded-xl border-2 border-dashed p-8 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      :class="
        effectiveDisabled
          ? 'cursor-not-allowed border-amber-500/40 bg-amber-500/5 opacity-80'
          : isDragging
            ? 'cursor-pointer border-primary bg-primary/5'
            : 'cursor-pointer border-border hover:border-primary/50 hover:bg-muted/30'
      "
      @dragenter="onDragEnter"
      @dragover="onDragOver"
      @dragleave="onDragLeave"
      @drop="onDrop"
      @click="!effectiveDisabled && !isUploading && fileInput?.click()"
      @keydown.enter="!effectiveDisabled && !isUploading && fileInput?.click()"
    >
      <input
        ref="fileInput"
        type="file"
        :accept="ACCEPTED_TYPES"
        multiple
        class="hidden"
        @change="onFileSelect"
      />

      <div v-if="isUploading" class="mx-auto flex max-w-sm flex-col items-center gap-3">
        <Loader2 class="size-7 animate-spin text-primary" />
        <p class="text-sm text-muted-foreground">{{ progressText || '正在上传并处理...' }}</p>
        <Progress :model-value="uploadPercent" class="h-2 w-full" />
        <p class="text-xs tabular-nums text-muted-foreground/70">{{ uploadPercent }}%</p>
      </div>

      <div v-else-if="!props.kbId" class="flex flex-col items-center gap-2">
        <AlertTriangle class="size-8 text-amber-600 dark:text-amber-400" />
        <p class="text-sm font-medium text-amber-700 dark:text-amber-400">请先创建或选择知识库</p>
        <p class="text-xs text-muted-foreground">选择目标知识库后即可拖拽或点击上传文档</p>
      </div>

      <div v-else-if="props.disabled" class="flex flex-col items-center gap-2">
        <AlertTriangle class="size-8 text-amber-600 dark:text-amber-400" />
        <p class="text-sm font-medium text-amber-700 dark:text-amber-400">
          嵌入模型未就绪，暂不能上传文档
        </p>
        <p class="text-xs text-muted-foreground">
          {{ props.disabledReason || '请先前往 智能体配置 → 向量嵌入 完成配置' }}
        </p>
      </div>

      <div v-else class="flex flex-col items-center gap-2">
        <Upload class="size-8 text-muted-foreground" />
        <p class="text-sm font-medium">拖拽文件到此处，或点击上传</p>
        <p class="text-xs text-muted-foreground">
          支持 PDF、DOCX、XLSX、HTML、TXT、MD、CSV（异步解析与索引，单文件最大 500MB）
        </p>
      </div>
    </div>

    <div v-else class="rounded-xl border-2 border-dashed border-border p-8 text-center">
      <ShieldAlert class="mx-auto mb-2 size-6 text-muted-foreground/50" />
      <p class="text-sm text-muted-foreground">没有文档上传权限</p>
    </div>

    <Alert v-if="error" variant="destructive">
      <AlertTriangle class="size-4" />
      <AlertTitle>上传提示</AlertTitle>
      <AlertDescription class="text-xs">{{ error }}</AlertDescription>
    </Alert>

    <Alert v-if="lastSummary" :variant="lastSummary.failed > 0 ? 'destructive' : 'default'">
      <CheckCircle2 v-if="lastSummary.failed === 0" class="size-4 text-green-600" />
      <AlertTriangle v-else class="size-4" />
      <AlertTitle class="text-xs font-semibold">
        上传结果：{{ lastSummary.success }} 个已受理，{{ lastSummary.failed }} 个失败
      </AlertTitle>
      <AlertDescription v-if="lastSummary.details.length > 0" class="mt-1 space-y-0.5 text-xs">
        <p v-for="(d, i) in lastSummary.details" :key="i">{{ d }}</p>
      </AlertDescription>
    </Alert>
  </div>
</template>
