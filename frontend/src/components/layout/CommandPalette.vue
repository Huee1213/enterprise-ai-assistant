<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  BarChart3,
  Bot,
  Database,
  FileCode2,
  FlaskConical,
  KeyRound,
  Layers,
  Loader2,
  MessageSquare,
  Plug,
  ScrollText,
  Search,
  Settings,
  ShieldCheck,
  User as UserIcon,
  Users,
} from '@lucide/vue'
import { searchConversationsGlobal } from '@/api/chat'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import { usePreferencesStore } from '@/stores/preferences'
import { useFoldersQuery } from '@/queries/folders'
import { usePromptsQuery } from '@/queries/prompts'
import { prefetchRoute } from '@/router'
import type { ConversationFolder, ConversationSearchHit } from '@/types'
import { formatRelativeTime } from '@/utils/format'
import { resolveFolderColorDot, resolveFolderIcon } from '@/components/folders/folderMeta'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'

const open = defineModel<boolean>('open', { default: false })

const router = useRouter()
const auth = useAuthStore()
const chat = useChatStore()
const preferences = usePreferencesStore()
const promptsQuery = usePromptsQuery(open)
const foldersQuery = useFoldersQuery(open)
const query = ref('')
const searchHits = ref<ConversationSearchHit[]>([])
const searchingMessages = ref(false)
let searchTimer: ReturnType<typeof setTimeout> | null = null
let searchSeq = 0

interface NavTarget {
  label: string
  hint: string
  path: string
  icon: typeof MessageSquare
  visible: boolean
}

const navTargets = computed<NavTarget[]>(() => [
  { label: '智能问答工作台', hint: '创作', path: '/', icon: MessageSquare, visible: true },
  {
    label: '提示词工作台',
    hint: '创作',
    path: '/prompts',
    icon: FileCode2,
    visible: true,
  },
  {
    label: '智能体编排',
    hint: '创作',
    path: '/agents',
    icon: Bot,
    visible: auth.effectiveIsAdmin && auth.hasPermission('agent.config'),
  },
  {
    label: '知识库存储与召回测试',
    hint: '管理',
    path: '/storage',
    icon: Database,
    visible: auth.effectiveIsAdmin && auth.hasGroupPermission('knowledge'),
  },
  {
    label: 'MCP 与连接器',
    hint: '管理',
    path: '/mcp',
    icon: Plug,
    visible: auth.effectiveIsAdmin && auth.hasPermission('mcp.manage'),
  },
  {
    label: '用量与配额分析',
    hint: '管理',
    path: '/usage',
    icon: BarChart3,
    visible: auth.effectiveIsAdmin && auth.hasPermission('audit.view'),
  },
  {
    label: '日志与运行追踪',
    hint: '管理',
    path: '/logs',
    icon: ScrollText,
    visible: auth.effectiveIsAdmin && auth.hasPermission('audit.view'),
  },
  {
    label: 'API 密钥管理',
    hint: '管理',
    path: '/api-keys',
    icon: KeyRound,
    visible: auth.effectiveIsAdmin && auth.hasPermission('apikeys.manage'),
  },
  {
    label: '异步任务队列',
    hint: '管理',
    path: '/batches',
    icon: Layers,
    visible: auth.effectiveIsAdmin && auth.hasPermission('batches.view'),
  },
  {
    label: '成员与 RBAC 权限',
    hint: '管理',
    path: '/users',
    icon: Users,
    visible: auth.effectiveIsAdmin && auth.hasGroupPermission('users'),
  },
  {
    label: '评测中心',
    hint: '优化',
    path: '/evaluations',
    icon: FlaskConical,
    visible: auth.effectiveIsAdmin && auth.hasPermission('evals.manage'),
  },
  {
    label: '个人中心',
    hint: '个人',
    path: '/profile',
    icon: UserIcon,
    visible: true,
  },
  {
    label: '账号与安全',
    hint: '个人',
    path: '/profile?tab=security',
    icon: ShieldCheck,
    visible: true,
  },
  { label: '系统设置', hint: '设置', path: '/settings', icon: Settings, visible: true },
])

const folders = computed(() => foldersQuery.data.value ?? [])
const folderMap = computed(() => new Map(folders.value.map((f) => [f.id, f])))

function folderOf(folderId?: string | null): ConversationFolder | undefined {
  if (!folderId) return undefined
  return folderMap.value.get(folderId)
}

