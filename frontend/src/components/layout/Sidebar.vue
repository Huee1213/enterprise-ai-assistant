<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { MessageSquare, Plus, RefreshCw, Search, Sparkles, Trash2, X } from '@lucide/vue'
import { useChatStore } from '@/stores/chat'
import { regenerateConversationTitle } from '@/api/chat'
import { splitHighlightParts } from '@/utils/markdown'
import BrandIcon from '@/components/common/BrandIcon.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface Props {
  collapsed?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  collapsed: false,
})

const emit = defineEmits<{
  close: []
}>()

const chat = useChatStore()
const confirmingDelete = ref<string | null>(null)
const regeneratingIds = ref<Set<string>>(new Set())
const searchQuery = ref('')

const filteredConversations = computed(() => {
  const q = searchQuery.value.toLowerCase().trim()
  if (!q) return chat.conversations
  return chat.conversations.filter((c) => c.title.toLowerCase().includes(q))
})

function handleNewChat() {
  chat.createConversation(false)
  emit('close')
}

function handleSelect(id: string) {
  void chat.selectConversation(id)
  searchQuery.value = ''
  emit('close')
}

async function handleRegenerateTitle(id: string) {
  if (regeneratingIds.value.has(id)) return
  const next = new Set(regeneratingIds.value)
  next.add(id)
  regeneratingIds.value = next
  try {
    const newTitle = await regenerateConversationTitle(id)
    const conv = chat.conversations.find((c) => c.id === id)
    if (conv) conv.title = newTitle
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重新生成标题失败')
  } finally {
    const done = new Set(regeneratingIds.value)
    done.delete(id)
    regeneratingIds.value = done
  }
}

function confirmDelete() {
  const id = confirmingDelete.value
  confirmingDelete.value = null
  if (!id) return
  void chat.deleteConversation(id)
}
</script>

