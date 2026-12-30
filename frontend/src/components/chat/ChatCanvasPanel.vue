<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  CheckCircle2,
  ChevronDown,
  Database,
  Download,
  FilePlus2,
  FileText,
  History,
  Loader2,
  Maximize2,
  Minimize2,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  X,
} from '@lucide/vue'
import {
  aiEditArtifact,
  createArtifact,
  deleteArtifact,
  diffArtifactVersions,
  exportArtifact,
  listArtifacts,
  restoreArtifactVersion,
  saveArtifactToKb,
  saveArtifactVersion,
  updateArtifact,
} from '@/api/artifacts'
import { formatDateTime } from '@/utils/format'
import { renderMarkdown } from '@/utils/markdown'
import type {
  ArtifactAiEditResponse,
  ArtifactDiffResponse,
  CanvasArtifact,
  ChatMetaOption,
  KnowledgeBase,
} from '@/types'
import { DEFAULT_CANVAS_AI_ACTIONS } from '@/components/chat/chatMeta'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import CanvasTiptapEditor from '@/components/editors/CanvasTiptapEditor.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  conversationId: string | null
  conversationTitle?: string
  knowledgeBases: KnowledgeBase[]
  canvasExpanded: boolean
  aiActions?: ChatMetaOption[]
}

const props = withDefaults(defineProps<Props>(), {
  conversationTitle: '协作文档',
  aiActions: () => [],
})

const emit = defineEmits<{
  close: []
  toggleExpand: []
  hasArtifactChange: [has: boolean, active: CanvasArtifact | null]
}>()

const artifacts = ref<CanvasArtifact[]>([])
const activeArtifact = ref<CanvasArtifact | null>(null)
const draftTitle = ref('')
const draftHtml = ref('')
const saveState = ref<'idle' | 'dirty' | 'saving' | 'saved'>('idle')
const savingVersion = ref(false)
const paperPulsing = ref(false)
const deleteDialogOpen = ref(false)
const deletingArtifact = ref(false)

// AI Edit Sheet
const aiSheetOpen = ref(false)
const selectedAction = ref('polish')
const customInstruction = ref('')
const aiLoading = ref(false)
const aiResult = ref<ArtifactAiEditResponse | null>(null)

// Version History & Diff Sheet
const diffSheetOpen = ref(false)
const diffFromVer = ref('1')
const diffToVer = ref('draft')
const diffLoading = ref(false)
const diffResult = ref<ArtifactDiffResponse | null>(null)

let loadSeq = 0
let autosaveTimer: ReturnType<typeof setTimeout> | null = null
let pulseTimer: ReturnType<typeof setTimeout> | null = null
let suppressDirty = false

const resolvedAiActions = computed(() =>
  props.aiActions.length ? props.aiActions : DEFAULT_CANVAS_AI_ACTIONS,
)

const versionOptions = computed(() => {
  const list = activeArtifact.value?.versions ?? []
  return list.map((v) => ({ value: String(v.version), label: v.label || `v${v.version}` }))
})

function triggerPulse() {
  if (pulseTimer) clearTimeout(pulseTimer)
  paperPulsing.value = false
  setTimeout(() => {
    paperPulsing.value = true
    pulseTimer = setTimeout(() => {
      paperPulsing.value = false
    }, 260)
  }, 10)
}

function emitArtifactState() {
  emit('hasArtifactChange', Boolean(activeArtifact.value), activeArtifact.value)
}

function clearAutosave() {
  if (autosaveTimer) {
    clearTimeout(autosaveTimer)
    autosaveTimer = null
  }
}

function applyActive(art: CanvasArtifact | null) {
  suppressDirty = true
  activeArtifact.value = art
  draftTitle.value = art?.title ?? ''
  draftHtml.value = art?.content_html ?? ''
  saveState.value = 'idle'
  window.setTimeout(() => {
    suppressDirty = false
  }, 50)
  emitArtifactState()
}

