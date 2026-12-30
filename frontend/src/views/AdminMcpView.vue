<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  AlertTriangle,
  Eye,
  Pencil,
  Play,
  Plug,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  ShieldCheck,
  Trash2,
  Wrench,
} from '@lucide/vue'
import { deleteMcpServer, testAllMcpServers, testMcpServer, updateMcpServer } from '@/api/mcp'
import { useInvalidateMcpServers, useMcpServersQuery, useMcpSummaryQuery } from '@/queries/mcp'
import { formatRelativeTime } from '@/utils/format'
import type { McpServer, McpToolInfo } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import McpServerDetailSheet from '@/components/mcp/McpServerDetailSheet.vue'
import McpServerFormDialog from '@/components/mcp/McpServerFormDialog.vue'
import McpToolPlaygroundDialog from '@/components/mcp/McpToolPlaygroundDialog.vue'
import {
  authTypeLabel,
  categoryLabel,
  effectiveToolName,
  MCP_CATEGORIES,
} from '@/components/mcp/mcpMeta'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'

const ALL_VALUE = '__all__'

const router = useRouter()
const mcpQuery = useMcpServersQuery(true)
const summaryQuery = useMcpSummaryQuery(true)
const invalidateMcp = useInvalidateMcpServers()

const searchText = ref('')
const statusFilter = ref(ALL_VALUE)
const transportFilter = ref(ALL_VALUE)
const categoryFilter = ref(ALL_VALUE)

const testingId = ref<string | null>(null)
const batchTesting = ref(false)

const formOpen = ref(false)
const editTarget = ref<McpServer | null>(null)

const detailOpen = ref(false)
const detailServer = ref<McpServer | null>(null)

const playgroundOpen = ref(false)
const playgroundServer = ref<McpServer | null>(null)
const playgroundTool = ref<McpToolInfo | null>(null)

const deleteTarget = ref<McpServer | null>(null)
const deleting = ref(false)

const servers = computed(() => mcpQuery.data.value ?? [])
const summary = computed(
  () =>
    summaryQuery.data.value ?? {
      total_servers: servers.value.length,
      enabled_servers: servers.value.filter((s) => s.enabled).length,
      disabled_servers: servers.value.filter((s) => !s.enabled).length,
      connected_servers: servers.value.filter(
        (s) => s.enabled && (s.last_status === 'connected' || s.last_status === 'ok'),
      ).length,
      error_servers: servers.value.filter((s) => s.enabled && s.last_status === 'error').length,
      unknown_servers: 0,
      total_tools: servers.value.reduce((acc, s) => acc + (s.cached_tools?.length ?? 0), 0),
      effective_tools: servers.value.reduce(
        (acc, s) => acc + (s.effective_tool_count ?? s.cached_tools?.length ?? 0),
        0,
      ),
      disabled_tools: 0,
      total_resources: 0,
      total_prompts: 0,
      hitl_protected_tools: 0,
      conflict_count: 0,
      conflicts: [],
      calls_7d: 0,
      calls_30d: 0,
      errors_30d: 0,
      avg_latency_ms: 0,
      enable_mcp_tools: true,
      hitl_enforced: true,
    },
)

const filteredServers = computed(() => {
  const q = searchText.value.trim().toLowerCase()
  return servers.value.filter((srv) => {
    if (statusFilter.value !== ALL_VALUE) {
      if (
        statusFilter.value === 'connected' &&
        !(srv.enabled && (srv.last_status === 'connected' || srv.last_status === 'ok'))
      ) {
        return false
      }
      if (statusFilter.value === 'error' && !(srv.enabled && srv.last_status === 'error')) {
        return false
      }
      if (statusFilter.value === 'disabled' && srv.enabled) {
        return false
      }
      if (statusFilter.value === 'conflict' && !srv.conflict_tools?.length) {
        return false
      }
    }
    if (transportFilter.value !== ALL_VALUE && srv.transport !== transportFilter.value) {
      return false
    }
    if (
      categoryFilter.value !== ALL_VALUE &&
      (srv.category || 'general') !== categoryFilter.value
    ) {
      return false
    }
    if (q) {
      const hay = [
        srv.name,
        srv.description,
        srv.url,
        srv.tool_prefix ?? '',
        ...(srv.tags ?? []),
        ...(srv.cached_tools ?? []).map((t) => `${t.name} ${t.description ?? ''}`),
      ]
        .join(' ')
        .toLowerCase()
      if (!hay.includes(q)) return false
    }
    return true
  })
})

