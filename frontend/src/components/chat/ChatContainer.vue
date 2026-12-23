<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import {
  ArrowDown,
  ArrowUpRight,
  BookOpen,
  ChevronDown,
  ChevronUp,
  Search,
  Sparkles,
  X,
} from '@lucide/vue'
import { useChatStore } from '@/stores/chat'
import { useAuthStore } from '@/stores/auth'
import { useChatSuggestionsQuery } from '@/queries/chat'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import BrandIcon from '@/components/common/BrandIcon.vue'
import ChatMessage from './ChatMessage.vue'
import ChatInput from './ChatInput.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'

interface Props {
  followMsgId?: string
}

const props = withDefaults(defineProps<Props>(), {
  followMsgId: '__latest__',
})

const emit = defineEmits<{
  viewSteps: [msgId: string]
}>()

const chat = useChatStore()
const auth = useAuthStore()
const { data: suggestionsData, isPending: suggestionsPending } = useChatSuggestionsQuery()
const { data: knowledgeBasesData } = useKnowledgeBasesQuery(false, true)
const suggestions = computed(() => suggestionsData.value || [])
const knowledgeBases = computed(() => knowledgeBasesData.value || [])

const scrollContainerRef = useTemplateRef<HTMLDivElement>('scrollContainerRef')
const searchInputRef = useTemplateRef<HTMLInputElement>('searchInputRef')
const messagesEndRef = useTemplateRef<HTMLDivElement>('messagesEndRef')
const msgRefs = new Map<string, HTMLElement>()

const confirmRetryMsgId = ref<string | null>(null)
const confirmDeleteMsgId = ref<string | null>(null)
const confirmDeleteMsgContent = ref('')

// Message search state
const showSearch = ref(false)
const searchQuery = ref('')
const currentMatchIdx = ref(-1)

// Smart scroll follow state
const isNearBottom = ref(true)
const showScrollBottom = ref(false)

// Timeline rail state
const activeDotIdx = ref(0)
const showTimeline = ref(false)
let timelineTimer: ReturnType<typeof setTimeout> | null = null
let scrollLocked = false

const filteredMatchIndices = computed(() => {
  const q = searchQuery.value.toLowerCase().trim()
  if (!q) return []
  return chat.messages
    .map((m, i) => ({ msg: m, idx: i }))
    .filter(({ msg }) => msg.content.toLowerCase().includes(q))
    .map(({ idx }) => idx)
})

watch(searchQuery, () => {
  currentMatchIdx.value = filteredMatchIndices.value.length > 0 ? 0 : -1
})

const userMsgItems = computed(() =>
  chat.messages
    .map((m, idx) => ({ m, idx }))
    .filter(({ m }) => m.role === 'user')
    .map(({ m, idx }) => ({
      id: m.id,
      idx,
      label: m.content.slice(0, 48) + (m.content.length > 48 ? '...' : ''),
    })),
)

// Dynamic window of at most 8 indicator bars centered around active user message
const visibleRailItems = computed(() => {
  const items = userMsgItems.value
  const maxBars = 8
  if (items.length <= maxBars) return items
  const activePos = Math.max(
    0,
    items.findIndex((i) => i.idx === activeDotIdx.value),
  )
  let start = Math.max(0, activePos - Math.floor(maxBars / 2))
  if (start + maxBars > items.length) start = items.length - maxBars
  return items.slice(start, start + maxBars)
})

function setMsgRef(id: string, el: unknown) {
  if (el instanceof HTMLElement) msgRefs.set(id, el)
  else msgRefs.delete(id)
}

function onTimelineEnter() {
  if (timelineTimer) {
    clearTimeout(timelineTimer)
    timelineTimer = null
  }
  showTimeline.value = true
}

function onTimelineLeave() {
  if (timelineTimer) clearTimeout(timelineTimer)
  timelineTimer = setTimeout(() => {
    showTimeline.value = false
    timelineTimer = null
  }, 300)
}