async function loadForConversation(convId: string | null) {
  const seq = ++loadSeq
  clearAutosave()
  if (!convId) {
    artifacts.value = []
    applyActive(null)
    return
  }
  try {
    const items = await listArtifacts(convId)
    if (seq !== loadSeq) return
    artifacts.value = items
    applyActive(items[0] ?? null)
  } catch {
    if (seq !== loadSeq) return
    artifacts.value = []
    applyActive(null)
  }
}

watch(
  () => props.conversationId,
  (id) => {
    void loadForConversation(id)
  },
  { immediate: true },
)

async function performAutosave() {
  if (!activeArtifact.value || saveState.value !== 'dirty') return
  const targetId = activeArtifact.value.id
  saveState.value = 'saving'
  try {
    const updated = await updateArtifact(targetId, {
      title: draftTitle.value.trim() || activeArtifact.value.title,
      content_html: draftHtml.value,
    })
    artifacts.value = artifacts.value.map((a) => (a.id === updated.id ? updated : a))
    if (activeArtifact.value?.id === updated.id) {
      activeArtifact.value = updated
      saveState.value = 'saved'
    }
    emitArtifactState()
  } catch {
    saveState.value = 'dirty'
  }
}

watch([draftTitle, draftHtml], () => {
  if (suppressDirty || !activeArtifact.value) return
  saveState.value = 'dirty'
  clearAutosave()
  autosaveTimer = setTimeout(() => {
    void performAutosave()
  }, 1500)
})

onUnmounted(() => {
  clearAutosave()
  if (pulseTimer) clearTimeout(pulseTimer)
})

function switchArtifact(artId: string) {
  const target = artifacts.value.find((a) => a.id === artId)
  if (target) {
    clearAutosave()
    applyActive(target)
  }
}

async function handleCreateBlank() {
  if (!props.conversationId) return
  try {
    const created = await createArtifact({
      conversation_id: props.conversationId,
      title: `协作文档 ${artifacts.value.length + 1}`,
      content_html: '<h2>新协作文档</h2><p>开始编写或从左侧对话转入内容...</p>',
      label: 'v1 · 新建空白稿',
    })
    artifacts.value = [created, ...artifacts.value]
    applyActive(created)
    triggerPulse()
    toast.success('已新建协作文档')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '新建画布失败')
  }
}

function requestDeleteArtifact() {
  if (!activeArtifact.value) return
  deleteDialogOpen.value = true
}

function cancelDeleteArtifact() {
  if (!deletingArtifact.value) deleteDialogOpen.value = false
}

async function confirmDeleteArtifact() {
  if (!activeArtifact.value || deletingArtifact.value) return
  deletingArtifact.value = true
  try {
    const targetId = activeArtifact.value.id
    await deleteArtifact(targetId)
    artifacts.value = artifacts.value.filter((a) => a.id !== targetId)
    applyActive(artifacts.value[0] ?? null)
    deleteDialogOpen.value = false
    toast.success('已删除画布文档')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除画布失败')
  } finally {
    deletingArtifact.value = false
  }
}

async function appendFromChat(text: string) {
  if (!props.conversationId) return
  const safeHtml = renderMarkdown(text)
  try {
    if (activeArtifact.value) {
      const merged = `${draftHtml.value || ''}<hr />${safeHtml}`
      const updated = await updateArtifact(activeArtifact.value.id, {
        title: draftTitle.value.trim() || activeArtifact.value.title,
        content_html: merged,
      })
      artifacts.value = artifacts.value.map((a) => (a.id === updated.id ? updated : a))
      applyActive(updated)
    } else {
      const created = await createArtifact({
        conversation_id: props.conversationId,
        title: props.conversationTitle || '协作文档',
        content_html: safeHtml,
        label: 'v1 · 由对话转入',
      })
      artifacts.value = [created, ...artifacts.value]
      applyActive(created)
    }
    triggerPulse()
    toast.success('已转入右侧协作文档画布')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '转入画布失败')
  }
}

