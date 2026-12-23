<script setup lang="ts">
import { computed, onUnmounted, ref, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'
import {
  Activity,
  BarChart3,
  ChevronDown,
  ChevronRight,
  Clock,
  FileText,
  Info,
  Lock,
  RefreshCw,
  Users,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { useHealthQuery } from '@/queries/health'
import { useDocumentsQuery } from '@/queries/documents'
import { useUsersQuery } from '@/queries/users'
import { useDashboardOverviewQuery } from '@/queries/audit'
import { formatUptime } from '@/utils/format'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const router = useRouter()
const auth = useAuthStore()
const canViewDocs = computed(() => auth.hasPermission('knowledge.view'))
const canViewUsers = computed(() => auth.hasPermission('users.view'))
const canJumpKnowledge = computed(() => auth.hasGroupPermission('knowledge'))
const canJumpUsers = computed(() => auth.hasGroupPermission('users'))
const canJumpAudit = computed(() => auth.hasPermission('audit.view'))
const canViewOverview = computed(
  () =>
    auth.isSuperAdmin ||
    auth.hasPermission('dashboard.view') ||
    auth.hasPermission('knowledge.view') ||
    auth.hasPermission('users.view') ||
    auth.hasPermission('audit.view'),
)

const interactiveCardClass =
  'group cursor-pointer transition-all duration-200 hover:-translate-y-0.5 hover:border-primary/30 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

const systemStatusEl = useTemplateRef<HTMLElement>('systemStatusEl')
const highlightSystemStatus = ref(false)
let highlightTimer: ReturnType<typeof setTimeout> | null = null

function jumpToKnowledge() {
  if (!canJumpKnowledge.value) return
  void router.push('/admin/documents')
}

function jumpToUsers() {
  if (!canJumpUsers.value) return
  void router.push('/admin/users')
}

function jumpToAuditUsage() {
  if (!canJumpAudit.value) return
  void router.push({ path: '/admin/audit', query: { tab: 'usage' } })
}

function jumpToSystemStatus() {
  systemStatusEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  highlightSystemStatus.value = true
  if (highlightTimer) clearTimeout(highlightTimer)
  highlightTimer = setTimeout(() => {
    highlightSystemStatus.value = false
    highlightTimer = null
  }, 1400)
}

onUnmounted(() => {
  if (highlightTimer) {
    clearTimeout(highlightTimer)
    highlightTimer = null
  }
})

const health = useHealthQuery()
const docsQuery = useDocumentsQuery(canViewDocs)
const usersQuery = useUsersQuery(canViewUsers)
const overviewQuery = useDashboardOverviewQuery(canViewOverview)

const overview = computed(() => overviewQuery.data.value ?? null)
const totalDocs = computed(() => overview.value?.total_docs ?? docsQuery.data.value?.length ?? 0)
const totalKbs = computed(() => overview.value?.total_kbs ?? 0)
const pendingDocs = computed(() => overview.value?.pending_docs ?? 0)
const failedDocs = computed(() => overview.value?.failed_docs ?? 0)
const totalChunks = computed(
  () =>
    overview.value?.total_chunks ??
    (docsQuery.data.value ?? []).reduce((sum, d) => sum + (d.chunk_count || 0), 0),
)

const dailyUsage = computed(() => overview.value?.daily_usage ?? [])
const maxDailyCalls = computed(() => Math.max(1, ...dailyUsage.value.map((d) => d.calls || 0)))

const userStats = computed(() => {
  const list = usersQuery.data.value ?? []
  return {
    total: overview.value?.total_users ?? list.length,
    employees: overview.value?.employees ?? list.filter((u) => u.role === 'employee').length,
    employeesOnline:
      overview.value?.employees_online ??
      list.filter((u) => u.role === 'employee' && u.is_online).length,
    admins:
      overview.value?.admins ??
      list.filter((u) => u.role === 'admin' || u.role === 'super_admin').length,
    adminsOnline:
      overview.value?.admins_online ??
      list.filter((u) => (u.role === 'admin' || u.role === 'super_admin') && u.is_online).length,
  }
})

const loading = computed(
  () =>
    (canViewDocs.value && docsQuery.isPending.value) ||
    (canViewUsers.value && usersQuery.isPending.value) ||
    (canViewOverview.value && overviewQuery.isPending.value && !overview.value) ||
    (health.isPending.value && !health.data.value),
)

const intervalPopoverOpen = ref(false)
const draftInterval = ref(String(health.refreshSeconds.value))
const intervalPresets = [10, 30, 60, 120]

function openIntervalPopover(open: boolean) {
  intervalPopoverOpen.value = open
  if (open) {
    draftInterval.value = String(health.refreshSeconds.value)
  }
}

function applyInterval() {
  const parsed = Number.parseInt(draftInterval.value, 10)
  const valid = Number.isFinite(parsed) ? Math.max(5, Math.min(300, parsed)) : 30
  health.setRefreshSeconds(valid)
  draftInterval.value = String(valid)
  intervalPopoverOpen.value = false
}

function selectPreset(seconds: number) {
  health.setRefreshSeconds(seconds)
  draftInterval.value = String(seconds)
  intervalPopoverOpen.value = false
}

function statusMeta(status: string): { label: string; dot: string; text: string } {
  if (status === 'connected') {
    return {
      label: '已连接',
      dot: 'bg-green-500',
      text: 'text-green-600 dark:text-green-400',
    }
  }
  if (status === 'configured') {
    return {
      label: '已配置',
      dot: 'bg-green-500',
      text: 'text-green-600 dark:text-green-400',
    }
  }
  if (status === 'not configured') {
    return {
      label: '未配置',
      dot: 'bg-amber-500',
      text: 'text-amber-600 dark:text-amber-400',
    }
  }
  return { label: '断开', dot: 'bg-red-500', text: 'text-destructive' }
}

const isHealthy = computed(() => health.data.value?.status === 'healthy')
</script>

<template>
  <div class="mx-auto max-w-6xl px-4 py-5 md:px-8 md:py-6 space-y-6">
    <div>
      <h1 class="text-xl font-bold tracking-tight">总览</h1>
      <p class="mt-0.5 text-sm text-muted-foreground">系统运行状态与核心数据统计</p>
    </div>

    <Transition name="panel-fade" mode="out-in">
      <div v-if="loading" key="loading" class="space-y-4">
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card v-for="i in 4" :key="i" class="gap-0 py-0 shadow-xs">
            <CardContent class="p-5 space-y-3">
              <div class="flex items-center gap-3">
                <Skeleton class="size-9 rounded-lg" />
                <div class="space-y-2">
                  <Skeleton class="h-3 w-16" />
                  <Skeleton class="h-7 w-14" />
                </div>
              </div>
              <Skeleton class="h-3 w-28" />
            </CardContent>
          </Card>
        </div>
        <Card class="gap-0 overflow-hidden py-0 shadow-xs">
          <CardContent class="p-5 space-y-3">
            <Skeleton class="h-4 w-32" />
            <Skeleton v-for="i in 4" :key="i" class="h-9 w-full" />
          </CardContent>
        </Card>
      </div>

      <div v-else key="content" class="space-y-5 md:space-y-6">
        <!-- KPI cards -->
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card
            class="gap-0 py-0 shadow-xs"
            :class="canJumpKnowledge ? interactiveCardClass : ''"
            :role="canJumpKnowledge ? 'button' : undefined"
            :tabindex="canJumpKnowledge ? 0 : undefined"
            :aria-label="canJumpKnowledge ? '前往知识库与文档管理' : undefined"
            @click="jumpToKnowledge"
            @keydown.enter.prevent="jumpToKnowledge"
            @keydown.space.prevent="jumpToKnowledge"
          >
            <CardContent class="p-5">
              <div class="mb-3 flex items-center gap-3">
                <div
                  class="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
                >
                  <FileText class="size-4" />
                </div>
                <div class="min-w-0 flex-1">
                  <p class="text-xs text-muted-foreground">知识库与文档</p>
                  <p v-if="canViewDocs" class="text-2xl font-bold tabular-nums">
                    {{ totalDocs.toLocaleString() }}
                  </p>
                  <p v-else class="flex items-center gap-1 text-xs text-muted-foreground mt-1">
                    <Lock class="size-3" /> 无查看权限
                  </p>
                </div>
                <ChevronRight
                  v-if="canJumpKnowledge"
                  class="size-4 shrink-0 text-muted-foreground/40 transition-all duration-200 group-hover:translate-x-0.5 group-hover:text-primary"
                />
              </div>
              <div v-if="canViewDocs" class="space-y-1.5 text-xs text-muted-foreground">
                <p>
                  <span v-if="totalKbs > 0">
                    <span class="font-medium tabular-nums text-foreground">{{ totalKbs }}</span>
                    个知识库 ·
                  </span>
                  <span class="font-medium tabular-nums text-foreground">
                    {{ totalChunks.toLocaleString() }}
                  </span>
                  个文本块
                </p>
                <div v-if="pendingDocs > 0 || failedDocs > 0" class="flex flex-wrap gap-1.5">
                  <Badge v-if="pendingDocs > 0" variant="secondary" class="px-1.5 py-0 text-[10px]">
                    处理中 {{ pendingDocs }}
                  </Badge>
                  <Badge
                    v-if="failedDocs > 0"
                    variant="destructive"
                    class="px-1.5 py-0 text-[10px]"
                  >
                    失败 {{ failedDocs }}
                  </Badge>
                </div>
              </div>
              <p v-else class="text-xs text-muted-foreground">需要 knowledge.view 权限</p>
            </CardContent>
          </Card>

          <Card
            class="gap-0 py-0 shadow-xs"
            :class="canJumpUsers ? interactiveCardClass : ''"
            :role="canJumpUsers ? 'button' : undefined"
            :tabindex="canJumpUsers ? 0 : undefined"
            :aria-label="canJumpUsers ? '前往用户管理' : undefined"
            @click="jumpToUsers"
            @keydown.enter.prevent="jumpToUsers"
            @keydown.space.prevent="jumpToUsers"
          >
            <CardContent class="p-5">
              <div class="mb-3 flex items-center gap-3">
                <div
                  class="flex size-9 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground"
                >
                  <Users class="size-4" />
                </div>
                <div class="min-w-0 flex-1">
                  <p class="text-xs text-muted-foreground">用户总数</p>
                  <p v-if="canViewUsers" class="text-2xl font-bold tabular-nums">
                    {{ userStats.total.toLocaleString() }}
                  </p>
                  <p v-else class="flex items-center gap-1 text-xs text-muted-foreground mt-1">
                    <Lock class="size-3" /> 无查看权限
                  </p>
                </div>
                <ChevronRight
                  v-if="canJumpUsers"
                  class="size-4 shrink-0 text-muted-foreground/40 transition-all duration-200 group-hover:translate-x-0.5 group-hover:text-primary"
                />
              </div>
              <div v-if="canViewUsers" class="space-y-1 text-xs text-muted-foreground">
                <div class="flex items-center justify-between">
                  <span>员工</span>
                  <span class="tabular-nums">
                    <span class="font-medium text-green-600 dark:text-green-400">
                      {{ userStats.employeesOnline }}
                    </span>
                    / {{ userStats.employees }} 在线
                  </span>
                </div>
                <div class="flex items-center justify-between">
                  <span>管理员</span>
                  <span class="tabular-nums">
                    <span class="font-medium text-green-600 dark:text-green-400">
                      {{ userStats.adminsOnline }}
                    </span>
                    / {{ userStats.admins }} 在线
                  </span>
                </div>
              </div>
              <p v-else class="text-xs text-muted-foreground">需要 users.view 权限</p>
            </CardContent>
          </Card>

          <Card
            class="gap-0 py-0 shadow-xs"
            :class="canJumpAudit ? interactiveCardClass : ''"
            :role="canJumpAudit ? 'button' : undefined"
            :tabindex="canJumpAudit ? 0 : undefined"
            :aria-label="canJumpAudit ? '前往 LLM 用量监控' : undefined"
            @click="jumpToAuditUsage"
            @keydown.enter.prevent="jumpToAuditUsage"
            @keydown.space.prevent="jumpToAuditUsage"
          >
            <CardContent class="p-5">
              <div class="mb-3 flex items-center gap-3">
                <div
                  class="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
                >
                  <BarChart3 class="size-4" />
                </div>
                <div class="min-w-0 flex-1">
                  <p class="text-xs text-muted-foreground">近 7 日调用</p>
                  <p v-if="overview" class="text-2xl font-bold tabular-nums">
                    {{ overview.calls_7d.toLocaleString() }}
                  </p>
                  <p v-else class="text-xs text-muted-foreground mt-1">暂无数据</p>
                </div>
                <ChevronRight
                  v-if="canJumpAudit"
                  class="size-4 shrink-0 text-muted-foreground/40 transition-all duration-200 group-hover:translate-x-0.5 group-hover:text-primary"
                />
              </div>
              <div v-if="overview" class="space-y-1 text-xs text-muted-foreground tabular-nums">
                <div class="flex items-center justify-between">
                  <span>Token 用量</span>
                  <span class="font-medium text-foreground">
                    {{ overview.tokens_7d.toLocaleString() }}
                  </span>
                </div>
                <div class="flex items-center justify-between">
                  <span>平均延迟</span>
                  <span>{{ overview.avg_latency_ms_7d }} ms</span>
                </div>
              </div>
              <p v-else class="text-xs text-muted-foreground">等待产生对话记录</p>
            </CardContent>
          </Card>

          <Card
            class="gap-0 py-0 shadow-xs"
            :class="interactiveCardClass"
            role="button"
            tabindex="0"
            aria-label="定位到系统状态详情"
            @click="jumpToSystemStatus"
            @keydown.enter.prevent="jumpToSystemStatus"
            @keydown.space.prevent="jumpToSystemStatus"
          >
            <CardContent class="p-5">
              <div class="mb-3 flex items-center gap-3">
                <div
                  class="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground"
                >
                  <Activity class="size-4" />
                </div>
                <div class="min-w-0 flex-1">
                  <p class="text-xs text-muted-foreground">运行状态</p>
                  <p
                    class="text-2xl font-bold"
                    :class="
                      health.data.value
                        ? isHealthy
                          ? 'text-green-600 dark:text-green-400'
                          : 'text-amber-600 dark:text-amber-400'
                        : 'text-muted-foreground'
                    "
                  >
                    {{ health.data.value ? (isHealthy ? '正常' : '降级') : '未知' }}
                  </p>
                </div>
                <ChevronDown
                  class="size-4 shrink-0 text-muted-foreground/40 transition-all duration-200 group-hover:translate-y-0.5 group-hover:text-primary"
                />
              </div>
              <p class="text-xs text-muted-foreground">
                运行时长 {{ formatUptime(health.data.value?.uptime_seconds) }}
              </p>
            </CardContent>
          </Card>
        </div>

        <!-- 7-day LLM usage trend -->
        <Card v-if="dailyUsage.length > 0" class="gap-0 overflow-hidden py-0 shadow-xs">
          <CardHeader
            class="flex flex-row items-center justify-between border-b border-border/60 bg-muted/30 px-5 py-3.5 space-y-0 [.border-b]:pb-3.5"
          >
            <CardTitle class="flex items-center gap-2 text-sm font-semibold">
              <BarChart3 class="size-4 text-muted-foreground" />
              近 7 日调用趋势
            </CardTitle>
            <span class="text-xs text-muted-foreground tabular-nums">
              共 {{ overview?.calls_7d.toLocaleString() ?? 0 }} 次调用 ·
              {{ overview?.tokens_7d.toLocaleString() ?? 0 }} tokens
            </span>
          </CardHeader>
          <CardContent class="p-5">
            <div class="grid h-36 grid-cols-7 items-end gap-2 sm:gap-3">
              <Tooltip v-for="point in dailyUsage" :key="point.date">
                <TooltipTrigger as-child>
                  <div class="flex h-full flex-col items-center justify-end gap-1.5">
                    <span class="text-[10px] tabular-nums text-muted-foreground">
                      {{ point.calls }}
                    </span>
                    <div class="flex w-full flex-1 items-end justify-center">
                      <div
                        class="w-full max-w-10 rounded-t-md bg-primary/80 transition-all duration-300 hover:bg-primary"
                        :class="point.errors > 0 ? 'ring-1 ring-destructive/50' : ''"
                        :style="{
                          height: `${point.calls > 0 ? Math.max(8, Math.round((point.calls / maxDailyCalls) * 100)) : 2}%`,
                          opacity: point.calls > 0 ? 1 : 0.25,
                        }"
                      />
                    </div>
                    <span class="text-[10px] tabular-nums text-muted-foreground">
                      {{ point.date.slice(5) }}
                    </span>
                  </div>
                </TooltipTrigger>
                <TooltipContent side="top" class="text-xs tabular-nums">
                  <p class="font-medium">{{ point.date }}</p>
                  <p>调用：{{ point.calls }} 次（异常 {{ point.errors }}）</p>
                  <p>Tokens：{{ point.tokens.toLocaleString() }}</p>
                  <p>平均延迟：{{ point.avg_latency_ms }} ms</p>
                </TooltipContent>
              </Tooltip>
            </div>
          </CardContent>
        </Card>

        <!-- System Status Detail -->
        <div ref="systemStatusEl" class="scroll-mt-6">
          <Card
            class="gap-0 overflow-hidden py-0 shadow-xs transition-all duration-300"
            :class="highlightSystemStatus ? 'ring-2 ring-primary/40 border-primary/40' : ''"
          >
            <CardHeader
              class="flex flex-row items-center justify-between border-b border-border/60 bg-muted/30 px-5 py-3.5 space-y-0 [.border-b]:pb-3.5"
            >
              <CardTitle class="flex items-center gap-2 text-sm font-semibold">
                <Info class="size-4 text-muted-foreground" />
                系统状态
              </CardTitle>

              <div
                class="inline-flex h-8 items-center divide-x divide-border/70 rounded-lg border border-border/80 bg-card shadow-2xs"
              >
                <Popover :open="intervalPopoverOpen" @update:open="openIntervalPopover">
                  <PopoverTrigger as-child>
                    <button
                      type="button"
                      class="inline-flex h-full cursor-pointer items-center gap-1.5 rounded-l-lg px-2.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      title="设置自动刷新间隔"
                      aria-label="设置自动刷新间隔"
                    >
                      <span
                        class="size-1.5 shrink-0 rounded-full"
                        :class="
                          health.isLoading.value ? 'bg-primary animate-pulse' : 'bg-emerald-500'
                        "
                      />
                      <Clock class="size-3.5" />
                      <span class="tabular-nums">{{ health.refreshSeconds.value }}s</span>
                    </button>
                  </PopoverTrigger>
                  <PopoverContent align="end" class="w-60 space-y-3 p-3">
                    <div class="space-y-1.5">
                      <p class="text-xs font-medium text-foreground">自动刷新间隔</p>
                      <div class="grid grid-cols-4 gap-1.5">
                        <button
                          v-for="sec in intervalPresets"
                          :key="sec"
                          type="button"
                          class="h-7 cursor-pointer rounded-md border text-xs font-medium tabular-nums transition-colors"
                          :class="
                            health.refreshSeconds.value === sec
                              ? 'border-primary/40 bg-primary/10 text-primary'
                              : 'border-border bg-background text-muted-foreground hover:bg-accent hover:text-foreground'
                          "
                          @click="selectPreset(sec)"
                        >
                          {{ sec }}s
                        </button>
                      </div>
                    </div>
                    <form
                      class="flex items-center gap-2 border-t border-border/60 pt-2.5"
                      @submit.prevent="applyInterval"
                    >
                      <Input
                        v-model="draftInterval"
                        type="number"
                        min="5"
                        max="300"
                        placeholder="5-300"
                        class="h-8 text-center text-xs tabular-nums"
                        @keydown.escape="intervalPopoverOpen = false"
                      />
                      <Button type="submit" size="xs" class="h-8 px-3">应用</Button>
                    </form>
                  </PopoverContent>
                </Popover>

                <button
                  type="button"
                  class="inline-flex h-full cursor-pointer items-center gap-1.5 rounded-r-lg px-2.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50"
                  title="立即刷新系统状态"
                  aria-label="手动刷新系统状态"
                  :disabled="health.isLoading.value"
                  @click="health.refetch()"
                >
                  <RefreshCw
                    class="size-3.5"
                    :class="health.isLoading.value ? 'animate-spin text-primary' : ''"
                  />
                  <span>刷新</span>
                </button>
              </div>
            </CardHeader>

            <CardContent class="p-4 md:p-5">
              <div v-if="health.data.value" class="grid grid-cols-1 lg:grid-cols-2 gap-x-8 gap-y-1">
                <div
                  v-for="svc in health.data.value.services || []"
                  :key="svc.name"
                  class="flex items-center justify-between border-b border-border/40 py-2.5"
                >
                  <div class="flex items-center gap-2.5">
                    <span class="size-2 rounded-full" :class="statusMeta(svc.status).dot" />
                    <span class="text-sm font-medium">{{ svc.name }}</span>
                  </div>
                  <div class="text-right">
                    <Badge variant="outline" class="text-xs" :class="statusMeta(svc.status).text">
                      {{ statusMeta(svc.status).label }}
                    </Badge>
                    <p v-if="svc.info" class="mt-0.5 text-[10px] text-muted-foreground/70">
                      {{ svc.info }}
                    </p>
                  </div>
                </div>

                <div class="flex items-center justify-between border-b border-border/40 py-2.5">
                  <span class="text-sm text-muted-foreground">服务器时间</span>
                  <span class="font-mono text-xs">
                    {{ health.data.value.server_time?.split(' UTC')[0] || '—' }}
                  </span>
                </div>
                <div class="flex items-center justify-between border-b border-border/40 py-2.5">
                  <span class="text-sm text-muted-foreground">运行时长</span>
                  <span class="text-sm">{{ formatUptime(health.data.value.uptime_seconds) }}</span>
                </div>
                <div class="flex items-center justify-between border-b border-border/40 py-2.5">
                  <span class="text-sm text-muted-foreground">系统版本</span>
                  <span class="font-mono text-sm">v{{ health.data.value.version }}</span>
                </div>
                <div class="flex items-center justify-between border-b border-border/40 py-2.5">
                  <span class="text-sm text-muted-foreground">当前管理员</span>
                  <span class="text-sm">{{ auth.user?.display_name || auth.user?.username }}</span>
                </div>
              </div>

              <p v-else class="py-6 text-center text-sm text-muted-foreground">无法获取系统状态</p>
            </CardContent>
          </Card>
        </div>
      </div>
    </Transition>
  </div>
</template>
