<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import {
  CheckCircle2,
  Loader2,
  Pencil,
  Plug,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
  Wrench,
  X,
} from '@lucide/vue'
import { createMcpServer, deleteMcpServer, testMcpServer, updateMcpServer } from '@/api/mcp'
import { useInvalidateMcpServers, useMcpServersQuery } from '@/queries/mcp'
import { formatDateTime } from '@/utils/format'
import type { McpServer, McpToolInfo } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface HeaderRow {
  key: string
  value: string
}

const serversQuery = useMcpServersQuery(true)
const invalidateServers = useInvalidateMcpServers()
const servers = computed(() => serversQuery.data.value ?? [])

const dialogOpen = ref(false)
const editingServer = ref<McpServer | null>(null)
const formName = ref('')
const formDesc = ref('')
const formTransport = ref<'streamable_http' | 'sse'>('streamable_http')
const formUrl = ref('')
const formTimeout = ref(30)
const formEnabled = ref(true)
const formRequireApproval = ref(false)
const formHeaders = ref<HeaderRow[]>([])
const saving = ref(false)
const formError = ref('')

const testingId = ref<string | null>(null)
const togglingId = ref<string | null>(null)
const confirmDeleteTarget = ref<McpServer | null>(null)
const deleting = ref(false)
const toolsDialogTarget = ref<McpServer | null>(null)

function openCreate() {
  editingServer.value = null
  formName.value = ''
  formDesc.value = ''
  formTransport.value = 'streamable_http'
  formUrl.value = ''
  formTimeout.value = 30
  formEnabled.value = true
  formRequireApproval.value = false
  formHeaders.value = []
  formError.value = ''
  dialogOpen.value = true
}

function openEdit(srv: McpServer) {
  editingServer.value = srv
  formName.value = srv.name
  formDesc.value = srv.description || ''
  formTransport.value = srv.transport === 'sse' ? 'sse' : 'streamable_http'
  formUrl.value = srv.url
  formTimeout.value = srv.timeout_seconds || 30
  formEnabled.value = Boolean(srv.enabled)
  formRequireApproval.value = Boolean(srv.require_approval)
  formHeaders.value = Object.entries(srv.headers_masked || {}).map(([key, value]) => ({
    key,
    value,
  }))
  formError.value = ''
  dialogOpen.value = true
}

function addHeaderRow() {
  formHeaders.value = [...formHeaders.value, { key: '', value: '' }]
}

function removeHeaderRow(idx: number) {
  formHeaders.value = formHeaders.value.filter((_, i) => i !== idx)
}

function statusMeta(status: string): { label: string; dot: string; className: string } {
  if (status === 'ok' || status === 'connected') {
    return {
      label: '正常',
      dot: 'bg-emerald-500',
      className: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
    }
  }
  if (status === 'error' || status === 'failed') {
    return {
      label: '异常',
      dot: 'bg-red-500',
      className: 'border-destructive/40 bg-destructive/10 text-destructive',
    }
  }
  return {
    label: '未检测',
    dot: 'bg-muted-foreground/40',
    className: 'border-border bg-muted text-muted-foreground',
  }
}