function scrollToMsg(msgId: string) {
  const msgIdx = chat.messages.findIndex((m) => m.id === msgId)
  if (msgIdx !== -1) {
    activeDotIdx.value = msgIdx
    scrollLocked = true
    window.setTimeout(() => {
      scrollLocked = false
    }, 350)
  }
  msgRefs.get(msgId)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function updateScrollPosition() {
  const el = scrollContainerRef.value
  if (!el) return
  const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
  isNearBottom.value = distFromBottom < 80
  showScrollBottom.value = distFromBottom > 240 && chat.messages.length > 0

  if (scrollLocked || chat.messages.length === 0) return

  const rect = el.getBoundingClientRect()
  const midY = rect.top + rect.height / 2
  let bestIdx = activeDotIdx.value
  let bestDist = Infinity

  for (const item of userMsgItems.value) {
    const msgEl = msgRefs.get(item.id)
    if (!msgEl) continue
    const mr = msgEl.getBoundingClientRect()
    const dist = Math.abs(mr.top + mr.height / 2 - midY)
    if (dist < bestDist) {
      bestDist = dist
      bestIdx = item.idx
    }
  }
  activeDotIdx.value = bestIdx
}

async function scrollToBottom(force = false) {
  if (!force && !isNearBottom.value) return
  await nextTick()
  messagesEndRef.value?.scrollIntoView({ behavior: force ? 'auto' : 'smooth' })
  if (force) {
    isNearBottom.value = true
    showScrollBottom.value = false
  }
}

watch(
  () => chat.messages.length,
  () => {
    void scrollToBottom(true)
  },
)

watch(
  () => chat.messages[chat.messages.length - 1]?.content,
  () => {
    void scrollToBottom(false)
  },
)

function toggleSearch() {
  showSearch.value = !showSearch.value
  if (showSearch.value) {
    void nextTick(() => {
      searchInputRef.value?.focus()
    })
  } else {
    searchQuery.value = ''
    currentMatchIdx.value = -1
  }
}

function jumpToMatch(dir: 'prev' | 'next') {
  const matches = filteredMatchIndices.value
  if (matches.length === 0) return
  if (currentMatchIdx.value === -1) {
    currentMatchIdx.value = 0
  } else {
    currentMatchIdx.value =
      dir === 'next'
        ? (currentMatchIdx.value + 1) % matches.length
        : (currentMatchIdx.value - 1 + matches.length) % matches.length
  }
  const targetMsg = chat.messages[matches[currentMatchIdx.value]]
  if (targetMsg) {
    msgRefs.get(targetMsg.id)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
}

function onSearchKeydown(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229) return
  if (e.key === 'Enter') {
    e.preventDefault()
    jumpToMatch(e.shiftKey ? 'prev' : 'next')
  }
}

function requestRetry(msgId: string) {
  confirmRetryMsgId.value = msgId
}

function executeRetry() {
  const msgId = confirmRetryMsgId.value
  confirmRetryMsgId.value = null
  if (!msgId) return
  const conv = chat.activeConversation
  if (!conv) return
  const idx = conv.messages.findIndex((m) => m.id === msgId)
  if (idx < 1) return
  const prevMsg = conv.messages[idx - 1]
  if (prevMsg.role !== 'user') return
  void chat.resendEdit(prevMsg.id, prevMsg.content)
}

function requestDeleteMsg(msgId: string) {
  const conv = chat.activeConversation
  if (!conv) return
  const msg = conv.messages.find((m) => m.id === msgId)
  if (!msg) return
  confirmDeleteMsgId.value = msgId
  confirmDeleteMsgContent.value = msg.content.slice(0, 80) + (msg.content.length > 80 ? '...' : '')
}

function executeDeleteMsg() {
  const msgId = confirmDeleteMsgId.value
  confirmDeleteMsgId.value = null
  if (!msgId) return
  void chat.deleteMessages([msgId])
}

function onKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
    if (chat.messages.length > 0) {
      e.preventDefault()
      if (!showSearch.value) toggleSearch()
      else searchInputRef.value?.focus()
    }
  }
  if (e.key === 'Escape' && showSearch.value) {
    toggleSearch()
  }
}

onMounted(() => {
  document.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  document.removeEventListener('keydown', onKeydown)
  if (timelineTimer) {
    clearTimeout(timelineTimer)
    timelineTimer = null
  }
})

function handleSend(message: string) {
  void chat.sendMessage(message)
}

function handleEdit(msgId: string, newContent: string) {
  void chat.resendEdit(msgId, newContent)
}

function shouldShowTimeDivider(idx: number): boolean {
  const cur = chat.messages[idx]
  if (!cur) return false
  const curDate = new Date(cur.timestamp)
  if (Number.isNaN(curDate.getTime())) return false
  if (idx === 0) return true
  const prev = chat.messages[idx - 1]
  if (!prev) return true
  const prevDate = new Date(prev.timestamp)
  if (Number.isNaN(prevDate.getTime())) return true
  const sameDay =
    curDate.getFullYear() === prevDate.getFullYear() &&
    curDate.getMonth() === prevDate.getMonth() &&
    curDate.getDate() === prevDate.getDate()
  return !sameDay || curDate.getTime() - prevDate.getTime() >= 5 * 60 * 1000
}

