<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  Check,
  Code2,
  Copy,
  ExternalLink,
  FlaskConical,
  History,
  Loader2,
  RotateCcw,
} from '@lucide/vue'
import type { EChartsCoreOption } from 'echarts/core'
import { getAgentDetail, rollbackAgentVersion } from '@/api/agents'
import { useThemeStore } from '@/stores/theme'
import type { AgentDetailResponse, AgentProfile, AgentVersionItem } from '@/types'
import { formatDateTime } from '@/utils/format'
import BaseEChart from '@/components/charts/BaseEChart.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { resolveAgentStatusMeta, resolveAgentVisibilityLabel } from './agentMeta'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  agent: AgentProfile | null
  initialTab?: 'versions' | 'metrics' | 'api'
}>()

const emit = defineEmits<{
  rolledBack: [agent: AgentProfile]
}>()

const router = useRouter()
const theme = useThemeStore()

const activeTab = ref<'versions' | 'metrics' | 'api'>('versions')
const loading = ref(false)
const detail = ref<AgentDetailResponse | null>(null)
const rollbackTarget = ref<AgentVersionItem | null>(null)
const rollingBack = ref(false)
const copiedKey = ref('')

async function loadDetail() {
  if (!props.agent?.id) return
  loading.value = true
  try {
    detail.value = await getAgentDetail(props.agent.id)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载智能体详情失败')
  } finally {
    loading.value = false
  }
}

watch(open, (val) => {
  if (val) {
    activeTab.value = props.initialTab ?? 'versions'
    void loadDetail()
  }
})

watch(
  () => props.agent?.id,
  () => {
    if (open.value) void loadDetail()
  },
)

const chartOption = computed<EChartsCoreOption>(() => {
  const daily = detail.value?.metrics_7d.daily ?? []
  const isDark = theme.isDark
  const primary = isDark ? '#F4F4F2' : '#141413'
  const secondary = isDark ? '#70706C' : '#878782'
  const axisText = isDark ? '#A1A19D' : '#6B6B67'
  const splitLine = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const area = isDark ? 'rgba(244,244,242,0.08)' : 'rgba(20,20,19,0.05)'

  return {
    tooltip: { trigger: 'axis' },
    grid: { top: 24, left: 34, right: 16, bottom: 26 },
    xAxis: {
      type: 'category',
      data: daily.map((d) => d.date.slice(5)),
      axisLabel: { color: axisText, fontSize: 10.5 },
      axisLine: { lineStyle: { color: splitLine } },
    },
    yAxis: [
      {
        type: 'value',
        name: '调用',
        minInterval: 1,
        nameTextStyle: { color: axisText, fontSize: 10 },
        axisLabel: { color: axisText, fontSize: 10.5 },
        splitLine: { lineStyle: { color: splitLine } },
      },
      {
        type: 'value',
        name: 'Tok',
        nameTextStyle: { color: axisText, fontSize: 10 },
        axisLabel: { color: axisText, fontSize: 10.5 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '调用次数',
        type: 'line',
        smooth: true,
        data: daily.map((d) => d.calls),
        lineStyle: { color: primary, width: 2 },
        itemStyle: { color: primary },
        areaStyle: { color: area },
      },
      {
        name: 'Token 消耗',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        data: daily.map((d) => d.tokens),
        lineStyle: { color: secondary, width: 1.5, type: 'dashed' },
        itemStyle: { color: secondary },
      },
    ],
  }
})

const pythonSnippet = computed(() => {
  const aid = props.agent?.id || '<agent_id>'
  const origin = typeof window !== 'undefined' ? window.location.origin : 'https://your-domain'
  return `from openai import OpenAI

client = OpenAI(
    base_url="${origin}/api/v1/openai",
    api_key="<YOUR_API_KEY>",
)

resp = client.chat.completions.create(
    model="agent:${aid}",
    messages=[{"role": "user", "content": "你好，请总结最新制度要点"}],
)
print(resp.choices[0].message.content)`
})

const curlSnippet = computed(() => {
  const aid = props.agent?.id || '<agent_id>'
  const origin = typeof window !== 'undefined' ? window.location.origin : 'https://your-domain'
  return `curl -X POST "${origin}/api/v1/openai/chat/completions" \\
  -H "Authorization: Bearer <YOUR_API_KEY>" \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "agent:${aid}",
    "messages": [{"role": "user", "content": "你好"}]
  }'`
})

async function copyText(key: string, text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedKey.value = key
    toast.success('已复制到剪贴板')
    window.setTimeout(() => {
      if (copiedKey.value === key) copiedKey.value = ''
    }, 1800)
  } catch {
    toast.error('复制失败')
  }
}

function askRollback(ver: AgentVersionItem) {
  rollbackTarget.value = ver
}

function cancelRollback() {
  rollbackTarget.value = null
}

