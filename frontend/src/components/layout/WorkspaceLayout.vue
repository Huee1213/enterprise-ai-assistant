<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  BarChart3,
  Bot,
  ChevronDown,
  ChevronRight,
  Code2,
  Database,
  FileText,
  FlaskConical,
  Folder,
  FolderPlus,
  KeyRound,
  Layers,
  LogOut,
  MessageSquare,
  Moon,
  PanelLeft,
  Plug,
  Plus,
  ScrollText,
  Search,
  Settings,
  Shield,
  Sun,
  User as UserIcon,
  Users,
  X,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import { useThemeStore } from '@/stores/theme'
import { createFolder } from '@/api/folders'
import { setActiveWorkspace } from '@/api/workspaces'
import { useFoldersQuery, useInvalidateFolders } from '@/queries/folders'
import { useHealthQuery } from '@/queries/health'
import { useInvalidateWorkspaces, useWorkspacesQuery } from '@/queries/workspaces'
import { prefetchRoute, prefetchWorkspaceRoutes } from '@/router'
import ApiDocsDrawer from '@/components/layout/ApiDocsDrawer.vue'
import CommandPalette from '@/components/layout/CommandPalette.vue'
import ProfileEditor from '@/components/common/ProfileEditor.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const auth = useAuthStore()
const chat = useChatStore()
const theme = useThemeStore()
const route = useRoute()
const router = useRouter()

const workspacesQuery = useWorkspacesQuery(computed(() => auth.isLoggedIn))
const invalidateWorkspaces = useInvalidateWorkspaces()
const foldersQuery = useFoldersQuery(computed(() => auth.isLoggedIn))
const invalidateFolders = useInvalidateFolders()
const healthQuery = useHealthQuery({ poll: false })

const sidebarCollapsed = ref(false)
const cmdOpen = ref(false)
const docsOpen = ref(false)
const folderDialogOpen = ref(false)
const newFolderName = ref('')
const creatingFolder = ref(false)
const folderFilterOpen = ref(false)
const folderFilter = ref('')
const collapsedFolders = ref<Record<string, boolean>>({})
const creatingChat = ref(false)

const profileEditorRef = useTemplateRef<{ open: () => void }>('profileEditorRef')
const folderFilterInputRef = useTemplateRef<HTMLInputElement>('folderFilterInputRef')

async function toggleFolderFilter() {
  folderFilterOpen.value = !folderFilterOpen.value
  if (folderFilterOpen.value) {
    await nextTick()
    folderFilterInputRef.value?.focus()
  } else {
    folderFilter.value = ''
  }
}

function closeFolderFilter() {
  folderFilterOpen.value = false
  folderFilter.value = ''
}

function clearFolderFilter() {
  folderFilter.value = ''
  folderFilterInputRef.value?.focus()
}

const pendingPath = ref<string | null>(null)
const showNavProgress = ref(false)
let navProgressTimer: ReturnType<typeof setTimeout> | null = null
let cancelPrefetch: (() => void) | null = null
let unsubBeforeEach: (() => void) | null = null
let unsubAfterEach: (() => void) | null = null
let unsubOnError: (() => void) | null = null

const createItems = computed(() => [
  { label: '智能问答', path: '/', icon: MessageSquare, visible: true },
  { label: '提示词工作台', path: '/prompts', icon: FileText, visible: true },
  {
    label: '智能体编排',
    path: '/agents',
    icon: Bot,
    visible: auth.effectiveIsAdmin && auth.hasPermission('agent.config'),
  },
])

const manageItems = computed(() => [
  {
    label: '知识库存储',
    path: '/storage',
    icon: Database,
    visible: auth.effectiveIsAdmin && auth.hasGroupPermission('knowledge'),
  },
  {
    label: 'MCP 与连接器',
    path: '/mcp',
    icon: Plug,
    visible: auth.effectiveIsAdmin && auth.hasPermission('mcp.manage'),
  },
  {
    label: '用量与配额',
    path: '/usage',
    icon: BarChart3,
    visible: auth.effectiveIsAdmin && auth.hasPermission('audit.view'),
  },
  {
    label: '日志与追踪',
    path: '/logs',
    icon: ScrollText,
    visible: auth.effectiveIsAdmin && auth.hasPermission('audit.view'),
  },
  {
    label: 'API 密钥',
    path: '/api-keys',
    icon: KeyRound,
    visible: auth.effectiveIsAdmin && auth.hasPermission('apikeys.manage'),
  },
  {
    label: '异步任务',
    path: '/batches',
    icon: Layers,
    visible: auth.effectiveIsAdmin && auth.hasPermission('batches.view'),
  },
  {
    label: '成员与权限',
    path: '/users',
    icon: Users,
    visible:
      auth.effectiveIsAdmin &&
      (auth.hasGroupPermission('users') || auth.hasGroupPermission('system.admins')),
  },
])

