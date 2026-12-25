<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  BarChart3,
  Bot,
  Database,
  FileCode2,
  FlaskConical,
  KeyRound,
  Layers,
  MessageSquare,
  Plug,
  ScrollText,
  Search,
  Settings,
  Users,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import { usePromptsQuery } from '@/queries/prompts'
import { formatRelativeTime } from '@/utils/format'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'

const open = defineModel<boolean>('open', { default: false })

const router = useRouter()
const auth = useAuthStore()
const chat = useChatStore()
const promptsQuery = usePromptsQuery(open)
const query = ref('')

interface NavTarget {
  label: string
  hint: string
  path: string
  icon: typeof MessageSquare
  visible: boolean
}

const navTargets = computed<NavTarget[]>(() => [
  { label: '智能问答工作台', hint: 'Create', path: '/', icon: MessageSquare, visible: true },
  {
    label: '提示词工作台 (Prompt Hub)',
    hint: 'Create',
    path: '/prompts',
    icon: FileCode2,
    visible: true,
  },
  {
    label: '智能体编排 (Agent Builder)',
    hint: 'Create',
    path: '/agents',
    icon: Bot,
    visible: auth.effectiveIsAdmin || auth.hasPermission('agent.config'),
  },
  {
    label: '知识库存储与召回测试',
    hint: 'Manage',
    path: '/storage',
    icon: Database,
    visible: auth.effectiveIsAdmin && auth.hasGroupPermission('knowledge'),
  },
  {
    label: 'MCP 与连接器',
    hint: 'Manage',
    path: '/mcp',
    icon: Plug,
    visible: auth.effectiveIsAdmin && auth.hasPermission('mcp.manage'),
  },
  {
    label: '用量与配额分析',
    hint: 'Manage',
    path: '/usage',
    icon: BarChart3,
    visible: auth.effectiveIsAdmin && auth.hasPermission('audit.view'),
  },
  {
    label: '日志与运行追踪',
    hint: 'Manage',
    path: '/logs',
    icon: ScrollText,
    visible: auth.effectiveIsAdmin && auth.hasPermission('audit.view'),
  },
  {
    label: 'API 密钥管理',
    hint: 'Manage',
    path: '/api-keys',
    icon: KeyRound,
    visible: auth.effectiveIsAdmin && auth.hasPermission('apikeys.manage'),
  },
  {
    label: '异步任务队列 (Batches)',
    hint: 'Manage',
    path: '/batches',
    icon: Layers,
    visible: auth.effectiveIsAdmin && auth.hasPermission('batches.view'),
  },
  {
    label: '成员与 RBAC 权限',
    hint: 'Manage',
    path: '/users',
    icon: Users,
    visible: auth.effectiveIsAdmin && auth.hasGroupPermission('users'),
  },
  {
    label: '评测中心 (Evaluation)',
    hint: 'Optimize',
    path: '/evaluations',
    icon: FlaskConical,
    visible: auth.hasPermission('evals.manage'),
  },
  { label: '系统设置', hint: 'Settings', path: '/settings', icon: Settings, visible: true },
])

const filteredNav = computed(() => {
  const allowed = navTargets.value.filter((item) => item.visible)
  const q = query.value.trim().toLowerCase()
  if (!q) return allowed
  return allowed.filter(
    (item) => item.label.toLowerCase().includes(q) || item.hint.toLowerCase().includes(q),
  )
})

const filteredConversations = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return chat.conversations.slice(0, 4)
  return chat.conversations.filter((c) => c.title.toLowerCase().includes(q)).slice(0, 5)
})

const filteredPrompts = computed(() => {
  const items = promptsQuery.data.value ?? []
  const q = query.value.trim().toLowerCase()
  if (!q) return items.slice(0, 4)
  return items.filter((p) => p.name.toLowerCase().includes(q)).slice(0, 5)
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
          placeholder="搜索页面、历史对话或提示词模板..."
          class="flex-1 bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none"
        />
        <kbd
          class="rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
        >
          ESC
        </kbd>
      </div>

      <div class="max-h-[380px] overflow-y-auto p-2">
        <div v-if="filteredNav.length" class="mb-2">
          <p class="px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground">模块导航</p>
          <button
            v-for="item in filteredNav"
            :key="item.path"
            type="button"
            class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-foreground transition-colors hover:bg-accent"
            @click="goTo(item.path)"
          >
            <component :is="item.icon" class="size-4 text-muted-foreground" />
            <span class="flex-1 truncate">{{ item.label }}</span>
            <span class="text-[11px] text-muted-foreground">{{ item.hint }}</span>
          </button>
        </div>

        <div v-if="filteredConversations.length" class="mb-2">
          <p class="px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground">最近对话</p>
          <button
            v-for="conv in filteredConversations"
            :key="conv.id"
            type="button"
            class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-foreground transition-colors hover:bg-accent"
            @click="openConversation(conv.id)"
          >
            <MessageSquare class="size-4 text-muted-foreground" />
            <span class="flex-1 truncate">{{ conv.title }}</span>
            <span class="text-[11px] text-muted-foreground">
              {{ formatRelativeTime(conv.updatedAt.toISOString()) }}
            </span>
          </button>
        </div>

        <div v-if="filteredPrompts.length">
          <p class="px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground">提示词模板</p>
          <button
            v-for="pmt in filteredPrompts"
            :key="pmt.id"
            type="button"
            class="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-foreground transition-colors hover:bg-accent"
            @click="goTo(`/prompts/${pmt.id}`)"
          >
            <FileCode2 class="size-4 text-muted-foreground" />
            <span class="flex-1 truncate">{{ pmt.name }}</span>
            <span class="font-mono text-[11px] text-muted-foreground">
              {{ pmt.model_config.model }}
            </span>
          </button>
        </div>

        <p
          v-if="!filteredNav.length && !filteredConversations.length && !filteredPrompts.length"
          class="py-8 text-center text-xs text-muted-foreground"
        >
          未找到匹配结果
        </p>
      </div>
    </DialogContent>
  </Dialog>
</template>
