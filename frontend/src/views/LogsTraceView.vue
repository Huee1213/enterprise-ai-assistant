<script setup lang="ts">
import { computed, ref } from 'vue'
import { useAuditLogsQuery, useTracesQuery } from '@/queries/audit'
import { formatDateTime } from '@/utils/format'
import type { TraceItem, TraceSpan } from '@/types'
import { Input } from '@/components/ui/input'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const q = ref('')
const activeTrace = ref<TraceItem | null>(null)
const drawerOpen = ref(false)

const traceParams = computed(() => ({
  page: 1,
  page_size: 50,
  q: q.value.trim(),
  status: '',
  model: '',
}))

const auditParams = computed(() => ({
  page: 1,
  page_size: 50,
  action: '',
  username: '',
  resource_type: '',
}))

const tracesQuery = useTracesQuery(traceParams, true)
const auditQuery = useAuditLogsQuery(auditParams, true)

const traces = computed(() => tracesQuery.data.value?.items ?? [])
const auditLogs = computed(() => auditQuery.data.value?.items ?? [])

const activeSpans = computed<
  Array<{ name: string; startMs: number; durationMs: number; meta: string }>
>(() => {
  const tr = activeTrace.value
  if (!tr) return []
  const raw = tr.trace_detail?.spans
  if (Array.isArray(raw) && raw.length > 0) {
    return raw.map((sp: TraceSpan) => ({
      name: sp.name,
      startMs: Number(sp.startMs ?? sp.start_ms ?? 0),
      durationMs: Number(sp.durationMs ?? sp.duration_ms ?? 0),
      meta: sp.meta || '',
    }))
  }
  return [
    {
      name: `${tr.model || 'LLM'} 生成响应`,
      startMs: 0,
      durationMs: Math.max(1, tr.latency_ms),
      meta: `TTFT ${tr.ttft_ms}ms · ${tr.total_tokens} tok`,
    },
  ]
})

function openTrace(tr: TraceItem) {
  activeTrace.value = tr
  drawerOpen.value = true
}

