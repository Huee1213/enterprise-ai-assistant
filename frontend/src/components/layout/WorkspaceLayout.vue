<script setup lang="ts">
import { computed, onMounted, ref, useTemplateRef } from 'vue'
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
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import { useThemeStore } from '@/stores/theme'
import { createFolder } from '@/api/folders'
import { setActiveWorkspace } from '@/api/workspaces'
import { useFoldersQuery, useInvalidateFolders } from '@/queries/folders'
import { useHealthQuery } from '@/queries/health'
import { useInvalidateWorkspaces, useWorkspacesQuery } from '@/queries/workspaces'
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

const createItems = computed(() => [
  { label: '智能问答', path: '/', icon: MessageSquare, visible: true },
  { label: '提示词工作台', path: '/prompts', icon: FileText, visible: true },
  {
    label: '智能体编排',
    path: '/agents',
    icon: Bot,
    visible: auth.effectiveIsAdmin || auth.hasPermission('agent.config'),
  },
])

const manageItems = [
  { label: '知识库存储', path: '/storage', icon: Database },
  { label: 'MCP 与连接器', path: '/mcp', icon: Plug },
  { label: '用量与配额', path: '/usage', icon: BarChart3 },
  { label: '日志与追踪', path: '/logs', icon: ScrollText },
  { label: 'API 密钥', path: '/api-keys', icon: KeyRound },
  { label: '异步任务', path: '/batches', icon: Layers },
  { label: '成员与权限', path: '/users', icon: Users },
]

const optimizeItems = [{ label: '评测中心', path: '/evaluations', icon: FlaskConical }]

const pageTitle = computed(() => {
  const p = route.path
  if (p === '/') return '智能问答'
  if (p.startsWith('/prompts/')) return '提示词 Studio'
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
})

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
  if (path === '/') return route.path === '/'
  return route.path === path || route.path.startsWith(path + '/')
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
    auth.effectiveIsAdmin ? '已切换至管理员视角（显示 Manage 模块）' : '已切换至普通成员视角',
  )
  if (!auth.effectiveIsAdmin && manageItems.some((item) => isActive(item.path))) {
    void router.push('/')
  }
}

function openProfile() {
  profileEditorRef.value?.open()
}

function handleLogout() {
  void auth.logout()
}

onMounted(() => {
  void chat.loadConversations()
})
</script>

