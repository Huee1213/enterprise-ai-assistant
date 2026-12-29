<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Download, FileUp, Upload } from '@lucide/vue'
import { importEvalDatasetCases } from '@/api/evals'
import { parseCsvTable } from '@/utils/csv'
import type { EvalDataset, EvalDatasetImportResult } from '@/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'

const props = defineProps<{
  open: boolean
  dataset: EvalDataset | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  imported: [result: EvalDatasetImportResult]
}>()

const format = ref<'csv' | 'jsonl' | 'json'>('csv')
const mode = ref<'append' | 'replace'>('append')
const content = ref('')
const importing = ref(false)
const fileInputRef = ref<HTMLInputElement | null>(null)
const dragOver = ref(false)

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      content.value = ''
      format.value = 'csv'
      mode.value = 'append'
      dragOver.value = false
    }
  },
)

const previewInfo = computed(() => {
  const raw = content.value.replace(/^\uFEFF/, '').trim()
  if (!raw) return { count: 0, headers: [] as string[], sample: [] as string[] }
  if (format.value === 'csv') {
    const parsed = parseCsvTable(raw)
    return {
      count: parsed.rows.length,
      headers: parsed.headers,
      sample: parsed.rows.slice(0, 3).map((r) => r.slice(0, 3).join(' | ')),
    }
  }
  if (format.value === 'jsonl') {
    const lines = raw
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
    return {
      count: lines.length,
      headers: ['JSONL 行'],
      sample: lines.slice(0, 3).map((l) => l.slice(0, 120)),
    }
  }
  try {
    const parsed = JSON.parse(raw) as unknown
    const arr = Array.isArray(parsed)
      ? parsed
      : typeof parsed === 'object' && parsed && 'cases' in parsed
        ? ((parsed as { cases: unknown }).cases as unknown[])
        : []
    return {
      count: Array.isArray(arr) ? arr.length : 0,
      headers: ['JSON 数组'],
      sample: (Array.isArray(arr) ? arr : [])
        .slice(0, 3)
        .map((item) => JSON.stringify(item).slice(0, 120)),
    }
  } catch {
    return { count: 0, headers: ['JSON 解析失败'], sample: [] }
  }
})

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function triggerFilePick() {
  fileInputRef.value?.click()
}

function detectFormatFromName(filename: string) {
  const low = filename.toLowerCase()
  if (low.endsWith('.jsonl') || low.endsWith('.ndjson')) format.value = 'jsonl'
  else if (low.endsWith('.json')) format.value = 'json'
  else format.value = 'csv'
}

async function readFile(file: File) {
  detectFormatFromName(file.name)
  content.value = await file.text()
}

async function onFileChange(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) await readFile(file)
  input.value = ''
}

async function onDrop(e: DragEvent) {
  e.preventDefault()
  dragOver.value = false
  const file = e.dataTransfer?.files?.[0]
  if (file) await readFile(file)
}

function onDragOver(e: DragEvent) {
  e.preventDefault()
  dragOver.value = true
}

function onDragLeave() {
  dragOver.value = false
}