async function handleSaveVersion() {
  if (!props.conversationId || savingVersion.value) return
  savingVersion.value = true
  clearAutosave()
  try {
    if (!activeArtifact.value) {
      const created = await createArtifact({
        conversation_id: props.conversationId,
        title: draftTitle.value.trim() || props.conversationTitle || '协作文档',
        content_html: draftHtml.value,
        label: 'v1 · 初稿',
      })
      artifacts.value = [created, ...artifacts.value]
      applyActive(created)
      toast.success('已保存快照 v1')
      return
    }
    await updateArtifact(activeArtifact.value.id, {
      title: draftTitle.value.trim() || activeArtifact.value.title,
      content_html: draftHtml.value,
    })
    const nextVer = (activeArtifact.value.versions?.length ?? 0) + 1
    const updated = await saveArtifactVersion(activeArtifact.value.id, {
      label: `v${nextVer} · 手动快照`,
      content_html: draftHtml.value,
    })
    artifacts.value = artifacts.value.map((a) => (a.id === updated.id ? updated : a))
    applyActive(updated)
    toast.success(`已保存快照 v${updated.active_version}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存版本失败')
  } finally {
    savingVersion.value = false
  }
}

async function handleRestoreVersion(ver: number) {
  if (!activeArtifact.value) return
  try {
    const updated = await restoreArtifactVersion(activeArtifact.value.id, ver)
    artifacts.value = artifacts.value.map((a) => (a.id === updated.id ? updated : a))
    applyActive(updated)
    diffSheetOpen.value = false
    triggerPulse()
    toast.success(`已恢复至版本 v${ver}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '恢复版本失败')
  }
}

async function handleExport(fmt: 'md' | 'html' | 'docx') {
  if (!activeArtifact.value) {
    toast.info('请先点击「存版本」保存文档后再导出')
    return
  }
  try {
    const updated = await updateArtifact(activeArtifact.value.id, {
      title: draftTitle.value.trim() || activeArtifact.value.title,
      content_html: draftHtml.value,
    })
    applyActive(updated)
    await exportArtifact(updated.id, fmt, updated.title || 'document')
    toast.success(`已导出 .${fmt}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出失败')
  }
}

async function handleSaveToKb(kbId: string, kbName: string) {
  if (!activeArtifact.value) {
    toast.info('请先保存文档后再存入知识库')
    return
  }
  try {
    const updated = await updateArtifact(activeArtifact.value.id, {
      title: draftTitle.value.trim() || activeArtifact.value.title,
      content_html: draftHtml.value,
    })
    const res = await saveArtifactToKb(updated.id, kbId)
    const refreshed: CanvasArtifact = { ...updated, kb_saved_doc_id: res.document_id }
    artifacts.value = artifacts.value.map((a) => (a.id === refreshed.id ? refreshed : a))
    applyActive(refreshed)
    toast.success(`已存入「${kbName}」：${res.filename}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '存入知识库失败')
  }
}

// ── AI Edit Sheet ─────────────────────────────────────────────────────────
function openAiSheet() {
  if (!activeArtifact.value) {
    toast.info('请先创建或保存画布文档后再使用 AI 改写')
    return
  }
  aiResult.value = null
  aiSheetOpen.value = true
}

function selectAiAction(key: string) {
  selectedAction.value = key
  if (key !== 'custom') {
    void runAiEdit()
  }
}

async function runAiEdit() {
  if (!activeArtifact.value || aiLoading.value) return
  aiLoading.value = true
  try {
    aiResult.value = await aiEditArtifact(activeArtifact.value.id, {
      action: selectedAction.value,
      instruction: customInstruction.value.trim(),
      content_html: draftHtml.value,
    })
  } catch (err) {
    toast.error(err instanceof Error ? err.message : 'AI 修订失败')
  } finally {
    aiLoading.value = false
  }
}