<template>
  <div class="flex h-screen w-screen overflow-hidden bg-background text-foreground">
    <!-- Left Sidebar -->
    <aside
      class="flex h-full shrink-0 flex-col border-r border-border bg-sidebar transition-all duration-200"
      :class="sidebarCollapsed ? 'w-[60px]' : 'w-[252px]'"
    >
      <!-- Brand -->
      <div class="flex h-12 shrink-0 items-center justify-between px-3">
        <button class="flex min-w-0 items-center gap-2.5 text-left" @click="go('/')">
          <span
            class="flex size-7 shrink-0 items-center justify-center rounded-lg bg-foreground text-xs font-bold text-background"
          >
            A
          </span>
          <span v-if="!sidebarCollapsed" class="truncate text-[14px] font-semibold tracking-tight">
            企业知识助手
          </span>
        </button>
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
      <div class="px-3 pb-2.5">
        <Button
          v-if="!sidebarCollapsed"
          variant="secondary"
          class="h-9 w-full justify-start gap-2 rounded-full bg-surface-pill px-3.5 text-[13px] font-medium hover:bg-accent"
          :disabled="creatingChat"
          @click="handleNewChat"
        >
          <Plus class="size-4" />
          新建对话
        </Button>
        <Button
          v-else
          variant="ghost"
          size="icon-sm"
          class="mx-auto flex"
          aria-label="展开侧栏"
          @click="sidebarCollapsed = false"
        >
          <PanelLeft class="size-4" />
        </Button>
      </div>

      <!-- Nav Scroll -->
      <nav class="flex-1 space-y-4 overflow-y-auto px-2.5 py-1">
        <!-- Create -->
        <div class="space-y-0.5">
          <p
            v-if="!sidebarCollapsed"
            class="px-2 pb-1 text-[11px] font-medium text-muted-foreground"
          >
            Create
          </p>
          <button
            v-for="item in createItems.filter((i) => i.visible)"
            :key="item.path"
            class="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-[13px] transition-colors"
            :class="
              isActive(item.path)
                ? 'bg-accent font-medium text-foreground'
                : 'text-foreground/80 hover:bg-accent/60 hover:text-foreground'
            "
            @click="go(item.path)"
          >
            <component :is="item.icon" class="size-4 shrink-0 text-muted-foreground" />
            <span v-if="!sidebarCollapsed" class="truncate">{{ item.label }}</span>
          </button>
        </div>

        <!-- Folders -->
        <div v-if="!sidebarCollapsed" class="space-y-0.5">
          <div class="flex items-center justify-between px-2 pb-1">
            <span class="text-[11px] font-medium text-muted-foreground">Folders</span>
            <div class="flex items-center gap-0.5">
              <button
                class="rounded p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"
                aria-label="新建文件夹"
                @click="folderDialogOpen = true"
              >
                <FolderPlus class="size-3.5" />
              </button>
              <button
                class="rounded p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"
                aria-label="筛选对话"
                @click="folderFilterOpen = !folderFilterOpen"
              >
                <Search class="size-3.5" />
              </button>
            </div>
          </div>
          <div v-if="folderFilterOpen" class="px-1.5 pb-1.5">
            <Input v-model="folderFilter" placeholder="筛选对话..." class="h-7 text-xs" />
          </div>

          <div v-for="folder in folders" :key="folder.id" class="space-y-0.5">
            <button
              class="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-[13px] text-foreground/85 hover:bg-accent/60"
              @click="toggleFolder(folder.id)"
            >
              <span class="flex min-w-0 items-center gap-2">
                <Folder class="size-3.5 shrink-0 text-muted-foreground" />
                <span class="truncate">{{ folder.name }}</span>
              </span>
              <ChevronDown
                v-if="isFolderExpanded(folder.id)"
                class="size-3.5 shrink-0 text-muted-foreground"
              />
              <ChevronRight v-else class="size-3.5 shrink-0 text-muted-foreground" />
            </button>
            <div v-if="isFolderExpanded(folder.id)" class="space-y-0.5 pl-6">
              <button
                v-for="conv in conversationsInFolder(folder.id)"
                :key="conv.id"
                class="block w-full truncate rounded-lg px-2 py-1 text-left text-[12.5px] transition-colors"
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

          <div v-if="uncategorizedConvs.length" class="space-y-0.5">
            <button
              class="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-[13px] text-foreground/85 hover:bg-accent/60"
              @click="toggleFolder('__uncategorized')"
            >
              <span class="flex min-w-0 items-center gap-2">
                <Folder class="size-3.5 shrink-0 text-muted-foreground" />
                <span class="truncate">未归类对话</span>
              </span>
              <ChevronDown
                v-if="isFolderExpanded('__uncategorized')"
                class="size-3.5 shrink-0 text-muted-foreground"
              />
              <ChevronRight v-else class="size-3.5 shrink-0 text-muted-foreground" />
            </button>
            <div v-if="isFolderExpanded('__uncategorized')" class="space-y-0.5 pl-6">
              <button
                v-for="conv in uncategorizedConvs"
                :key="conv.id"
                class="block w-full truncate rounded-lg px-2 py-1 text-left text-[12.5px] transition-colors"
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

        <!-- Manage -->
        <div v-if="auth.effectiveIsAdmin" class="space-y-0.5">
          <p
            v-if="!sidebarCollapsed"
            class="px-2 pb-1 text-[11px] font-medium text-muted-foreground"
          >
            Manage
          </p>
          <button
            v-for="item in manageItems"
            :key="item.path"
            class="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-[13px] transition-colors"
            :class="
              isActive(item.path)
                ? 'bg-accent font-medium text-foreground'
                : 'text-foreground/80 hover:bg-accent/60 hover:text-foreground'
            "
            @click="go(item.path)"
          >
            <component :is="item.icon" class="size-4 shrink-0 text-muted-foreground" />
            <span v-if="!sidebarCollapsed" class="truncate">{{ item.label }}</span>
          </button>
        </div>

        <!-- Optimize -->
        <div class="space-y-0.5">
          <p
            v-if="!sidebarCollapsed"
            class="px-2 pb-1 text-[11px] font-medium text-muted-foreground"
          >
            Optimize
          </p>
          <button
            v-for="item in optimizeItems"
            :key="item.path"
            class="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-[13px] transition-colors"
            :class="
              isActive(item.path)
                ? 'bg-accent font-medium text-foreground'
                : 'text-foreground/80 hover:bg-accent/60 hover:text-foreground'
            "
            @click="go(item.path)"
          >
            <component :is="item.icon" class="size-4 shrink-0 text-muted-foreground" />
            <span v-if="!sidebarCollapsed" class="truncate">{{ item.label }}</span>
          </button>
        </div>
      </nav>

      <!-- Quota & Infra Card -->
      <div v-if="!sidebarCollapsed" class="shrink-0 space-y-2 border-t border-border p-2.5">
        <div class="rounded-xl border border-border bg-card p-3">
          <div class="mb-1.5 flex items-center justify-between text-[11.5px]">
            <span class="font-medium text-foreground">本月 Token 配额</span>
            <span class="tabular-nums text-muted-foreground">{{ quotaPercent }}%</span>
          </div>
          <Progress :model-value="quotaPercent" class="h-1.5" />
          <div class="mt-2.5 flex items-center gap-2.5 text-[10.5px] text-muted-foreground">
            <span class="flex items-center gap-1">
              <span
                class="size-1.5 rounded-full"
                :class="dbOnline ? 'bg-emerald-500' : 'bg-destructive'"
              />
              PostgreSQL
            </span>
            <span class="flex items-center gap-1">
              <span
                class="size-1.5 rounded-full"
                :class="redisOnline ? 'bg-emerald-500' : 'bg-destructive'"
              />
              Valkey
            </span>
            <span class="flex items-center gap-1">
              <span
                class="size-1.5 rounded-full"
                :class="workerOnline ? 'bg-emerald-500' : 'bg-amber-500'"
              />
              Taskiq
            </span>
          </div>
        </div>

        <button
          class="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-[13px] text-foreground/80 hover:bg-accent/60"
          :class="isActive('/settings') ? 'bg-accent font-medium text-foreground' : ''"
          @click="go('/settings')"
        >
          <span class="flex items-center gap-2">
            <Settings class="size-4 text-muted-foreground" />
            系统设置
          </span>
          <span class="text-[11px] text-muted-foreground">v2.5</span>
        </button>
      </div>
    </aside>

    <!-- Main Column -->
    <div class="flex min-w-0 flex-1 flex-col overflow-hidden">
      <!-- Top Bar -->
      <header
        class="flex h-12 shrink-0 items-center justify-between border-b border-border bg-background px-4"
      >
        <div class="flex min-w-0 items-center gap-2 text-[13px]">
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <button
                class="flex items-center gap-1.5 rounded-md px-1.5 py-1 font-medium text-foreground hover:bg-accent"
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
          <span class="truncate text-muted-foreground">{{ pageTitle }}</span>
        </div>

        <div class="flex shrink-0 items-center gap-2">
          <button
            class="hidden h-8 items-center gap-2 rounded-full border border-border bg-surface-subtle px-3 text-xs text-muted-foreground transition-colors hover:bg-accent sm:flex"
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
            API Docs
          </Button>

          <Button
            variant="ghost"
            size="icon-xs"
            class="text-muted-foreground"
            :aria-label="theme.isDark ? '切换浅色模式' : '切换深色模式'"
            @click="theme.toggle()"
          >
            <Sun v-if="theme.isDark" class="size-4" />
            <Moon v-else class="size-4" />
          </Button>

          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <button
                class="flex size-7 items-center justify-center rounded-full bg-surface-pill text-xs font-medium text-foreground transition-colors hover:bg-accent"
                :title="auth.user?.display_name || auth.user?.username || '用户'"
                aria-label="用户菜单"
              >
                {{ userInitial }}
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
      </header>

      <!-- Route View -->
      <main class="min-h-0 flex-1 overflow-hidden">
        <router-view />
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
