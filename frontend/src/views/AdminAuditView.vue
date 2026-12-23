<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { toast } from 'vue-sonner'
import { Activity, ChevronLeft, ChevronRight, RefreshCw, ShieldCheck } from '@lucide/vue'
import { fetchAuditLogs, fetchUsageLogs } from '@/api/audit'
import { useTabDirection } from '@/composables/useTabDirection'
import { formatDateTime } from '@/utils/format'
import type { AuditLogItem, LlmUsageLogItem } from '@/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

const route = useRoute()
const activeTab = ref<'logs' | 'usage'>(route.query.tab === 'usage' ? 'usage' : 'logs')
const tabTransition = useTabDirection(activeTab, ['logs', 'usage'] as const)
const pageSize = 20

// Audit logs state
const auditItems = ref<AuditLogItem[]>([])
const auditTotal = ref(0)
const auditPage = ref(1)
const auditAction = ref('')
const auditUsername = ref('')
const auditResourceType = ref('')
const auditLoading = ref(false)

// Usage logs state
const usageItems = ref<LlmUsageLogItem[]>([])
const usageTotal = ref(0)
const usagePage = ref(1)
const usageModel = ref('')
const usageStatus = ref('all')
const usageUsername = ref('')
const usageLoading = ref(false)

const auditTotalPages = computed(() => Math.max(1, Math.ceil(auditTotal.value / pageSize)))
const usageTotalPages = computed(() => Math.max(1, Math.ceil(usageTotal.value / pageSize)))

async function loadAuditLogs() {
  auditLoading.value = true
  try {
    const res = await fetchAuditLogs({
      page: auditPage.value,
      page_size: pageSize,
      action: auditAction.value.trim(),
      username: auditUsername.value.trim(),
      resource_type: auditResourceType.value.trim(),
    })
    auditItems.value = res.items || []
    auditTotal.value = res.total || 0
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载审计日志失败')
  } finally {
    auditLoading.value = false
  }
}

async function loadUsageLogs() {
  usageLoading.value = true
  try {
    const res = await fetchUsageLogs({
      page: usagePage.value,
      page_size: pageSize,
      model: usageModel.value.trim(),
      status: usageStatus.value === 'all' ? '' : usageStatus.value,
      username: usageUsername.value.trim(),
    })
    usageItems.value = res.items || []
    usageTotal.value = res.total || 0
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载 LLM 用量失败')
  } finally {
    usageLoading.value = false
  }
}

function searchAudit() {
  auditPage.value = 1
  void loadAuditLogs()
}

function searchUsage() {
  usagePage.value = 1
  void loadUsageLogs()
}

function changeAuditPage(delta: number) {
  const next = auditPage.value + delta
  if (next < 1 || next > auditTotalPages.value) return
  auditPage.value = next
  void loadAuditLogs()
}

function changeUsagePage(delta: number) {
  const next = usagePage.value + delta
  if (next < 1 || next > usageTotalPages.value) return
  usagePage.value = next
  void loadUsageLogs()
}

function summarizeDetail(detail: Record<string, unknown>): string {
  if (!detail || Object.keys(detail).length === 0) return '—'
  const str = JSON.stringify(detail)
  return str.length > 90 ? `${str.slice(0, 90)}…` : str
}

function usageStatusClass(status: string): string {
  if (status === 'ok') {
    return 'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
  }
  if (status === 'interrupted') {
    return 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-400'
  }
  return 'border-destructive/40 bg-destructive/10 text-destructive'
}

watch(activeTab, (tab) => {
  if (tab === 'logs' && auditItems.value.length === 0) void loadAuditLogs()
  if (tab === 'usage' && usageItems.value.length === 0) void loadUsageLogs()
})

watch(
  () => route.query.tab,
  (tab) => {
    if (tab === 'usage' || tab === 'logs') {
      activeTab.value = tab
    }
  },
)

onMounted(() => {
  if (activeTab.value === 'usage') {
    void loadUsageLogs()
  } else {
    void loadAuditLogs()
  }
})
</script>

