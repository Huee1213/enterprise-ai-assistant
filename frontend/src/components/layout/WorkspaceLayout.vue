<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  BarChart3,
  Bot,
  ChevronDown,
  Code2,
  Database,
  FileText,
  FlaskConical,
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
  ShieldCheck,
  Sparkles,
  Sun,
  User as UserIcon,
  Users,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import { usePreferencesStore } from '@/stores/preferences'
import { useThemeStore } from '@/stores/theme'
import { setActiveWorkspace } from '@/api/workspaces'
import { useHealthQuery } from '@/queries/health'
import { useInvalidateWorkspaces, useWorkspacesQuery } from '@/queries/workspaces'
import { prefetchRoute, prefetchWorkspaceRoutes } from '@/router'
import { formatCompactNumber } from '@/utils/format'
import ApiDocsDrawer from '@/components/layout/ApiDocsDrawer.vue'
import CommandPalette from '@/components/layout/CommandPalette.vue'
import SidebarStatusCard from '@/components/layout/SidebarStatusCard.vue'
import SidebarFoldersSection from '@/components/folders/SidebarFoldersSection.vue'
import { Progress } from '@/components/ui/progress'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const auth = useAuthStore()
const chat = useChatStore()
const preferences = usePreferencesStore()
const theme = useThemeStore()
const route = useRoute()
const router = useRouter()

const workspacesQuery = useWorkspacesQuery(computed(() => auth.isLoggedIn))
const invalidateWorkspaces = useInvalidateWorkspaces()
const healthQuery = useHealthQuery({ poll: false })

const sidebarCollapsed = ref(false)
const cmdOpen = ref(false)
const docsOpen = ref(false)
const creatingChat = ref(false)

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
  if (p.startsWith('/profile')) return '个人中心'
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
const appVersionLabel = computed(() =>
  healthQuery.data.value?.version ? `v${healthQuery.data.value.version}` : 'v2.5',
)

const personalQuota = computed(() => workspacesQuery.data.value?.personal_quota ?? null)
const personalQuotaPct = computed(() => personalQuota.value?.percent ?? 0)
const personalQuotaBarClass = computed(() => {
  if (!personalQuota.value?.monthly_token_quota) return 'bg-primary'
  if (personalQuotaPct.value >= 100) return 'bg-destructive'
  if (personalQuotaPct.value >= 80) return 'bg-amber-500'
  return 'bg-primary'
})
const userRoleBadge = computed(() => {
  const u = auth.user
  if (!u) return '成员'
  if (u.is_super_admin || u.role === 'super_admin') return '超管'
  if (u.role === 'admin') return '管理员'
  return '成员'
})

function handleRefreshStatus() {
  void Promise.all([healthQuery.refetch(), invalidateWorkspaces()])
}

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
    '/profile',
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

function goProfileTab(tab: string) {
  void router.push(tab === 'basic' ? '/profile' : `/profile?tab=${tab}`)
}

async function handleNewChat() {
  if (creatingChat.value) return
  creatingChat.value = true
  try {
    await chat.createNewConversation({
      title: '新对话',
      folder_id: null,
      create_artifact: preferences.autoCreateCanvas,
    })
    await router.push('/')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '新建对话失败')
  } finally {
    creatingChat.value = false
  }
}

