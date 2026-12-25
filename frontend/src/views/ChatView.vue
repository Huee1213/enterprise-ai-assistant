<script setup lang="ts">
import { computed, nextTick, onMounted, ref, useTemplateRef, watch } from 'vue'
import { toast } from 'vue-sonner'
import { SplitterGroup, SplitterPanel, SplitterResizeHandle } from 'reka-ui'
import {
  CheckCircle2,
  Database,
  Download,
  FileText,
  History,
  Maximize2,
  Minimize2,
  Save,
  ShieldAlert,
  Sparkles,
  X,
  XCircle,
} from '@lucide/vue'
import { useChatStore } from '@/stores/chat'
import {
  createArtifact,
  exportArtifact,
  listArtifacts,
  restoreArtifactVersion,
  saveArtifactToKb,
  saveArtifactVersion,
  updateArtifact,
} from '@/api/artifacts'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import { renderMarkdown } from '@/utils/markdown'
import type { CanvasArtifact, Source } from '@/types'
import ChatInput from '@/components/chat/ChatInput.vue'
import CanvasTiptapEditor from '@/components/editors/CanvasTiptapEditor.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

const chat = useChatStore()
const kbQuery = useKnowledgeBasesQuery(false)
const scrollRef = useTemplateRef<HTMLDivElement>('scrollRef')

const canvasOpen = ref(false)
const canvasExpanded = ref(false)
const activeArtifact = ref<CanvasArtifact | null>(null)
const draftTitle = ref('')
const draftHtml = ref('')
const savingVersion = ref(false)
const citationOpen = ref(false)
const activeCitation = ref<Source | null>(null)
const hitlBusyId = ref<string | null>(null)

const conv = computed(() => chat.activeConversation)
const knowledgeBases = computed(() => kbQuery.data.value ?? [])