<template>
  <aside
    class="relative flex h-full flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-all duration-200"
    :class="props.collapsed ? 'w-14' : 'w-64'"
  >
    <!-- Header (matches ChatView header height h-13) -->
    <div
      class="flex h-13 shrink-0 items-center border-b border-sidebar-border"
      :class="props.collapsed ? 'justify-center px-2' : 'justify-between px-3.5'"
    >
      <div class="flex min-w-0 items-center gap-2">
        <BrandIcon class="size-5 shrink-0 text-primary" />
        <span v-show="!props.collapsed" class="truncate text-sm font-semibold">AI 知识助手</span>
      </div>
      <Button
        v-show="!props.collapsed"
        variant="ghost"
        size="icon-xs"
        class="md:hidden"
        aria-label="关闭侧栏"
        @click="emit('close')"
      >
        <X class="size-4" />
      </Button>
    </div>

    <!-- New chat & search section -->
    <div
      :class="
        props.collapsed
          ? 'flex flex-col items-center p-2'
          : 'space-y-2.5 border-b border-sidebar-border/60 px-3 py-3'
      "
    >
      <Tooltip v-if="props.collapsed">
        <TooltipTrigger as-child>
          <Button size="icon" class="size-9" aria-label="新对话" @click="handleNewChat">
            <Plus class="size-4" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="right">新对话</TooltipContent>
      </Tooltip>
      <Button v-else class="group h-9 w-full text-sm shadow-xs" @click="handleNewChat">
        <Plus class="size-4 transition-transform duration-200 group-hover:rotate-90" />
        <span>新对话</span>
      </Button>

      <div v-show="!props.collapsed" class="relative">
        <Search
          class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground/65"
        />
        <Input
          v-model="searchQuery"
          type="text"
          placeholder="搜索历史对话..."
          class="h-9 rounded-lg border-sidebar-border/90 bg-background/85 pl-8 pr-7 text-xs shadow-2xs transition-colors placeholder:text-muted-foreground/70 focus-visible:bg-background dark:bg-card/60 dark:focus-visible:bg-card"
        />
        <button
          v-if="searchQuery"
          type="button"
          class="absolute right-2 top-1/2 -translate-y-1/2 cursor-pointer text-muted-foreground hover:text-foreground"
          aria-label="清除搜索"
          @click="searchQuery = ''"
        >
          <X class="size-3.5" />
        </button>
      </div>
    </div>

    <!-- Conversation list (no nested buttons!) -->
    <nav
      class="flex-1 overflow-y-auto"
      :class="props.collapsed ? 'flex flex-col items-center px-1 py-2' : 'px-3 py-2.5'"
    >
      <div
        v-if="!props.collapsed && filteredConversations.length > 0"
        class="mb-1.5 flex items-center justify-between px-1 text-[11px] font-medium text-muted-foreground/75"
      >
        <span>最近对话</span>
        <span class="tabular-nums">{{ filteredConversations.length }}</span>
      </div>

      <div
        v-if="!props.collapsed && chat.conversations.length === 0"
        class="flex flex-col items-center justify-center gap-2 py-10 text-center text-muted-foreground"
      >
        <MessageSquare class="size-5 opacity-40" />
        <p class="text-xs">暂无历史对话</p>
      </div>
      <p
        v-else-if="!props.collapsed && searchQuery && filteredConversations.length === 0"
        class="py-8 text-center text-xs text-muted-foreground"
      >
        未找到匹配对话
      </p>

      <div class="w-full space-y-1" :class="props.collapsed ? 'flex flex-col items-center' : ''">
        <template v-for="conv in filteredConversations" :key="conv.id">
          <Tooltip v-if="props.collapsed">
            <TooltipTrigger as-child>
              <Button
                :variant="conv.id === chat.activeConversationId ? 'secondary' : 'ghost'"
                size="icon"
                class="size-9"
                :aria-label="conv.title"
                @click="handleSelect(conv.id)"
              >
                <MessageSquare class="size-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right">{{ conv.title }}</TooltipContent>
          </Tooltip>

          <div
            v-else
            role="button"
            tabindex="0"
            class="group flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-sm transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            :class="
              conv.id === chat.activeConversationId
                ? 'bg-background font-medium text-foreground shadow-2xs ring-1 ring-border/70 dark:bg-sidebar-accent'
                : 'text-sidebar-foreground/80 hover:bg-sidebar-muted/80'
            "
            @click="handleSelect(conv.id)"
            @keydown.enter.self="handleSelect(conv.id)"
            @keydown.space.prevent.self="handleSelect(conv.id)"
          >
            <MessageSquare
              class="size-3.5 shrink-0"
              :class="
                conv.id === chat.activeConversationId ? 'text-primary' : 'text-muted-foreground/65'
              "
            />
            <span
              class="min-w-0 flex-1 truncate text-left text-xs"
              :class="{ 'animate-pulse': regeneratingIds.has(conv.id) }"
            >
              <template v-if="searchQuery">
                <template
                  v-for="(part, pi) in splitHighlightParts(conv.title, searchQuery)"
                  :key="pi"
                >
                  <mark v-if="part.match" class="rounded-xs bg-primary/20 px-0.5 text-foreground">
                    {{ part.text }}
                  </mark>
                  <template v-else>{{ part.text }}</template>
                </template>
              </template>
              <template v-else>{{ conv.title }}</template>
            </span>

            <div
              class="flex shrink-0 items-center gap-0.5 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100 transition-opacity"
            >
              <Button
                variant="ghost"
                size="icon-xs"
                class="size-6 text-muted-foreground hover:text-primary"
                :disabled="regeneratingIds.has(conv.id)"
                title="重新生成标题"
                aria-label="重新生成标题"
                @click.stop="handleRegenerateTitle(conv.id)"
              >
                <RefreshCw
                  class="size-3"
                  :class="{ 'animate-spin': regeneratingIds.has(conv.id) }"
                />
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                class="size-6 text-muted-foreground hover:text-destructive"
                title="删除对话"
                aria-label="删除对话"
                @click.stop="confirmingDelete = conv.id"
              >
                <Trash2 class="size-3" />
              </Button>
            </div>
          </div>
        </template>
      </div>
    </nav>

    <!-- Footer: Agent mode switch -->
    <div
      class="border-t border-sidebar-border"
      :class="props.collapsed ? 'flex flex-col items-center p-2' : 'p-3'"
    >
      <div
        v-if="!props.collapsed"
        class="flex items-center justify-between gap-2 rounded-xl border border-sidebar-border/80 bg-background/60 px-3 py-2.5 dark:bg-card/50"
      >
        <div class="min-w-0">
          <div class="flex items-center gap-1.5 text-xs font-medium text-foreground">
            <Sparkles
              class="size-3.5 shrink-0"
              :class="chat.useAgentMode ? 'text-primary' : 'text-muted-foreground'"
            />
            <span>Agent 模式</span>
          </div>
          <p class="mt-0.5 truncate text-[11px] text-muted-foreground">
            {{ chat.useAgentMode ? '工具调用与联网检索' : '仅基于知识库回答' }}
          </p>
        </div>
        <Switch
          :model-value="chat.useAgentMode"
          aria-label="切换 Agent 模式"
          @update:model-value="chat.toggleAgentMode()"
        />
      </div>

      <Tooltip v-else>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon"
            class="size-9"
            :aria-label="chat.useAgentMode ? '关闭 Agent 模式' : '开启 Agent 模式'"
            @click="chat.toggleAgentMode()"
          >
            <Sparkles
              class="size-4"
              :class="chat.useAgentMode ? 'text-primary' : 'text-muted-foreground/50'"
            />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="right">
          {{ chat.useAgentMode ? 'Agent 模式已开启（点击切换）' : '纯 RAG 模式（点击切换）' }}
        </TooltipContent>
      </Tooltip>
    </div>

    <ConfirmDialog
      v-if="confirmingDelete"
      title="删除对话"
      message="确定删除此对话？删除后不可恢复。"
      destructive
      @confirm="confirmDelete"
      @cancel="confirmingDelete = null"
    />
  </aside>
</template>
