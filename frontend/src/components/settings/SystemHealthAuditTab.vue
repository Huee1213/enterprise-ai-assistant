<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Activity,
  CheckCircle2,
  ExternalLink,
  History,
  RefreshCw,
  RotateCcw,
  Server,
  XCircle,
} from '@lucide/vue'
import { resetAgentConfig } from '@/api/agentConfig'
import { useConfigAuditQuery } from '@/queries/agentConfig'
import { useAuthStore } from '@/stores/auth'
import type { AgentConfigResponse, HealthStatus } from '@/types'
import { formatDateTime, formatRelativeTime, formatUptime } from '@/utils/format'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

const props = defineProps<{
  health: HealthStatus | null
  healthLoading: boolean
  pollSeconds: number
  pollingEnabled: boolean
  canManageSettings: boolean
  configResponse: AgentConfigResponse | null
}>()

const emit = defineEmits<{
  refreshHealth: []
  changePoll: [seconds: number]
  configReset: []
}>()

const router = useRouter()
const auth = useAuthStore()
const auditQuery = useConfigAuditQuery(
  computed(() => props.canManageSettings),
  15,
)

const resetAllOpen = ref(false)
const resettingAll = ref(false)

const POLL_OPTIONS = [
  { label: '关闭', value: 0 },
  { label: '15s', value: 15 },
  { label: '30s', value: 30 },
  { label: '60s', value: 60 },
]

const ACTION_LABELS: Record<string, string> = {
  'agent_config.update': '更新运行配置',
  'agent_config.reset': '恢复默认配置',
  'agent_config.test_llm': '测试模型连通性',
  'workspace.create': '新建工作空间',
  'workspace.settings_update': '更新空间策略',
  'workspace.delete': '删除工作空间',
  'embedding.reindex': '触发全库重索引',
  'embedding.delete': '删除本地向量缓存',
}

const services = computed(() => props.health?.services ?? [])
const overriddenKeys = computed(() => props.configResponse?.overridden_keys ?? [])
const runtimeInfo = computed(() => props.configResponse?.runtime_info ?? null)
const auditItems = computed(() => auditQuery.data.value ?? [])

function isServiceHealthy(status: string) {
  return status === 'connected' || status === 'configured' || status === 'ok'
}

function actionLabel(action: string): string {
  return ACTION_LABELS[action] || action
}

function formatDetailSummary(detail: Record<string, unknown>): string {
  if (Array.isArray(detail.keys) && detail.keys.length > 0) {
    return `字段：${detail.keys.slice(0, 6).join(', ')}${detail.keys.length > 6 ? ' 等' : ''}`
  }
  if (typeof detail.section === 'string') {
    return `分区：${detail.section === 'all' ? '全部' : detail.section}`
  }
  if (typeof detail.model === 'string') {
    const okTxt = detail.ok === true ? '成功' : detail.ok === false ? '失败' : ''
    const lat = typeof detail.latency_ms === 'number' ? `${detail.latency_ms}ms` : ''
    return [detail.model, okTxt, lat].filter(Boolean).join(' · ')
  }
  if (typeof detail.name === 'string') {
    return `空间：${detail.name}`
  }
  const keys = Object.keys(detail)
  return keys.length ? keys.slice(0, 5).join(', ') : '—'
}

function selectPoll(sec: number) {
  emit('changePoll', sec)
}

function triggerRefresh() {
  emit('refreshHealth')
  if (props.canManageSettings) {
    void auditQuery.refetch()
  }
}

function askResetAll() {
  resetAllOpen.value = true
}

function cancelResetAll() {
  resetAllOpen.value = false
}

async function confirmResetAll() {
  if (resettingAll.value) return
  resettingAll.value = true
  try {
    await resetAgentConfig()
    resetAllOpen.value = false
    emit('configReset')
    toast.success('已恢复全部运行时配置为 .env 默认值')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '恢复全部配置失败')
  } finally {
    resettingAll.value = false
  }
}

function goLogs() {
  void router.push('/logs')
}

function goBatches() {
  void router.push('/batches')
}
</script>

