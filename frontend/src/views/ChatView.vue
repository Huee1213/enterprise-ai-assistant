<script setup lang="ts">
import { onMounted, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import {
  Activity,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings2,
} from '@lucide/vue'
import { useChatStore } from '@/stores/chat'
import { useAuthStore } from '@/stores/auth'
import BrandIcon from '@/components/common/BrandIcon.vue'
import ChatContainer from '@/components/chat/ChatContainer.vue'
import Sidebar from '@/components/layout/Sidebar.vue'
import ThemeToggle from '@/components/layout/ThemeToggle.vue'
import ProfileEditor from '@/components/common/ProfileEditor.vue'
import AgentDebugPanel from '@/components/agent/AgentDebugPanel.vue'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const FOLLOW_LATEST = '__latest__'

const chat = useChatStore()
const auth = useAuthStore()
const showDebug = ref(false)
const mobileSidebarOpen = ref(false)
const mobileDebugOpen = ref(false)
const sidebarCollapsed = ref(false)
const followMsgId = ref<string>(FOLLOW_LATEST)
const chatContainerRef = useTemplateRef<InstanceType<typeof ChatContainer>>('chatContainerRef')
const profileEditorRef = useTemplateRef<InstanceType<typeof ProfileEditor>>('profileEditorRef')

function openProfileEditor() {
  profileEditorRef.value?.open()
}

function toggleDebugPanel() {
  if (window.innerWidth < 768) {
    mobileDebugOpen.value = !mobileDebugOpen.value
  } else {
    showDebug.value = !showDebug.value
  }
}

function onViewSteps(msgId: string) {
  followMsgId.value = msgId
  if (!auth.isAdmin) return
  if (window.innerWidth < 768) mobileDebugOpen.value = true
  else showDebug.value = true
}

watch(
  () => chat.activeConversationId,
  () => {
    followMsgId.value = FOLLOW_LATEST
  },
)

// Resizable debug panel width (desktop)
const debugWidth = ref(440)
let resizing = false
function startResize(e: PointerEvent) {
  if (e.button !== 0) return
  resizing = true
  window.addEventListener('pointermove', onResizeMove)
  window.addEventListener('pointerup', stopResize)
  e.preventDefault()
}
function onResizeMove(e: PointerEvent) {
  if (!resizing) return
  const w = window.innerWidth - e.clientX
  debugWidth.value = Math.max(340, Math.min(820, w))
}
function stopResize() {
  resizing = false
  window.removeEventListener('pointermove', onResizeMove)
  window.removeEventListener('pointerup', stopResize)
}

onUnmounted(stopResize)

onMounted(() => {
  // Incrementally merge server conversations without wiping local in-memory state
  void chat.loadConversations()
})
</script>

<template>
  <div class="relative flex h-screen overflow-hidden bg-background">
    <!-- Desktop Sidebar -->
    <div class="relative hidden md:flex h-full shrink-0">
      <Sidebar :collapsed="sidebarCollapsed" />
    </div>

    <!-- Mobile Sidebar Sheet -->
    <Sheet v-model:open="mobileSidebarOpen">
      <SheetContent side="left" class="w-64 p-0 [&>button]:hidden">
        <SheetTitle class="sr-only">对话列表</SheetTitle>
        <Sidebar :collapsed="false" @close="mobileSidebarOpen = false" />
      </SheetContent>
    </Sheet>

    <!-- Main Chat Area -->
    <div class="flex min-w-0 flex-1 flex-col">
      <header
        class="flex h-13 shrink-0 items-center justify-between gap-3 border-b border-border/70 bg-background/85 px-3 backdrop-blur-md sm:px-4"
      >
        <div class="flex min-w-0 items-center gap-2">
          <Button
            variant="ghost"
            size="icon-sm"
            class="md:hidden shrink-0"
            aria-label="打开对话侧栏"
            @click="mobileSidebarOpen = true"
          >
            <Menu class="size-4" />
          </Button>
          <Tooltip>
            <TooltipTrigger as-child>
              <Button
                variant="ghost"
                size="icon-sm"
                class="hidden shrink-0 text-muted-foreground hover:text-foreground md:inline-flex"
                :aria-label="sidebarCollapsed ? '展开侧栏' : '收起侧栏'"
                @click="sidebarCollapsed = !sidebarCollapsed"
              >
                <PanelLeftOpen v-if="sidebarCollapsed" class="size-4" />
                <PanelLeftClose v-else class="size-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="bottom">
              {{ sidebarCollapsed ? '展开侧栏' : '收起侧栏' }}
            </TooltipContent>
          </Tooltip>
          <div class="hidden h-4 w-px bg-border/80 md:block" aria-hidden="true" />
          <BrandIcon v-if="sidebarCollapsed" class="hidden size-4 shrink-0 text-primary md:block" />
          <span class="truncate text-sm font-medium text-foreground">
            {{ chat.activeConversation?.title || '企业 AI 知识助手' }}
          </span>
          <span
            v-if="chat.messages.length > 0"
            class="hidden shrink-0 rounded-full bg-muted px-2 py-0.5 text-[11px] font-normal tabular-nums text-muted-foreground sm:inline-flex"
          >
            {{ chat.messages.length }} 条消息
          </span>
        </div>

        <div class="flex shrink-0 items-center gap-1">
          <Tooltip v-if="chat.messages.length > 0">
            <TooltipTrigger as-child>
              <Button
                variant="ghost"
                size="icon-sm"
                class="shrink-0 text-muted-foreground hover:text-foreground"
                aria-label="搜索对话内容"
                @click="chatContainerRef?.toggleSearch()"
              >
                <Search class="size-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="bottom">搜索对话内容 (Ctrl+F)</TooltipContent>
          </Tooltip>

          <Tooltip v-if="auth.isAdmin">
            <TooltipTrigger as-child>
              <Button
                variant="ghost"
                size="icon-sm"
                :class="
                  showDebug || mobileDebugOpen
                    ? 'bg-accent text-accent-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                "
                aria-label="切换 Agent 调试面板"
                @click="toggleDebugPanel"
              >
                <Activity class="size-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="bottom">
              {{ showDebug ? '隐藏调试面板' : '显示调试面板' }}
            </TooltipContent>
          </Tooltip>

          <Button
            v-if="auth.isAdmin"
            as-child
            variant="ghost"
            size="sm"
            class="h-8 text-xs text-muted-foreground hover:text-foreground"
          >
            <router-link to="/admin">
              <Settings2 class="size-3.5" />
              <span class="hidden sm:inline">后台</span>
            </router-link>
          </Button>

          <ThemeToggle />

          <button
            type="button"
            class="ml-0.5 flex cursor-pointer items-center gap-1.5 rounded-full bg-muted/45 py-1 pl-1 pr-2.5 transition-colors hover:bg-accent/80"
            title="编辑个人资料"
            @click="openProfileEditor"
          >
            <Avatar class="size-6">
              <AvatarImage
                v-if="auth.user?.avatar_url"
                :src="auth.user.avatar_url"
                :alt="auth.user?.display_name || auth.user?.username"
              />
              <AvatarFallback class="bg-primary/10 text-[10px] font-bold text-primary">
                {{ (auth.user?.display_name || auth.user?.username || '?')[0] }}
              </AvatarFallback>
            </Avatar>
            <span class="hidden max-w-[120px] truncate text-xs text-muted-foreground sm:inline">
              {{ auth.user?.display_name || auth.user?.username }}
            </span>
          </button>

          <div class="mx-0.5 h-4 w-px bg-border/80" aria-hidden="true" />

          <Tooltip>
            <TooltipTrigger as-child>
              <Button
                variant="ghost"
                size="icon-sm"
                class="text-muted-foreground hover:text-destructive"
                aria-label="退出登录"
                @click="auth.logout()"
              >
                <LogOut class="size-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="bottom">退出登录</TooltipContent>
          </Tooltip>
        </div>
      </header>

      <ChatContainer
        ref="chatContainerRef"
        :follow-msg-id="followMsgId"
        @view-steps="onViewSteps"
      />
    </div>

    <!-- Desktop Agent Debug Panel -->
    <Transition name="drawer-right">
      <div
        v-if="auth.isAdmin && showDebug"
        class="relative hidden h-full shrink-0 flex-col border-l border-border bg-card md:flex"
        :style="{ width: `${debugWidth}px` }"
      >
        <div
          class="group absolute left-0 top-0 bottom-0 z-10 w-2 cursor-col-resize select-none"
          title="拖动调整面板宽度"
          @pointerdown="startResize"
        >
          <div
            class="mx-auto h-full w-1 bg-transparent transition-colors group-hover:bg-primary/50 group-active:bg-primary"
          />
        </div>
        <AgentDebugPanel
          :follow-msg-id="followMsgId"
          @follow-change="followMsgId = $event"
          @close="showDebug = false"
        />
      </div>
    </Transition>

    <!-- Mobile Agent Debug Sheet -->
    <Sheet v-if="auth.isAdmin" v-model:open="mobileDebugOpen">
      <SheetContent side="right" class="w-[90vw] max-w-[460px] p-0 [&>button]:hidden">
        <SheetTitle class="sr-only">Agent 调试面板</SheetTitle>
        <AgentDebugPanel
          :follow-msg-id="followMsgId"
          @follow-change="followMsgId = $event"
          @close="mobileDebugOpen = false"
        />
      </SheetContent>
    </Sheet>

    <ProfileEditor ref="profileEditorRef" />
  </div>
</template>
