<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import type { EChartsCoreOption } from 'echarts/core'
import {
  Activity,
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from '@lucide/vue'
import { verifyApiKey, verifyMyApiKey } from '@/api/apiKeys'
import { useApiKeyDetailQuery } from '@/queries/apiKeys'
import { useThemeStore } from '@/stores/theme'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import type { ApiKeyItem, ApiKeyVerifyResponse } from '@/types'
import BaseEChart from '@/components/charts/BaseEChart.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

interface Props {
  open: boolean
  keyId: string | null
  personalMode?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  personalMode: false,
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  edit: [item: ApiKeyItem]
  rotate: [item: ApiKeyItem]
}>()

const router = useRouter()
const theme = useThemeStore()

const rangeDays = ref(14)
const verifyRawInput = ref('')
const verifying = ref(false)
const verifyResult = ref<ApiKeyVerifyResponse | null>(null)
const copiedSnippet = ref<string | null>(null)

const detailQuery = useApiKeyDetailQuery(
  computed(() => props.keyId),
  rangeDays,
  computed(() => props.personalMode),
  computed(() => props.open),
)

const detail = computed(() => detailQuery.data.value ?? null)
const keyItem = computed(() => detail.value?.key ?? null)

watch(
  () => [props.open, props.keyId],
  () => {
    verifyResult.value = null
    verifyRawInput.value = ''
  },
)

const apiOrigin = computed(() =>
  typeof window !== 'undefined' && window.location?.origin
    ? `${window.location.origin}/api/v1`
    : '/api/v1',
)

const statusBadge = computed(() => {
  const eff = keyItem.value?.effective_status || keyItem.value?.status || 'active'
  if (eff === 'active') {
    return { label: '生效中', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  }
  if (eff === 'expiring_soon') {
    return { label: '即将过期', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  if (eff === 'expired') {
    return { label: '已过期', cls: 'bg-destructive/10 text-destructive' }
  }
  if (eff === 'disabled') {
    return { label: '已暂停', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  return { label: '已吊销', cls: 'bg-muted text-muted-foreground' }
})

const chartOption = computed<EChartsCoreOption>(() => {
  const daily = detail.value?.daily ?? []
  const isDark = theme.isDark
  const primaryColor = isDark ? '#F4F4F2' : '#141413'
  const secondaryColor = isDark ? '#A8A8A4' : '#70706C'
  const axisColor = isDark ? '#A1A19D' : '#6B6B67'
  const gridColor = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(20,20,19,0.07)'
  const areaFill = isDark ? 'rgba(244,244,242,0.08)' : 'rgba(20,20,19,0.05)'

  return {
    tooltip: { trigger: 'axis' },
    legend: {
      bottom: 0,
      textStyle: { color: axisColor, fontSize: 11 },
    },
    grid: { top: 20, left: 42, right: 48, bottom: 42 },
    xAxis: {
      type: 'category',
      data: daily.map((d) => d.date),
      axisLabel: { color: axisColor, fontSize: 10 },
      axisLine: { lineStyle: { color: gridColor } },
    },
    yAxis: [
      {
        type: 'value',
        name: '调用',
        nameTextStyle: { color: axisColor, fontSize: 10 },
        axisLabel: { color: axisColor, fontSize: 10 },
        splitLine: { lineStyle: { color: gridColor } },
      },
      {
        type: 'value',
        name: 'Token',
        nameTextStyle: { color: axisColor, fontSize: 10 },
        axisLabel: { color: axisColor, fontSize: 10 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '调用次数',
        type: 'bar',
        yAxisIndex: 0,
        barMaxWidth: 16,
        itemStyle: { color: secondaryColor, borderRadius: [4, 4, 0, 0] },
        data: daily.map((d) => d.requests),
      },
      {
        name: 'Token 消耗',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        symbolSize: 4,
        lineStyle: { color: primaryColor, width: 2 },
        itemStyle: { color: primaryColor },
        areaStyle: { color: areaFill },
        data: daily.map((d) => d.tokens),
      },
    ],
  }
})

const selectedModelHint = computed(() => keyItem.value?.allowed_models?.[0] || '')

const openaiPySnippet = computed(
  () => `from openai import OpenAI

client = OpenAI(
    base_url="${apiOrigin.value}/openai",
    api_key="sk-ent-YOUR_KEY",
)

stream = client.chat.completions.create(
    model="${selectedModelHint.value}",
    messages=[{"role": "user", "content": "请总结本季度关键制度更新"}],
    stream=True,
)
for chunk in stream:
    delta = chunk.choices[0].delta.content if chunk.choices else None
    if delta:
        print(delta, end="", flush=True)`,
)

const openaiTsSnippet = computed(
  () => `import OpenAI from 'openai'

const client = new OpenAI({
  baseURL: '${apiOrigin.value}/openai',
  apiKey: 'sk-ent-YOUR_KEY',
})

const resp = await client.chat.completions.create({
  model: '${selectedModelHint.value}',
  messages: [{ role: 'user', content: '查询差旅住宿报销标准' }],
})
console.log(resp.choices[0]?.message?.content)`,
)

const nativeCurlSnippet = computed(
  () => `curl -N -X POST ${apiOrigin.value}/chat/stream \\
  -H "Authorization: Bearer sk-ent-YOUR_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"message":"总结企业差旅报销标准","mode":"rag","kb_ids":[]}'`,
)

function setDays(d: number) {
  rangeDays.value = d
}

function handleOpenChange(val: boolean) {
  emit('update:open', val)
}

function handleEditClick() {
  if (keyItem.value) emit('edit', keyItem.value)
}

function handleRotateClick() {
  if (keyItem.value) emit('rotate', keyItem.value)
}

function jumpToLogs() {
  if (!keyItem.value) return
  emit('update:open', false)
  void router.push({ path: '/logs', query: { api_key_id: keyItem.value.id } })
}

async function copyCode(id: string, text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedSnippet.value = id
    toast.success('已复制接入代码')
    window.setTimeout(() => {
      if (copiedSnippet.value === id) copiedSnippet.value = null
    }, 1500)
  } catch {
    toast.info('请手动选中复制')
  }
}

async function runVerify() {
  if (!props.keyId || verifying.value) return
  verifying.value = true
  try {
    verifyResult.value = props.personalMode
      ? await verifyMyApiKey(props.keyId, verifyRawInput.value.trim())
      : await verifyApiKey(props.keyId, verifyRawInput.value.trim())
    if (verifyResult.value.ok) {
      toast.success('在线策略自检通过')
    } else {
      toast.warning('自检发现异常项，请查看诊断详情')
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '自检失败')
  } finally {
    verifying.value = false
  }
}
</script>

<template>
  <Sheet :open="open" @update:open="handleOpenChange">
    <SheetContent side="right" class="flex w-[92vw] flex-col gap-0 p-0 sm:max-w-2xl">
      <SheetHeader class="border-b border-border px-6 py-4">
        <div class="flex flex-wrap items-start justify-between gap-2 pr-6">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <KeyRound class="size-4 shrink-0 text-muted-foreground" />
              <SheetTitle class="truncate text-base">
                {{ keyItem?.name || 'API 密钥详情' }}
              </SheetTitle>
              <span
                v-if="keyItem"
                class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                :class="statusBadge.cls"
              >
                {{ statusBadge.label }}
              </span>
              <span
                v-if="keyItem"
                class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] text-muted-foreground"
              >
                {{ keyItem.owner_type === 'personal' ? '个人密钥' : '空间密钥' }}
              </span>
            </div>
            <SheetDescription class="mt-1 font-mono text-xs">
              {{ keyItem?.key_prefix || '' }}
              <span v-if="keyItem?.description" class="font-sans">
                · {{ keyItem.description }}
              </span>
            </SheetDescription>
          </div>
          <div v-if="keyItem && keyItem.status !== 'revoked'" class="flex items-center gap-1.5">
            <Button variant="outline" size="xs" class="rounded-full" @click="handleEditClick">
              编辑
            </Button>
            <Button variant="outline" size="xs" class="rounded-full" @click="handleRotateClick">
              <RefreshCw class="size-3" />
              轮换
            </Button>
          </div>
        </div>
      </SheetHeader>

      <div class="flex-1 overflow-y-auto px-6 py-5">
        <div
          v-if="detailQuery.isLoading.value && !detail"
          class="py-12 text-center text-xs text-muted-foreground"
        >
          正在加载密钥详情...
        </div>

        <Tabs v-else-if="detail && keyItem" default-value="overview" class="space-y-4">
          <TabsList class="grid w-full grid-cols-4 bg-muted">
            <TabsTrigger value="overview" class="text-xs">概览与用量</TabsTrigger>
            <TabsTrigger value="logs" class="text-xs">调用与审计</TabsTrigger>
            <TabsTrigger value="security" class="text-xs">策略与自检</TabsTrigger>
            <TabsTrigger value="snippets" class="text-xs">快速接入</TabsTrigger>
          </TabsList>

          <!-- Tab 1: Overview & ECharts -->
          <TabsContent value="overview" class="space-y-4">
            <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[11px] text-muted-foreground">区间调用</p>
                <p class="mt-1 text-lg font-bold tracking-tight tabular-nums">
                  {{ detail.usage_summary.requests.toLocaleString() }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[11px] text-muted-foreground">Token 消耗</p>
                <p class="mt-1 text-lg font-bold tracking-tight tabular-nums">
                  {{ detail.usage_summary.tokens.toLocaleString() }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[11px] text-muted-foreground">平均耗时</p>
                <p class="mt-1 text-lg font-bold tracking-tight tabular-nums">
                  {{ detail.usage_summary.avg_latency_ms }}ms
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[11px] text-muted-foreground">错误率</p>
                <p class="mt-1 text-lg font-bold tracking-tight tabular-nums">
                  {{ detail.usage_summary.error_rate }}%
                </p>
              </div>
            </div>

            <!-- 30d Quota bar -->
            <div class="rounded-xl border border-border p-3.5">
              <div class="flex items-center justify-between text-xs">
                <span class="font-medium text-foreground">近 30 日 Token 配额</span>
                <span class="font-mono text-muted-foreground tabular-nums">
                  {{ (keyItem.tokens_30d ?? 0).toLocaleString() }} /
                  {{
                    keyItem.monthly_token_quota != null
                      ? keyItem.monthly_token_quota.toLocaleString()
                      : '不限'
                  }}
                </span>
              </div>
              <Progress
                v-if="keyItem.monthly_token_quota != null"
                :model-value="keyItem.quota_percent ?? 0"
                class="mt-2 h-2"
              />
            </div>

            <!-- Trend chart -->
            <div class="rounded-2xl border border-border bg-card p-4">
              <div class="mb-2 flex items-center justify-between">
                <p class="text-xs font-semibold text-foreground">调用量与 Token 消耗趋势</p>
                <div class="flex items-center gap-1 rounded-full bg-muted p-0.5">
                  <button
                    v-for="d in [7, 14, 30]"
                    :key="d"
                    type="button"
                    class="rounded-full px-2.5 py-0.5 text-[11px] transition-colors"
                    :class="
                      rangeDays === d
                        ? 'bg-card font-medium text-foreground shadow-xs'
                        : 'text-muted-foreground hover:text-foreground'
                    "
                    @click="setDays(d)"
                  >
                    {{ d }}天
                  </button>
                </div>
              </div>
              <BaseEChart :option="chartOption" height="220px" />
            </div>

            <!-- Metadata -->
            <dl
              class="grid grid-cols-2 gap-x-4 gap-y-2.5 rounded-xl border border-border p-4 text-xs"
            >
              <div>
                <dt class="text-muted-foreground">签发人</dt>
                <dd class="mt-0.5 font-medium">{{ keyItem.created_by || '—' }}</dd>
              </div>
              <div>
                <dt class="text-muted-foreground">累计 API 请求（含非 LLM）</dt>
                <dd class="mt-0.5 font-mono tabular-nums">
                  {{ (keyItem.request_count ?? 0).toLocaleString() }}
                </dd>
              </div>
              <div>
                <dt class="text-muted-foreground">最近使用时间</dt>
                <dd class="mt-0.5">
                  {{ keyItem.last_used_at ? formatRelativeTime(keyItem.last_used_at) : '未使用' }}
                </dd>
              </div>
              <div>
                <dt class="text-muted-foreground">最近来源 IP</dt>
                <dd class="mt-0.5 font-mono">{{ keyItem.last_used_ip || '—' }}</dd>
              </div>
              <div>
                <dt class="text-muted-foreground">过期时间</dt>
                <dd class="mt-0.5 font-mono">
                  {{ keyItem.expires_at ? formatDateTime(keyItem.expires_at) : '长期有效' }}
                </dd>
              </div>
              <div>
                <dt class="text-muted-foreground">轮换溯源</dt>
                <dd class="mt-0.5 font-mono">
                  {{ keyItem.rotated_from_prefix || '初始签发' }}
                </dd>
              </div>
            </dl>
          </TabsContent>

          <!-- Tab 2: Recent Traces & Audit -->
          <TabsContent value="logs" class="space-y-4">
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <p class="text-xs font-semibold text-foreground">最近 15 条 LLM 调用记录</p>
                <Button
                  v-if="!personalMode"
                  variant="ghost"
                  size="xs"
                  class="text-xs"
                  @click="jumpToLogs"
                >
                  在日志追踪中查看全部
                  <ExternalLink class="size-3" />
                </Button>
              </div>
              <div class="divide-y divide-border rounded-xl border border-border text-xs">
                <div
                  v-for="tr in detail.recent_traces"
                  :key="tr.id"
                  class="flex items-center justify-between gap-2 px-3.5 py-2.5"
                >
                  <div class="min-w-0">
                    <p class="truncate font-medium text-foreground">
                      {{ tr.query_preview || `${tr.mode} 调用` }}
                    </p>
                    <p class="font-mono text-[10.5px] text-muted-foreground">
                      {{ tr.id }} · {{ tr.model }} · {{ tr.mode }} ·
                      {{ formatDateTime(tr.timestamp) }}
                    </p>
                  </div>
                  <div class="shrink-0 text-right font-mono text-[11px] tabular-nums">
                    <p>{{ tr.total_tokens }} tok</p>
                    <p class="text-muted-foreground">{{ tr.latency_ms }}ms</p>
                  </div>
                </div>
                <div
                  v-if="!detail.recent_traces.length"
                  class="py-6 text-center text-muted-foreground"
                >
                  暂无 LLM 调用记录
                </div>
              </div>
            </div>

            <div class="space-y-2">
              <p class="text-xs font-semibold text-foreground">密钥操作审计时间线</p>
              <div class="divide-y divide-border rounded-xl border border-border text-xs">
                <div
                  v-for="a in detail.audit_logs"
                  :key="a.id"
                  class="flex items-center justify-between gap-2 px-3.5 py-2"
                >
                  <div>
                    <span class="font-mono font-medium">{{ a.action }}</span>
                    <span class="ml-2 text-muted-foreground">{{ a.username }}</span>
                  </div>
                  <span class="font-mono text-[10.5px] text-muted-foreground">
                    {{ formatDateTime(a.created_at) }}
                  </span>
                </div>
                <div
                  v-if="!detail.audit_logs.length"
                  class="py-6 text-center text-muted-foreground"
                >
                  暂无审计事件
                </div>
              </div>
            </div>
          </TabsContent>

          <!-- Tab 3: Security Policies & Diagnostics -->
          <TabsContent value="security" class="space-y-4">
            <div class="space-y-3 rounded-xl border border-border p-4 text-xs">
              <div>
                <p class="text-muted-foreground">权限范围（Scopes）</p>
                <div class="mt-1.5 flex flex-wrap gap-1.5">
                  <span
                    v-for="sc in keyItem.scopes"
                    :key="sc"
                    class="rounded-full bg-surface-pill px-2.5 py-0.5 font-mono text-[11px]"
                  >
                    {{ sc }}
                  </span>
                </div>
              </div>
              <div>
                <p class="text-muted-foreground">IP / CIDR 白名单</p>
                <p v-if="!keyItem.allowed_ips?.length" class="mt-1 text-foreground">不限来源 IP</p>
                <div v-else class="mt-1.5 flex flex-wrap gap-1.5">
                  <span
                    v-for="ip in keyItem.allowed_ips"
                    :key="ip"
                    class="rounded-full bg-surface-pill px-2.5 py-0.5 font-mono text-[11px]"
                  >
                    {{ ip }}
                  </span>
                </div>
              </div>
              <div>
                <p class="text-muted-foreground">限定知识库</p>
                <p v-if="!keyItem.allowed_kb_names?.length" class="mt-1 text-foreground">
                  沿用签发者知识库 ACL
                </p>
                <div v-else class="mt-1.5 flex flex-wrap gap-1.5">
                  <span
                    v-for="kb in keyItem.allowed_kb_names"
                    :key="kb.id"
                    class="rounded-full bg-surface-pill px-2.5 py-0.5 text-[11px]"
                  >
                    {{ kb.name }}
                  </span>
                </div>
              </div>
              <div>
                <p class="text-muted-foreground">限定模型</p>
                <p v-if="!keyItem.allowed_models?.length" class="mt-1 text-foreground">不限模型</p>
                <div v-else class="mt-1.5 flex flex-wrap gap-1.5">
                  <span
                    v-for="m in keyItem.allowed_models"
                    :key="m"
                    class="rounded-full bg-surface-pill px-2.5 py-0.5 font-mono text-[11px]"
                  >
                    {{ m }}
                  </span>
                </div>
              </div>
            </div>

            <div class="space-y-3 rounded-xl border border-border bg-surface-subtle p-4">
              <div class="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                <ShieldCheck class="size-4 text-muted-foreground" />
                在线策略与连通性自检
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <Input
                  v-model="verifyRawInput"
                  placeholder="选填：粘贴 sk-ent-... 明文以核对 SHA-256 摘要"
                  class="h-9 min-w-[220px] flex-1 font-mono text-xs"
                />
                <Button
                  size="sm"
                  class="rounded-full px-4"
                  :disabled="verifying"
                  @click="runVerify"
                >
                  <Activity class="size-3.5" />
                  {{ verifying ? '检测中...' : '执行自检' }}
                </Button>
              </div>
              <div v-if="verifyResult" class="space-y-2 pt-1">
                <div
                  v-for="ck in verifyResult.checks"
                  :key="ck.name"
                  class="flex items-start gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs"
                >
                  <CheckCircle2
                    v-if="ck.status === 'ok'"
                    class="mt-0.5 size-3.5 shrink-0 text-emerald-600"
                  />
                  <AlertTriangle
                    v-else-if="ck.status === 'warn'"
                    class="mt-0.5 size-3.5 shrink-0 text-amber-600"
                  />
                  <XCircle v-else class="mt-0.5 size-3.5 shrink-0 text-destructive" />
                  <div>
                    <p class="font-medium text-foreground">{{ ck.name }}</p>
                    <p class="text-[11px] text-muted-foreground">{{ ck.message }}</p>
                  </div>
                </div>
              </div>
            </div>
          </TabsContent>

          <!-- Tab 4: Tailored Snippets -->
          <TabsContent value="snippets" class="space-y-4">
            <div class="space-y-1.5">
              <div class="flex items-center justify-between">
                <p class="text-xs font-medium text-foreground">OpenAI Python SDK（流式）</p>
                <Button variant="ghost" size="xs" @click="copyCode('py', openaiPySnippet)">
                  <Check v-if="copiedSnippet === 'py'" class="size-3 text-emerald-600" />
                  <Copy v-else class="size-3" />
                  复制
                </Button>
              </div>
              <pre
                class="overflow-x-auto rounded-xl border border-border bg-surface-subtle p-3.5 font-mono text-[11.5px] leading-relaxed"
              ><code>{{ openaiPySnippet }}</code></pre>
            </div>

            <div class="space-y-1.5">
              <div class="flex items-center justify-between">
                <p class="text-xs font-medium text-foreground">OpenAI TypeScript SDK</p>
                <Button variant="ghost" size="xs" @click="copyCode('ts', openaiTsSnippet)">
                  <Check v-if="copiedSnippet === 'ts'" class="size-3 text-emerald-600" />
                  <Copy v-else class="size-3" />
                  复制
                </Button>
              </div>
              <pre
                class="overflow-x-auto rounded-xl border border-border bg-surface-subtle p-3.5 font-mono text-[11.5px] leading-relaxed"
              ><code>{{ openaiTsSnippet }}</code></pre>
            </div>

            <div class="space-y-1.5">
              <div class="flex items-center justify-between">
                <p class="text-xs font-medium text-foreground">原生 /chat/stream cURL</p>
                <Button variant="ghost" size="xs" @click="copyCode('curl', nativeCurlSnippet)">
                  <Check v-if="copiedSnippet === 'curl'" class="size-3 text-emerald-600" />
                  <Copy v-else class="size-3" />
                  复制
                </Button>
              </div>
              <pre
                class="overflow-x-auto rounded-xl border border-border bg-surface-subtle p-3.5 font-mono text-[11.5px] leading-relaxed"
              ><code>{{ nativeCurlSnippet }}</code></pre>
            </div>
          </TabsContent>
        </Tabs>
      </div>
    </SheetContent>
  </Sheet>
</template>