<template>
  <div class="mx-auto max-w-6xl space-y-5 px-4 py-5 md:px-8 md:py-6">
    <div>
      <h1 class="text-xl font-bold tracking-tight md:text-2xl">审计与用量监控</h1>
      <p class="mt-0.5 text-sm text-muted-foreground">
        追踪系统关键操作审计记录与 LLM 调用 Token 消耗、延迟及异常状态
      </p>
    </div>

    <Tabs v-model="activeTab" class="space-y-4">
      <TabsList class="w-fit">
        <TabsTrigger value="logs">
          <ShieldCheck class="size-3.5" />
          操作审计日志
        </TabsTrigger>
        <TabsTrigger value="usage">
          <Activity class="size-3.5" />
          LLM 用量监控
        </TabsTrigger>
      </TabsList>

      <Transition :name="tabTransition" mode="out-in">
        <div v-if="activeTab === 'logs'" key="logs" class="space-y-4">
          <form class="flex flex-wrap items-center gap-2" @submit.prevent="searchAudit">
            <Input
              v-model="auditAction"
              placeholder="动作，如 knowledge_base"
              class="h-8 w-44 text-xs"
            />
            <Input v-model="auditUsername" placeholder="用户名" class="h-8 w-36 text-xs" />
            <Input
              v-model="auditResourceType"
              placeholder="资源类型，如 document"
              class="h-8 w-44 text-xs"
            />
            <Button type="submit" size="sm" class="h-8" :disabled="auditLoading">
              <RefreshCw class="size-3.5" :class="auditLoading ? 'animate-spin' : ''" />
              查询 / 刷新
            </Button>
          </form>

          <Card class="gap-0 overflow-hidden py-0 shadow-xs">
            <div v-if="auditLoading && auditItems.length === 0" class="space-y-3 p-5">
              <Skeleton v-for="i in 5" :key="i" class="h-10 w-full" />
            </div>
            <div v-else class="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow class="bg-muted/40 hover:bg-muted/40">
                    <TableHead class="pl-5 whitespace-nowrap">时间</TableHead>
                    <TableHead>用户</TableHead>
                    <TableHead>动作</TableHead>
                    <TableHead>资源</TableHead>
                    <TableHead>IP / Request ID</TableHead>
                    <TableHead class="pr-5">详情</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow v-if="auditItems.length === 0">
                    <TableCell colspan="6" class="py-10 text-center text-sm text-muted-foreground">
                      暂无审计日志记录
                    </TableCell>
                  </TableRow>
                  <TableRow v-for="item in auditItems" :key="item.id">
                    <TableCell
                      class="whitespace-nowrap py-2.5 pl-5 text-xs tabular-nums text-muted-foreground"
                    >
                      {{ formatDateTime(item.created_at) }}
                    </TableCell>
                    <TableCell class="py-2.5 text-xs font-medium">
                      {{ item.username || '—' }}
                    </TableCell>
                    <TableCell class="py-2.5">
                      <Badge variant="secondary" class="font-mono text-[10px]">
                        {{ item.action }}
                      </Badge>
                    </TableCell>
                    <TableCell class="py-2.5 text-xs text-muted-foreground">
                      <span>{{ item.resource_type || '—' }}</span>
                      <span v-if="item.resource_id" class="ml-1 font-mono text-[10px] opacity-75">
                        {{ item.resource_id.slice(0, 12) }}
                      </span>
                    </TableCell>
                    <TableCell class="py-2.5 font-mono text-[10px] text-muted-foreground">
                      <div>{{ item.ip_address || '—' }}</div>
                      <div v-if="item.request_id" class="opacity-70">
                        {{ item.request_id.slice(0, 12) }}
                      </div>
                    </TableCell>
                    <TableCell
                      class="max-w-[240px] truncate py-2.5 pr-5 font-mono text-[11px] text-muted-foreground"
                    >
                      {{ summarizeDetail(item.detail) }}
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </div>

            <div
              class="flex items-center justify-between border-t border-border/60 px-5 py-3 text-xs text-muted-foreground"
            >
              <span class="tabular-nums"
                >共 {{ auditTotal }} 条 · 第 {{ auditPage }} / {{ auditTotalPages }} 页</span
              >
              <div class="flex items-center gap-1.5">
                <Button
                  variant="outline"
                  size="xs"
                  :disabled="auditPage <= 1 || auditLoading"
                  @click="changeAuditPage(-1)"
                >
                  <ChevronLeft class="size-3.5" />
                  上一页
                </Button>
                <Button
                  variant="outline"
                  size="xs"
                  :disabled="auditPage >= auditTotalPages || auditLoading"
                  @click="changeAuditPage(1)"
                >
                  下一页
                  <ChevronRight class="size-3.5" />
                </Button>
              </div>
            </div>
          </Card>
        </div>

        <div v-else key="usage" class="space-y-4">
          <form class="flex flex-wrap items-center gap-2" @submit.prevent="searchUsage">
            <Input v-model="usageModel" placeholder="模型名称" class="h-8 w-44 text-xs" />
            <Input v-model="usageUsername" placeholder="用户名" class="h-8 w-36 text-xs" />
            <Select
              :model-value="usageStatus"
              @update:model-value="(v) => (usageStatus = String(v))"
            >
              <SelectTrigger class="h-8 w-28 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all" class="text-xs">全部状态</SelectItem>
                <SelectItem value="ok" class="text-xs">成功</SelectItem>
                <SelectItem value="interrupted" class="text-xs">审批中断</SelectItem>
                <SelectItem value="error" class="text-xs">错误</SelectItem>
              </SelectContent>
            </Select>
            <Button type="submit" size="sm" class="h-8" :disabled="usageLoading">
              <RefreshCw class="size-3.5" :class="usageLoading ? 'animate-spin' : ''" />
              查询 / 刷新
            </Button>
          </form>

          <Card class="gap-0 overflow-hidden py-0 shadow-xs">
            <div v-if="usageLoading && usageItems.length === 0" class="space-y-3 p-5">
              <Skeleton v-for="i in 5" :key="i" class="h-10 w-full" />
            </div>
            <div v-else class="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow class="bg-muted/40 hover:bg-muted/40">
                    <TableHead class="pl-5 whitespace-nowrap">时间</TableHead>
                    <TableHead>用户 / 模式</TableHead>
                    <TableHead>模型</TableHead>
                    <TableHead class="text-right">Tokens (入/出/总)</TableHead>
                    <TableHead class="text-right">延迟 (TTFT/总)</TableHead>
                    <TableHead class="text-center">工具调用</TableHead>
                    <TableHead class="pr-5 text-right">状态</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  <TableRow v-if="usageItems.length === 0">
                    <TableCell colspan="7" class="py-10 text-center text-sm text-muted-foreground">
                      暂无 LLM 调用记录
                    </TableCell>
                  </TableRow>
                  <TableRow v-for="item in usageItems" :key="item.id">
                    <TableCell
                      class="whitespace-nowrap py-2.5 pl-5 text-xs tabular-nums text-muted-foreground"
                    >
                      {{ formatDateTime(item.created_at) }}
                    </TableCell>
                    <TableCell class="py-2.5">
                      <div class="text-xs font-medium">{{ item.username || '—' }}</div>
                      <Badge variant="outline" class="mt-0.5 text-[10px]">{{ item.mode }}</Badge>
                    </TableCell>
                    <TableCell class="py-2.5">
                      <div class="font-mono text-xs text-foreground">{{ item.model || '—' }}</div>
                      <div class="text-[10px] text-muted-foreground">{{ item.provider }}</div>
                    </TableCell>
                    <TableCell class="py-2.5 text-right font-mono text-xs tabular-nums">
                      <span class="text-muted-foreground">{{ item.prompt_tokens }}</span>
                      <span class="mx-1 text-muted-foreground/50">/</span>
                      <span class="text-muted-foreground">{{ item.completion_tokens }}</span>
                      <span class="mx-1 text-muted-foreground/50">/</span>
                      <span class="font-semibold text-foreground">{{ item.total_tokens }}</span>
                    </TableCell>
                    <TableCell
                      class="py-2.5 text-right font-mono text-xs tabular-nums text-muted-foreground"
                    >
                      {{ item.ttft_ms }}ms / {{ item.latency_ms }}ms
                    </TableCell>
                    <TableCell class="py-2.5 text-center text-xs tabular-nums">
                      {{ item.tool_calls_count }}
                    </TableCell>
                    <TableCell class="py-2.5 pr-5 text-right">
                      <Badge
                        variant="outline"
                        class="text-[10px]"
                        :class="usageStatusClass(item.status)"
                      >
                        {{
                          item.status === 'ok'
                            ? '成功'
                            : item.status === 'interrupted'
                              ? '中断'
                              : '错误'
                        }}
                      </Badge>
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </div>

            <div
              class="flex items-center justify-between border-t border-border/60 px-5 py-3 text-xs text-muted-foreground"
            >
              <span class="tabular-nums"
                >共 {{ usageTotal }} 条 · 第 {{ usagePage }} / {{ usageTotalPages }} 页</span
              >
              <div class="flex items-center gap-1.5">
                <Button
                  variant="outline"
                  size="xs"
                  :disabled="usagePage <= 1 || usageLoading"
                  @click="changeUsagePage(-1)"
                >
                  <ChevronLeft class="size-3.5" />
                  上一页
                </Button>
                <Button
                  variant="outline"
                  size="xs"
                  :disabled="usagePage >= usageTotalPages || usageLoading"
                  @click="changeUsagePage(1)"
                >
                  下一页
                  <ChevronRight class="size-3.5" />
                </Button>
              </div>
            </div>
          </Card>
        </div>
      </Transition>
    </Tabs>
  </div>
</template>