<template>
  <div class="space-y-5">
    <!-- Health Overview & Polling -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="space-y-1">
          <div class="flex flex-wrap items-center gap-2">
            <h2 class="flex items-center gap-2 text-sm font-semibold">
              <Activity class="size-4" />
              基础设施健康状态
            </h2>
            <span
              class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
              :class="
                health?.status === 'healthy'
                  ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
              "
            >
              {{ health?.status === 'healthy' ? '核心服务正常' : health ? '部分降级' : '检测中' }}
            </span>
          </div>
          <p class="text-[11px] text-muted-foreground tabular-nums">
            版本 v{{ health?.version || '2.5.0' }}
            <span> · 运行时长 {{ formatUptime(health?.uptime_seconds) }}</span>
            <span v-if="health?.server_time" class="hidden sm:inline">
              · {{ health.server_time }}
            </span>
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <div
            class="flex items-center gap-0.5 rounded-full border border-border bg-surface-subtle p-0.5"
          >
            <span class="px-2 text-[10.5px] text-muted-foreground">轮询</span>
            <button
              v-for="opt in POLL_OPTIONS"
              :key="opt.value"
              type="button"
              class="rounded-full px-2 py-0.5 text-[10.5px] font-medium tabular-nums transition-colors"
              :class="
                (opt.value === 0 && !pollingEnabled) ||
                (pollingEnabled && pollSeconds === opt.value)
                  ? 'bg-primary text-primary-foreground'
                  : 'text-muted-foreground hover:text-foreground'
              "
              @click="selectPoll(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>
          <Button
            variant="outline"
            size="xs"
            class="rounded-full px-3 text-xs"
            :disabled="healthLoading"
            @click="triggerRefresh"
          >
            <RefreshCw class="size-3.5" :class="healthLoading ? 'animate-spin' : ''" />
            立即刷新
          </Button>
        </div>
      </div>

      <div class="grid gap-3 border-t border-border/60 pt-3.5 sm:grid-cols-2 lg:grid-cols-3">
        <div
          v-for="svc in services"
          :key="svc.name"
          class="flex items-start gap-2.5 rounded-xl border border-border/70 bg-surface-subtle p-3.5 transition-all duration-200 hover:border-foreground/25 hover:shadow-xs"
        >
          <Transition name="icon-swap" mode="out-in">
            <CheckCircle2
              v-if="isServiceHealthy(svc.status)"
              key="ok"
              class="mt-0.5 size-4 shrink-0 text-emerald-500"
            />
            <XCircle v-else key="warn" class="mt-0.5 size-4 shrink-0 text-amber-500" />
          </Transition>
          <div class="min-w-0">
            <p class="truncate text-xs font-medium">{{ svc.name }}</p>
            <p class="mt-0.5 truncate text-[11px] text-muted-foreground">
              {{ svc.info || svc.status }}
            </p>
          </div>
        </div>
      </div>
    </div>

    <!-- Admin Only: Runtime Environment & Overrides -->
    <div
      v-if="canManageSettings"
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="flex items-center gap-2 text-sm font-semibold">
          <Server class="size-4" />
          运行环境摘要与覆盖配置
        </h2>
        <Button
          variant="outline"
          size="xs"
          class="rounded-full border-destructive/35 px-3 text-xs text-destructive hover:bg-destructive/5"
          :disabled="overriddenKeys.length === 0 || resettingAll"
          @click="askResetAll"
        >
          <RotateCcw class="size-3.5" />
          恢复全部默认配置
        </Button>
      </div>

      <div
        v-if="runtimeInfo"
        class="grid gap-2.5 border-t border-border/60 pt-3.5 sm:grid-cols-2 lg:grid-cols-3"
      >
        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">运行环境 / 数据库</p>
          <p class="mt-1 font-mono text-xs font-medium">
            {{ runtimeInfo.environment }} · {{ runtimeInfo.database_engine }}
          </p>
        </div>
        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">Valkey / Taskiq 模式</p>
          <p class="mt-1 font-mono text-xs font-medium">
            {{ runtimeInfo.redis_mode }} · {{ runtimeInfo.taskiq_mode }}
          </p>
        </div>
        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">存储与大小上限</p>
          <p class="mt-1 font-mono text-xs font-medium tabular-nums">
            {{ runtimeInfo.storage_backend }} · 文档 {{ runtimeInfo.max_upload_size_mb }}MB / 头像
            {{ runtimeInfo.max_avatar_size_mb }}MB
          </p>
        </div>
        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">JWT 有效期</p>
          <p class="mt-1 font-mono text-xs font-medium tabular-nums">
            Access {{ runtimeInfo.access_token_expire_minutes }}m / Refresh
            {{ runtimeInfo.refresh_token_expire_days }}d
          </p>
        </div>
        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">加密密钥隔离</p>
          <p
            class="mt-1 text-xs font-medium"
            :class="
              runtimeInfo.encryption_key_dedicated
                ? 'text-emerald-700 dark:text-emerald-400'
                : 'text-amber-700 dark:text-amber-300'
            "
          >
            {{
              runtimeInfo.encryption_key_dedicated ? '独立 ENCRYPTION_KEY' : '派生自 JWT_SECRET_KEY'
            }}
          </p>
        </div>
        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">可观测性追踪</p>
          <p class="mt-1 font-mono text-xs font-medium">
            OTel {{ runtimeInfo.otel_enabled ? '已启用' : '关闭' }} · LangSmith
            {{ runtimeInfo.langsmith_tracing ? '已启用' : '关闭' }}
          </p>
        </div>
        <div
          class="rounded-xl border border-border/70 bg-surface-subtle p-3 sm:col-span-2 lg:col-span-3"
        >
          <p class="text-[11px] text-muted-foreground">外部检索 / 模型镜像地址</p>
          <p class="mt-1 break-all font-mono text-xs">
            SearXNG: {{ runtimeInfo.searxng_url }} · HF Mirror: {{ runtimeInfo.hf_endpoint }}
          </p>
        </div>
      </div>

      <div class="space-y-2 border-t border-border/60 pt-3.5">
        <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span class="font-medium"> 数据库覆盖项（{{ overriddenKeys.length }}） </span>
          <span
            v-if="configResponse?.updated_at"
            class="text-[11px] text-muted-foreground tabular-nums"
          >
            最近更新：{{ formatDateTime(configResponse.updated_at) }}
          </span>
        </div>
        <div v-if="overriddenKeys.length" class="flex flex-wrap gap-1.5">
          <Badge
            v-for="key in overriddenKeys"
            :key="key"
            variant="secondary"
            class="rounded-full font-mono text-[10.5px]"
          >
            {{ key }}
          </Badge>
        </div>
        <p v-else class="text-[11px] text-muted-foreground">
          当前全部运行时参数均使用服务端 <code class="font-mono">.env</code> 默认值。
        </p>
      </div>
    </div>

    <!-- Admin Only: Recent Config Audit Summary -->
    <div
      v-if="canManageSettings"
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="flex items-center gap-2 text-sm font-semibold">
          <History class="size-4" />
          最近配置变更审计
        </h2>
        <div class="flex items-center gap-1.5">
          <Button
            v-if="auth.hasPermission('batches.view')"
            variant="ghost"
            size="xs"
            class="rounded-full px-2.5 text-xs"
            @click="goBatches"
          >
            <ExternalLink class="size-3.5" />
            异步任务
          </Button>
          <Button
            v-if="auth.hasPermission('audit.view')"
            variant="ghost"
            size="xs"
            class="rounded-full px-2.5 text-xs"
            @click="goLogs"
          >
            <ExternalLink class="size-3.5" />
            日志与追踪
          </Button>
        </div>
      </div>

      <div
        v-if="!auditItems.length"
        class="rounded-xl border border-dashed border-border py-8 text-center text-xs text-muted-foreground"
      >
        暂无配置变更审计记录
      </div>

      <div v-else class="overflow-hidden rounded-xl border border-border">
        <div class="overflow-x-auto">
          <table class="w-full text-left text-xs">
            <thead
              class="border-b border-border bg-surface-subtle text-[11px] font-medium text-muted-foreground"
            >
              <tr>
                <th class="px-3.5 py-2">操作</th>
                <th class="px-3.5 py-2">操作人</th>
                <th class="px-3.5 py-2">摘要</th>
                <th class="px-3.5 py-2 text-right">时间</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-border/70">
              <tr
                v-for="item in auditItems"
                :key="item.id"
                class="transition-colors hover:bg-surface-subtle"
              >
                <td class="whitespace-nowrap px-3.5 py-2.5 font-medium text-foreground">
                  {{ actionLabel(item.action) }}
                </td>
                <td
                  class="whitespace-nowrap px-3.5 py-2.5 font-mono text-[11.5px] text-muted-foreground"
                >
                  {{ item.username || 'system' }}
                </td>
                <td class="max-w-xs truncate px-3.5 py-2.5 text-[11.5px] text-muted-foreground">
                  {{ formatDetailSummary(item.detail) }}
                </td>
                <td
                  class="whitespace-nowrap px-3.5 py-2.5 text-right text-[11px] text-muted-foreground tabular-nums"
                >
                  {{ formatRelativeTime(item.created_at) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <ConfirmDialog
      :open="resetAllOpen"
      title="恢复全部默认配置"
      message="将清除数据库中全部运行时配置覆盖项（LLM、Embedding、检索、Agent），统一回退到服务端 .env 默认值并广播热同步。确认继续？"
      confirm-text="全部恢复默认"
      destructive
      :loading="resettingAll"
      @confirm="confirmResetAll"
      @cancel="cancelResetAll"
    />
  </div>
</template>