async function applyAiEdit() {
  if (!activeArtifact.value || !aiResult.value) return
  try {
    const updated = await saveArtifactVersion(activeArtifact.value.id, {
      label: `v${(activeArtifact.value.versions?.length ?? 0) + 1} · AI ${
        resolvedAiActions.value.find((a) => a.key === aiResult.value?.action)?.label || '修订'
      }`,
      content_html: aiResult.value.revised_html,
      content_markdown: aiResult.value.revised_markdown,
    })
    artifacts.value = artifacts.value.map((a) => (a.id === updated.id ? updated : a))
    applyActive(updated)
    aiSheetOpen.value = false
    triggerPulse()
    toast.success(`已应用 AI 修订并保存为 v${updated.active_version}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '应用修订失败')
  }
}

// ── Diff Sheet ────────────────────────────────────────────────────────────
async function loadDiff() {
  if (!activeArtifact.value || !diffFromVer.value) return
  diffLoading.value = true
  try {
    diffResult.value = await diffArtifactVersions(
      activeArtifact.value.id,
      Number(diffFromVer.value),
      diffToVer.value,
    )
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载版本差异失败')
  } finally {
    diffLoading.value = false
  }
}

function openDiffSheet() {
  if (!activeArtifact.value?.versions.length) return
  const latest = activeArtifact.value.versions[0]!
  diffFromVer.value = String(latest.version)
  diffToVer.value = 'draft'
  diffSheetOpen.value = true
  void loadDiff()
}

function handleDiffFromChange(val: unknown) {
  diffFromVer.value = typeof val === 'string' ? val : '1'
  void loadDiff()
}

function handleDiffToChange(val: unknown) {
  diffToVer.value = typeof val === 'string' ? val : 'draft'
  void loadDiff()
}

function lineClass(type: 'equal' | 'add' | 'remove'): string {
  if (type === 'add') return 'bg-emerald-500/10 text-emerald-800 dark:text-emerald-300'
  if (type === 'remove') return 'bg-destructive/10 text-destructive'
  return 'text-muted-foreground'
}

function linePrefix(type: 'equal' | 'add' | 'remove'): string {
  if (type === 'add') return '+'
  if (type === 'remove') return '-'
  return ' '
}

defineExpose({
  appendFromChat,
  reload: () => loadForConversation(props.conversationId),
  getActiveArtifact: () => activeArtifact.value,
})
</script>

<template>
  <div class="canvas-inner flex h-full min-w-0 flex-col">
    <!-- Canvas Header -->
    <div
      class="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-border/70 bg-background/90 px-4"
    >
      <div class="flex min-w-0 items-center gap-2">
        <div class="flex items-center rounded-full border border-border bg-background p-0.5">
          <Button
            variant="ghost"
            size="icon-xs"
            class="rounded-full"
            aria-label="关闭画布"
            @click="emit('close')"
          >
            <X class="size-3.5" />
          </Button>
          <Button
            variant="ghost"
            size="icon-xs"
            class="rounded-full"
            :aria-label="props.canvasExpanded ? '还原分栏' : '展开画布'"
            @click="emit('toggleExpand')"
          >
            <Transition name="icon-swap" mode="out-in">
              <Minimize2 v-if="props.canvasExpanded" key="min" class="size-3.5" />
              <Maximize2 v-else key="max" class="size-3.5" />
            </Transition>
          </Button>
        </div>

        <!-- Multi-artifact Switcher -->
        <DropdownMenu v-if="props.conversationId">
          <DropdownMenuTrigger as-child>
            <button
              type="button"
              class="inline-flex max-w-[180px] cursor-pointer items-center gap-1.5 rounded-full border border-border/70 bg-surface-subtle px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:bg-accent"
            >
              <FileText class="size-3 shrink-0 text-muted-foreground" />
              <span class="truncate">{{ draftTitle || '未命名文档' }}</span>
              <ChevronDown class="size-3 shrink-0 text-muted-foreground" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" class="w-56">
            <DropdownMenuItem
              v-for="art in artifacts"
              :key="art.id"
              class="cursor-pointer justify-between gap-2 text-xs"
              @click="switchArtifact(art.id)"
            >
              <span class="truncate">{{ art.title }}</span>
              <span class="shrink-0 font-mono text-[10px] text-muted-foreground">
                v{{ art.active_version }}
              </span>
            </DropdownMenuItem>
            <DropdownMenuSeparator v-if="artifacts.length" />
            <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleCreateBlank">
              <FilePlus2 class="size-3.5" />
              新建空白文档
            </DropdownMenuItem>
            <DropdownMenuItem
              v-if="activeArtifact"
              class="cursor-pointer gap-2 text-xs text-destructive focus:text-destructive"
              @click="requestDeleteArtifact"
            >
              <Trash2 class="size-3.5" />
              删除当前文档
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <!-- Autosave Status -->
        <span
          v-if="saveState !== 'idle'"
          class="hidden text-[10.5px] text-muted-foreground sm:inline"
        >
          {{
            saveState === 'saving'
              ? '自动保存中...'
              : saveState === 'dirty'
                ? '有未保存修改'
                : '已自动保存'
          }}
        </span>

        <!-- KB Saved Badge -->
        <span
          v-if="activeArtifact?.kb_saved_doc_id"
          class="hidden items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-400 md:inline-flex"
        >
          <CheckCircle2 class="size-2.5" />
          已入库
        </span>
      </div>

      <div class="flex shrink-0 items-center gap-1">
        <Button
          variant="outline"
          size="xs"
          class="h-7 gap-1 rounded-full px-2.5 text-xs"
          :disabled="!activeArtifact"
          @click="openAiSheet"
        >
          <Sparkles class="size-3" />
          <span class="hidden sm:inline">AI 改写</span>
        </Button>

        <Button
          v-if="activeArtifact?.versions.length"
          variant="ghost"
          size="icon-xs"
          aria-label="版本历史与对比"
          title="版本历史与对比"
          @click="openDiffSheet"
        >
          <History class="size-3.5 text-muted-foreground" />
        </Button>

        <DropdownMenu v-if="props.knowledgeBases.length">
          <DropdownMenuTrigger as-child>
            <Button variant="ghost" size="icon-xs" aria-label="存入知识库" title="存入知识库">
              <Database class="size-3.5 text-muted-foreground" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" class="w-48">
            <DropdownMenuItem
              v-for="kb in props.knowledgeBases"
              :key="kb.id"
              class="cursor-pointer text-xs"
              @click="handleSaveToKb(kb.id, kb.name)"
            >
              存入「{{ kb.name }}」
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <Button variant="ghost" size="icon-xs" aria-label="导出文档">
              <Download class="size-3.5 text-muted-foreground" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" class="w-36">
            <DropdownMenuItem class="cursor-pointer text-xs" @click="handleExport('md')">
              导出 Markdown
            </DropdownMenuItem>
            <DropdownMenuItem class="cursor-pointer text-xs" @click="handleExport('html')">
              导出 HTML
            </DropdownMenuItem>
            <DropdownMenuItem class="cursor-pointer text-xs" @click="handleExport('docx')">
              导出 DOCX
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <Button
          size="xs"
          class="h-7 gap-1 rounded-full px-3 text-xs"
          :disabled="savingVersion"
          @click="handleSaveVersion"
        >
          <Save class="size-3" />
          存版本
        </Button>
      </div>
    </div>

    <!-- Paper Area -->
    <div class="flex-1 overflow-y-auto px-6 py-6">
      <div
        class="canvas-paper mx-auto min-h-[600px] max-w-[740px] rounded-2xl border border-border/80 bg-card px-8 py-8 shadow-sm transition-all duration-250 ease-[cubic-bezier(0.22,1,0.36,1)]"
        :class="{ 'animate-canvas-pulse': paperPulsing }"
      >
        <input
          v-model="draftTitle"
          type="text"
          placeholder="文档标题..."
          class="mb-4 w-full bg-transparent text-xl font-semibold tracking-tight text-foreground focus:outline-none"
        />
        <CanvasTiptapEditor v-model="draftHtml" />
      </div>
    </div>

    <!-- AI Edit Sheet -->
    <Sheet v-model:open="aiSheetOpen">
      <SheetContent side="right" class="flex w-[92vw] flex-col p-0 sm:max-w-lg">
        <SheetHeader class="border-b border-border px-5 py-4">
          <SheetTitle class="flex items-center gap-2 text-sm font-semibold">
            <Sparkles class="size-4 text-muted-foreground" />
            AI 辅助改写与 Diff 预览
          </SheetTitle>
          <SheetDescription class="text-xs">
            选择预设改写动作或输入自定义指令，审阅行级差异后一键应用并生成新版本快照。
          </SheetDescription>
        </SheetHeader>

        <div class="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="act in resolvedAiActions"
              :key="act.key"
              type="button"
              class="cursor-pointer rounded-full border px-3 py-1 text-xs transition-colors"
              :class="
                selectedAction === act.key
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border bg-background text-muted-foreground hover:bg-accent hover:text-foreground'
              "
              @click="selectAiAction(act.key)"
            >
              {{ act.label }}
            </button>
          </div>

          <div v-if="selectedAction === 'custom'" class="space-y-2">
            <Textarea
              v-model="customInstruction"
              rows="2"
              placeholder="例如：增加风险评估小节，语气更面向管理层汇报"
              class="text-xs"
            />
            <Button
              variant="outline"
              size="xs"
              class="gap-1.5 rounded-full text-xs"
              :disabled="aiLoading"
              @click="runAiEdit"
            >
              <RefreshCw class="size-3" :class="aiLoading ? 'animate-spin' : ''" />
              生成修订方案
            </Button>
          </div>

          <div
            v-if="aiLoading"
            class="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground"
          >
            <Loader2 class="size-4 animate-spin" />
            正在生成修订内容与行级 Diff...
          </div>

          <template v-else-if="aiResult">
            <div class="flex flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
              <span
                class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-emerald-700 dark:text-emerald-400"
              >
                +{{ aiResult.added_lines }} 行
              </span>
              <span class="rounded-full bg-destructive/10 px-2 py-0.5 text-destructive">
                -{{ aiResult.removed_lines }} 行
              </span>
              <span class="text-muted-foreground">{{ aiResult.summary }}</span>
            </div>

            <div class="overflow-hidden rounded-xl border border-border bg-surface-subtle">
              <div
                class="flex items-center justify-between border-b border-border px-3 py-1.5 text-[11px] text-muted-foreground"
              >
                <span>行级差异（Unified Diff）</span>
                <button
                  type="button"
                  class="inline-flex cursor-pointer items-center gap-1 hover:text-foreground"
                  @click="runAiEdit"
                >
                  <RefreshCw class="size-3" />
                  重新生成
                </button>
              </div>
              <div class="max-h-80 overflow-auto py-1 font-mono text-[11px] leading-5">
                <div
                  v-for="(line, idx) in aiResult.diff_lines"
                  :key="idx"
                  class="flex px-3 whitespace-pre-wrap break-all"
                  :class="lineClass(line.type)"
                >
                  <span class="w-4 shrink-0 select-none opacity-70">{{
                    linePrefix(line.type)
                  }}</span>
                  <span class="min-w-0 flex-1">{{ line.text || ' ' }}</span>
                </div>
              </div>
            </div>
          </template>
        </div>

        <div class="flex items-center justify-end gap-2 border-t border-border px-5 py-3">
          <Button
            variant="outline"
            size="sm"
            class="rounded-full text-xs"
            @click="aiSheetOpen = false"
          >
            关闭
          </Button>
          <Button
            size="sm"
            class="rounded-full text-xs"
            :disabled="!aiResult || aiLoading"
            @click="applyAiEdit"
          >
            应用并存档新版本
          </Button>
        </div>
      </SheetContent>
    </Sheet>

    <!-- Version History & Diff Sheet -->
    <Sheet v-model:open="diffSheetOpen">
      <SheetContent side="right" class="flex w-[92vw] flex-col p-0 sm:max-w-lg">
        <SheetHeader class="border-b border-border px-5 py-4">
          <SheetTitle class="flex items-center gap-2 text-sm font-semibold">
            <History class="size-4 text-muted-foreground" />
            版本历史与行级对比
          </SheetTitle>
          <SheetDescription class="text-xs">
            比较任意历史快照与当前草稿的差异，或一键恢复指定版本。
          </SheetDescription>
        </SheetHeader>

        <div class="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <div class="grid grid-cols-2 gap-2.5">
            <div class="space-y-1">
              <span class="text-[11px] text-muted-foreground">基准版本</span>
              <Select :model-value="diffFromVer" @update:model-value="handleDiffFromChange">
                <SelectTrigger class="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem
                    v-for="v in versionOptions"
                    :key="v.value"
                    :value="v.value"
                    class="text-xs"
                  >
                    {{ v.label }}
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div class="space-y-1">
              <span class="text-[11px] text-muted-foreground">对比目标</span>
              <Select :model-value="diffToVer" @update:model-value="handleDiffToChange">
                <SelectTrigger class="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="draft" class="text-xs">当前草稿</SelectItem>
                  <SelectItem
                    v-for="v in versionOptions"
                    :key="v.value"
                    :value="v.value"
                    class="text-xs"
                  >
                    {{ v.label }}
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          <div
            v-if="diffLoading"
            class="flex items-center justify-center gap-2 py-8 text-xs text-muted-foreground"
          >
            <Loader2 class="size-4 animate-spin" />
            计算差异中...
          </div>

          <div
            v-else-if="diffResult"
            class="overflow-hidden rounded-xl border border-border bg-surface-subtle"
          >
            <div
              class="flex items-center justify-between border-b border-border px-3 py-1.5 font-mono text-[11px]"
            >
              <span class="text-muted-foreground">
                {{ diffResult.from_label }} → {{ diffResult.to_label }}
              </span>
              <span class="tabular-nums">
                <span class="text-emerald-700 dark:text-emerald-400"
                  >+{{ diffResult.added_lines }}</span
                >
                /
                <span class="text-destructive">-{{ diffResult.removed_lines }}</span>
              </span>
            </div>
            <div class="max-h-64 overflow-auto py-1 font-mono text-[11px] leading-5">
              <div
                v-for="(line, idx) in diffResult.diff_lines"
                :key="idx"
                class="flex px-3 whitespace-pre-wrap break-all"
                :class="lineClass(line.type)"
              >
                <span class="w-4 shrink-0 select-none opacity-70">{{ linePrefix(line.type) }}</span>
                <span class="min-w-0 flex-1">{{ line.text || ' ' }}</span>
              </div>
            </div>
          </div>

          <div v-if="activeArtifact?.versions.length" class="space-y-2">
            <p class="text-[11.5px] font-medium text-muted-foreground">全部快照</p>
            <div
              v-for="v in activeArtifact.versions"
              :key="v.version"
              class="flex items-center justify-between gap-2 rounded-xl border border-border bg-card px-3 py-2 text-xs"
            >
              <div class="min-w-0">
                <p class="truncate font-medium text-foreground">{{ v.label }}</p>
                <p class="text-[10.5px] text-muted-foreground">
                  {{ formatDateTime(v.created_at) }}
                </p>
              </div>
              <Button
                variant="outline"
                size="xs"
                class="shrink-0 rounded-full text-[11px]"
                @click="handleRestoreVersion(v.version)"
              >
                恢复
              </Button>
            </div>
          </div>
        </div>
      </SheetContent>
    </Sheet>

    <ConfirmDialog
      :open="deleteDialogOpen"
      title="删除画布文档"
      :message="`确定删除文档「${activeArtifact?.title ?? ''}」吗？其全部历史版本快照也将被移除。`"
      confirm-text="确认删除"
      destructive
      :loading="deletingArtifact"
      @confirm="confirmDeleteArtifact"
      @cancel="cancelDeleteArtifact"
    />
  </div>
</template>