const optimizeItems = computed(() => [
  {
    label: '评测中心',
    path: '/evaluations',
    icon: FlaskConical,
    visible: auth.effectiveIsAdmin && auth.hasPermission('evals.manage'),
  },
])
const visibleManageItems = computed(() => manageItems.value.filter((item) => item.visible))
const visibleOptimizeItems = computed(() => optimizeItems.value.filter((item) => item.visible))

function titleForPath(p: string) {
  if (p === '/') return '智能问答'
  if (p.startsWith('/prompts/')) return '提示词工作室'
  if (p.startsWith('/prompts')) return '提示词工作台'
  if (p.startsWith('/agents')) return '智能体编排'
  if (p.startsWith('/storage')) return '知识库存储'
  if (p.startsWith('/mcp')) return 'MCP 与连接器'
  if (p.startsWith('/usage')) return '用量与配额'
  if (p.startsWith('/logs')) return '日志与追踪'
  if (p.startsWith('/api-keys')) return 'API 密钥'
  if (p.startsWith('/batches')) return '异步任务'
  if (p.startsWith('/users')) return '成员与权限'
  if (p.startsWith('/evaluations')) return '评测中心'
  if (p.startsWith('/settings')) return '系统设置'
  return '工作台'
}

const pageTitle = computed(() => titleForPath(pendingPath.value ?? route.path))

const workspaces = computed(() => workspacesQuery.data.value?.items ?? [])
const activeWorkspaceId = computed(
  () => workspacesQuery.data.value?.active_workspace_id ?? workspaces.value[0]?.id ?? '',
)
const activeWorkspaceName = computed(() => {
  const found = workspaces.value.find((w) => w.id === activeWorkspaceId.value)
  return found?.name ?? '默认企业空间'
})
const quotaPercent = computed(() => workspacesQuery.data.value?.quota?.percent ?? 0)

const folders = computed(() => foldersQuery.data.value ?? [])
const uncategorizedConvs = computed(() => {
  const known = new Set(folders.value.map((f) => f.id))
  const q = folderFilter.value.trim().toLowerCase()
  return chat.conversations.filter(
    (c) => (!c.folder_id || !known.has(c.folder_id)) && (!q || c.title.toLowerCase().includes(q)),
  )
})

const dbOnline = computed(() => healthQuery.data.value?.db_connected ?? true)
const redisOnline = computed(() => healthQuery.data.value?.redis_connected ?? true)
const workerOnline = computed(() => healthQuery.data.value?.worker_alive ?? true)

const userInitial = computed(() => {
  const name = auth.user?.display_name || auth.user?.username || 'A'
  return name.trim().slice(0, 1).toUpperCase()
})

function isActive(path: string) {
  const target = pendingPath.value ?? route.path
  if (path === '/') return target === '/'
  return target === path || target.startsWith(path + '/')
}

function clearNavProgress() {
  if (navProgressTimer) {
    clearTimeout(navProgressTimer)
    navProgressTimer = null
  }
  pendingPath.value = null
  showNavProgress.value = false
}

function visibleNavPaths(): string[] {
  return [
    ...createItems.value.filter((i) => i.visible).map((i) => i.path),
    ...visibleManageItems.value.map((i) => i.path),
    ...visibleOptimizeItems.value.map((i) => i.path),
    '/settings',
  ]
}

function scheduleWorkspacePrefetch() {
  cancelPrefetch?.()
  cancelPrefetch = prefetchWorkspaceRoutes(visibleNavPaths())
}

function go(path: string) {
  void router.push(path)
}

function isFolderExpanded(folderId: string) {
  return !collapsedFolders.value[folderId]
}

function toggleFolder(folderId: string) {
  collapsedFolders.value = {
    ...collapsedFolders.value,
    [folderId]: !collapsedFolders.value[folderId],
  }
}