async function saveServer() {
  const name = formName.value.trim()
  const url = formUrl.value.trim()
  if (!name) {
    formError.value = '请输入服务名称'
    return
  }
  if (!url) {
    formError.value = '请输入服务 URL'
    return
  }

  const headers: Record<string, string> = {}
  for (const row of formHeaders.value) {
    const k = row.key.trim()
    if (!k) continue
    headers[k] = row.value
  }

  const payload = {
    name,
    description: formDesc.value.trim(),
    transport: formTransport.value,
    url,
    headers,
    enabled: formEnabled.value,
    require_approval: formRequireApproval.value,
    timeout_seconds: Math.max(5, Math.min(180, Number(formTimeout.value) || 30)),
  }

  saving.value = true
  formError.value = ''
  try {
    if (editingServer.value) {
      await updateMcpServer(editingServer.value.id, payload)
      toast.success('MCP 服务已更新')
    } else {
      await createMcpServer(payload)
      toast.success('MCP 服务已添加')
    }
    dialogOpen.value = false
    await invalidateServers()
  } catch (err) {
    formError.value = err instanceof Error ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function handleToggleEnabled(srv: McpServer, nextEnabled: boolean) {
  togglingId.value = srv.id
  try {
    await updateMcpServer(srv.id, { enabled: nextEnabled })
    toast.success(nextEnabled ? `已启用「${srv.name}」` : `已停用「${srv.name}」`)
    await invalidateServers()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '状态切换失败')
  } finally {
    togglingId.value = null
  }
}

async function handleTest(srv: McpServer) {
  testingId.value = srv.id
  try {
    const res = await testMcpServer(srv.id)
    if (res.ok) {
      toast.success(`连接成功，发现 ${res.tools?.length || 0} 个工具`)
    } else {
      toast.error(`连接失败：${res.error || '未知错误'}`)
    }
    await invalidateServers()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '测试连接失败')
  } finally {
    testingId.value = null
  }
}

