<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  AlertTriangle,
  Bot,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileCode2,
  Lock,
  MessageSquareText,
  Pencil,
  Play,
  Plug,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from '@lucide/vue'
import { testMcpServer, updateMcpServer } from '@/api/mcp'
import { useInvalidateMcpServers, useMcpServerDetailQuery } from '@/queries/mcp'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import type { McpServer, McpToolInfo } from '@/types'
import { authTypeLabel, categoryLabel, effectiveToolName, formatMcpAuditAction } from './mcpMeta'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

interface Props {
  open: boolean
  serverId: string | null
  initialServer?: McpServer | null
}

const props = withDefaults(defineProps<Props>(), {
  initialServer: null,
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  edit: [srv: McpServer]
  delete: [srv: McpServer]
  playground: [srv: McpServer, tool: McpToolInfo]
}>()

const router = useRouter()
const invalidateMcp = useInvalidateMcpServers()
const detailQuery = useMcpServerDetailQuery(
  computed(() => props.serverId),
  computed(() => props.open && Boolean(props.serverId)),
)

const probing = ref(false)
const updatingTool = ref<string | null>(null)
const expandedSchemas = ref<Record<string, boolean>>({})

const server = computed(() => detailQuery.data.value?.server ?? props.initialServer ?? null)
const detail = computed(() => detailQuery.data.value ?? null)
const disabledSet = computed(() => new Set(server.value?.disabled_tools ?? []))
const hitlSet = computed(() => new Set(server.value?.hitl_tools ?? []))
const conflictSet = computed(() => new Set(server.value?.conflict_tools ?? []))

const statusClass = computed(() => {
  const srv = server.value
  if (!srv || !srv.enabled) return 'bg-muted-foreground/40'
  if (srv.last_status === 'connected' || srv.last_status === 'ok') return 'bg-emerald-500'
  if (srv.last_status === 'error') return 'bg-destructive'
  return 'bg-amber-500'
})

const statusLabel = computed(() => {
  const srv = server.value
  if (!srv) return '未知'
  if (!srv.enabled) return '已停用'
  if (srv.last_status === 'connected' || srv.last_status === 'ok') return '已连通'
  if (srv.last_status === 'error') return '连接异常'
  return '待探测'
})

function toggleSchema(toolName: string) {
  expandedSchemas.value = {
    ...expandedSchemas.value,
    [toolName]: !expandedSchemas.value[toolName],
  }
}

function schemaText(tool: McpToolInfo): string {
  if (!tool.input_schema || Object.keys(tool.input_schema).length === 0) return '{}'
  return JSON.stringify(tool.input_schema, null, 2)
}

async function runProbe() {
  if (!server.value || probing.value) return
  probing.value = true
  try {
    const res = await testMcpServer(server.value.id)
    await invalidateMcp()
    if (res.ok) {
      toast.success(
        `已同步：${res.tools.length} 工具 / ${res.resources?.length ?? 0} 资源 / ${res.prompts?.length ?? 0} 提示词`,
      )
    } else {
      toast.error(`探测失败：${res.error || '连接超时'}`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '探测失败')
  } finally {
    probing.value = false
  }
}

async function toggleToolDisabled(toolName: string, enableVal: boolean) {
  if (!server.value) return
  updatingTool.value = `disable:${toolName}`
  const next = new Set(server.value.disabled_tools ?? [])
  if (enableVal) next.delete(toolName)
  else next.add(toolName)
  try {
    await updateMcpServer(server.value.id, { disabled_tools: Array.from(next) })
    await invalidateMcp()
    toast.success(`工具 ${toolName} 已${enableVal ? '启用' : '屏蔽'}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新工具启用状态失败')
  } finally {
    updatingTool.value = null
  }
}

async function toggleToolHitl(toolName: string, val: boolean) {
  if (!server.value || server.value.require_approval) return
  updatingTool.value = `hitl:${toolName}`
  const next = new Set(server.value.hitl_tools ?? [])
  if (val) next.add(toolName)
  else next.delete(toolName)
  try {
    await updateMcpServer(server.value.id, { hitl_tools: Array.from(next) })
    await invalidateMcp()
    toast.success(`工具 ${toolName} 人工审批已${val ? '开启' : '关闭'}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新审批规则失败')
  } finally {
    updatingTool.value = null
  }
}

async function toggleServerApproval(val: boolean) {
  if (!server.value) return
  try {
    await updateMcpServer(server.value.id, { require_approval: val })
    await invalidateMcp()
    toast.success(val ? '已开启整服强制人工审批' : '已切换为按工具精细审批')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新失败')
  }
}

function openPlayground(tool: McpToolInfo) {
  if (!server.value) return
  emit('playground', server.value, tool)
}

function handleEdit() {
  if (!server.value) return
  emit('edit', server.value)
}

function handleDelete() {
  if (!server.value) return
  emit('delete', server.value)
}

function goToAgents() {
  emit('update:open', false)
  router.push('/agents')
}

function goToLogs(traceId?: string) {
  emit('update:open', false)
  if (traceId) {
    router.push({ path: '/logs', query: { tab: 'traces', q: traceId } })
  } else {
    router.push({ path: '/logs', query: { tab: 'traces' } })
  }
}
</script>

<template>
  <Sheet :open="open" @update:open="(val) => emit('update:open', val)">
    <SheetContent class="flex w-[92vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-2xl">
      <div class="border-b border-border px-6 py-5">
        <SheetHeader class="space-y-2 text-left">
          <div class="flex flex-wrap items-start justify-between gap-3 pr-6">
            <div class="flex min-w-0 items-start gap-3">
              <div
                class="flex size-10 shrink-0 items-center justify-center rounded-xl bg-surface-pill"
              >
                <Plug class="size-4.5" />
              </div>
              <div class="min-w-0">
                <div class="flex flex-wrap items-center gap-2">
                  <SheetTitle class="truncate text-base">{{
                    server?.name || '连接器详情'
                  }}</SheetTitle>
                  <span
                    class="inline-flex items-center gap-1.5 rounded-full border border-border px-2 py-0.5 text-[10.5px]"
                  >
                    <span class="size-1.5 rounded-full" :class="statusClass" />
                    {{ statusLabel }}
                  </span>
                  <span
                    v-if="server?.tool_prefix"
                    class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10px]"
                  >
                    prefix: {{ server.tool_prefix }}
                  </span>
                </div>
                <SheetDescription class="mt-0.5 truncate font-mono text-[11px]">
                  {{ server?.transport }} · {{ server?.url }}
                </SheetDescription>
              </div>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2 pt-1">
            <Button
              variant="outline"
              size="xs"
              class="rounded-full"
              :disabled="probing"
              @click="runProbe"
            >
              <RefreshCw class="size-3" :class="probing ? 'animate-spin' : ''" />
              重新探测能力
            </Button>
            <Button variant="outline" size="xs" class="rounded-full" @click="handleEdit">
              <Pencil class="size-3" />
              编辑配置
            </Button>
            <Button
              variant="ghost"
              size="xs"
              class="rounded-full text-muted-foreground hover:text-destructive"
              @click="handleDelete"
            >
              <Trash2 class="size-3" />
              删除
            </Button>
          </div>
        </SheetHeader>

        <div
          v-if="detail?.conflicts?.length"
          class="mt-3 flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-200"
        >
          <AlertTriangle class="mt-0.5 size-3.5 shrink-0" />
          <div>
            检测到 {{ detail.conflicts.length }} 个工具名与其他已启用连接器冲突：
            <span class="font-mono font-medium">
              {{ detail.conflicts.map((c) => c.tool_name).join(', ') }}
            </span>
            。建议设置工具前缀或屏蔽重复工具。
          </div>
        </div>
      </div>

      <div v-if="server" class="flex-1 overflow-y-auto px-6 py-4">
        <Tabs default-value="tools" class="space-y-4">
          <TabsList class="grid w-full grid-cols-4">
            <TabsTrigger value="tools" class="text-[11px]">
              工具目录 ({{ server.cached_tools?.length ?? 0 }})
            </TabsTrigger>
            <TabsTrigger value="caps" class="text-[11px]">
              资源/提示词 ({{
                (server.cached_resources?.length ?? 0) + (server.cached_prompts?.length ?? 0)
              }})
            </TabsTrigger>
            <TabsTrigger value="obs" class="text-[11px]">调用观测</TabsTrigger>
            <TabsTrigger value="sec" class="text-[11px]">连接与安全</TabsTrigger>
          </TabsList>

          <!-- Tab 1: Tools Directory -->
          <TabsContent value="tools" class="space-y-3">
            <div
              v-if="server.require_approval"
              class="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-200"
            >
              <Lock class="mt-0.5 size-3.5 shrink-0" />
              <span
                >当前连接器已启用「整服强制人工审批」，以下单工具 HITL
                开关均已被强制锁定为开启。</span
              >
            </div>

            <div
              v-for="tool in server.cached_tools"
              :key="tool.name"
              class="rounded-2xl border border-border bg-card p-3.5 transition-colors"
              :class="disabledSet.has(tool.name) ? 'opacity-65' : ''"
            >
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div class="min-w-0 flex-1">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <span class="font-mono text-xs font-semibold">
                      {{ effectiveToolName(tool.name, server.tool_prefix) }}
                    </span>
                    <span
                      v-if="server.tool_prefix"
                      class="rounded bg-surface-pill px-1.5 py-0.5 font-mono text-[9.5px] text-muted-foreground"
                    >
                      原名: {{ tool.name }}
                    </span>
                    <span
                      v-if="conflictSet.has(effectiveToolName(tool.name, server.tool_prefix))"
                      class="rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[9.5px] font-medium text-amber-700 dark:text-amber-300"
                    >
                      重名冲突
                    </span>
                    <span
                      v-if="tool.annotations?.readOnlyHint"
                      class="rounded-full bg-surface-pill px-1.5 py-0.5 text-[9.5px] text-muted-foreground"
                    >
                      只读
                    </span>
                    <span
                      v-if="tool.annotations?.destructiveHint"
                      class="rounded-full bg-destructive/15 px-1.5 py-0.5 text-[9.5px] text-destructive"
                    >
                      破坏性
                    </span>
                  </div>
                  <p class="mt-1 text-[11px] text-muted-foreground">
                    {{ tool.description || '外部 MCP 工具' }}
                  </p>
                </div>

                <Button
                  variant="outline"
                  size="xs"
                  class="h-7 shrink-0 gap-1 rounded-full px-2.5 text-[11px]"
                  @click="openPlayground(tool)"
                >
                  <Play class="size-3" />
                  在线试跑
                </Button>
              </div>

              <div
                class="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5"
              >
                <button
                  type="button"
                  class="inline-flex cursor-pointer items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                  @click="toggleSchema(tool.name)"
                >
                  <ChevronDown v-if="expandedSchemas[tool.name]" class="size-3.5" />
                  <ChevronRight v-else class="size-3.5" />
                  入参 Schema
                </button>

                <div class="flex flex-wrap items-center gap-4 text-[11px]">
                  <label
                    class="flex items-center gap-1.5 text-muted-foreground"
                    :class="server.require_approval ? 'cursor-not-allowed' : ''"
                  >
                    <ShieldCheck class="size-3.5" />
                    <span>{{ server.require_approval ? '审批(整服锁定)' : '人工审批' }}</span>
                    <Switch
                      :model-value="server.require_approval || hitlSet.has(tool.name)"
                      :disabled="server.require_approval || updatingTool === `hitl:${tool.name}`"
                      @update:model-value="(val) => toggleToolHitl(tool.name, val)"
                    />
                  </label>
                  <label class="flex items-center gap-1.5">
                    <span>{{ disabledSet.has(tool.name) ? '已屏蔽' : '已启用' }}</span>
                    <Switch
                      :model-value="!disabledSet.has(tool.name)"
                      :disabled="updatingTool === `disable:${tool.name}`"
                      @update:model-value="(val) => toggleToolDisabled(tool.name, val)"
                    />
                  </label>
                </div>
              </div>

              <pre
                v-if="expandedSchemas[tool.name]"
                class="mt-2 max-h-48 overflow-auto rounded-xl bg-surface-subtle p-2.5 font-mono text-[10.5px] leading-relaxed"
                >{{ schemaText(tool) }}</pre>
            </div>

            <div
              v-if="!server.cached_tools?.length"
              class="rounded-2xl border border-dashed border-border py-10 text-center text-xs text-muted-foreground"
            >
              尚未发现任何工具，请点击顶部「重新探测能力」。
            </div>
          </TabsContent>

          <!-- Tab 2: Resources & Prompts -->
          <TabsContent value="caps" class="space-y-4">
            <div class="space-y-2">
              <h3 class="flex items-center gap-1.5 text-xs font-semibold">
                <FileCode2 class="size-3.5" />
                Resources ({{ server.cached_resources?.length ?? 0 }})
              </h3>
              <div
                v-for="res in server.cached_resources ?? []"
                :key="res.uri"
                class="rounded-xl border border-border bg-surface-subtle p-3 text-xs"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="font-medium">{{ res.name || res.uri }}</span>
                  <span
                    v-if="res.mime_type"
                    class="rounded bg-background px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                  >
                    {{ res.mime_type }}
                  </span>
                </div>
                <p class="mt-0.5 truncate font-mono text-[10.5px] text-muted-foreground">
                  {{ res.uri }}
                </p>
                <p v-if="res.description" class="mt-1 text-[11px] text-muted-foreground">
                  {{ res.description }}
                </p>
              </div>
              <p
                v-if="!server.cached_resources?.length"
                class="rounded-xl border border-dashed border-border/70 py-5 text-center text-[11px] text-muted-foreground"
              >
                该服务未声明 MCP Resources
              </p>
            </div>

            <div class="space-y-2">
              <h3 class="flex items-center gap-1.5 text-xs font-semibold">
                <MessageSquareText class="size-3.5" />
                Prompts ({{ server.cached_prompts?.length ?? 0 }})
              </h3>
              <div
                v-for="pr in server.cached_prompts ?? []"
                :key="pr.name"
                class="rounded-xl border border-border bg-surface-subtle p-3 text-xs"
              >
                <p class="font-mono font-medium">{{ pr.name }}</p>
                <p v-if="pr.description" class="mt-0.5 text-[11px] text-muted-foreground">
                  {{ pr.description }}
                </p>
                <div v-if="pr.arguments?.length" class="mt-2 flex flex-wrap gap-1.5">
                  <span
                    v-for="arg in pr.arguments"
                    :key="arg.name"
                    class="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px]"
                  >
                    {{ arg.name }}{{ arg.required ? '*' : '' }}
                  </span>
                </div>
              </div>
              <p
                v-if="!server.cached_prompts?.length"
                class="rounded-xl border border-dashed border-border/70 py-5 text-center text-[11px] text-muted-foreground"
              >
                该服务未声明 MCP Prompts
              </p>
            </div>
          </TabsContent>

          <!-- Tab 3: Telemetry & Bound Agents -->
          <TabsContent value="obs" class="space-y-4">
            <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[10.5px] text-muted-foreground">7d 调用</p>
                <p class="mt-1 text-lg font-semibold tabular-nums">
                  {{ detail?.stats.calls_7d ?? server.calls_7d ?? 0 }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[10.5px] text-muted-foreground">30d 调用</p>
                <p class="mt-1 text-lg font-semibold tabular-nums">
                  {{ detail?.stats.calls_30d ?? 0 }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[10.5px] text-muted-foreground">成功率</p>
                <p class="mt-1 text-lg font-semibold tabular-nums">
                  {{ detail?.stats.success_rate ?? 100 }}%
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[10.5px] text-muted-foreground">平均耗时</p>
                <p class="mt-1 text-lg font-semibold tabular-nums">
                  {{ detail?.stats.avg_latency_ms ?? 0 }}ms
                </p>
              </div>
            </div>

            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <h3 class="flex items-center gap-1.5 text-xs font-semibold">
                  <Bot class="size-3.5" />
                  关联智能体 ({{ detail?.bound_agents.length ?? 0 }})
                </h3>
                <Button variant="ghost" size="xs" class="h-6 gap-1 text-[11px]" @click="goToAgents">
                  前往编排
                  <ExternalLink class="size-3" />
                </Button>
              </div>
              <div v-if="detail?.bound_agents.length" class="flex flex-wrap gap-2">
                <button
                  v-for="ag in detail.bound_agents"
                  :key="ag.id"
                  type="button"
                  class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-3 py-1 text-xs hover:bg-accent"
                  @click="goToAgents"
                >
                  <span>{{ ag.name }}</span>
                  <span
                    v-if="ag.is_default"
                    class="rounded bg-foreground px-1 text-[9px] text-background"
                    >默认</span
                  >
                </button>
              </div>
              <p v-else class="text-[11px] text-muted-foreground">
                暂无智能体显式绑定该连接器或引用其工具（未指定连接器的智能体默认可使用全部已启用连接器）。
              </p>
            </div>

            <div v-if="detail?.top_tools.length" class="space-y-2">
              <h3 class="text-xs font-semibold">热门工具（30d）</h3>
              <div class="space-y-1.5">
                <div
                  v-for="item in detail.top_tools"
                  :key="item.name"
                  class="flex items-center justify-between rounded-xl border border-border/70 px-3 py-2 text-xs"
                >
                  <span class="truncate font-mono">{{ item.name }}</span>
                  <div
                    class="flex shrink-0 items-center gap-3 text-[11px] text-muted-foreground tabular-nums"
                  >
                    <span>{{ item.calls }} 次</span>
                    <span v-if="item.errors > 0" class="text-destructive"
                      >{{ item.errors }} 错</span
                    >
                    <span>{{ item.avg_latency_ms }}ms</span>
                  </div>
                </div>
              </div>
            </div>

            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <h3 class="flex items-center gap-1.5 text-xs font-semibold">
                  <Activity class="size-3.5" />
                  近期调用记录
                </h3>
                <Button variant="ghost" size="xs" class="h-6 gap-1 text-[11px]" @click="goToLogs()">
                  查看全部追踪
                  <ExternalLink class="size-3" />
                </Button>
              </div>
              <div v-if="detail?.recent_calls.length" class="space-y-1.5">
                <button
                  v-for="call in detail.recent_calls"
                  :key="`${call.trace_id}-${call.timestamp}-${call.tool_name}`"
                  type="button"
                  class="flex w-full cursor-pointer items-center justify-between gap-2 rounded-xl border border-border/70 px-3 py-2 text-left text-xs hover:bg-surface-subtle"
                  @click="goToLogs(call.trace_id)"
                >
                  <div class="min-w-0 flex-1">
                    <div class="flex items-center gap-1.5">
                      <span
                        class="size-1.5 rounded-full"
                        :class="call.status === 'ok' ? 'bg-emerald-500' : 'bg-destructive'"
                      />
                      <span class="truncate font-mono font-medium">{{ call.tool_name }}</span>
                      <span class="text-[10.5px] text-muted-foreground"
                        >· {{ call.username || 'system' }}</span
                      >
                    </div>
                    <p
                      v-if="call.query_preview"
                      class="mt-0.5 truncate text-[10.5px] text-muted-foreground"
                    >
                      {{ call.query_preview }}
                    </p>
                  </div>
                  <div class="shrink-0 text-right text-[10.5px] text-muted-foreground tabular-nums">
                    <p>{{ call.duration_ms }}ms</p>
                    <p>{{ formatRelativeTime(call.timestamp) }}</p>
                  </div>
                </button>
              </div>
              <p
                v-else
                class="rounded-xl border border-dashed border-border/70 py-5 text-center text-[11px] text-muted-foreground"
              >
                近 30 天暂无调用记录
              </p>
            </div>
          </TabsContent>

          <!-- Tab 4: Connection & Security -->
          <TabsContent value="sec" class="space-y-4">
            <div
              class="grid gap-3 rounded-2xl border border-border bg-surface-subtle p-4 text-xs sm:grid-cols-2"
            >
              <div>
                <p class="text-[10.5px] text-muted-foreground">业务分类</p>
                <p class="mt-0.5 font-medium">{{ categoryLabel(server.category) }}</p>
              </div>
              <div>
                <p class="text-[10.5px] text-muted-foreground">鉴权方式</p>
                <p class="mt-0.5 font-medium">{{ authTypeLabel(server.auth_type) }}</p>
              </div>
              <div>
                <p class="text-[10.5px] text-muted-foreground">超时阈值</p>
                <p class="mt-0.5 font-mono tabular-nums">{{ server.timeout_seconds }}s</p>
              </div>
              <div>
                <p class="text-[10.5px] text-muted-foreground">最近探测耗时</p>
                <p class="mt-0.5 font-mono tabular-nums">{{ server.latency_ms ?? 0 }}ms</p>
              </div>
              <div v-if="server.server_info?.name || server.server_info?.version">
                <p class="text-[10.5px] text-muted-foreground">服务端信息</p>
                <p class="mt-0.5 font-mono">
                  {{ server.server_info?.name || 'MCP' }} {{ server.server_info?.version || '' }}
                </p>
              </div>
              <div v-if="server.server_info?.protocol_version">
                <p class="text-[10.5px] text-muted-foreground">协议版本</p>
                <p class="mt-0.5 font-mono">{{ server.server_info.protocol_version }}</p>
              </div>
            </div>

            <div
              class="flex items-center justify-between rounded-2xl border border-border px-4 py-3 text-xs"
            >
              <div class="pr-3">
                <p class="font-medium">整服强制人工审批</p>
                <p class="mt-0.5 text-[11px] text-muted-foreground">
                  开启后所有工具执行前均触发 HITL 确认；关闭后可在「工具目录」逐项控制
                </p>
              </div>
              <Switch
                :model-value="server.require_approval"
                @update:model-value="toggleServerApproval"
              />
            </div>

            <div class="space-y-2">
              <h3 class="text-xs font-semibold">脱敏请求头（Fernet 加密保存）</h3>
              <div
                v-if="Object.keys(server.headers_masked || {}).length"
                class="space-y-1.5 rounded-xl border border-border bg-surface-subtle p-3 font-mono text-[11px]"
              >
                <div
                  v-for="(val, key) in server.headers_masked"
                  :key="key"
                  class="flex items-center justify-between gap-2"
                >
                  <span class="font-medium">{{ key }}</span>
                  <span class="truncate text-muted-foreground">{{ val }}</span>
                </div>
              </div>
              <p v-else class="text-[11px] text-muted-foreground">未配置自定义请求头</p>
            </div>

            <div class="space-y-2">
              <h3 class="text-xs font-semibold">最近审计事件</h3>
              <div v-if="detail?.recent_audits.length" class="space-y-1.5">
                <div
                  v-for="aud in detail.recent_audits"
                  :key="aud.id"
                  class="flex items-center justify-between gap-2 rounded-xl border border-border/70 px-3 py-2 text-xs"
                >
                  <div class="min-w-0">
                    <span class="font-medium">{{ formatMcpAuditAction(aud.action) }}</span>
                    <span class="ml-1.5 text-[11px] text-muted-foreground">{{ aud.username }}</span>
                  </div>
                  <span class="shrink-0 font-mono text-[10.5px] text-muted-foreground">
                    {{ formatDateTime(aud.created_at) }}
                  </span>
                </div>
              </div>
              <p v-else class="text-[11px] text-muted-foreground">暂无审计记录</p>
            </div>
          </TabsContent>
        </Tabs>
      </div>
    </SheetContent>
  </Sheet>
</template>
