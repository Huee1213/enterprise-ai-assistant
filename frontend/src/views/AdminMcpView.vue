<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { Plug, Plus, RefreshCw, ShieldCheck, Trash2 } from '@lucide/vue'
import { createMcpServer, deleteMcpServer, testMcpServer, updateMcpServer } from '@/api/mcp'
import { useInvalidateMcpServers, useMcpServersQuery } from '@/queries/mcp'
import { formatRelativeTime } from '@/utils/format'
import type { McpServer } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'

const mcpQuery = useMcpServersQuery(true)
const invalidateMcp = useInvalidateMcpServers()

const testingId = ref<string | null>(null)
const createOpen = ref(false)
const creating = ref(false)
const newName = ref('')
const newUrl = ref('')
const newTransport = ref<'streamable_http' | 'sse'>('streamable_http')
const deleteTarget = ref<McpServer | null>(null)
const deleting = ref(false)

const servers = computed(() => mcpQuery.data.value ?? [])

function isToolHitl(srv: McpServer, toolName: string): boolean {
  return (srv.hitl_tools ?? []).includes(toolName)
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

async function toggleToolHitl(srv: McpServer, toolName: string, val: boolean) {
  const current = new Set(srv.hitl_tools ?? [])
  if (val) current.add(toolName)
  else current.delete(toolName)
  try {
    await updateMcpServer(srv.id, { hitl_tools: Array.from(current) })
    await invalidateMcp()
    toast.success(`${toolName} 人工审批已${val ? '开启' : '关闭'}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新人工审批配置失败')
  }
}

async function pingServer(srv: McpServer) {
  testingId.value = srv.id
  try {
    const res = await testMcpServer(srv.id)
    await invalidateMcp()
    if (res.ok) {
      toast.success(`${srv.name} 连通正常（延迟 ${res.latency_ms ?? srv.latency_ms ?? 0}ms）`)
    } else {
      toast.error(`${srv.name} 探测失败：${res.error || '连接超时'}`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '探测失败')
  } finally {
    testingId.value = null
  }
}

async function submitCreate() {
  if (!newName.value.trim() || !newUrl.value.trim() || creating.value) return
  creating.value = true
  try {
    await createMcpServer({
      name: newName.value.trim(),
      transport: newTransport.value,
      url: newUrl.value.trim(),
      enabled: true,
      require_approval: true,
      timeout_seconds: 30,
      hitl_tools: [],
    })
    newName.value = ''
    newUrl.value = ''
    createOpen.value = false
    await invalidateMcp()
    toast.success('已新增 MCP 连接器')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '新增失败')
  } finally {
    creating.value = false
  }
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
    await deleteMcpServer(deleteTarget.value.id)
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
    <div class="mx-auto max-w-6xl space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">MCP 与连接器</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            接入外部 MCP 工具服务，配置传输协议与高危操作人工审批开关
          </p>
        </div>
        <Button size="sm" class="rounded-full px-4 text-xs" @click="createOpen = true">
          <Plus class="size-3.5" />
          新增连接器
        </Button>
      </div>

      <TransitionGroup name="list" tag="div" class="grid gap-4 md:grid-cols-2">
        <div
          v-for="srv in servers"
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
                <div class="flex items-center gap-2">
                  <h2 class="truncate text-sm font-semibold">{{ srv.name }}</h2>
                  <span
                    class="size-2 shrink-0 rounded-full transition-colors duration-200"
                    :class="
                      srv.enabled && (srv.last_status === 'connected' || srv.last_status === 'ok')
                        ? 'bg-emerald-500'
                        : srv.enabled
                          ? 'bg-amber-500'
                          : 'bg-muted-foreground/40'
                    "
                  />
                </div>
                <p class="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">
                  {{ srv.transport }} · {{ srv.url }}
                </p>
                <p
                  v-if="srv.last_status === 'error' && srv.last_error"
                  class="mt-1 line-clamp-2 text-[11px] text-destructive"
                >
                  {{ srv.last_error }}
                </p>
              </div>
            </div>
            <div class="flex shrink-0 items-center gap-2">
              <Switch
                :model-value="srv.enabled"
                @update:model-value="(val) => toggleEnabled(srv, val)"
              />
            </div>
          </div>

          <div class="mt-4 flex flex-1 flex-col gap-2">
            <div
              v-for="t in srv.cached_tools"
              :key="t.name"
              class="flex items-center justify-between gap-2 rounded-xl border border-border/70 bg-surface-subtle px-3 py-2 text-xs transition-colors duration-150 hover:border-border"
            >
              <div class="min-w-0">
                <p class="truncate font-mono font-medium">{{ t.name }}</p>
                <p class="truncate text-[11px] text-muted-foreground">
                  {{ t.description || '外部 MCP 工具' }}
                </p>
              </div>
              <label class="flex shrink-0 items-center gap-1.5 text-[10.5px] text-muted-foreground">
                <ShieldCheck class="size-3.5" />
                人工审批
                <Switch
                  :model-value="isToolHitl(srv, t.name)"
                  @update:model-value="(val) => toggleToolHitl(srv, t.name, val)"
                />
              </label>
            </div>
            <p
              v-if="!srv.cached_tools?.length"
              class="rounded-xl border border-dashed border-border/70 py-4 text-center text-[11px] text-muted-foreground"
            >
              尚未同步工具列表，点击下方「探测连通性」获取
            </p>
          </div>

          <div
            class="mt-4 flex items-center justify-between border-t border-border/60 pt-3 text-[11px] text-muted-foreground"
          >
            <span>
              延迟 {{ srv.latency_ms ?? 0 }}ms · 同步于
              {{ formatRelativeTime(srv.last_checked_at || srv.updated_at) }}
            </span>
            <div class="flex items-center gap-1">
              <Button
                variant="ghost"
                size="icon-xs"
                class="text-muted-foreground hover:text-destructive"
                aria-label="删除连接器"
                @click="askDelete(srv)"
              >
                <Trash2 class="size-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="xs"
                class="h-6 gap-1 text-[11px]"
                :disabled="testingId === srv.id"
                @click="pingServer(srv)"
              >
                <RefreshCw class="size-3" :class="testingId === srv.id ? 'animate-spin' : ''" />
                探测连通性
              </Button>
            </div>
          </div>
        </div>
      </TransitionGroup>
    </div>

    <Dialog v-model:open="createOpen">
      <DialogContent class="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle class="text-sm">新增 MCP 连接器</DialogTitle>
          <DialogDescription class="text-xs"
            >填入外部 MCP 服务的传输协议与端点地址。</DialogDescription
          >
        </DialogHeader>
        <div class="space-y-3 py-2">
          <Input
            v-model="newName"
            placeholder="连接器名称（如：飞书协作中台）"
            class="h-9 text-sm"
          />
          <Input
            v-model="newUrl"
            placeholder="https://mcp.example.com/sse"
            class="h-9 font-mono text-xs"
          />
          <div class="flex gap-1.5">
            <button
              v-for="tp in ['streamable_http', 'sse']"
              :key="tp"
              class="cursor-pointer rounded-full border px-3 py-1 font-mono text-xs transition-all duration-150 active:scale-[0.97]"
              :class="
                newTransport === tp
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border text-muted-foreground hover:bg-accent'
              "
              @click="newTransport = tp as 'streamable_http' | 'sse'"
            >
              {{ tp }}
            </button>
          </div>
        </div>
        <DialogFooter>
          <Button
            size="sm"
            class="rounded-full"
            :disabled="!newName.trim() || !newUrl.trim() || creating"
            @click="submitCreate"
          >
            创建
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除 MCP 连接器"
      :message="`确定删除「${deleteTarget?.name || ''}」？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