const filteredNav = computed(() => {
  const allowed = navTargets.value.filter((item) => item.visible)
  const q = query.value.trim().toLowerCase()
  if (!q) return allowed
  return allowed.filter(
    (item) => item.label.toLowerCase().includes(q) || item.hint.toLowerCase().includes(q),
  )
})

const filteredFolders = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return folders.value.slice(0, 4)
  return folders.value
    .filter(
      (f) => f.name.toLowerCase().includes(q) || (f.description || '').toLowerCase().includes(q),
    )
    .slice(0, 5)
})

const filteredConversations = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return chat.conversations.slice(0, 4)
  return chat.conversations.filter((c) => c.title.toLowerCase().includes(q)).slice(0, 5)
})

const messageOnlyHits = computed(() =>
  searchHits.value.filter((hit) => hit.match_type === 'message').slice(0, 6),
)

const filteredPrompts = computed(() => {
  const items = promptsQuery.data.value ?? []
  const q = query.value.trim().toLowerCase()
  if (!q) return items.slice(0, 4)
  return items.filter((p) => p.name.toLowerCase().includes(q)).slice(0, 5)
})

const hasAnyResult = computed(
  () =>
    filteredNav.value.length > 0 ||
    filteredFolders.value.length > 0 ||
    filteredConversations.value.length > 0 ||
    messageOnlyHits.value.length > 0 ||
    filteredPrompts.value.length > 0,
)

function clearSearchTimer() {
  if (searchTimer) {
    clearTimeout(searchTimer)
    searchTimer = null
  }
}

watch(query, (raw) => {
  clearSearchTimer()
  const q = raw.trim()
  if (q.length < 2) {
    searchHits.value = []
    searchingMessages.value = false
    return
  }
  const reqSeq = ++searchSeq
  searchingMessages.value = true
  searchTimer = setTimeout(async () => {
    try {
      const hits = await searchConversationsGlobal({ q, limit: 12 })
      if (reqSeq === searchSeq) {
        searchHits.value = hits
      }
    } catch {
      if (reqSeq === searchSeq) {
        searchHits.value = []
      }
    } finally {
      if (reqSeq === searchSeq) {
        searchingMessages.value = false
      }
    }
  }, 250)
})

watch(open, (val) => {
  if (!val) {
    clearSearchTimer()
    searchHits.value = []
    searchingMessages.value = false
  }
})

function goTo(path: string) {
  open.value = false
  query.value = ''
  void router.push(path)
}

function openConversation(id: string) {
  void chat.selectConversation(id)
  goTo('/')
}

async function openFolder(folderId: string) {
  const latest = chat.conversations.find((c) => c.folder_id === folderId)
  if (latest) {
    openConversation(latest.id)
    return
  }
  open.value = false
  query.value = ''
  try {
    await chat.createNewConversation({
      title: '新对话',
      folder_id: folderId,
      inheritFolderDefaults: true,
      create_artifact: preferences.autoCreateCanvas,
    })
    void router.push('/')
  } catch {
    void router.push('/')
  }
}

function onKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    open.value = !open.value
  }
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  clearSearchTimer()
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="gap-0 overflow-hidden p-0 sm:max-w-lg [&>button]:hidden">
      <DialogTitle class="sr-only">全局命令搜索</DialogTitle>
      <div class="flex items-center gap-2.5 border-b border-border px-4 py-3">
        <Search class="size-4 shrink-0 text-muted-foreground" />
        <input
          v-model="query"
          type="text"
          autofocus
          placeholder="搜索页面、文件夹、历史对话或消息正文..."
          class="flex-1 bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none"
        />
        <Loader2
          v-if="searchingMessages"
          class="size-3.5 shrink-0 animate-spin text-muted-foreground"
        />
        <kbd
          class="rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
        >
          ESC
        </kbd>
      </div>

      <div class="max-h-[420px] overflow-y-auto p-2">
        <div v-if="filteredNav.length" class="mb-2">
          <p class="px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground">模块导航</p>
          <TransitionGroup name="list" tag="div">
            <button
              v-for="item in filteredNav"
              :key="item.path"
              type="button"
              class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-foreground transition-all duration-150 hover:bg-accent active:scale-[0.99]"
              @mouseenter="prefetchRoute(item.path)"
              @focus="prefetchRoute(item.path)"
              @click="goTo(item.path)"
            >
              <component :is="item.icon" class="size-4 text-muted-foreground" />
              <span class="flex-1 truncate">{{ item.label }}</span>
              <span class="text-[11px] text-muted-foreground">{{ item.hint }}</span>
            </button>
          </TransitionGroup>
        </div>

        <div v-if="filteredFolders.length" class="mb-2">
          <p class="px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground">对话文件夹</p>
          <button
            v-for="folder in filteredFolders"
            :key="folder.id"
            type="button"
            class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-foreground transition-all duration-150 hover:bg-accent active:scale-[0.99]"
            @click="openFolder(folder.id)"
          >
            <component
              :is="resolveFolderIcon(folder.icon)"
              class="size-4 shrink-0 text-muted-foreground"
            />
            <span class="min-w-0 flex-1 truncate">{{ folder.name }}</span>
            <span
              class="inline-flex items-center gap-1.5 rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] tabular-nums text-muted-foreground"
            >
              <span class="size-1.5 rounded-full" :class="resolveFolderColorDot(folder.color)" />
              {{ folder.conversation_count ?? 0 }} 个对话
            </span>
          </button>
        </div>

        <div v-if="filteredConversations.length" class="mb-2">
          <p class="px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground">最近对话</p>
          <TransitionGroup name="list" tag="div">
            <button
              v-for="conv in filteredConversations"
              :key="conv.id"
              type="button"
              class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-foreground transition-all duration-150 hover:bg-accent active:scale-[0.99]"
              @click="openConversation(conv.id)"
            >
              <MessageSquare class="size-4 shrink-0 text-muted-foreground" />
              <span class="min-w-0 flex-1 truncate">{{ conv.title }}</span>
              <span
                v-if="folderOf(conv.folder_id)"
                class="hidden max-w-[110px] items-center gap-1 truncate rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] text-muted-foreground sm:inline-flex"
              >
                <span
                  class="size-1.5 shrink-0 rounded-full"
                  :class="resolveFolderColorDot(folderOf(conv.folder_id)?.color)"
                />
                <span class="truncate">{{ folderOf(conv.folder_id)?.name }}</span>
              </span>
              <span class="shrink-0 text-[11px] text-muted-foreground">
                {{ formatRelativeTime(conv.updatedAt.toISOString()) }}
              </span>
            </button>
          </TransitionGroup>
        </div>

        <div v-if="messageOnlyHits.length" class="mb-2">
          <p class="px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground">历史消息内容</p>
          <button
            v-for="hit in messageOnlyHits"
            :key="`msg-${hit.conversation_id}`"
            type="button"
            class="flex w-full cursor-pointer flex-col gap-0.5 rounded-lg px-2.5 py-2 text-left transition-all duration-150 hover:bg-accent active:scale-[0.99]"
            @click="openConversation(hit.conversation_id)"
          >
            <div class="flex items-center gap-2">
              <span class="min-w-0 flex-1 truncate text-xs font-medium text-foreground">
                {{ hit.title }}
              </span>
              <span
                v-if="hit.folder_name"
                class="rounded-full bg-surface-pill px-1.5 py-0.5 text-[10px] text-muted-foreground"
              >
                {{ hit.folder_name }}
              </span>
            </div>
            <p class="line-clamp-1 text-[11.5px] text-muted-foreground">
              {{ hit.snippet }}
            </p>
          </button>
        </div>

        <div v-if="filteredPrompts.length">
          <p class="px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground">提示词模板</p>
          <TransitionGroup name="list" tag="div">
            <button
              v-for="pmt in filteredPrompts"
              :key="pmt.id"
              type="button"
              class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-foreground transition-all duration-150 hover:bg-accent active:scale-[0.99]"
              @mouseenter="prefetchRoute('/prompts/:id')"
              @focus="prefetchRoute('/prompts/:id')"
              @click="goTo(`/prompts/${pmt.id}`)"
            >
              <FileCode2 class="size-4 text-muted-foreground" />
              <span class="flex-1 truncate">{{ pmt.name }}</span>
              <span class="font-mono text-[11px] text-muted-foreground">
                {{ pmt.model_config.model }}
              </span>
            </button>
          </TransitionGroup>
        </div>

        <p
          v-if="!hasAnyResult && !searchingMessages"
          class="py-8 text-center text-xs text-muted-foreground"
        >
          未找到匹配结果
        </p>
      </div>
    </DialogContent>
  </Dialog>
</template>