const hasActiveFilter = computed(
  () =>
    Boolean(searchText.value.trim()) ||
    statusFilter.value !== ALL_VALUE ||
    transportFilter.value !== ALL_VALUE ||
    categoryFilter.value !== ALL_VALUE,
)

function resetFilters() {
  searchText.value = ''
  statusFilter.value = ALL_VALUE
  transportFilter.value = ALL_VALUE
  categoryFilter.value = ALL_VALUE
}

function toggleKpiStatus(next: string) {
  statusFilter.value = statusFilter.value === next ? ALL_VALUE : next
}

function statusDotClass(srv: McpServer): string {
  if (!srv.enabled) return 'bg-muted-foreground/40'
  if (srv.last_status === 'connected' || srv.last_status === 'ok') return 'bg-emerald-500'
  if (srv.last_status === 'error') return 'bg-destructive'
  return 'bg-amber-500'
}

function previewTools(srv: McpServer): McpToolInfo[] {
  const disabled = new Set(srv.disabled_tools ?? [])
  return (srv.cached_tools ?? []).filter((t) => !disabled.has(t.name)).slice(0, 3)
}

function openCreate() {
  editTarget.value = null
  formOpen.value = true
}

function openEdit(srv: McpServer) {
  editTarget.value = srv
  formOpen.value = true
}

function openDetail(srv: McpServer) {
  detailServer.value = srv
  detailOpen.value = true
}

function openPlayground(srv: McpServer, tool: McpToolInfo) {
  playgroundServer.value = srv
  playgroundTool.value = tool
  playgroundOpen.value = true
}

function goToRuntimeSettings() {
  router.push({ path: '/settings', query: { tab: 'runtime' } })
}

async function refreshAll() {
  await invalidateMcp()
  toast.success('已刷新连接器状态')
}