function formatTimeDivider(ts: Date | string | number): string {
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`
  const now = new Date()
  const isToday =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate()
  if (isToday) return `今天 ${hm}`
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  const isYesterday =
    d.getFullYear() === yesterday.getFullYear() &&
    d.getMonth() === yesterday.getMonth() &&
    d.getDate() === yesterday.getDate()
  if (isYesterday) return `昨天 ${hm}`
  if (d.getFullYear() === now.getFullYear()) {
    return `${d.getMonth() + 1}月${d.getDate()}日 ${hm}`
  }
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${hm}`
}

defineExpose({ toggleSearch })
</script>

<template>
  <div class="relative flex min-h-0 flex-1 flex-col">
    <!-- Non-overlapping sticky search bar -->
    <Transition name="slide-down">
      <div
        v-if="showSearch"
        class="shrink-0 border-b border-border/70 bg-card/95 px-4 py-2 shadow-xs backdrop-blur-sm"
      >
        <div class="mx-auto flex w-full max-w-3xl items-center gap-2">
          <Search class="size-4 shrink-0 text-muted-foreground" />
          <input
            ref="searchInputRef"
            v-model="searchQuery"
            type="text"
            placeholder="搜索当前对话内容..."
            class="h-7 flex-1 bg-transparent text-sm text-foreground placeholder:text-muted-foreground/50 focus:outline-none"
            @keydown="onSearchKeydown"
          />
          <span class="shrink-0 text-xs tabular-nums text-muted-foreground">
            {{
              filteredMatchIndices.length > 0
                ? `${currentMatchIdx + 1}/${filteredMatchIndices.length}`
                : '0/0'
            }}
          </span>
          <Button
            variant="ghost"
            size="icon-xs"
            :disabled="filteredMatchIndices.length === 0"
            title="上一个 (Shift+Enter)"
            aria-label="上一个匹配"
            @click="jumpToMatch('prev')"
          >
            <ChevronUp class="size-4" />
          </Button>
          <Button
            variant="ghost"
            size="icon-xs"
            :disabled="filteredMatchIndices.length === 0"
            title="下一个 (Enter)"
            aria-label="下一个匹配"
            @click="jumpToMatch('next')"
          >
            <ChevronDown class="size-4" />
          </Button>
          <Button
            variant="ghost"
            size="icon-xs"
            title="关闭搜索 (Esc)"
            aria-label="关闭搜索"
            @click="toggleSearch"
          >
            <X class="size-4" />
          </Button>
        </div>
      </div>
    </Transition>

    <!-- Subtle ambient gradient behind empty state -->
    <div
      v-if="chat.messages.length === 0"
      aria-hidden="true"
      class="pointer-events-none absolute inset-x-0 top-0 h-72 bg-[radial-gradient(ellipse_55%_45%_at_50%_0%,hsl(221_83%_53%/0.07),transparent_70%)] dark:bg-[radial-gradient(ellipse_55%_45%_at_50%_0%,hsl(217_91%_60%/0.1),transparent_70%)]"
    />

    <!-- Messages area -->
    <div
      ref="scrollContainerRef"
      class="relative min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6"
      @scroll="updateScrollPosition"
    >
      <div
        class="mx-auto flex max-w-3xl flex-col"
        :class="chat.messages.length === 0 ? 'min-h-full justify-center py-6' : 'space-y-7 pb-10'"
      >
        <template v-if="chat.messages.length === 0">
          <div class="flex flex-col items-center justify-center text-center">
            <div class="flex flex-col items-center animate-fade-in-up">
              <div
                class="mb-5 flex size-16 items-center justify-center rounded-2xl bg-gradient-to-b from-primary/15 to-primary/5 text-primary shadow-sm ring-1 ring-primary/20"
              >
                <BrandIcon class="size-8" />
              </div>
              <h2 class="text-2xl font-semibold tracking-tight sm:text-[26px]">企业 AI 知识助手</h2>
              <p class="mt-2 max-w-md text-sm text-muted-foreground">
                {{
                  auth.isAdmin ? '上传企业文档后即可测试智能问答。' : '企业文档已就绪，开始提问吧。'
                }}
              </p>
              <div class="mt-4 flex flex-wrap items-center justify-center gap-2">
                <span
                  class="rounded-full border border-border/60 bg-muted/40 px-2.5 py-0.5 text-xs text-muted-foreground"
                >
                  知识库精准检索
                </span>
                <span
                  class="rounded-full border border-border/60 bg-muted/40 px-2.5 py-0.5 text-xs text-muted-foreground"
                >
                  多步工具推理
                </span>
                <span
                  class="rounded-full border border-border/60 bg-muted/40 px-2.5 py-0.5 text-xs text-muted-foreground"
                >
                  来源可追溯
                </span>
              </div>
            </div>

            <div
              v-if="!suggestionsPending && suggestions.length > 0"
              class="mt-8 w-full max-w-2xl animate-fade-in"
            >
              <p class="mb-3 text-xs font-medium text-muted-foreground/75">
                试试这些基于知识库的问题：
              </p>
              <div class="grid grid-cols-1 gap-3 text-left sm:grid-cols-2">
                <button
                  v-for="s in suggestions"
                  :key="s.id"
                  type="button"
                  class="group cursor-pointer rounded-xl text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  @click="handleSend(s.question)"
                >
                  <div
                    class="flex h-full items-start gap-3 rounded-xl border border-border bg-card p-3.5 shadow-2xs transition-all duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:bg-accent/30 hover:shadow-sm active:translate-y-0"
                  >
                    <div
                      class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary transition-colors group-hover:bg-primary/15"
                    >
                      <Sparkles v-if="s.id === '__kb_overview__'" class="size-4" />
                      <BookOpen v-else class="size-4" />
                    </div>
                    <div class="min-w-0 flex-1">
                      <p class="text-xs font-medium text-foreground">{{ s.title }}</p>
                      <p
                        class="mt-0.5 line-clamp-2 text-[11px] leading-relaxed text-muted-foreground"
                      >
                        {{ s.question }}
                      </p>
                    </div>
                    <ArrowUpRight
                      class="mt-0.5 size-3.5 shrink-0 text-muted-foreground/40 transition-all duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-primary"
                    />
                  </div>
                </button>
              </div>
            </div>

            <div
              v-else-if="!suggestionsPending && suggestions.length === 0"
              class="mt-7 w-full max-w-md rounded-2xl border border-dashed border-border bg-muted/25 px-5 py-4 text-center animate-fade-in"
            >
              <div
                class="flex items-center justify-center gap-2 text-sm font-medium text-foreground"
              >
                <BookOpen class="size-4 text-muted-foreground" />
                <span>知识库暂无文档</span>
              </div>
              <p class="mt-1.5 text-xs leading-relaxed text-muted-foreground">
                {{
                  auth.isAdmin
                    ? '上传企业文档后即可启用知识库精准检索，您也可以直接开始通用对话。'
                    : '请联系管理员上传企业文档，您也可以直接输入问题开始对话。'
                }}
              </p>
              <Button
                v-if="auth.hasGroupPermission('documents') || auth.isAdmin"
                as-child
                variant="outline"
                size="sm"
                class="mt-3"
              >
                <router-link to="/admin/documents">前往上传文档</router-link>
              </Button>
            </div>
          </div>
        </template>

        <template v-else>
          <div
            v-for="(msg, idx) in chat.messages"
            :key="msg.id"
            :ref="(el) => setMsgRef(msg.id, el)"
            class="space-y-4 rounded-2xl transition-all duration-200"
            :class="
              filteredMatchIndices.includes(idx) &&
              currentMatchIdx !== -1 &&
              filteredMatchIndices[currentMatchIdx] === idx
                ? '-mx-2 p-2 ring-2 ring-primary/45'
                : filteredMatchIndices.includes(idx)
                  ? '-mx-2 p-2 ring-1 ring-primary/20'
                  : ''
            "
          >
            <div
              v-if="shouldShowTimeDivider(idx)"
              class="py-1 text-center text-xs tabular-nums text-muted-foreground/65 select-none"
            >
              {{ formatTimeDivider(msg.timestamp) }}
            </div>
            <ChatMessage
              :message="msg"
              :msg-index="idx"
              :is-streaming="
                chat.isStreaming && msg.id === chat.streamingMessageId && msg.role === 'assistant'
              "
              :is-last-msg="idx === chat.messages.length - 1"
              :search-query="searchQuery"
              :followed="props.followMsgId === msg.id"
              @edit="handleEdit"
              @retry="requestRetry"
              @delete-msg="requestDeleteMsg"
              @view-steps="emit('viewSteps', $event)"
              @approve="(msgId, approved) => chat.resumeApproval(msgId, approved)"
            />
          </div>
        </template>
        <div ref="messagesEndRef" />
      </div>
    </div>

    <!-- Scroll-to-bottom floating button -->
    <Transition name="scale-fade">
      <Button
        v-if="showScrollBottom"
        variant="outline"
        size="icon"
        class="fixed bottom-28 left-1/2 z-20 size-9 -translate-x-1/2 rounded-full border-border/80 bg-background/95 text-foreground shadow-md backdrop-blur-sm hover:bg-accent md:absolute md:bottom-28"
        title="回到底部"
        aria-label="回到底部"
        @click="scrollToBottom(true)"
      >
        <ArrowDown class="size-4" />
      </Button>
    </Transition>

    <!-- Dynamic windowed right-side message navigation rail -->
    <div
      v-if="userMsgItems.length >= 2"
      class="pointer-events-none absolute inset-y-0 right-4 z-10 hidden sm:flex items-center"
    >
      <div
        class="pointer-events-auto relative flex items-center"
        @mouseenter="onTimelineEnter"
        @mouseleave="onTimelineLeave"
      >
        <div class="flex flex-col items-end justify-center gap-1.5 py-2">
          <button
            v-for="item in visibleRailItems"
            :key="item.id"
            type="button"
            class="h-1 cursor-pointer rounded-full transition-all duration-200"
            :class="
              activeDotIdx === item.idx
                ? 'w-5 bg-primary'
                : 'w-2 bg-muted-foreground/30 hover:bg-muted-foreground/60'
            "
            :title="item.label"
            @click="scrollToMsg(item.id)"
          />
        </div>

        <Transition name="scale-fade">
          <div
            v-show="showTimeline"
            class="absolute right-6 max-h-[320px] min-w-[220px] max-w-[340px] origin-right overflow-y-auto rounded-lg border border-border bg-popover py-1.5 text-popover-foreground shadow-xl"
            @mouseenter="onTimelineEnter"
            @mouseleave="onTimelineLeave"
          >
            <div
              class="sticky top-0 flex items-center justify-between border-b border-border/50 bg-popover px-3 py-1.5 text-[10px] font-medium text-muted-foreground"
            >
              <span>消息定位 ({{ userMsgItems.length }})</span>
              <span class="opacity-60">点击跳转</span>
            </div>
            <button
              v-for="(item, i) in userMsgItems"
              :key="item.id"
              type="button"
              class="flex w-full cursor-pointer items-start gap-2 border-b border-border/30 px-3 py-2 text-left transition-colors last:border-0 hover:bg-muted/50"
              :class="activeDotIdx === item.idx ? 'bg-primary/5' : ''"
              @click="scrollToMsg(item.id)"
            >
              <span
                class="mt-0.5 w-4 shrink-0 text-right font-mono text-[10px] text-muted-foreground/50"
              >
                {{ i + 1 }}
              </span>
              <span class="min-w-0 flex-1 line-clamp-2 break-words text-xs leading-relaxed">
                {{ item.label }}
              </span>
            </button>
          </div>
        </Transition>
      </div>
    </div>

    <ChatInput
      :disabled="chat.isStreaming"
      :is-streaming="chat.isStreaming"
      :agent-mode="chat.useAgentMode"
      :knowledge-bases="knowledgeBases"
      :selected-kb-ids="chat.selectedKbIds"
      @send="handleSend"
      @stop="chat.stopStreaming()"
      @toggle-agent-mode="chat.toggleAgentMode()"
      @toggle-kb="chat.toggleKbSelection($event)"
      @clear-kbs="chat.clearSelectedKbs()"
    />

    <ConfirmDialog
      v-if="confirmRetryMsgId"
      title="重新生成"
      message="确定重新生成回答？当前 AI 回答将被替换。"
      @confirm="executeRetry"
      @cancel="confirmRetryMsgId = null"
    />
    <ConfirmDialog
      v-if="confirmDeleteMsgId"
      title="删除消息"
      :message="`确定删除这条消息？\n「${confirmDeleteMsgContent}」`"
      destructive
      @confirm="executeDeleteMsg"
      @cancel="confirmDeleteMsgId = null"
    />
  </div>
</template>