async function confirmRollback() {
  if (!props.agent?.id || !rollbackTarget.value || rollingBack.value) return
  rollingBack.value = true
  try {
    const res = await rollbackAgentVersion(props.agent.id, rollbackTarget.value.version)
    toast.success(`已回滚至 v${rollbackTarget.value.version}，并发布为 v${res.version.version}`)
    rollbackTarget.value = null
    emit('rolledBack', res.agent)
    await loadDetail()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '回滚失败')
  } finally {
    rollingBack.value = false
  }
}

function goLogs() {
  if (!props.agent?.id) return
  open.value = false
  void router.push({ path: '/logs', query: { agent_id: props.agent.id } })
}

function goEvals() {
  if (!props.agent?.id) return
  open.value = false
  void router.push({ path: '/evaluations', query: { agent_id: props.agent.id } })
}

function setTab(val: string | number) {
  if (val === 'versions' || val === 'metrics' || val === 'api') {
    activeTab.value = val
  }
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent class="flex w-[92vw] flex-col overflow-hidden p-0 sm:max-w-lg">
      <SheetHeader class="border-b border-border px-5 py-4">
        <SheetTitle class="flex items-center gap-2 text-sm font-semibold">
          <span class="truncate">{{ agent?.name || '智能体详情' }}</span>
          <span
            v-if="agent"
            class="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium"
            :class="resolveAgentStatusMeta(agent.status).badgeClass"
          >
            {{ resolveAgentStatusMeta(agent.status).label }}
          </span>
        </SheetTitle>
        <SheetDescription class="text-xs">
          管理发布版本快照与一键回滚，查看近 7 天调用观测及 OpenAI 兼容接口接入方式。
        </SheetDescription>
      </SheetHeader>

      <div class="flex-1 overflow-y-auto px-5 py-4">
        <div v-if="loading && !detail" class="flex items-center justify-center py-16">
          <Loader2 class="size-5 animate-spin text-muted-foreground" />
        </div>

        <Tabs v-else :model-value="activeTab" @update:model-value="setTab">
          <TabsList class="grid w-full grid-cols-3">
            <TabsTrigger value="versions" class="text-xs">
              <History class="mr-1.5 size-3.5" />
              版本历史
            </TabsTrigger>
            <TabsTrigger value="metrics" class="text-xs">
              <Activity class="mr-1.5 size-3.5" />
              调用观测
            </TabsTrigger>
            <TabsTrigger value="api" class="text-xs">
              <Code2 class="mr-1.5 size-3.5" />
              API 与引用
            </TabsTrigger>
          </TabsList>

          <TabsContent value="versions" class="mt-4 space-y-2.5">
            <div v-if="detail?.versions.length" class="space-y-2.5">
              <div
                v-for="ver in detail.versions"
                :key="ver.id"
                class="rounded-2xl border border-border bg-card p-3.5"
              >
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0">
                    <div class="flex flex-wrap items-center gap-1.5">
                      <span
                        class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] font-semibold"
                      >
                        v{{ ver.version }}
                      </span>
                      <span
                        v-if="agent?.current_version === ver.version"
                        class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-400"
                      >
                        当前版本
                      </span>
                      <span class="truncate text-xs font-medium text-foreground">
                        {{ ver.note || '发布快照' }}
                      </span>
                    </div>
                    <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
                      {{ ver.author_name || '系统' }} · {{ formatDateTime(ver.created_at) }}
                    </p>
                  </div>
                  <Button
                    v-if="agent?.current_version !== ver.version"
                    variant="outline"
                    size="xs"
                    class="shrink-0 rounded-full text-[11px]"
                    @click="askRollback(ver)"
                  >
                    <RotateCcw class="size-3" />
                    回滚
                  </Button>
                </div>
                <div
                  class="mt-2.5 flex flex-wrap gap-1.5 font-mono text-[10px] text-muted-foreground"
                >
                  <span class="rounded bg-surface-subtle px-1.5 py-0.5">
                    {{ ver.summary.model || '-' }}
                  </span>
                  <span class="rounded bg-surface-subtle px-1.5 py-0.5">
                    KB {{ ver.summary.kb_count }}
                  </span>
                  <span class="rounded bg-surface-subtle px-1.5 py-0.5">
                    MCP {{ ver.summary.mcp_count }}
                  </span>
                  <span class="rounded bg-surface-subtle px-1.5 py-0.5">
                    工具 {{ ver.summary.tool_count }}
                  </span>
                  <span class="rounded bg-surface-subtle px-1.5 py-0.5">
                    审批 {{ ver.summary.hitl_count }}
                  </span>
                </div>
              </div>
            </div>
            <p
              v-else
              class="rounded-2xl border border-dashed border-border py-10 text-center text-xs text-muted-foreground"
            >
              尚无已发布版本记录。点击「保存并发布」将生成 v1 快照。
            </p>
          </TabsContent>

          <TabsContent value="metrics" class="mt-4 space-y-4">
            <div class="grid grid-cols-2 gap-2.5">
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[11px] text-muted-foreground">近 7 天调用</p>
                <p class="mt-1 text-lg font-bold tracking-tight tabular-nums">
                  {{ detail?.metrics_7d.calls ?? 0 }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[11px] text-muted-foreground">近 7 天 Token</p>
                <p class="mt-1 text-lg font-bold tracking-tight tabular-nums">
                  {{ (detail?.metrics_7d.total_tokens ?? 0).toLocaleString() }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[11px] text-muted-foreground">平均 / P95 延迟</p>
                <p class="mt-1 text-sm font-semibold tabular-nums">
                  {{ detail?.metrics_7d.avg_latency_ms ?? 0 }} /
                  {{ detail?.metrics_7d.p95_latency_ms ?? 0 }} ms
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[11px] text-muted-foreground">错误率</p>
                <p class="mt-1 text-sm font-semibold tabular-nums">
                  {{ detail?.metrics_7d.error_rate ?? 0 }}%
                </p>
              </div>
            </div>

            <div class="rounded-2xl border border-border bg-card p-3">
              <p class="mb-2 text-xs font-medium text-foreground">近 7 天调用与 Token 趋势</p>
              <BaseEChart :option="chartOption" height="220px" />
            </div>

            <div class="flex flex-wrap gap-2">
              <Button variant="outline" size="xs" class="rounded-full text-xs" @click="goLogs">
                <ExternalLink class="size-3.5" />
                查看调用追踪
              </Button>
              <Button variant="outline" size="xs" class="rounded-full text-xs" @click="goEvals">
                <FlaskConical class="size-3.5" />
                发起评测对比
              </Button>
            </div>
          </TabsContent>

          <TabsContent value="api" class="mt-4 space-y-4">
            <div class="grid grid-cols-3 gap-2">
              <div class="rounded-xl border border-border bg-surface-subtle p-3 text-center">
                <p class="text-[10.5px] text-muted-foreground">关联文件夹</p>
                <p class="mt-1 text-base font-bold tabular-nums">
                  {{ detail?.bindings.folder_count ?? 0 }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3 text-center">
                <p class="text-[10.5px] text-muted-foreground">历史对话</p>
                <p class="mt-1 text-base font-bold tabular-nums">
                  {{ detail?.bindings.conversation_count ?? 0 }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3 text-center">
                <p class="text-[10.5px] text-muted-foreground">评测任务</p>
                <p class="mt-1 text-base font-bold tabular-nums">
                  {{ detail?.bindings.eval_run_count ?? 0 }}
                </p>
              </div>
            </div>

            <div class="rounded-xl border border-border bg-surface-subtle p-3 text-xs">
              <p class="text-[11px] text-muted-foreground">模型标识（OpenAI 兼容接口）</p>
              <div class="mt-1.5 flex items-center justify-between gap-2">
                <code class="truncate font-mono text-[11.5px] font-medium">
                  agent:{{ agent?.id }}
                </code>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="复制模型标识"
                  @click="copyText('id', `agent:${agent?.id || ''}`)"
                >
                  <Check v-if="copiedKey === 'id'" class="size-3.5 text-emerald-600" />
                  <Copy v-else class="size-3.5" />
                </Button>
              </div>
              <p class="mt-1.5 text-[11px] text-muted-foreground">
                可见范围：{{ resolveAgentVisibilityLabel(agent?.visibility) }}
              </p>
            </div>

            <div class="space-y-1.5">
              <div class="flex items-center justify-between">
                <span class="text-xs font-medium">Python OpenAI SDK</span>
                <Button
                  variant="ghost"
                  size="xs"
                  class="h-6 text-[11px]"
                  @click="copyText('py', pythonSnippet)"
                >
                  <Check v-if="copiedKey === 'py'" class="size-3 text-emerald-600" />
                  <Copy v-else class="size-3" />
                  复制
                </Button>
              </div>
              <pre
                class="overflow-x-auto rounded-xl border border-border bg-surface-subtle p-3 font-mono text-[11px] leading-relaxed"
              ><code>{{ pythonSnippet }}</code></pre>
            </div>

            <div class="space-y-1.5">
              <div class="flex items-center justify-between">
                <span class="text-xs font-medium">cURL</span>
                <Button
                  variant="ghost"
                  size="xs"
                  class="h-6 text-[11px]"
                  @click="copyText('curl', curlSnippet)"
                >
                  <Check v-if="copiedKey === 'curl'" class="size-3 text-emerald-600" />
                  <Copy v-else class="size-3" />
                  复制
                </Button>
              </div>
              <pre
                class="overflow-x-auto rounded-xl border border-border bg-surface-subtle p-3 font-mono text-[11px] leading-relaxed"
              ><code>{{ curlSnippet }}</code></pre>
            </div>
          </TabsContent>
        </Tabs>
      </div>
    </SheetContent>

    <ConfirmDialog
      :open="!!rollbackTarget"
      title="回滚智能体版本"
      :message="`确定将「${agent?.name || ''}」回滚至 v${rollbackTarget?.version ?? ''}？系统将还原该版本快照并发布为新版本。`"
      confirm-text="确认回滚"
      :loading="rollingBack"
      @confirm="confirmRollback"
      @cancel="cancelRollback"
    />
  </Sheet>
</template>