async function runBatchTest() {
  if (batchTesting.value) return
  batchTesting.value = true
  try {
    const res = await testAllMcpServers(false)
    await invalidateMcp()
    if (res.failed === 0) {
      toast.success(`批量巡检完成：${res.succeeded}/${res.total} 个服务连通正常`)
    } else {
      toast.warning(`批量巡检完成：${res.succeeded} 正常，${res.failed} 异常`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量巡检失败')
  } finally {
    batchTesting.value = false
  }
}

async function toggleEnabled(srv: McpServer, val: boolean) {
  try {
    await updateMcpServer(srv.id, { enabled: val })
    await invalidateMcp()
    toast.success(`${srv.name} 已${val ? '启用' : '停用'}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新失败')
  }
}

async function pingServer(srv: McpServer) {
  testingId.value = srv.id
  try {
    const res = await testMcpServer(srv.id)
    await invalidateMcp()
    if (res.ok) {
      toast.success(`${srv.name} 连通正常（${res.latency_ms ?? 0}ms · ${res.tools.length} 工具）`)
    } else {
      toast.error(`${srv.name} 探测失败：${res.error || '连接超时'}`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '探测失败')
  } finally {
    testingId.value = null
  }
}

async function handleSaved() {
  await invalidateMcp()
}

async function handleToolInvoked() {
  await invalidateMcp()
}

function askDelete(srv: McpServer) {
  deleteTarget.value = srv
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    const targetId = deleteTarget.value.id
    await deleteMcpServer(targetId)
    if (detailServer.value?.id === targetId) {
      detailOpen.value = false
      detailServer.value = null
    }
    deleteTarget.value = null
    await invalidateMcp()
    toast.success('已删除 MCP 连接器')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-5">
      <!-- Global disabled warning banner -->
      <div
        v-if="summary.enable_mcp_tools === false"
        class="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-900 dark:text-amber-200"
      >
        <div class="flex items-center gap-2">
          <AlertTriangle class="size-4 shrink-0" />
          <span
            >全局运行参数
            <code class="font-mono font-semibold">enable_mcp_tools</code>
            已关闭，当前所有智能体对话不会加载外部 MCP 工具。</span
          >
        </div>
        <Button
          variant="outline"
          size="xs"
          class="rounded-full bg-background/80"
          @click="goToRuntimeSettings"
        >
          <Settings2 class="size-3" />
          前往系统设置开启
        </Button>
      </div>

      <!-- Page Header -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">MCP 与连接器</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            统一治理外部 MCP 工具服务、能力目录、鉴权密钥、前缀冲突与调用观测
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            class="rounded-full px-3.5 text-xs"
            :disabled="batchTesting || servers.length === 0"
            @click="runBatchTest"
          >
            <Activity class="size-3.5" :class="batchTesting ? 'animate-pulse' : ''" />
            {{ batchTesting ? '巡检中…' : '批量巡检' }}
          </Button>
          <Button
            variant="outline"
            size="icon-sm"
            class="rounded-full"
            aria-label="刷新连接器"
            @click="refreshAll"
          >
            <RefreshCw class="size-3.5" />
          </Button>
          <Button size="sm" class="rounded-full px-4 text-xs" @click="openCreate">
            <Plus class="size-3.5" />
            新增连接器
          </Button>
        </div>
      </div>

      <!-- Clickable KPI Cards -->
      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-all hover:border-foreground/30"
          :class="
            statusFilter === 'connected'
              ? 'border-foreground ring-1 ring-foreground/20'
              : 'border-border'
          "
          @click="toggleKpiStatus('connected')"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span>在线连接器</span>
            <Plug class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
            {{ summary.connected_servers }}
            <span class="text-xs font-normal text-muted-foreground"
              >/ {{ summary.total_servers }}</span
            >
          </p>
          <p class="mt-1 text-[11px] text-muted-foreground">
            启用 {{ summary.enabled_servers }} · 停用 {{ summary.disabled_servers }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-all hover:border-foreground/30"
          :class="
            statusFilter === 'conflict'
              ? 'border-foreground ring-1 ring-foreground/20'
              : 'border-border'
          "
          @click="toggleKpiStatus('conflict')"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span>生效工具与冲突</span>
            <Wrench class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
            {{ summary.effective_tools }}
            <span
              v-if="summary.conflict_count > 0"
              class="ml-1.5 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-medium text-amber-700 dark:text-amber-300"
            >
              {{ summary.conflict_count }} 冲突
            </span>
          </p>
          <p class="mt-1 text-[11px] text-muted-foreground">
            资源 {{ summary.total_resources }} · 提示词 {{ summary.total_prompts }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-all hover:border-foreground/30"
          @click="resetFilters"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span>受控审批工具</span>
            <ShieldCheck class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
            {{ summary.hitl_protected_tools }}
          </p>
          <p class="mt-1 text-[11px] text-muted-foreground">
            {{ summary.hitl_enforced ? '空间 HITL 强校验已开启' : '空间 HITL 强校验未开启' }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border bg-card p-4 text-left transition-all hover:border-foreground/30"
          :class="
            statusFilter === 'error'
              ? 'border-foreground ring-1 ring-foreground/20'
              : 'border-border'
          "
          @click="toggleKpiStatus('error')"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span>7d 调用与异常</span>
            <Activity class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
            {{ summary.calls_7d }}
            <span
              v-if="summary.error_servers > 0"
              class="ml-1.5 rounded-full bg-destructive/15 px-2 py-0.5 text-[10.5px] font-medium text-destructive"
            >
              {{ summary.error_servers }} 异常服务
            </span>
          </p>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            30d 均耗时 {{ summary.avg_latency_ms }}ms · 错误 {{ summary.errors_30d }}
          </p>
        </button>
      </div>

      <!-- Filter Toolbar -->
      <div class="flex flex-wrap items-center gap-2.5">
        <div class="relative min-w-[200px] flex-1">
          <Search
            class="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            v-model="searchText"
            placeholder="搜索名称、地址、标签或工具名…"
            class="h-9 pl-8 text-xs"
          />
        </div>
        <Select v-model="statusFilter">
          <SelectTrigger class="h-9 w-32 text-xs">
            <SelectValue placeholder="状态" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem :value="ALL_VALUE" class="text-xs">全部状态</SelectItem>
            <SelectItem value="connected" class="text-xs">已连通</SelectItem>
            <SelectItem value="error" class="text-xs">连接异常</SelectItem>
            <SelectItem value="conflict" class="text-xs">存在冲突</SelectItem>
            <SelectItem value="disabled" class="text-xs">已停用</SelectItem>
          </SelectContent>
        </Select>
        <Select v-model="transportFilter">
          <SelectTrigger class="h-9 w-36 text-xs">
            <SelectValue placeholder="传输协议" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem :value="ALL_VALUE" class="text-xs">全部协议</SelectItem>
            <SelectItem value="streamable_http" class="text-xs">streamable_http</SelectItem>
            <SelectItem value="sse" class="text-xs">sse</SelectItem>
          </SelectContent>
        </Select>
        <Select v-model="categoryFilter">
          <SelectTrigger class="h-9 w-32 text-xs">
            <SelectValue placeholder="业务分类" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem :value="ALL_VALUE" class="text-xs">全部分类</SelectItem>
            <SelectItem v-for="c in MCP_CATEGORIES" :key="c.value" :value="c.value" class="text-xs">
              {{ c.label }}
            </SelectItem>
          </SelectContent>
        </Select>
        <Button
          v-if="hasActiveFilter"
          variant="ghost"
          size="sm"
          class="h-9 text-xs"
          @click="resetFilters"
        >
          重置
        </Button>
      </div>

      <!-- Connectors Grid -->
      <div v-if="filteredServers.length" class="grid gap-4 md:grid-cols-2">
        <div
          v-for="srv in filteredServers"
          :key="srv.id"
          class="flex flex-col rounded-2xl border border-border bg-card p-5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
        >
          <div class="flex items-start justify-between gap-3">
            <div class="flex min-w-0 items-start gap-3">
              <div
                class="flex size-9 shrink-0 items-center justify-center rounded-xl bg-surface-pill"
              >
                <Plug class="size-4" />
              </div>
              <div class="min-w-0">
                <div class="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    class="cursor-pointer truncate text-sm font-semibold hover:underline"
                    @click="openDetail(srv)"
                  >
                    {{ srv.name }}
                  </button>
                  <span class="size-2 shrink-0 rounded-full" :class="statusDotClass(srv)" />
                  <span
                    class="rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
                  >
                    {{ categoryLabel(srv.category) }}
                  </span>
                  <span
                    v-if="srv.tool_prefix"
                    class="rounded-full border border-border px-1.5 py-0.5 font-mono text-[9.5px]"
                  >
                    {{ srv.tool_prefix }}__
                  </span>
                </div>
                <p class="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">
                  {{ srv.transport }} · {{ srv.url }}
                </p>
                <p v-if="srv.description" class="mt-1 line-clamp-1 text-xs text-muted-foreground">
                  {{ srv.description }}
                </p>
              </div>
            </div>
            <Switch
              :model-value="srv.enabled"
              @update:model-value="(val) => toggleEnabled(srv, val)"
            />
          </div>

          <!-- Badges / Alerts -->
          <div class="mt-3 flex flex-wrap items-center gap-1.5 text-[10.5px]">
            <span class="rounded-full border border-border px-2 py-0.5 text-muted-foreground">
              {{ authTypeLabel(srv.auth_type) }}
            </span>
            <span
              v-if="srv.require_approval"
              class="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 font-medium text-amber-700 dark:text-amber-300"
            >
              <ShieldCheck class="size-3" />
              整服审批
            </span>
            <span
              v-if="srv.conflict_tools?.length"
              class="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 font-medium text-amber-700 dark:text-amber-300"
            >
              <AlertTriangle class="size-3" />
              {{ srv.conflict_tools.length }} 个重名工具
            </span>
            <span
              v-for="tag in (srv.tags ?? []).slice(0, 3)"
              :key="tag"
              class="rounded-full bg-surface-subtle px-2 py-0.5 text-muted-foreground"
            >
              #{{ tag }}
            </span>
          </div>

          <p
            v-if="srv.last_status === 'error' && srv.last_error"
            class="mt-2 line-clamp-2 rounded-lg bg-destructive/5 px-2.5 py-1.5 text-[11px] text-destructive"
          >
            {{ srv.last_error }}
          </p>

          <!-- Micro-stats -->
          <div
            class="mt-3 grid grid-cols-4 gap-2 rounded-xl bg-surface-subtle px-3 py-2 text-center text-[10.5px]"
          >
            <div>
              <p class="font-semibold text-foreground tabular-nums">
                {{ srv.effective_tool_count ?? srv.cached_tools?.length ?? 0 }}
              </p>
              <p class="text-muted-foreground">生效工具</p>
            </div>
            <div>
              <p class="font-semibold text-foreground tabular-nums">
                {{ (srv.resource_count ?? 0) + (srv.prompt_count ?? 0) }}
              </p>
              <p class="text-muted-foreground">资源/提示</p>
            </div>
            <div>
              <p class="font-semibold text-foreground tabular-nums">
                {{ srv.bound_agent_count ?? 0 }}
              </p>
              <p class="text-muted-foreground">绑定智能体</p>
            </div>
            <div>
              <p class="font-semibold text-foreground tabular-nums">{{ srv.calls_7d ?? 0 }}</p>
              <p class="text-muted-foreground">7d 调用</p>
            </div>
          </div>

          <!-- Top 3 Tools Preview -->
          <div class="mt-3 flex flex-1 flex-col gap-1.5">
            <div
              v-for="tool in previewTools(srv)"
              :key="tool.name"
              class="flex items-center justify-between gap-2 rounded-xl border border-border/60 bg-background px-2.5 py-1.5 text-[11px]"
            >
              <div class="min-w-0">
                <p class="truncate font-mono font-medium">
                  {{ effectiveToolName(tool.name, srv.tool_prefix) }}
                </p>
              </div>
              <Button
                variant="ghost"
                size="xs"
                class="h-6 shrink-0 gap-1 rounded-full px-2 text-[10.5px]"
                @click="openPlayground(srv, tool)"
              >
                <Play class="size-2.5" />
                试跑
              </Button>
            </div>
            <p
              v-if="previewTools(srv).length === 0"
              class="rounded-xl border border-dashed border-border/70 py-3.5 text-center text-[11px] text-muted-foreground"
            >
              {{
                (srv.cached_tools?.length ?? 0) > 0
                  ? '所有工具均已屏蔽'
                  : '尚未同步工具列表，点击下方「探测」获取'
              }}
            </p>
            <p
              v-else-if="(srv.effective_tool_count ?? srv.cached_tools?.length ?? 0) > 3"
              class="px-1 text-[10.5px] text-muted-foreground"
            >
              其余
              {{ (srv.effective_tool_count ?? srv.cached_tools?.length ?? 0) - 3 }}
              个工具请在「详情与试跑」中查看
            </p>
          </div>

          <!-- Footer Actions -->
          <div
            class="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-3 text-[11px] text-muted-foreground"
          >
            <span class="tabular-nums">
              {{ srv.latency_ms ?? 0 }}ms ·
              {{ formatRelativeTime(srv.last_checked_at || srv.updated_at) }}
            </span>
            <div class="flex items-center gap-1">
              <Button
                variant="ghost"
                size="xs"
                class="h-6 gap-1 text-[11px]"
                @click="openDetail(srv)"
              >
                <Eye class="size-3" />
                详情与试跑
              </Button>
              <Button
                variant="ghost"
                size="xs"
                class="h-6 gap-1 text-[11px]"
                @click="openEdit(srv)"
              >
                <Pencil class="size-3" />
                编辑
              </Button>
              <Button
                variant="ghost"
                size="xs"
                class="h-6 gap-1 text-[11px]"
                :disabled="testingId === srv.id"
                @click="pingServer(srv)"
              >
                <RefreshCw class="size-3" :class="testingId === srv.id ? 'animate-spin' : ''" />
                探测
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                class="text-muted-foreground hover:text-destructive"
                aria-label="删除连接器"
                @click="askDelete(srv)"
              >
                <Trash2 class="size-3.5" />
              </Button>
            </div>
          </div>
        </div>
      </div>

      <!-- Empty State -->
      <div
        v-else
        class="flex flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-card/50 px-6 py-16 text-center"
      >
        <div class="flex size-12 items-center justify-center rounded-2xl bg-surface-pill">
          <Plug class="size-5 text-muted-foreground" />
        </div>
        <h2 class="mt-4 text-sm font-semibold">
          {{ hasActiveFilter ? '没有匹配的连接器' : '尚未接入 MCP 连接器' }}
        </h2>
        <p class="mt-1 max-w-sm text-xs text-muted-foreground">
          {{
            hasActiveFilter
              ? '请调整搜索关键词或筛选条件后重试。'
              : '接入 Streamable HTTP 或 SSE 协议的 MCP 服务，为企业智能体扩展安全的外部工具能力。'
          }}
        </p>
        <div class="mt-4 flex items-center gap-2">
          <Button
            v-if="hasActiveFilter"
            variant="outline"
            size="sm"
            class="rounded-full"
            @click="resetFilters"
          >
            清除筛选
          </Button>
          <Button size="sm" class="rounded-full px-4" @click="openCreate">
            <Plus class="size-3.5" />
            新增连接器
          </Button>
        </div>
      </div>
    </div>

    <McpServerFormDialog v-model:open="formOpen" :server="editTarget" @saved="handleSaved" />

    <McpServerDetailSheet
      v-model:open="detailOpen"
      :server-id="detailServer?.id ?? null"
      :initial-server="detailServer"
      @edit="openEdit"
      @delete="askDelete"
      @playground="openPlayground"
    />

    <McpToolPlaygroundDialog
      v-model:open="playgroundOpen"
      :server="playgroundServer"
      :tool="playgroundTool"
      @invoked="handleToolInvoked"
    />

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除 MCP 连接器"
      :message="`确定删除「${deleteTarget?.name || ''}」？关联的智能体将不再加载其工具。`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