function handleThemeToggle() {
  theme.toggle()
  if (auth.isLoggedIn) {
    void preferences.savePreferences({ theme_mode: theme.mode }).catch(() => {
      // ignore background preference sync errors
    })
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

function openProfileBasic() {
  goProfileTab('basic')
}

function openProfileSecurity() {
  goProfileTab('security')
}

function openProfileAi() {
  goProfileTab('ai')
}

function openProfileUsage() {
  goProfileTab('usage')
}

function openProfileApiKeys() {
  goProfileTab('api-keys')
}

function openSettings() {
  void router.push('/settings')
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

watch(
  () => chat.isStreaming,
  (streaming, wasStreaming) => {
    if (wasStreaming && !streaming) {
      void invalidateWorkspaces()
    }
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
      class="flex h-full shrink-0 flex-col overflow-hidden border-r border-border bg-sidebar transition-[width] duration-250 ease-[cubic-bezier(0.22,1,0.36,1)]"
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
      <div v-else class="flex flex-col items-center gap-1.5 pb-2">
        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-sm"
              class="size-8 rounded-lg text-muted-foreground hover:text-foreground"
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
              class="size-8 rounded-full bg-surface-pill hover:bg-accent"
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
        class="flex-1 overflow-x-hidden overflow-y-auto py-1"
        :class="sidebarCollapsed ? 'scrollbar-none space-y-1 px-0' : 'space-y-4 px-2.5'"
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
                    ? 'mx-auto size-8 justify-center p-0'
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
        <SidebarFoldersSection
          :collapsed="sidebarCollapsed"
          @open-command-palette="cmdOpen = true"
        />

        <!-- Manage -->
        <div class="collapse-grid" :data-open="visibleManageItems.length > 0">
          <div class="collapse-inner">
            <div class="space-y-0.5">
              <div v-if="sidebarCollapsed" class="mx-auto my-1 h-px w-5 bg-border/80" />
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
                        ? 'mx-auto size-8 justify-center p-0'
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
              <div v-if="sidebarCollapsed" class="mx-auto my-1 h-px w-5 bg-border/80" />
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
                        ? 'mx-auto size-8 justify-center p-0'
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
        <SidebarStatusCard
          :workspaces-payload="workspacesQuery.data.value ?? null"
          :health="healthQuery.data.value ?? null"
          :health-loading="healthQuery.isLoading.value"
          :health-error="Boolean(healthQuery.error.value)"
          :active-workspace-name="activeWorkspaceName"
          @refresh="handleRefreshStatus"
          @navigate="go"
        />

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
          <span class="font-mono text-[11px] text-muted-foreground">{{ appVersionLabel }}</span>
        </button>
      </div>
      <div v-else class="flex shrink-0 flex-col items-center gap-1.5 border-t border-border py-2">
        <SidebarStatusCard
          collapsed
          :workspaces-payload="workspacesQuery.data.value ?? null"
          :health="healthQuery.data.value ?? null"
          :health-loading="healthQuery.isLoading.value"
          :health-error="Boolean(healthQuery.error.value)"
          :active-workspace-name="activeWorkspaceName"
          @refresh="handleRefreshStatus"
          @navigate="go"
        />
        <Tooltip>
          <TooltipTrigger as-child>
            <button
              aria-label="系统设置"
              class="mx-auto flex size-8 items-center justify-center rounded-lg transition-all duration-150 active:scale-[0.98]"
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
          <TooltipContent side="right" :side-offset="8">
            系统设置 · {{ appVersionLabel }}
          </TooltipContent>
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
            @click="handleThemeToggle"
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
            <DropdownMenuContent align="end" class="w-60 rounded-xl p-1.5">
              <div class="space-y-2.5 px-2 py-2">
                <div class="flex items-center gap-2.5">
                  <div
                    class="flex size-8 shrink-0 items-center justify-center overflow-hidden rounded-full bg-surface-pill text-xs font-semibold text-foreground"
                  >
                    <img
                      v-if="auth.user?.avatar_url"
                      :src="auth.user.avatar_url"
                      :alt="auth.user?.display_name || auth.user?.username || '用户头像'"
                      class="size-full object-cover"
                    />
                    <span v-else>{{ userInitial }}</span>
                  </div>
                  <div class="min-w-0 flex-1">
                    <div class="flex items-center gap-1.5">
                      <p class="truncate text-xs font-medium text-foreground">
                        {{ auth.user?.display_name || auth.user?.username }}
                      </p>
                      <span
                        class="shrink-0 rounded-full bg-secondary px-1.5 py-0 text-[9.5px] font-medium text-muted-foreground"
                      >
                        {{ userRoleBadge }}
                      </span>
                    </div>
                    <p class="truncate text-[11px] text-muted-foreground">
                      <span class="font-mono">@{{ auth.user?.username }}</span>
                      <span v-if="auth.user?.department"> · {{ auth.user.department }}</span>
                    </p>
                  </div>
                </div>

                <div
                  v-if="personalQuota"
                  class="space-y-1 rounded-lg bg-surface-subtle px-2.5 py-2"
                >
                  <div class="flex items-center justify-between text-[10.5px] tabular-nums">
                    <span class="text-muted-foreground">近 30 天用量</span>
                    <span class="font-medium text-foreground">
                      {{ formatCompactNumber(personalQuota.used_tokens_30d) }}
                      <template v-if="personalQuota.monthly_token_quota">
                        / {{ formatCompactNumber(personalQuota.monthly_token_quota) }}
                      </template>
                    </span>
                  </div>
                  <Progress
                    v-if="personalQuota.monthly_token_quota"
                    :model-value="personalQuotaPct"
                    class="h-1"
                    :indicator-class="personalQuotaBarClass"
                  />
                </div>
              </div>
              <DropdownMenuSeparator />
              <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="openProfileBasic">
                <UserIcon class="size-3.5" />
                个人中心
              </DropdownMenuItem>
              <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="openProfileSecurity">
                <ShieldCheck class="size-3.5" />
                账号与安全
              </DropdownMenuItem>
              <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="openProfileAi">
                <Sparkles class="size-3.5" />
                AI 偏好与记忆
              </DropdownMenuItem>
              <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="openProfileUsage">
                <BarChart3 class="size-3.5" />
                用量与权限
              </DropdownMenuItem>
              <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="openProfileApiKeys">
                <KeyRound class="size-3.5" />
                我的 API 密钥
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="openSettings">
                <Settings class="size-3.5" />
                系统设置
              </DropdownMenuItem>
              <DropdownMenuSeparator />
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
  </div>
</template>