function scrollToBottom() {
  void nextTick(() => {
    const el = scrollRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

async function loadArtifactForConv(convId: string | null) {
  if (!convId) {
    activeArtifact.value = null
    draftTitle.value = ''
    draftHtml.value = ''
    canvasOpen.value = false
    return
  }
  try {
    const items = await listArtifacts(convId)
    const found = items[0] ?? null
    activeArtifact.value = found
    if (found) {
      draftTitle.value = found.title
      draftHtml.value = found.content_html
      canvasOpen.value = true
    } else {
      draftTitle.value = ''
      draftHtml.value = ''
      canvasOpen.value = false
    }
  } catch {
    activeArtifact.value = null
    canvasOpen.value = false
  }
}

watch(
  () => chat.activeConversationId,
  (id) => {
    void loadArtifactForConv(id)
    scrollToBottom()
  },
  { immediate: true },
)

watch(
  () => chat.messages.length,
  () => {
    scrollToBottom()
  },
)

onMounted(async () => {
  if (!chat.conversations.length) {
    await chat.loadConversations()
  }
  if (!chat.activeConversationId && chat.conversations[0]) {
    await chat.selectConversation(chat.conversations[0].id)
  } else if (chat.activeConversationId && !chat.messages.length) {
    await chat.selectConversation(chat.activeConversationId)
  }
})

async function handleSend(text: string) {
  await chat.sendMessage(text)
  scrollToBottom()
}

function handleStop() {
  chat.stopStreaming()
}

function inspectCitation(cit: Source) {
  activeCitation.value = cit
  citationOpen.value = true
}

function formatHitScore(cit: Source): string {
  const val = cit.rerank_score ?? cit.score ?? cit.rrf_score ?? 0
  return Number(val).toFixed(2)
}

async function handleHitl(msgId: string, decision: 'approved' | 'rejected') {
  hitlBusyId.value = msgId
  try {
    await chat.resolveMessageHitl(msgId, decision)
    if (decision === 'approved') {
      toast.success('已批准执行高危工具调用')
    } else {
      toast.info('已拒绝高危工具调用')
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '审批操作失败')
  } finally {
    hitlBusyId.value = null
  }
}

async function handlePendingApproval(msgId: string, approved: boolean) {
  await chat.resumeApproval(msgId, approved)
  toast.success(approved ? '已批准继续执行' : '已拒绝并中止工具调用')
}

async function sendToCanvas(text: string) {
  const convId = chat.activeConversationId
  if (!convId) return
  const safeHtml = renderMarkdown(text)
  try {
    if (activeArtifact.value) {
      const merged = `${draftHtml.value || ''}<hr />${safeHtml}`
      const updated = await updateArtifact(activeArtifact.value.id, {
        title: draftTitle.value || activeArtifact.value.title,
        content_html: merged,
      })
      activeArtifact.value = updated
      draftTitle.value = updated.title
      draftHtml.value = updated.content_html
    } else {
      const created = await createArtifact({
        conversation_id: convId,
        title: conv.value?.title || '协作文档',
        content_html: safeHtml,
        label: 'v1 · 由对话转入',
      })
      activeArtifact.value = created
      draftTitle.value = created.title
      draftHtml.value = created.content_html
    }
    canvasOpen.value = true
    toast.success('已转入右侧 Tiptap 文档画布')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '转入画布失败')
  }
}

async function handleSaveVersion() {
  if (!chat.activeConversationId || savingVersion.value) return
  savingVersion.value = true
  try {
    if (!activeArtifact.value) {
      const created = await createArtifact({
        conversation_id: chat.activeConversationId,
        title: draftTitle.value.trim() || conv.value?.title || '协作文档',
        content_html: draftHtml.value,
        label: 'v1 · 初稿',
      })
      activeArtifact.value = created
      draftTitle.value = created.title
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
    activeArtifact.value = updated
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
    activeArtifact.value = updated
    draftTitle.value = updated.title
    draftHtml.value = updated.content_html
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
    await exportArtifact(activeArtifact.value.id, fmt, draftTitle.value || 'document')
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
    const res = await saveArtifactToKb(activeArtifact.value.id, kbId)
    toast.success(`已存入「${kbName}」：${res.filename}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '存入知识库失败')
  }
}
</script>

<template>
  <div class="flex h-full flex-col bg-background">
    <!-- Sub-toolbar -->
    <div class="flex h-10 shrink-0 items-center justify-between border-b border-border/60 px-5">
      <div class="flex min-w-0 items-center gap-2">
        <span class="truncate text-xs font-medium text-muted-foreground">
          {{ conv?.title || '新对话' }}
        </span>
        <span
          v-if="conv?.messages.length"
          class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] tabular-nums text-muted-foreground"
        >
          {{ conv.messages.length }} 条消息
        </span>
      </div>
      <div class="flex items-center gap-1.5">
        <Button
          variant="ghost"
          size="xs"
          class="h-7 gap-1.5 rounded-full px-2.5 text-xs"
          :class="canvasOpen ? 'bg-secondary font-medium text-foreground' : 'text-muted-foreground'"
          @click="canvasOpen = !canvasOpen"
        >
          <FileText class="size-3.5" />
          文档画布
          <span
            v-if="activeArtifact?.versions.length"
            class="rounded-full bg-background px-1.5 text-[10px] tabular-nums"
          >
            v{{ activeArtifact.active_version }}
          </span>
        </Button>
      </div>
    </div>

    <!-- Split Workspace -->
    <SplitterGroup
      :key="canvasOpen ? (canvasExpanded ? 'max' : 'split') : 'chat'"
      direction="horizontal"
      class="min-h-0 flex-1"
    >
      <SplitterPanel
        v-if="!canvasExpanded"
        :default-size="canvasOpen ? 46 : 100"
        :min-size="30"
        class="flex h-full min-w-0 flex-col bg-background"
      >
        <!-- Messages -->
        <div ref="scrollRef" class="flex-1 overflow-y-auto px-5 py-6">
          <div class="mx-auto max-w-2xl space-y-6">
            <div
              v-if="!conv?.messages.length && !chat.loadingHistory"
              class="flex flex-col items-center justify-center py-20 text-center"
            >
              <div
                class="mb-4 flex size-12 items-center justify-center rounded-2xl bg-surface-pill"
              >
                <Sparkles class="size-5 text-foreground" />
              </div>
              <h2 class="text-lg font-semibold tracking-tight">企业 AI 知识助手</h2>
              <p class="mt-1.5 max-w-sm text-xs text-muted-foreground">
                输入问题体验混合检索引用、HITL 审批拦截与右侧 Tiptap 协作文档画布。
              </p>
            </div>

            <div
              v-for="msg in conv?.messages"
              :key="msg.id"
              :class="msg.role === 'user' ? 'flex justify-end' : 'space-y-3'"
            >
              <!-- User Bubble -->
              <div
                v-if="msg.role === 'user'"
                class="max-w-[85%] rounded-2xl bg-surface-pill px-4 py-2.5 text-[13.5px] leading-relaxed text-foreground"
              >
                {{ msg.content }}
              </div>

              <!-- Assistant Turn -->
              <div v-else class="space-y-3">
                <div class="flex items-center gap-2 text-[11px] text-muted-foreground">
                  <span
                    class="flex size-5 items-center justify-center rounded-md bg-foreground text-[10px] font-bold text-background"
                  >
                    A
                  </span>
                  <span class="font-medium text-foreground">企业知识助手</span>
                  <span
                    v-if="msg.model"
                    class="rounded bg-surface-pill px-1.5 py-0.5 font-mono text-[10px]"
                  >
                    {{ msg.model }}
                  </span>
                  <span v-if="msg.usage?.total_tokens" class="tabular-nums">
                    {{ msg.usage.total_tokens }} tok
                  </span>
                  <span>· {{ formatRelativeTime(msg.timestamp) }}</span>
                </div>

                <div
                  class="markdown-content text-[13.5px] leading-7 text-foreground"
                  v-html="
                    renderMarkdown(msg.content || (msg.status === 'streaming' ? '正在思考...' : ''))
                  "
                />

                <!-- Citations -->
                <div v-if="msg.sources?.length" class="flex flex-wrap items-center gap-1.5 pt-1">
                  <button
                    v-for="(cit, idx) in msg.sources"
                    :key="`${msg.id}-src-${idx}`"
                    class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-[11.5px] text-foreground/85 transition-colors hover:bg-accent"
                    @click="inspectCitation(cit)"
                  >
                    <span
                      class="rounded-full bg-background px-1.5 font-mono text-[10px] font-semibold"
                    >
                      {{ idx + 1 }}
                    </span>
                    <span class="max-w-[200px] truncate">{{ cit.source }}</span>
                    <span class="font-mono text-[10px] text-muted-foreground">
                      {{ formatHitScore(cit) }}
                    </span>
                  </button>
                </div>

                <!-- Persistent HITL Approval Card -->
                <div
                  v-if="msg.hitl"
                  class="rounded-2xl border border-amber-500/35 bg-amber-500/5 p-4"
                >
                  <div class="flex items-start justify-between gap-2">
                    <div class="flex items-center gap-2">
                      <ShieldAlert class="size-4 text-amber-600 dark:text-amber-400" />
                      <span class="text-[13px] font-semibold text-foreground">
                        {{ msg.hitl.title }}
                      </span>
                    </div>
                    <span
                      class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                      :class="
                        msg.hitl.status === 'pending'
                          ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                          : msg.hitl.status === 'approved'
                            ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                            : 'bg-muted text-muted-foreground'
                      "
                    >
                      {{
                        msg.hitl.status === 'pending'
                          ? '待审批'
                          : msg.hitl.status === 'approved'
                            ? '已批准执行'
                            : '已拒绝'
                      }}
                    </span>
                  </div>
                  <p class="mt-1.5 text-xs text-muted-foreground">{{ msg.hitl.summary }}</p>
                  <dl
                    class="mt-3 space-y-1 rounded-xl border border-border/70 bg-background/80 p-3 text-[11.5px]"
                  >
                    <div v-for="(val, key) in msg.hitl.payload" :key="key" class="flex gap-2">
                      <dt class="w-16 shrink-0 text-muted-foreground">{{ key }}</dt>
                      <dd class="font-mono text-foreground">{{ val }}</dd>
                    </div>
                  </dl>
                  <div v-if="msg.hitl.status === 'pending'" class="mt-3 flex items-center gap-2">
                    <Button
                      size="xs"
                      class="rounded-full px-3.5 text-xs"
                      :disabled="hitlBusyId === msg.id"
                      @click="handleHitl(msg.id, 'approved')"
                    >
                      <CheckCircle2 class="size-3.5" />
                      批准执行
                    </Button>
                    <Button
                      variant="outline"
                      size="xs"
                      class="rounded-full px-3.5 text-xs"
                      :disabled="hitlBusyId === msg.id"
                      @click="handleHitl(msg.id, 'rejected')"
                    >
                      <XCircle class="size-3.5" />
                      拒绝
                    </Button>
                  </div>
                </div>

                <!-- Live LangGraph Interrupt HITL Card -->
                <div
                  v-if="msg.pendingApproval"
                  class="rounded-2xl border border-amber-500/35 bg-amber-500/5 p-4"
                >
                  <div class="flex items-center gap-2">
                    <ShieldAlert class="size-4 text-amber-600 dark:text-amber-400" />
                    <span class="text-[13px] font-semibold">工具调用待人工确认</span>
                  </div>
                  <div
                    v-for="tc in msg.pendingApproval.tools"
                    :key="tc.id"
                    class="mt-2 rounded-xl border border-border/70 bg-background/80 p-3 font-mono text-[11.5px]"
                  >
                    <p class="font-semibold text-foreground">{{ tc.name }}</p>
                    <pre class="mt-1 overflow-x-auto text-muted-foreground">{{
                      JSON.stringify(tc.args, null, 2)
                    }}</pre>
                  </div>
                  <div class="mt-3 flex items-center gap-2">
                    <Button
                      size="xs"
                      class="rounded-full px-3.5 text-xs"
                      @click="handlePendingApproval(msg.id, true)"
                    >
                      <CheckCircle2 class="size-3.5" />
                      批准执行
                    </Button>
                    <Button
                      variant="outline"
                      size="xs"
                      class="rounded-full px-3.5 text-xs"
                      @click="handlePendingApproval(msg.id, false)"
                    >
                      <XCircle class="size-3.5" />
                      拒绝
                    </Button>
                  </div>
                </div>

                <!-- Turn Actions -->
                <div
                  v-if="msg.content && msg.status !== 'streaming'"
                  class="flex items-center gap-2"
                >
                  <Button
                    variant="ghost"
                    size="xs"
                    class="h-6 gap-1 rounded-full px-2 text-[11px] text-muted-foreground hover:text-foreground"
                    @click="sendToCanvas(msg.content)"
                  >
                    <FileText class="size-3" />
                    转入画布协作编辑
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <ChatInput
          :is-streaming="chat.isStreaming"
          :agent-mode="chat.useAgentMode"
          :knowledge-bases="knowledgeBases"
          :selected-kb-ids="chat.selectedKbIds"
          @send="handleSend"
          @stop="handleStop"
          @toggle-agent-mode="chat.toggleAgentMode()"
          @toggle-kb="chat.toggleKbSelection"
          @clear-kbs="chat.clearSelectedKbs()"
        />
      </SplitterPanel>

      <SplitterResizeHandle
        v-if="canvasOpen && !canvasExpanded"
        class="w-px bg-border transition-colors hover:w-1 hover:bg-foreground/25"
      />

      <!-- Right Tiptap Canvas -->
      <SplitterPanel
        v-if="canvasOpen"
        :default-size="canvasExpanded ? 100 : 54"
        :min-size="35"
        class="flex h-full min-w-0 flex-col bg-surface-canvas"
      >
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
                @click="canvasOpen = false"
              >
                <X class="size-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                class="rounded-full"
                :aria-label="canvasExpanded ? '还原分栏' : '展开画布'"
                @click="canvasExpanded = !canvasExpanded"
              >
                <Minimize2 v-if="canvasExpanded" class="size-3.5" />
                <Maximize2 v-else class="size-3.5" />
              </Button>
            </div>
            <span class="truncate text-xs font-medium text-foreground">
              {{ draftTitle || '未命名文档' }}
            </span>
          </div>

          <div class="flex shrink-0 items-center gap-1">
            <DropdownMenu v-if="activeArtifact?.versions.length">
              <DropdownMenuTrigger as-child>
                <Button variant="ghost" size="icon-xs" aria-label="版本历史">
                  <History class="size-3.5 text-muted-foreground" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" class="w-56">
                <DropdownMenuItem
                  v-for="v in activeArtifact.versions"
                  :key="v.version"
                  class="cursor-pointer text-xs"
                  @click="handleRestoreVersion(v.version)"
                >
                  <div class="min-w-0 flex-1">
                    <p class="truncate font-medium">{{ v.label }}</p>
                    <p class="text-[10.5px] text-muted-foreground">
                      {{ formatDateTime(v.created_at) }}
                    </p>
                  </div>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            <DropdownMenu v-if="knowledgeBases.length">
              <DropdownMenuTrigger as-child>
                <Button variant="ghost" size="icon-xs" aria-label="存入知识库" title="存入知识库">
                  <Database class="size-3.5 text-muted-foreground" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" class="w-48">
                <DropdownMenuItem
                  v-for="kb in knowledgeBases"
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

        <div class="flex-1 overflow-y-auto px-6 py-6">
          <div
            class="mx-auto min-h-[600px] max-w-[740px] rounded-2xl border border-border/80 bg-card px-8 py-8 shadow-sm"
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
      </SplitterPanel>
    </SplitterGroup>

    <!-- Citation Sheet -->
    <Sheet v-model:open="citationOpen">
      <SheetContent side="right" class="w-[90vw] sm:max-w-md">
        <SheetHeader>
          <SheetTitle class="text-sm">{{ activeCitation?.source }}</SheetTitle>
          <SheetDescription class="text-xs">
            {{ activeCitation?.kb_name || activeCitation?.kb_id || '企业知识库' }}
          </SheetDescription>
        </SheetHeader>
        <div v-if="activeCitation" class="mt-5 space-y-4">
          <div
            class="flex items-center justify-between rounded-xl border border-border bg-surface-subtle px-3.5 py-2.5 text-xs"
          >
            <span class="text-muted-foreground">混合检索相关度</span>
            <span class="font-mono font-semibold">{{ formatHitScore(activeCitation) }}</span>
          </div>
          <div class="rounded-xl border border-border bg-card p-4 text-[13px] leading-relaxed">
            {{ activeCitation.content }}
          </div>
        </div>
      </SheetContent>
    </Sheet>
  </div>
</template>