async function executeDelete() {
  const target = confirmDeleteTarget.value
  if (!target) return
  deleting.value = true
  try {
    await deleteMcpServer(target.id)
    toast.success(`已删除「${target.name}」`)
    confirmDeleteTarget.value = null
    await invalidateServers()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}

const activeTools = computed<McpToolInfo[]>(() => toolsDialogTarget.value?.cached_tools ?? [])
</script>

<template>
  <div class="mx-auto max-w-6xl space-y-5 px-4 py-5 md:px-8 md:py-6">
    <div class="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
      <div>
        <h1 class="text-xl font-bold tracking-tight md:text-2xl">MCP 工具服务</h1>
        <p class="mt-0.5 text-sm text-muted-foreground">
          接入外部 Model Context Protocol 服务，为 Agent 提供可扩展工具能力与 HITL 审批控制
        </p>
      </div>
      <div class="flex items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          :disabled="serversQuery.isLoading.value"
          @click="serversQuery.refetch()"
        >
          <RefreshCw class="size-3.5" :class="serversQuery.isLoading.value ? 'animate-spin' : ''" />
          刷新
        </Button>
        <Button size="sm" @click="openCreate">
          <Plus class="size-4" />
          新增 MCP 服务
        </Button>
      </div>
    </div>

    <Card class="gap-0 overflow-hidden py-0 shadow-xs">
      <div v-if="serversQuery.isPending.value && servers.length === 0" class="space-y-3 p-5">
        <Skeleton v-for="i in 3" :key="i" class="h-12 w-full" />
      </div>

      <CardContent v-else-if="servers.length === 0" class="p-12 text-center">
        <Plug class="mx-auto mb-3 size-8 text-muted-foreground/40" />
        <p class="text-sm font-medium text-foreground">暂未接入 MCP 服务</p>
        <p class="mt-1 text-xs text-muted-foreground">
          点击右上角「新增 MCP 服务」接入 Streamable HTTP 或 SSE 协议的工具服务
        </p>
      </CardContent>

      <template v-else>
        <!-- Desktop table -->
        <div class="hidden overflow-x-auto sm:block">
          <Table>
            <TableHeader>
              <TableRow class="bg-muted/40 hover:bg-muted/40">
                <TableHead class="pl-5">服务</TableHead>
                <TableHead>协议 / 地址</TableHead>
                <TableHead>状态</TableHead>
                <TableHead>工具</TableHead>
                <TableHead>启用</TableHead>
                <TableHead class="pr-5 text-right">操作</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow v-for="srv in servers" :key="srv.id">
                <TableCell class="py-3 pl-5">
                  <div class="space-y-0.5">
                    <div class="flex items-center gap-2">
                      <span class="text-sm font-medium text-foreground">{{ srv.name }}</span>
                      <Badge
                        v-if="srv.require_approval"
                        variant="outline"
                        class="border-amber-500/40 bg-amber-500/10 px-1.5 py-0 text-[10px] text-amber-700 dark:text-amber-400"
                      >
                        <ShieldAlert class="mr-0.5 size-2.5" />
                        HITL 审批
                      </Badge>
                    </div>
                    <p
                      v-if="srv.description"
                      class="max-w-[260px] truncate text-xs text-muted-foreground"
                    >
                      {{ srv.description }}
                    </p>
                  </div>
                </TableCell>
                <TableCell class="py-3">
                  <div class="space-y-1">
                    <Badge variant="secondary" class="text-[10px]">
                      {{ srv.transport === 'sse' ? 'SSE' : 'Streamable HTTP' }}
                    </Badge>
                    <p class="max-w-[240px] truncate font-mono text-[11px] text-muted-foreground">
                      {{ srv.url }}
                    </p>
                  </div>
                </TableCell>
                <TableCell class="py-3">
                  <Tooltip v-if="srv.last_error">
                    <TooltipTrigger as-child>
                      <Badge
                        variant="outline"
                        class="gap-1.5 text-[10px]"
                        :class="statusMeta(srv.last_status).className"
                      >
                        <span
                          class="size-1.5 rounded-full"
                          :class="statusMeta(srv.last_status).dot"
                        />
                        {{ statusMeta(srv.last_status).label }}
                      </Badge>
                    </TooltipTrigger>
                    <TooltipContent side="top" class="max-w-xs text-xs">
                      {{ srv.last_error }}
                    </TooltipContent>
                  </Tooltip>
                  <Badge
                    v-else
                    variant="outline"
                    class="gap-1.5 text-[10px]"
                    :class="statusMeta(srv.last_status).className"
                  >
                    <span class="size-1.5 rounded-full" :class="statusMeta(srv.last_status).dot" />
                    {{ statusMeta(srv.last_status).label }}
                  </Badge>
                  <p v-if="srv.last_checked_at" class="mt-0.5 text-[10px] text-muted-foreground/70">
                    {{ formatDateTime(srv.last_checked_at) }}
                  </p>
                </TableCell>
                <TableCell class="py-3">
                  <button
                    type="button"
                    class="inline-flex cursor-pointer items-center gap-1 rounded-md border border-border px-2 py-0.5 text-xs font-medium transition-colors hover:bg-accent"
                    @click="toolsDialogTarget = srv"
                  >
                    <Wrench class="size-3 text-muted-foreground" />
                    <span class="tabular-nums">{{ srv.cached_tools?.length || 0 }}</span>
                  </button>
                </TableCell>
                <TableCell class="py-3">
                  <Switch
                    :model-value="Boolean(srv.enabled)"
                    :disabled="togglingId === srv.id"
                    @update:model-value="(v) => handleToggleEnabled(srv, Boolean(v))"
                  />
                </TableCell>
                <TableCell class="py-3 pr-5 text-right">
                  <div class="inline-flex items-center justify-end gap-0.5">
                    <Button
                      variant="ghost"
                      size="xs"
                      :disabled="testingId === srv.id"
                      @click="handleTest(srv)"
                    >
                      <Loader2 v-if="testingId === srv.id" class="size-3.5 animate-spin" />
                      <CheckCircle2 v-else class="size-3.5" />
                      测试连接
                    </Button>
                    <Button variant="ghost" size="xs" @click="openEdit(srv)">
                      <Pencil class="size-3.5" />
                      编辑
                    </Button>
                    <Button
                      variant="ghost"
                      size="xs"
                      class="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                      @click="confirmDeleteTarget = srv"
                    >
                      <Trash2 class="size-3.5" />
                      删除
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </div>

        <!-- Mobile cards -->
        <div class="divide-y divide-border sm:hidden">
          <div v-for="srv in servers" :key="srv.id" class="space-y-2.5 p-4">
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <p class="truncate text-sm font-medium">{{ srv.name }}</p>
                <p class="truncate font-mono text-[11px] text-muted-foreground">{{ srv.url }}</p>
              </div>
              <Switch
                :model-value="Boolean(srv.enabled)"
                :disabled="togglingId === srv.id"
                @update:model-value="(v) => handleToggleEnabled(srv, Boolean(v))"
              />
            </div>
            <div class="flex flex-wrap items-center gap-1.5">
              <Badge variant="secondary" class="text-[10px]">
                {{ srv.transport === 'sse' ? 'SSE' : 'Streamable HTTP' }}
              </Badge>
              <Badge
                variant="outline"
                class="gap-1 text-[10px]"
                :class="statusMeta(srv.last_status).className"
              >
                <span class="size-1.5 rounded-full" :class="statusMeta(srv.last_status).dot" />
                {{ statusMeta(srv.last_status).label }}
              </Badge>
              <Badge
                v-if="srv.require_approval"
                variant="outline"
                class="border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700 dark:text-amber-400"
              >
                HITL 审批
              </Badge>
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded border border-border px-1.5 py-0.5 text-[10px]"
                @click="toolsDialogTarget = srv"
              >
                <Wrench class="size-2.5" />
                {{ srv.cached_tools?.length || 0 }} 工具
              </button>
            </div>
            <div class="flex flex-wrap items-center gap-1">
              <Button
                variant="ghost"
                size="xs"
                :disabled="testingId === srv.id"
                @click="handleTest(srv)"
              >
                <Loader2 v-if="testingId === srv.id" class="size-3.5 animate-spin" />
                <CheckCircle2 v-else class="size-3.5" />
                测试
              </Button>
              <Button variant="ghost" size="xs" @click="openEdit(srv)">
                <Pencil class="size-3.5" />
                编辑
              </Button>
              <Button
                variant="ghost"
                size="xs"
                class="text-muted-foreground hover:text-destructive"
                @click="confirmDeleteTarget = srv"
              >
                <Trash2 class="size-3.5" />
                删除
              </Button>
            </div>
          </div>
        </div>
      </template>
    </Card>

    <!-- Create / Edit Dialog -->
    <Dialog v-model:open="dialogOpen">
      <DialogContent class="flex max-h-[88vh] max-w-lg flex-col overflow-hidden">
        <DialogHeader>
          <DialogTitle>{{ editingServer ? '编辑 MCP 服务' : '新增 MCP 服务' }}</DialogTitle>
          <DialogDescription class="text-xs">
            Headers 中的敏感凭证在后端经 Fernet 加密存储，编辑时保留含 `•` 的掩码即保持原值不变
          </DialogDescription>
        </DialogHeader>

        <div class="min-h-0 flex-1 space-y-4 overflow-y-auto py-1 pr-1">
          <div class="space-y-1.5">
            <Label for="mcp-name" class="text-xs">服务名称</Label>
            <Input
              id="mcp-name"
              v-model="formName"
              placeholder="例如：ERP 订单工具"
              maxlength="100"
            />
          </div>

          <div class="space-y-1.5">
            <Label for="mcp-desc" class="text-xs">描述</Label>
            <Textarea
              id="mcp-desc"
              v-model="formDesc"
              rows="2"
              placeholder="简要描述该服务提供的工具能力"
              class="resize-none text-xs"
            />
          </div>

          <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div class="space-y-1.5 sm:col-span-2">
              <Label class="text-xs">传输协议</Label>
              <Select
                :model-value="formTransport"
                @update:model-value="
                  (v) => (formTransport = v === 'sse' ? 'sse' : 'streamable_http')
                "
              >
                <SelectTrigger class="h-9 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="streamable_http" class="text-xs">Streamable HTTP</SelectItem>
                  <SelectItem value="sse" class="text-xs">SSE</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div class="space-y-1.5">
              <Label for="mcp-timeout" class="text-xs">超时（秒）</Label>
              <Input
                id="mcp-timeout"
                v-model.number="formTimeout"
                type="number"
                min="5"
                max="180"
                class="h-9 tabular-nums text-xs"
              />
            </div>
          </div>

          <div class="space-y-1.5">
            <Label for="mcp-url" class="text-xs">服务 URL</Label>
            <Input
              id="mcp-url"
              v-model="formUrl"
              placeholder="https://mcp.example.com/mcp"
              class="font-mono text-xs"
            />
          </div>

          <div class="flex flex-wrap items-center gap-6">
            <label class="flex cursor-pointer items-center gap-2 text-xs">
              <Switch
                :model-value="formEnabled"
                @update:model-value="(v) => (formEnabled = Boolean(v))"
              />
              <span>启用服务</span>
            </label>
            <label class="flex cursor-pointer items-center gap-2 text-xs">
              <Switch
                :model-value="formRequireApproval"
                @update:model-value="(v) => (formRequireApproval = Boolean(v))"
              />
              <span>调用前需要人工审批 (HITL)</span>
            </label>
          </div>

          <div class="space-y-2">
            <div class="flex items-center justify-between">
              <Label class="text-xs">自定义 HTTP Headers</Label>
              <Button type="button" variant="outline" size="xs" @click="addHeaderRow">
                <Plus class="size-3" />
                添加 Header
              </Button>
            </div>
            <div v-if="formHeaders.length === 0" class="text-[11px] text-muted-foreground">
              可选，例如 Authorization: Bearer ...
            </div>
            <div v-for="(row, idx) in formHeaders" :key="idx" class="flex items-center gap-2">
              <Input
                v-model="row.key"
                placeholder="Header 名称"
                class="h-8 flex-1 font-mono text-xs"
              />
              <Input
                v-model="row.value"
                placeholder="Header 值"
                class="h-8 flex-1 font-mono text-xs"
              />
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                class="text-muted-foreground hover:text-destructive"
                @click="removeHeaderRow(idx)"
              >
                <X class="size-3.5" />
              </Button>
            </div>
          </div>

          <p v-if="formError" class="text-xs text-destructive">{{ formError }}</p>
        </div>

        <DialogFooter>
          <Button variant="outline" @click="dialogOpen = false">取消</Button>
          <Button :disabled="saving" @click="saveServer">
            <Loader2 v-if="saving" class="size-4 animate-spin" />
            {{ saving ? '保存中...' : '保存' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- Tools List Dialog -->
    <Dialog
      :open="Boolean(toolsDialogTarget)"
      @update:open="(v) => !v && (toolsDialogTarget = null)"
    >
      <DialogContent
        v-if="toolsDialogTarget"
        class="flex max-h-[80vh] max-w-lg flex-col overflow-hidden"
      >
        <DialogHeader>
          <DialogTitle>已发现工具 — {{ toolsDialogTarget.name }}</DialogTitle>
          <DialogDescription class="text-xs">
            共缓存 {{ activeTools.length }} 个工具（点击「测试连接」可重新同步）
          </DialogDescription>
        </DialogHeader>
        <div class="min-h-0 flex-1 space-y-2 overflow-y-auto py-1">
          <p v-if="activeTools.length === 0" class="py-8 text-center text-xs text-muted-foreground">
            暂无缓存工具信息，请先测试连接
          </p>
          <div
            v-for="tool in activeTools"
            :key="tool.name"
            class="rounded-lg border border-border p-3 space-y-1"
          >
            <p class="font-mono text-xs font-semibold text-foreground">{{ tool.name }}</p>
            <p class="text-xs text-muted-foreground">{{ tool.description || '无描述' }}</p>
          </div>
        </div>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      v-if="confirmDeleteTarget"
      title="删除 MCP 服务"
      :message="`确定删除 MCP 服务「${confirmDeleteTarget.name}」？删除后 Agent 将无法继续调用该服务的工具。`"
      destructive
      :loading="deleting"
      @confirm="executeDelete"
      @cancel="confirmDeleteTarget = null"
    />
  </div>
</template>
