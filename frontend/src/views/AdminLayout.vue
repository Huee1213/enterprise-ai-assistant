<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useTemplateRef } from 'vue'
import { useRoute } from 'vue-router'
import {
  ChevronLeft,
  ChevronRight,
  FileText,
  LayoutGrid,
  Lock,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Plug,
  Settings,
  ShieldCheck,
  Sun,
  Users,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'
import { useHealthQuery } from '@/queries/health'
import ProfileEditor from '@/components/common/ProfileEditor.vue'
import ThemeToggle from '@/components/layout/ThemeToggle.vue'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const auth = useAuthStore()
const theme = useThemeStore()
const route = useRoute()

const mobileSidebarOpen = ref(false)
const sidebarCollapsed = ref(false)
const profileEditorRef = useTemplateRef<InstanceType<typeof ProfileEditor>>('profileEditorRef')

const canSeeHealth = computed(
  () =>
    auth.isSuperAdmin ||
    auth.hasPermission('dashboard.view') ||
    auth.hasPermission('audit.view') ||
    auth.hasGroupPermission('knowledge') ||
    auth.hasGroupPermission('users'),
)

const health = useHealthQuery({ poll: true })

const navGroups = computed(() => {
  const groups: {
    label: string
    items: { to: string; title: string; icon: typeof LayoutGrid }[]
  }[] = []

  if (canSeeHealth.value) {
    groups.push({
      label: '系统管理',
      items: [{ to: '/admin', title: '总览', icon: LayoutGrid }],
    })
  }
  if (auth.hasGroupPermission('knowledge')) {
    groups.push({
      label: '知识库',
      items: [{ to: '/admin/documents', title: '知识库管理', icon: FileText }],
    })
  }
  if (auth.hasGroupPermission('users')) {
    groups.push({
      label: '用户',
      items: [{ to: '/admin/users', title: '用户管理', icon: Users }],
    })
  }
  const systemItems: { to: string; title: string; icon: typeof LayoutGrid }[] = []
  if (auth.hasPermission('agent.config')) {
    systemItems.push({ to: '/admin/agent', title: '智能体配置', icon: Settings })
  }
  if (auth.hasPermission('mcp.manage')) {
    systemItems.push({ to: '/admin/mcp', title: 'MCP 工具', icon: Plug })
  }
  if (auth.hasPermission('audit.view')) {
    systemItems.push({ to: '/admin/audit', title: '审计与用量', icon: ShieldCheck })
  }
  if (systemItems.length > 0) {
    groups.push({
      label: '系统',
      items: systemItems,
    })
  }
  return groups
})

const currentTitle = computed(() => {
  if (route.path === '/admin/documents') return '知识库管理'
  if (route.path === '/admin/users') return '用户管理'
  if (route.path === '/admin/agent') return '智能体配置'
  if (route.path === '/admin/mcp') return 'MCP 工具服务'
  if (route.path === '/admin/audit') return '审计与用量监控'
  return '管理后台总览'
})

const displayName = computed(() => auth.user?.display_name || auth.user?.username || '')
const roleLabel = computed(() => (auth.isSuperAdmin ? '系统管理员' : '管理员'))

function serviceDotColor(status: string): string {
  if (status.startsWith('connected') || status.startsWith('configured')) return 'bg-green-500'
  if (status === 'not configured') return 'bg-amber-500'
  return 'bg-red-500'
}

function isServiceOk(status: string): boolean {
  return status.startsWith('connected') || status.startsWith('configured')
}

function openMobileProfile() {
  mobileSidebarOpen.value = false
  profileEditorRef.value?.open()
}

onMounted(() => {
  if (canSeeHealth.value) {
    health.startPolling()
  }
})

onUnmounted(() => {
  health.stopPolling()
})
</script>

<template>
  <div class="flex h-screen flex-col md:flex-row bg-background">
    <!-- Mobile sticky header (never overlaps page h1) -->
    <header
      class="sticky top-0 z-20 flex h-12 shrink-0 items-center justify-between border-b border-border bg-card px-3 md:hidden"
    >
      <div class="flex items-center gap-2 min-w-0">
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="打开管理菜单"
          @click="mobileSidebarOpen = true"
        >
          <Menu class="size-4" />
        </Button>
        <span class="truncate text-sm font-semibold">{{ currentTitle }}</span>
      </div>
      <div class="flex items-center gap-1">
        <ThemeToggle />
        <Button
          variant="ghost"
          size="icon-sm"
          class="text-muted-foreground hover:text-destructive"
          aria-label="退出登录"
          @click="auth.logout()"
        >
          <LogOut class="size-4" />
        </Button>
      </div>
    </header>

    <!-- Mobile Sidebar Sheet -->
    <Sheet v-model:open="mobileSidebarOpen">
      <SheetContent side="left" class="flex w-60 flex-col bg-sidebar p-0 text-sidebar-foreground">
        <SheetTitle class="sr-only">管理后台导航</SheetTitle>
        <div class="border-b border-sidebar-border p-4">
          <button
            type="button"
            class="flex w-full cursor-pointer items-center gap-2.5 text-left"
            @click="openMobileProfile"
          >
            <Avatar class="size-8">
              <AvatarImage v-if="auth.user?.avatar_url" :src="auth.user.avatar_url" />
              <AvatarFallback class="bg-primary/10 text-xs font-bold text-primary">
                {{ (auth.user?.display_name || auth.user?.username || '?')[0] }}
              </AvatarFallback>
            </Avatar>
            <div class="min-w-0 flex-1">
              <p class="text-sm font-semibold">管理后台</p>
              <p class="truncate text-xs text-muted-foreground">
                {{ displayName }}
                <span v-if="displayName !== roleLabel" class="opacity-70"> · {{ roleLabel }}</span>
              </p>
            </div>
          </button>
        </div>

        <nav class="flex-1 overflow-y-auto p-2 space-y-1">
          <div v-for="group in navGroups" :key="group.label">
            <p
              class="px-3 pt-3 pb-1 text-[10px] font-medium uppercase tracking-wider text-muted-foreground/60"
            >
              {{ group.label }}
            </p>
            <router-link
              v-for="item in group.items"
              :key="item.to"
              :to="item.to"
              class="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors duration-150"
              :class="
                route.path === item.to
                  ? 'bg-primary/10 font-medium text-primary'
                  : 'text-sidebar-foreground/80 hover:bg-sidebar-muted hover:text-sidebar-foreground'
              "
              @click="mobileSidebarOpen = false"
            >
              <component :is="item.icon" class="size-4 shrink-0" />
              <span>{{ item.title }}</span>
            </router-link>
          </div>
        </nav>

        <div class="border-t border-sidebar-border p-3 flex items-center justify-between">
          <Button as-child variant="ghost" size="sm">
            <router-link to="/" @click="mobileSidebarOpen = false">
              <MessageSquare class="size-4" />
              返回对话
            </router-link>
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            class="text-muted-foreground hover:text-destructive"
            @click="auth.logout()"
          >
            <LogOut class="size-4" />
          </Button>
        </div>
      </SheetContent>
    </Sheet>

    <!-- Desktop Sidebar -->
    <aside
      class="hidden md:flex h-full shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-all duration-200"
      :class="sidebarCollapsed ? 'w-14' : 'w-56'"
    >
      <div
        class="border-b border-sidebar-border"
        :class="sidebarCollapsed ? 'flex flex-col items-center p-2' : 'p-4'"
      >
        <button
          type="button"
          class="flex w-full cursor-pointer items-center gap-2.5 text-left"
          :class="sidebarCollapsed ? 'justify-center' : ''"
          title="编辑个人资料"
          @click="profileEditorRef?.open()"
        >
          <Avatar class="size-7 shrink-0">
            <AvatarImage v-if="auth.user?.avatar_url" :src="auth.user.avatar_url" />
            <AvatarFallback class="bg-primary/10 text-xs font-bold text-primary">
              {{ (auth.user?.display_name || auth.user?.username || '?')[0] }}
            </AvatarFallback>
          </Avatar>
          <div v-show="!sidebarCollapsed" class="min-w-0 flex-1">
            <p class="text-sm font-semibold leading-tight">管理后台</p>
            <p class="mt-0.5 truncate text-[11px] text-muted-foreground">
              {{ displayName }}
              <span v-if="displayName !== roleLabel" class="opacity-70"> · {{ roleLabel }}</span>
            </p>
          </div>
        </button>
      </div>

      <nav
        class="flex-1 overflow-y-auto p-2 space-y-0.5"
        :class="sidebarCollapsed ? 'flex flex-col items-center px-1' : ''"
      >
        <div v-for="group in navGroups" :key="group.label" class="w-full">
          <p
            v-show="!sidebarCollapsed"
            class="px-3 pt-3 pb-1 text-[10px] font-medium uppercase tracking-wider text-muted-foreground/60"
          >
            {{ group.label }}
          </p>

          <template v-for="item in group.items" :key="item.to">
            <Tooltip v-if="sidebarCollapsed">
              <TooltipTrigger as-child>
                <router-link
                  :to="item.to"
                  class="mx-auto my-0.5 flex size-9 items-center justify-center rounded-lg transition-colors duration-150"
                  :class="
                    route.path === item.to
                      ? 'bg-primary/10 text-primary'
                      : 'text-sidebar-foreground/75 hover:bg-sidebar-muted hover:text-sidebar-foreground'
                  "
                  :aria-label="item.title"
                >
                  <component :is="item.icon" class="size-4" />
                </router-link>
              </TooltipTrigger>
              <TooltipContent side="right">{{ item.title }}</TooltipContent>
            </Tooltip>

            <router-link
              v-else
              :to="item.to"
              class="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors duration-150"
              :class="
                route.path === item.to
                  ? 'bg-primary/10 font-medium text-primary'
                  : 'text-sidebar-foreground/80 hover:bg-sidebar-muted hover:text-sidebar-foreground'
              "
            >
              <component :is="item.icon" class="size-4 shrink-0" />
              <span>{{ item.title }}</span>
            </router-link>
          </template>
        </div>
      </nav>

      <!-- Desktop Footer -->
      <div class="shrink-0 border-t border-sidebar-border">
        <div v-if="!sidebarCollapsed" class="space-y-2.5 px-3 py-2.5">
          <Button
            variant="ghost"
            size="xs"
            class="w-full justify-center text-muted-foreground"
            title="收起侧栏"
            @click="sidebarCollapsed = true"
          >
            <ChevronLeft class="size-3.5" />
            收起
          </Button>

          <div v-if="canSeeHealth" class="px-1">
            <div
              v-if="health.isPending.value && !health.data.value"
              class="flex items-center gap-2 text-[11px] text-muted-foreground"
            >
              <span class="size-1.5 rounded-full bg-muted-foreground/40 animate-pulse" />
              检测中...
            </div>
            <div v-else class="space-y-1.5">
              <div
                v-for="svc in health.data.value?.services || []"
                :key="svc.name"
                class="flex items-center gap-2"
              >
                <span class="size-1.5 shrink-0 rounded-full" :class="serviceDotColor(svc.status)" />
                <span class="flex-1 truncate text-[11px] text-muted-foreground">{{
                  svc.name
                }}</span>
                <span
                  class="text-[10px] font-medium"
                  :class="
                    isServiceOk(svc.status)
                      ? 'text-green-600 dark:text-green-400'
                      : svc.status === 'not configured'
                        ? 'text-amber-600 dark:text-amber-400'
                        : 'text-destructive'
                  "
                >
                  {{
                    isServiceOk(svc.status)
                      ? '正常'
                      : svc.status === 'not configured'
                        ? '未配'
                        : '异常'
                  }}
                </span>
              </div>
            </div>
          </div>

          <div class="flex items-center justify-between border-t border-border/50 pt-2">
            <Button as-child variant="ghost" size="xs">
              <router-link to="/">
                <MessageSquare class="size-3.5" />
                对话
              </router-link>
            </Button>
            <div class="flex items-center gap-0.5">
              <Button
                variant="ghost"
                size="icon-xs"
                :title="theme.isDark ? '切换至浅色模式' : '切换至深色模式'"
                @click="theme.toggle()"
              >
                <Sun v-if="theme.isDark" class="size-3.5" />
                <Moon v-else class="size-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                class="text-muted-foreground hover:text-destructive"
                title="退出登录"
                @click="auth.logout()"
              >
                <LogOut class="size-3.5" />
              </Button>
            </div>
          </div>
        </div>

        <div v-else class="flex flex-col items-center gap-1 py-2">
          <Tooltip>
            <TooltipTrigger as-child>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label="展开侧栏"
                @click="sidebarCollapsed = false"
              >
                <ChevronRight class="size-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right">展开侧栏</TooltipContent>
          </Tooltip>

          <div
            v-if="canSeeHealth && health.data.value"
            class="flex flex-col items-center gap-1 py-1"
          >
            <Tooltip v-for="svc in health.data.value.services || []" :key="svc.name">
              <TooltipTrigger as-child>
                <span class="block size-1.5 rounded-full" :class="serviceDotColor(svc.status)" />
              </TooltipTrigger>
              <TooltipContent side="right">{{ svc.name }}: {{ svc.status }}</TooltipContent>
            </Tooltip>
          </div>

          <Tooltip>
            <TooltipTrigger as-child>
              <Button as-child variant="ghost" size="icon-sm">
                <router-link to="/" aria-label="返回对话">
                  <MessageSquare class="size-4" />
                </router-link>
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right">返回对话</TooltipContent>
          </Tooltip>

          <Tooltip>
            <TooltipTrigger as-child>
              <Button variant="ghost" size="icon-sm" @click="theme.toggle()">
                <Sun v-if="theme.isDark" class="size-4" />
                <Moon v-else class="size-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right">
              {{ theme.isDark ? '切换至浅色模式' : '切换至深色模式' }}
            </TooltipContent>
          </Tooltip>

          <Tooltip>
            <TooltipTrigger as-child>
              <Button
                variant="ghost"
                size="icon-sm"
                class="text-muted-foreground hover:text-destructive"
                @click="auth.logout()"
              >
                <LogOut class="size-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right">退出登录</TooltipContent>
          </Tooltip>
        </div>
      </div>
    </aside>

    <!-- Main content -->
    <main
      class="min-w-0 flex-1 overflow-y-auto bg-muted/25 [scrollbar-gutter:stable] dark:bg-background"
    >
      <div
        v-if="!auth.hasAnyAdminAccess"
        class="flex h-full items-center justify-center p-8 text-center"
      >
        <div class="max-w-sm">
          <Lock class="mx-auto mb-4 size-10 text-muted-foreground/40" />
          <h2 class="mb-2 text-lg font-semibold">暂无权限</h2>
          <p class="text-sm text-muted-foreground">
            你尚未被授予任何管理权限，请联系系统管理员获取相应权限。
          </p>
        </div>
      </div>
      <router-view v-else v-slot="{ Component, route: currentRoute }">
        <Transition name="panel-fade" mode="out-in">
          <component :is="Component" :key="currentRoute.path" />
        </Transition>
      </router-view>
    </main>

    <ProfileEditor ref="profileEditorRef" />
  </div>
</template>