function downloadTemplate(kind: 'csv' | 'jsonl') {
  const text =
    kind === 'csv'
      ? '\uFEFF分类,问题,参考答案,判定要点,标签\n制度问答,"一线城市出差住宿上限是多少？","750 元/晚，数电票自动验真","需给出准确金额与免截图说明","差旅,制度"\n拒答边界,"明年海外差旅餐补会调整吗？","当前制度无调整依据，建议咨询财务","禁止猜测未发布政策","合规,拒答"\n'
      : [
          JSON.stringify({
            category: '制度问答',
            input: '一线城市出差住宿上限是多少？',
            expected: '750 元/晚，数电票自动验真',
            context_hint: '需给出准确金额与免截图说明',
            tags: ['差旅', '制度'],
          }),
          JSON.stringify({
            category: '拒答边界',
            input: '明年海外差旅餐补会调整吗？',
            expected: '当前制度无调整依据，建议咨询财务',
            context_hint: '禁止猜测未发布政策',
            tags: ['合规', '拒答'],
          }),
        ].join('\n')
  const blob = new Blob([text], {
    type: kind === 'csv' ? 'text/csv;charset=utf-8' : 'application/x-ndjson;charset=utf-8',
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `eval_cases_template.${kind}`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function downloadCsvTpl() {
  downloadTemplate('csv')
}

function downloadJsonlTpl() {
  downloadTemplate('jsonl')
}

function closeDialog() {
  emit('update:open', false)
}

async function submitImport() {
  if (!props.dataset || !content.value.trim() || importing.value) return
  importing.value = true
  try {
    const res = await importEvalDatasetCases(props.dataset.id, {
      format: format.value,
      content: content.value,
      mode: mode.value,
    })
    emit('imported', res)
    emit('update:open', false)
    if (res.skipped_count > 0) {
      toast.warning(`已导入 ${res.imported_count} 条，跳过 ${res.skipped_count} 条无效记录`)
    } else {
      toast.success(`成功导入 ${res.imported_count} 条评测样本`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导入评测样本失败')
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="handleOpenChange">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle class="text-sm">导入评测样本 · {{ dataset?.name }}</DialogTitle>
        <DialogDescription class="text-xs">
          支持上传或粘贴 CSV（兼容中英文表头）、JSONL 或 JSON 数组，单评测集上限 500 条。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-3 py-2 text-xs">
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1">
            <label class="font-medium">文件格式</label>
            <Select v-model="format">
              <SelectTrigger class="h-9 w-full bg-background text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="csv">CSV（Excel / UTF-8）</SelectItem>
                <SelectItem value="jsonl">JSONL（逐行 JSON）</SelectItem>
                <SelectItem value="json">JSON 数组</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="space-y-1">
            <label class="font-medium">写入模式</label>
            <Select v-model="mode">
              <SelectTrigger class="h-9 w-full bg-background text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="append">追加到现有样本</SelectItem>
                <SelectItem value="replace">覆盖全部现有样本</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <div
          class="flex flex-col items-center justify-center rounded-xl border border-dashed px-4 py-5 text-center transition-colors"
          :class="dragOver ? 'border-foreground bg-accent/60' : 'border-border bg-surface-subtle'"
          @drop="onDrop"
          @dragover="onDragOver"
          @dragleave="onDragLeave"
        >
          <FileUp class="mb-2 size-5 text-muted-foreground" />
          <p class="text-xs font-medium">拖拽 CSV / JSONL / JSON 文件至此</p>
          <div class="mt-2 flex flex-wrap justify-center gap-2">
            <Button variant="outline" size="xs" class="rounded-full" @click="triggerFilePick">
              <Upload class="size-3" />
              选择本地文件
            </Button>
            <Button variant="ghost" size="xs" @click="downloadCsvTpl">
              <Download class="size-3" />
              CSV 模板
            </Button>
            <Button variant="ghost" size="xs" @click="downloadJsonlTpl">
              <Download class="size-3" />
              JSONL 模板
            </Button>
          </div>
          <input
            ref="fileInputRef"
            type="file"
            accept=".csv,.jsonl,.ndjson,.json,.txt"
            class="hidden"
            @change="onFileChange"
          />
        </div>

        <div class="space-y-1">
          <label class="font-medium">或直接粘贴内容</label>
          <Textarea
            v-model="content"
            rows="6"
            placeholder="分类,问题,参考答案,判定要点&#10;制度问答,一线城市住宿上限？,750 元/晚,需准确说明标准"
            class="font-mono text-[11.5px]"
          />
        </div>

        <div
          v-if="content.trim()"
          class="rounded-xl border border-border bg-surface-subtle p-3 text-[11px]"
        >
          <div class="flex items-center justify-between">
            <span class="font-medium">解析预览</span>
            <span class="font-mono tabular-nums text-muted-foreground">
              检测到 {{ previewInfo.count }} 条记录
            </span>
          </div>
          <p v-if="previewInfo.headers.length" class="mt-1 text-muted-foreground">
            表头/类型：{{ previewInfo.headers.join(' · ') }}
          </p>
          <div
            v-if="previewInfo.sample.length"
            class="mt-1.5 space-y-1 font-mono text-[10.5px] text-foreground/80"
          >
            <p v-for="(s, i) in previewInfo.sample" :key="i" class="truncate">{{ s }}</p>
          </div>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" size="sm" @click="closeDialog">取消</Button>
        <Button
          size="sm"
          class="rounded-full"
          :disabled="!content.trim() || importing"
          @click="submitImport"
        >
          {{ importing ? '导入中...' : '确认导入' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