function detailSummary(detail: Record<string, unknown>): string {
  const entries = Object.entries(detail || {})
  if (!entries.length) return ''
  return entries
    .slice(0, 3)
    .map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`)
    .join(', ')
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <div>
        <h1 class="text-xl font-semibold tracking-tight">日志与追踪</h1>
        <p class="mt-0.5 text-[13px] text-muted-foreground">
          查看 Agent 多阶段调用链瀑布图与系统安全审计记录
        </p>
      </div>

      <Tabs default-value="traces">
        <TabsList>
          <TabsTrigger value="traces" class="text-xs">Agent 运行追踪</TabsTrigger>
          <TabsTrigger value="audit" class="text-xs">系统审计日志</TabsTrigger>
        </TabsList>

        <TabsContent value="traces" class="mt-4 space-y-3">
          <Input
            v-model="q"
            placeholder="搜索问题摘要、模型或成员..."
            class="h-9 max-w-sm text-xs"
          />
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <table class="w-full text-left text-[13px]">
              <thead
                class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
              >
                <tr>
                  <th class="px-4 py-3">追踪 ID / 问题摘要</th>
                  <th class="px-4 py-3">模型</th>
                  <th class="px-4 py-3">状态</th>
                  <th class="px-4 py-3">成员</th>
                  <th class="px-4 py-3 text-right">Token</th>
                  <th class="px-4 py-3 text-right">总耗时</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/70">
                <tr
                  v-for="tr in traces"
                  :key="tr.id"
                  class="cursor-pointer transition-colors duration-150 hover:bg-surface-subtle"
                  @click="openTrace(tr)"
                >
                  <td class="px-4 py-3">
                    <p class="font-medium text-foreground">
                      {{ tr.query_preview || `${tr.mode} 调用` }}
                    </p>
                    <p class="font-mono text-[10.5px] text-muted-foreground">
                      {{ tr.id }} · {{ formatDateTime(tr.timestamp) }} · {{ tr.mode }}
                    </p>
                  </td>
                  <td class="px-4 py-3 font-mono text-xs">{{ tr.model }}</td>
                  <td class="px-4 py-3">
                    <span
                      class="rounded-full px-2 py-0.5 text-[10.5px] font-medium transition-colors duration-200"
                      :class="
                        tr.status === 'ok'
                          ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                          : tr.status === 'interrupted'
                            ? 'bg-amber-500/10 text-amber-700 dark:text-amber-400'
                            : 'bg-destructive/10 text-destructive'
                      "
                    >
                      {{
                        tr.status === 'ok'
                          ? '成功'
                          : tr.status === 'interrupted'
                            ? '待审批'
                            : '异常'
                      }}
                    </span>
                  </td>
                  <td class="px-4 py-3 text-xs">{{ tr.username }}</td>
                  <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                    {{ tr.total_tokens }}
                  </td>
                  <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                    {{ tr.latency_ms }} ms
                  </td>
                </tr>
                <tr v-if="!traces.length">
                  <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
                    暂无匹配的调用追踪记录
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </TabsContent>

        <TabsContent value="audit" class="mt-4">
          <div class="overflow-hidden rounded-2xl border border-border bg-card">
            <table class="w-full text-left text-[13px]">
              <thead
                class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
              >
                <tr>
                  <th class="px-4 py-3">时间</th>
                  <th class="px-4 py-3">操作人</th>
                  <th class="px-4 py-3">动作</th>
                  <th class="px-4 py-3">资源对象</th>
                  <th class="px-4 py-3">IP</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-border/70">
                <tr
                  v-for="a in auditLogs"
                  :key="a.id"
                  class="transition-colors duration-150 hover:bg-surface-subtle"
                >
                  <td class="px-4 py-3 text-xs text-muted-foreground">
                    {{ formatDateTime(a.created_at) }}
                  </td>
                  <td class="px-4 py-3 font-medium">{{ a.username }}</td>
                  <td class="px-4 py-3 font-mono text-xs">{{ a.action }}</td>
                  <td class="px-4 py-3 text-xs text-muted-foreground">
                    {{ a.resource_type }} {{ a.resource_id }}
                    <span v-if="detailSummary(a.detail)"> · {{ detailSummary(a.detail) }}</span>
                  </td>
                  <td class="px-4 py-3 font-mono text-xs text-muted-foreground">
                    {{ a.ip_address || '—' }}
                  </td>
                </tr>
                <tr v-if="!auditLogs.length">
                  <td colspan="5" class="py-10 text-center text-xs text-muted-foreground">
                    暂无审计日志
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </TabsContent>
      </Tabs>
    </div>

    <Sheet v-model:open="drawerOpen">
      <SheetContent side="right" class="w-[92vw] sm:max-w-lg">
        <SheetHeader v-if="activeTrace">
          <SheetTitle class="text-sm">{{ activeTrace.id }} · 调用链瀑布图</SheetTitle>
          <SheetDescription class="text-xs">
            {{ activeTrace.model }} · TTFT {{ activeTrace.ttft_ms }}ms · 总耗时
            {{ activeTrace.latency_ms }}ms
          </SheetDescription>
        </SheetHeader>
        <div v-if="activeTrace" class="mt-5 space-y-4">
          <div class="rounded-xl border border-border bg-surface-subtle p-3.5 text-xs">
            {{ activeTrace.query_preview || `${activeTrace.mode} 调用详情` }}
          </div>
          <div
            v-if="activeTrace.error_message"
            class="rounded-xl border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
          >
            {{ activeTrace.error_message }}
          </div>
          <div class="grid grid-cols-3 gap-2 text-center">
            <div class="rounded-xl border border-border p-2.5">
              <p class="text-[10.5px] text-muted-foreground">输入 Token</p>
              <p class="mt-0.5 font-mono text-sm font-semibold">{{ activeTrace.prompt_tokens }}</p>
            </div>
            <div class="rounded-xl border border-border p-2.5">
              <p class="text-[10.5px] text-muted-foreground">输出 Token</p>
              <p class="mt-0.5 font-mono text-sm font-semibold">
                {{ activeTrace.completion_tokens }}
              </p>
            </div>
            <div class="rounded-xl border border-border p-2.5">
              <p class="text-[10.5px] text-muted-foreground">阶段数</p>
              <p class="mt-0.5 font-mono text-sm font-semibold">{{ activeSpans.length }}</p>
            </div>
          </div>
          <div class="space-y-3">
            <div v-for="(sp, idx) in activeSpans" :key="`${sp.name}-${idx}`" class="space-y-1">
              <div class="flex justify-between text-xs">
                <span class="font-medium">{{ sp.name }}</span>
                <span class="font-mono text-muted-foreground">{{ sp.durationMs }}ms</span>
              </div>
              <div class="h-2.5 w-full overflow-hidden rounded-full bg-surface-pill">
                <div
                  class="animate-bar-grow h-full rounded-full bg-foreground"
                  :style="{
                    marginLeft: `${Math.min(90, (sp.startMs / Math.max(1, activeTrace.latency_ms)) * 100)}%`,
                    width: `${Math.max(4, (sp.durationMs / Math.max(1, activeTrace.latency_ms)) * 100)}%`,
                  }"
                />
              </div>
              <p v-if="sp.meta" class="text-[10.5px] text-muted-foreground">{{ sp.meta }}</p>
            </div>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  </div>
</template>