function conversationsInFolder(folderId: string) {
  const q = folderFilter.value.trim().toLowerCase()
  return chat.conversations.filter(
    (c) => c.folder_id === folderId && (!q || c.title.toLowerCase().includes(q)),
  )
}

async function handleNewChat() {
  if (creatingChat.value) return
  creatingChat.value = true
  try {
    await chat.createNewConversation({ title: '新对话', create_artifact: true })
    await router.push('/')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '新建对话失败')
  } finally {
    creatingChat.value = false
  }
}

async function openConversation(id: string) {
  await chat.selectConversation(id)
  void router.push('/')
}

async function submitNewFolder() {
  const name = newFolderName.value.trim()
  if (!name || creatingFolder.value) return
  creatingFolder.value = true
  try {
    await createFolder(name, folders.value.length)
    await invalidateFolders()
    newFolderName.value = ''
    folderDialogOpen.value = false
    toast.success('已创建文件夹')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '创建文件夹失败')
  } finally {
    creatingFolder.value = false
  }
}

async function selectWorkspace(wsId: string, wsName: string) {
  try {
    await setActiveWorkspace(wsId)
    await invalidateWorkspaces()
    toast.success(`已切换空间：${wsName}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '切换工作空间失败')
  }
}

function handleToggleRole() {
  auth.togglePerspective()
  toast.success(
    auth.effectiveIsAdmin ? '已切换至管理员视角（显示管理模块）' : '已切换至普通成员视角',
  )
  const adminOnlyPaths = [
    ...manageItems.value.map((item) => item.path),
    ...optimizeItems.value.map((item) => item.path),
    '/agents',
  ]
  if (!auth.effectiveIsAdmin && adminOnlyPaths.some((path) => isActive(path))) {
    void router.push('/')
  }
}

function openProfile() {
  profileEditorRef.value?.open()
}

function handleLogout() {
  void auth.logout()
}

watch(
  () => auth.effectiveIsAdmin,
  (isAdmin) => {
    if (isAdmin) scheduleWorkspacePrefetch()
  },
)

onMounted(() => {
  void chat.loadConversations()
  scheduleWorkspacePrefetch()

  unsubBeforeEach = router.beforeEach((to) => {
    if (to.path !== route.path) {
      pendingPath.value = to.path
      if (navProgressTimer) clearTimeout(navProgressTimer)
      navProgressTimer = setTimeout(() => {
        showNavProgress.value = true
        navProgressTimer = null
      }, 90)
    }
    return true
  })
  unsubAfterEach = router.afterEach(() => {
    clearNavProgress()
  })
  unsubOnError = router.onError(() => {
    clearNavProgress()
  })
})

onUnmounted(() => {
  clearNavProgress()
  cancelPrefetch?.()
  unsubBeforeEach?.()
  unsubAfterEach?.()
  unsubOnError?.()
})
</script>

<template>
  <div class="flex h-screen w-screen overflow-hidden bg-background text-foreground">
    <!-- Left Sidebar -->
    <aside
      class="flex h-full shrink-0 flex-col border-r border-border bg-sidebar transition-[width] duration-250 ease-[cubic-bezier(0.22,1,0.36,1)]"
      :class="sidebarCollapsed ? 'w-[60px]' : 'w-[252px]'"
    >
      <!-- Brand -->
      <div
        class="flex h-12 shrink-0 items-center transition-[padding] duration-200"
        :class="sidebarCollapsed ? 'justify-center px-0' : 'justify-between px-3'"
      >
        <Tooltip :disabled="!sidebarCollapsed">
          <TooltipTrigger as-child>
            <button
              class="flex min-w-0 items-center gap-2.5 text-left transition-all duration-150 active:scale-[0.98]"
              aria-label="企业知识助手"
              @click="go('/')"
            >
              <span
                class="flex size-7 shrink-0 items-center justify-center rounded-lg bg-foreground text-xs font-bold text-background transition-transform duration-150"
              >
                A
              </span>
              <span
                v-if="!sidebarCollapsed"
                class="truncate text-[14px] font-semibold tracking-tight"
              >
                企业知识助手
              </span>
            </button>
          </TooltipTrigger>
          <TooltipContent side="right" :side-offset="8">企业知识助手</TooltipContent>
        </Tooltip>
        <Button
          v-if="!sidebarCollapsed"
          variant="ghost"
          size="icon-xs"
          class="text-muted-foreground"
          aria-label="收起侧栏"
          @click="sidebarCollapsed = true"
        >
          <PanelLeft class="size-4" />
        </Button>
      </div>

      <!-- New Chat Pill -->
      <div v-if="!sidebarCollapsed" class="px-3 pb-2.5">
        <Button
          variant="secondary"
          class="h-9 w-full justify-start gap-2 rounded-full bg-surface-pill px-3.5 text-[13px] font-medium hover:bg-accent"
          :disabled="creatingChat"
          @click="handleNewChat"
        >
          <Plus class="size-4" />
          新建对话
        </Button>
      </div>
      <div v-else class="flex flex-col items-center gap-1.5 pb-2.5">
        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-sm"
              class="size-9 rounded-lg text-muted-foreground hover:text-foreground"
              aria-label="展开侧栏"
              @click="sidebarCollapsed = false"
            >
              <PanelLeft class="size-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="right" :side-offset="8">展开侧栏</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="secondary"
              size="icon-sm"
              class="size-9 rounded-full bg-surface-pill hover:bg-accent"
              :disabled="creatingChat"
              aria-label="新建对话"
              @click="handleNewChat"
            >
              <Plus class="size-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="right" :side-offset="8">新建对话</TooltipContent>
        </Tooltip>
      </div>

      <!-- Nav Scroll -->
      <nav
        class="flex-1 overflow-y-auto py-1"
        :class="sidebarCollapsed ? 'space-y-1.5 px-0' : 'space-y-4 px-2.5'"
      >
        <!-- Create -->
        <div class="space-y-0.5">
          <p
            v-if="!sidebarCollapsed"
            class="px-2 pb-1 text-[11px] font-medium text-muted-foreground"
          >
            创作
          </p>
          <Tooltip
            v-for="item in createItems.filter((i) => i.visible)"
            :key="item.path"
            :disabled="!sidebarCollapsed"
          >
            <TooltipTrigger as-child>
              <button
                class="flex items-center rounded-lg text-[13px] transition-all duration-150 active:scale-[0.98]"
                :class="[
                  sidebarCollapsed
                    ? 'mx-auto size-9 justify-center p-0'
                    : 'w-full gap-2.5 px-2 py-1.5',
                  isActive(item.path)
                    ? 'bg-accent font-medium text-foreground'
                    : 'text-foreground/80 hover:bg-accent/60 hover:text-foreground',
                ]"
                :aria-label="item.label"
                @mouseenter="prefetchRoute(item.path)"
                @focus="prefetchRoute(item.path)"
                @click="go(item.path)"
              >
                <component
                  :is="item.icon"
                  class="size-4 shrink-0 transition-colors duration-150"
                  :class="isActive(item.path) ? 'text-foreground' : 'text-muted-foreground'"
                />
                <span v-if="!sidebarCollapsed" class="truncate">{{ item.label }}</span>
              </button>
            </TooltipTrigger>
            <TooltipContent side="right" :side-offset="8">{{ item.label }}</TooltipContent>
          </Tooltip>
        </div>

        <!-- Folders -->
        <div v-if="!sidebarCollapsed" class="space-y-0.5">
          <div class="flex items-center justify-between px-2 pb-1">
            <span class="text-[11px] font-medium text-muted-foreground">文件夹</span>
            <div class="flex items-center gap-0.5">
              <button
                class="rounded p-0.5 text-muted-foreground transition-all duration-150 hover:bg-accent hover:text-foreground active:scale-95"
                aria-label="新建文件夹"
                @click="folderDialogOpen = true"
              >
                <FolderPlus class="size-3.5" />
              </button>
              <button
                class="rounded p-0.5 transition-all duration-150 active:scale-95"
                :class="
                  folderFilterOpen || folderFilter.trim()
                    ? 'bg-accent text-foreground'
                    : 'text-muted-foreground hover:bg-accent hover:text-foreground'
                "
                aria-label="筛选对话"
                @click="toggleFolderFilter"
              >
                <Search class="size-3.5" />
              </button>
            </div>
          </div>
          <div class="collapse-grid" :data-open="folderFilterOpen">
            <div class="collapse-inner">
              <div class="px-1.5 pt-1 pb-2">
                <div class="relative">
                  <Search
                    class="pointer-events-none absolute top-1/2 left-2.5 size-3 -translate-y-1/2 text-muted-foreground"
                  />
                  <input
                    ref="folderFilterInputRef"
                    v-model="folderFilter"
                    type="text"
                    placeholder="筛选对话..."
                    class="h-7 w-full rounded-lg border border-border/80 bg-background/90 pr-6 pl-7 text-xs text-foreground placeholder:text-muted-foreground/75 transition-[color,background-color,border-color,box-shadow] duration-150 outline-none focus:border-foreground/35 focus:bg-background focus:ring-2 focus:ring-ring/12"
                    @keydown.esc="closeFolderFilter"
                  />
                  <Transition name="scale-fade">
                    <button
                      v-if="folderFilter"
                      type="button"
                      aria-label="清空筛选"
                      class="absolute top-1/2 right-1.5 flex size-4 -translate-y-1/2 items-center justify-center rounded-full text-muted-foreground transition-colors duration-150 hover:bg-accent hover:text-foreground"
                      @click="clearFolderFilter"
                    >
                      <X class="size-3" />
                    </button>
                  </Transition>
                </div>
              </div>
            </div>
          </div>

          <div v-for="folder in folders" :key="folder.id" class="space-y-0.5">
            <button
              class="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-[13px] text-foreground/85 transition-all duration-150 hover:bg-accent/60 active:scale-[0.98]"
              @click="toggleFolder(folder.id)"
            >
              <span class="flex min-w-0 items-center gap-2">
                <Folder class="size-3.5 shrink-0 text-muted-foreground" />
                <span class="truncate">{{ folder.name }}</span>
              </span>
              <ChevronRight
                class="size-3.5 shrink-0 text-muted-foreground transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]"
                :class="isFolderExpanded(folder.id) ? 'rotate-90' : ''"
              />
            </button>
            <div class="collapse-grid" :data-open="isFolderExpanded(folder.id)">
              <div class="collapse-inner">
                <div class="space-y-0.5 pl-6">
                  <button
                    v-for="conv in conversationsInFolder(folder.id)"
                    :key="conv.id"
                    class="block w-full truncate rounded-lg px-2 py-1 text-left text-[12.5px] transition-all duration-150 active:scale-[0.98]"
                    :class="
                      route.path === '/' && chat.activeConversationId === conv.id
                        ? 'bg-accent font-medium text-foreground'
                        : 'text-muted-foreground hover:bg-accent/50 hover:text-foreground'
                    "
                    @click="openConversation(conv.id)"
                  >
                    {{ conv.title }}
                  </button>
                  <p
                    v-if="!conversationsInFolder(folder.id).length"
                    class="px-2 py-1 text-[11px] text-muted-foreground/70"
                  >
                    暂无匹配对话
                  </p>
                </div>
              </div>
            </div>
          </div>

          <div v-if="uncategorizedConvs.length" class="space-y-0.5">
            <button
              class="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-[13px] text-foreground/85 transition-all duration-150 hover:bg-accent/60 active:scale-[0.98]"
              @click="toggleFolder('__uncategorized')"
            >
              <span class="flex min-w-0 items-center gap-2">
                <Folder class="size-3.5 shrink-0 text-muted-foreground" />
                <span class="truncate">未归类对话</span>
              </span>
              <ChevronRight
                class="size-3.5 shrink-0 text-muted-foreground transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]"
                :class="isFolderExpanded('__uncategorized') ? 'rotate-90' : ''"
              />
            </button>
            <div class="collapse-grid" :data-open="isFolderExpanded('__uncategorized')">
              <div class="collapse-inner">
                <div class="space-y-0.5 pl-6">
                  <button
                    v-for="conv in uncategorizedConvs"
                    :key="conv.id"
                    class="block w-full truncate rounded-lg px-2 py-1 text-left text-[12.5px] transition-all duration-150 active:scale-[0.98]"
                    :class="
                      route.path === '/' && chat.activeConversationId === conv.id
                        ? 'bg-accent font-medium text-foreground'
                        : 'text-muted-foreground hover:bg-accent/50 hover:text-foreground'
                    "
                    @click="openConversation(conv.id)"
                  >
                    {{ conv.title }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Manage -->
        <div class="collapse-grid" :data-open="visibleManageItems.length > 0">
          <div class="collapse-inner">
            <div class="space-y-0.5">
              <div v-if="sidebarCollapsed" class="mx-auto my-1.5 h-px w-5 bg-border/80" />
              <p
                v-if="!sidebarCollapsed"
                class="px-2 pb-1 text-[11px] font-medium text-muted-foreground"
              >
                管理
              </p>
              <Tooltip
                v-for="item in visibleManageItems"
                :key="item.path"
                :disabled="!sidebarCollapsed"
              >
                <TooltipTrigger as-child>
                  <button
                    class="flex items-center rounded-lg text-[13px] transition-all duration-150 active:scale-[0.98]"
                    :class="[
                      sidebarCollapsed
                        ? 'mx-auto size-9 justify-center p-0'
                        : 'w-full gap-2.5 px-2 py-1.5',
                      isActive(item.path)
                        ? 'bg-accent font-medium text-foreground'
                        : 'text-foreground/80 hover:bg-accent/60 hover:text-foreground',
                    ]"
                    :aria-label="item.label"
                    @mouseenter="prefetchRoute(item.path)"
                    @focus="prefetchRoute(item.path)"
                    @click="go(item.path)"
                  >
                    <component
                      :is="item.icon"
                      class="size-4 shrink-0 transition-colors duration-150"
                      :class="isActive(item.path) ? 'text-foreground' : 'text-muted-foreground'"
                    />
                    <span v-if="!sidebarCollapsed" class="truncate">{{ item.label }}</span>
                  </button>
                </TooltipTrigger>
                <TooltipContent side="right" :side-offset="8">{{ item.label }}</TooltipContent>
              </Tooltip>
            </div>
          </div>
        </div>

        <!-- Optimize -->
        <div class="collapse-grid" :data-open="visibleOptimizeItems.length > 0">
          <div class="collapse-inner">
            <div class="space-y-0.5">
              <div v-if="sidebarCollapsed" class="mx-auto my-1.5 h-px w-5 bg-border/80" />
              <p
                v-if="!sidebarCollapsed"
                class="px-2 pb-1 text-[11px] font-medium text-muted-foreground"
              >
                优化
              </p>
              <Tooltip
                v-for="item in visibleOptimizeItems"
                :key="item.path"
                :disabled="!sidebarCollapsed"
              >
                <TooltipTrigger as-child>
                  <button
                    class="flex items-center rounded-lg text-[13px] transition-all duration-150 active:scale-[0.98]"
                    :class="[
                      sidebarCollapsed
                        ? 'mx-auto size-9 justify-center p-0'
                        : 'w-full gap-2.5 px-2 py-1.5',
                      isActive(item.path)
                        ? 'bg-accent font-medium text-foreground'
                        : 'text-foreground/80 hover:bg-accent/60 hover:text-foreground',
                    ]"
                    :aria-label="item.label"
                    @mouseenter="prefetchRoute(item.path)"
                    @focus="prefetchRoute(item.path)"
                    @click="go(item.path)"
                  >
                    <component
                      :is="item.icon"
                      class="size-4 shrink-0 transition-colors duration-150"
                      :class="isActive(item.path) ? 'text-foreground' : 'text-muted-foreground'"
                    />
                    <span v-if="!sidebarCollapsed" class="truncate">{{ item.label }}</span>
                  </button>
                </TooltipTrigger>
                <TooltipContent side="right" :side-offset="8">{{ item.label }}</TooltipContent>
              </Tooltip>
            </div>
          </div>
        </div>
      </nav>

      <!-- Quota & Infra Card -->
      <div v-if="!sidebarCollapsed" class="shrink-0 space-y-2 border-t border-border p-2.5">
        <div class="rounded-xl border border-border bg-card p-3 transition-colors duration-200">
          <div class="mb-1.5 flex items-center justify-between text-[11.5px]">
            <span class="font-medium text-foreground">本月 Token 配额</span>
            <span class="tabular-nums text-muted-foreground">{{ quotaPercent }}%</span>
          </div>
          <Progress :model-value="quotaPercent" class="h-1.5" />
          <div class="mt-2.5 flex items-center gap-2.5 text-[10.5px] text-muted-foreground">
            <span class="flex items-center gap-1">
              <span
                class="size-1.5 rounded-full transition-colors duration-300"
                :class="dbOnline ? 'bg-emerald-500' : 'bg-destructive'"
              />
              PostgreSQL
            </span>
            <span class="flex items-center gap-1">
              <span
                class="size-1.5 rounded-full transition-colors duration-300"
                :class="redisOnline ? 'bg-emerald-500' : 'bg-destructive'"
              />
              Valkey
            </span>
            <span class="flex items-center gap-1">
              <span
                class="size-1.5 rounded-full transition-colors duration-300"
                :class="workerOnline ? 'bg-emerald-500' : 'bg-amber-500'"
              />
              Taskiq
            </span>
          </div>
        </div>

        <button
          class="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-[13px] text-foreground/80 transition-all duration-150 hover:bg-accent/60 active:scale-[0.98]"
          :class="isActive('/settings') ? 'bg-accent font-medium text-foreground' : ''"
          @mouseenter="prefetchRoute('/settings')"
          @focus="prefetchRoute('/settings')"
          @click="go('/settings')"
        >
          <span class="flex items-center gap-2">
            <Settings
              class="size-4 transition-colors duration-150"
              :class="isActive('/settings') ? 'text-foreground' : 'text-muted-foreground'"
            />
            系统设置
          </span>
          <span class="text-[11px] text-muted-foreground">v2.5</span>
        </button>
      </div>
      <div v-else class="flex shrink-0 flex-col items-center gap-2 border-t border-border py-2.5">
        <Tooltip>
          <TooltipTrigger as-child>
            <div
              class="flex cursor-default items-center gap-1 rounded-full border border-border/70 bg-card px-2 py-1.5"
              aria-label="运行状态与配额"
            >
              <span
                class="size-1.5 rounded-full transition-colors duration-300"
                :class="dbOnline ? 'bg-emerald-500' : 'bg-destructive'"
              />
              <span
                class="size-1.5 rounded-full transition-colors duration-300"
                :class="redisOnline ? 'bg-emerald-500' : 'bg-destructive'"
              />
              <span
                class="size-1.5 rounded-full transition-colors duration-300"
                :class="workerOnline ? 'bg-emerald-500' : 'bg-amber-500'"
              />
            </div>
          </TooltipTrigger>
          <TooltipContent side="right" :side-offset="8">
            本月配额 {{ quotaPercent }}% · PG {{ dbOnline ? '正常' : '异常' }} / Valkey
            {{ redisOnline ? '正常' : '异常' }} / Taskiq {{ workerOnline ? '正常' : '异常' }}
          </TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger as-child>
            <button
              aria-label="系统设置"
              class="mx-auto flex size-9 items-center justify-center rounded-lg transition-all duration-150 active:scale-[0.98]"
              :class="
                isActive('/settings')
                  ? 'bg-accent text-foreground'
                  : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground'
              "
              @mouseenter="prefetchRoute('/settings')"
              @focus="prefetchRoute('/settings')"
              @click="go('/settings')"
            >
              <Settings class="size-4" />
            </button>
          </TooltipTrigger>
          <TooltipContent side="right" :side-offset="8">系统设置 · v2.5</TooltipContent>
        </Tooltip>
      </div>
    </aside>

    <!-- Main Column -->
    <div class="flex min-w-0 flex-1 flex-col overflow-hidden">
      <!-- Top Bar -->
      <header
        class="relative flex h-12 shrink-0 items-center justify-between border-b border-border bg-background px-4"
      >
        <div class="flex min-w-0 items-center gap-2 text-[13px]">
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <button
                class="flex items-center gap-1.5 rounded-md px-1.5 py-1 font-medium text-foreground transition-all duration-150 hover:bg-accent active:scale-[0.98]"
              >
                <span class="truncate">{{ activeWorkspaceName }}</span>
                <ChevronDown class="size-3.5 text-muted-foreground" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" class="w-48">
              <DropdownMenuItem
                v-for="ws in workspaces"
                :key="ws.id"
                class="cursor-pointer text-xs"
                @click="selectWorkspace(ws.id, ws.name)"
              >
                <span class="flex-1 truncate">{{ ws.name }}</span>
                <span
                  v-if="ws.id === activeWorkspaceId"
                  class="size-1.5 rounded-full bg-foreground"
                />
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <span class="text-muted-foreground/60">/</span>
          <Transition name="slide-down" mode="out-in">
            <span :key="pageTitle" class="truncate text-muted-foreground">{{ pageTitle }}</span>
          </Transition>
        </div>

        <div class="flex shrink-0 items-center gap-2">
          <button
            class="hidden h-8 items-center gap-2 rounded-full border border-border bg-surface-subtle px-3 text-xs text-muted-foreground transition-all duration-150 hover:bg-accent active:scale-[0.98] sm:flex"
            @click="cmdOpen = true"
          >
            <Search class="size-3.5" />
            <span>搜索...</span>
            <kbd
              class="rounded border border-border bg-background px-1.5 py-0.5 font-mono text-[10px]"
            >
              ⌘K
            </kbd>
          </button>

          <Button
            v-if="auth.isAdmin"
            variant="outline"
            size="xs"
            class="h-7 gap-1.5 rounded-full px-2.5 text-[11.5px]"
            @click="handleToggleRole"
          >
            <Shield class="size-3" />
            {{ auth.effectiveIsAdmin ? '管理员视角' : '成员视角' }}
          </Button>

          <Button
            variant="ghost"
            size="xs"
            class="hidden h-7 gap-1 text-xs text-muted-foreground md:flex"
            @click="docsOpen = true"
          >
            <Code2 class="size-3.5" />
            API 文档
          </Button>

          <Button
            variant="ghost"
            size="icon-xs"
            class="text-muted-foreground"
            :aria-label="theme.isDark ? '切换浅色模式' : '切换深色模式'"
            @click="theme.toggle()"
          >
            <Transition name="icon-swap" mode="out-in">
              <Sun v-if="theme.isDark" key="sun" class="size-4" />
              <Moon v-else key="moon" class="size-4" />
            </Transition>
          </Button>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <button
                class="flex size-7 items-center justify-center overflow-hidden rounded-full bg-surface-pill text-xs font-medium text-foreground transition-all duration-150 hover:bg-accent active:scale-95"
                :title="auth.user?.display_name || auth.user?.username || '用户'"
                aria-label="用户菜单"
              >
                <img
                  v-if="auth.user?.avatar_url"
                  :src="auth.user.avatar_url"
                  :alt="auth.user?.display_name || auth.user?.username || '用户头像'"
                  class="size-full object-cover"
                />
                <span v-else>{{ userInitial }}</span>
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" class="w-48">
              <div class="px-2.5 py-2">
                <p class="truncate text-xs font-medium text-foreground">
                  {{ auth.user?.display_name || auth.user?.username }}
                </p>
                <p class="truncate text-[11px] text-muted-foreground">
                  {{ auth.user?.department || auth.user?.username }}
                </p>
              </div>
              <DropdownMenuSeparator />
              <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="openProfile">
                <UserIcon class="size-3.5" />
                个人资料
              </DropdownMenuItem>
              <DropdownMenuItem
                class="cursor-pointer gap-2 text-xs text-destructive focus:text-destructive"
                @click="handleLogout"
              >
                <LogOut class="size-3.5" />
                退出登录
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>

        <Transition name="fade">
          <div
            v-if="showNavProgress"
            class="pointer-events-none absolute inset-x-0 bottom-0 h-[2px] overflow-hidden bg-transparent"
          >
            <div class="animate-progress-indeterminate absolute inset-y-0 w-1/3 bg-foreground/60" />
          </div>
        </Transition>
      </header>

      <!-- Route View -->
      <main class="relative min-h-0 flex-1 overflow-hidden">
        <router-view v-slot="{ Component, route: currentRoute }">
          <Transition name="view-fade">
            <component :is="Component" :key="currentRoute.path" />
          </Transition>
        </router-view>
      </main>
    </div>

    <CommandPalette v-model:open="cmdOpen" />
    <ApiDocsDrawer v-model:open="docsOpen" />
    <ProfileEditor ref="profileEditorRef" />

    <!-- Create Folder Dialog -->
    <Dialog v-model:open="folderDialogOpen">
      <DialogContent class="sm:max-w-xs">
        <DialogHeader>
          <DialogTitle class="text-sm">新建对话文件夹</DialogTitle>
          <DialogDescription class="text-xs">
            按业务主题分组管理对话与画布文档。
          </DialogDescription>
        </DialogHeader>
        <Input
          v-model="newFolderName"
          placeholder="例如：Q3 预算评审"
          class="h-9 text-sm"
          @keydown.enter="submitNewFolder"
        />
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="outline" size="sm" @click="folderDialogOpen = false">取消</Button>
          <Button
            size="sm"
            class="rounded-full"
            :disabled="!newFolderName.trim() || creatingFolder"
            @click="submitNewFolder"
          >
            创建
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  </div>
</template>
