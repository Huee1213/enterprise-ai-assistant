<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Activity,
  Bot,
  Building2,
  Cpu,
  KeyRound,
  Shield,
  SlidersHorizontal,
  User as UserIcon,
} from '@lucide/vue'
import { useAgentConfigQuery, useInvalidateAgentConfig } from '@/queries/agentConfig'
import { useHealthQuery } from '@/queries/health'
import { useInvalidateWorkspaces, useWorkspacesQuery } from '@/queries/workspaces'
import { useAuthStore } from '@/stores/auth'
import AgentRuntimeTab from '@/components/settings/AgentRuntimeTab.vue'
import ModelsEmbeddingTab from '@/components/settings/ModelsEmbeddingTab.vue'
import PersonalApiKeysTab from '@/components/settings/PersonalApiKeysTab.vue'
import PersonalSettingsTab from '@/components/settings/PersonalSettingsTab.vue'
import RetrievalSettingsTab from '@/components/settings/RetrievalSettingsTab.vue'
import SystemHealthAuditTab from '@/components/settings/SystemHealthAuditTab.vue'
import WorkspaceGovernanceTab from '@/components/settings/WorkspaceGovernanceTab.vue'
import { Badge } from '@/components/ui/badge'

type SettingsTabKey =
  'preferences' | 'api-keys' | 'workspace' | 'models' | 'retrieval' | 'agent' | 'system'

interface NavItem {
  key: SettingsTabKey
  label: string
  icon: typeof UserIcon
  adminOnly?: boolean
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const canManageSettings = computed(
  () => auth.effectiveIsAdmin && auth.hasPermission('agent.config'),
)

const isPreviewingMember = computed(() => auth.isAdmin && !auth.effectiveIsAdmin)

const workspacesQuery = useWorkspacesQuery(computed(() => auth.isLoggedIn))
const invalidateWorkspaces = useInvalidateWorkspaces()
const agentConfigQuery = useAgentConfigQuery(canManageSettings)
const invalidateAgentConfig = useInvalidateAgentConfig()
const healthQuery = useHealthQuery({ poll: true })

const pollingEnabled = ref(false)
const activeTab = ref<SettingsTabKey>('preferences')

const navGroups = computed(() => {
  const groups: Array<{ title: string; items: NavItem[] }> = [
    {
      title: '个人与账号',
      items: [
        { key: 'preferences', label: '个人偏好与会话', icon: UserIcon },
        { key: 'api-keys', label: '我的 API 密钥', icon: KeyRound },
      ],
    },
  ]
  if (canManageSettings.value) {
    groups.push({
      title: '平台治理与引擎',
      items: [
        { key: 'workspace', label: '工作空间与安全', icon: Building2, adminOnly: true },
        { key: 'models', label: '大模型与向量引擎', icon: Cpu, adminOnly: true },
        { key: 'retrieval', label: '检索、重排与分块', icon: SlidersHorizontal, adminOnly: true },
        { key: 'agent', label: '智能体运行时与工具', icon: Bot, adminOnly: true },
      ],
    })
  }
  groups.push({
    title: '监控与诊断',
    items: [
      {
        key: 'system',
        label: canManageSettings.value ? '运行状态与审计' : '运行状态',
        icon: Activity,
      },
    ],
  })
  return groups
})

const flatNavItems = computed(() => navGroups.value.flatMap((g) => g.items))
const allowedTabKeys = computed(() => new Set(flatNavItems.value.map((i) => i.key)))

function resolveTabFromQuery(raw: unknown): SettingsTabKey {
  const val = typeof raw === 'string' ? raw : ''
  if (allowedTabKeys.value.has(val as SettingsTabKey)) {
    return val as SettingsTabKey
  }
  return canManageSettings.value ? 'workspace' : 'preferences'
}

watch(
  [() => route.query.tab, canManageSettings],
  ([tabQuery]) => {
    const resolved = resolveTabFromQuery(tabQuery)
    if (activeTab.value !== resolved) {
      activeTab.value = resolved
    }
  },
  { immediate: true },
)

const activeWorkspace = computed(() => {
  const p = workspacesQuery.data.value
  if (!p?.items?.length) return null
  return p.items.find((w) => w.id === p.active_workspace_id) ?? p.items[0] ?? null
})

const overriddenCount = computed(() => agentConfigQuery.data.value?.overridden_keys?.length ?? 0)

function selectTab(key: SettingsTabKey) {
  if (!allowedTabKeys.value.has(key)) return
  activeTab.value = key
  void router.replace({ query: { ...route.query, tab: key } })
}

function handleTabFromChild(key: string) {
  selectTab(key as SettingsTabKey)
}

async function handleWorkspacesRefresh() {
  await invalidateWorkspaces()
  if (canManageSettings.value) {
    await invalidateAgentConfig()
  }
}

async function handleConfigUpdated() {
  await Promise.all([invalidateAgentConfig(), healthQuery.refetch()])
}

function handleRefreshHealth() {
  void healthQuery.refetch()
}

function handleChangePoll(seconds: number) {
  if (seconds <= 0) {
    healthQuery.stopPolling()
    pollingEnabled.value = false
    return
  }
  if (!pollingEnabled.value) {
    pollingEnabled.value = true
    healthQuery.startPolling()
  }
  healthQuery.setRefreshSeconds(seconds)
}

onUnmounted(() => {
  if (pollingEnabled.value) {
    healthQuery.stopPolling()
    pollingEnabled.value = false
  }
})
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-5xl space-y-6">
      <!-- Page Header -->
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">系统设置</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            {{
              canManageSettings
                ? '统一管理个人偏好、工作空间治理、大模型与向量引擎及系统运行状态'
                : '管理个人外观偏好、对话习惯、登录会话并查看服务健康状态'
            }}
          </p>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <span
            class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-[11px] font-medium"
          >
            <span
              class="size-1.5 rounded-full"
              :class="
                healthQuery.data.value?.status === 'healthy' ? 'bg-emerald-500' : 'bg-amber-500'
              "
            />
            {{
              healthQuery.data.value?.status === 'healthy'
                ? '系统运行正常'
                : healthQuery.data.value
                  ? '部分服务降级'
                  : '状态检测中'
            }}
          </span>
          <Badge variant="secondary" class="rounded-full font-mono text-[10.5px]">
            v{{ healthQuery.data.value?.version || '2.5.0' }}
          </Badge>
          <Badge
            v-if="canManageSettings && overriddenCount > 0"
            variant="outline"
            class="rounded-full text-[10.5px] tabular-nums"
          >
            已覆盖 {{ overriddenCount }} 项
          </Badge>
        </div>
      </div>

      <!-- Member Perspective Notice -->
      <div
        v-if="isPreviewingMember"
        class="flex items-center gap-2 rounded-2xl border border-amber-500/30 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-700 dark:text-amber-300"
      >
        <Shield class="size-4 shrink-0" />
        <span
          >当前处于「成员视角」，仅展示普通成员可见的个人偏好与系统状态。切回顶栏「管理员视角」可管理平台配置。</span
        >
      </div>

      <!-- Mobile Horizontal Navigation -->
      <div class="flex gap-1.5 overflow-x-auto pb-1 lg:hidden">
        <button
          v-for="item in flatNavItems"
          :key="item.key"
          type="button"
          class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-all"
          :class="
            activeTab === item.key
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-card text-muted-foreground hover:text-foreground'
          "
          @click="selectTab(item.key)"
        >
          <component :is="item.icon" class="size-3.5" />
          {{ item.label }}
        </button>
      </div>

      <!-- Desktop Split Layout -->
      <div class="grid gap-6 lg:grid-cols-12">
        <aside class="hidden lg:col-span-3 lg:block">
          <nav class="sticky top-0 space-y-5">
            <div v-for="group in navGroups" :key="group.title" class="space-y-1">
              <p class="px-2.5 pb-1 text-[11px] font-medium text-muted-foreground">
                {{ group.title }}
              </p>
              <button
                v-for="item in group.items"
                :key="item.key"
                type="button"
                class="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[13px] transition-all duration-150 active:scale-[0.98]"
                :class="
                  activeTab === item.key
                    ? 'bg-accent font-medium text-foreground'
                    : 'text-foreground/80 hover:bg-accent/60 hover:text-foreground'
                "
                @click="selectTab(item.key)"
              >
                <component
                  :is="item.icon"
                  class="size-4 shrink-0"
                  :class="activeTab === item.key ? 'text-foreground' : 'text-muted-foreground'"
                />
                <span class="truncate">{{ item.label }}</span>
              </button>
            </div>
          </nav>
        </aside>

        <section class="min-w-0 lg:col-span-9">
          <Transition name="panel-fade" mode="out-in">
            <PersonalSettingsTab v-if="activeTab === 'preferences'" key="preferences" />
            <PersonalApiKeysTab v-else-if="activeTab === 'api-keys'" key="api-keys" />
            <WorkspaceGovernanceTab
              v-else-if="activeTab === 'workspace' && canManageSettings"
              key="workspace"
              :payload="workspacesQuery.data.value ?? null"
              :runtime-info="agentConfigQuery.data.value?.runtime_info"
              @refresh="handleWorkspacesRefresh"
            />
            <ModelsEmbeddingTab
              v-else-if="activeTab === 'models' && canManageSettings"
              key="models"
              :config-response="agentConfigQuery.data.value ?? null"
              :enabled="canManageSettings"
              @updated="handleConfigUpdated"
            />
            <RetrievalSettingsTab
              v-else-if="activeTab === 'retrieval' && canManageSettings"
              key="retrieval"
              :config-response="agentConfigQuery.data.value ?? null"
              @updated="handleConfigUpdated"
            />
            <AgentRuntimeTab
              v-else-if="activeTab === 'agent' && canManageSettings"
              key="agent"
              :config-response="agentConfigQuery.data.value ?? null"
              :active-workspace="activeWorkspace"
              @updated="handleConfigUpdated"
              @goto-tab="handleTabFromChild"
            />
            <SystemHealthAuditTab
              v-else
              key="system"
              :health="healthQuery.data.value ?? null"
              :health-loading="healthQuery.isLoading.value"
              :poll-seconds="healthQuery.refreshSeconds.value"
              :polling-enabled="pollingEnabled"
              :can-manage-settings="canManageSettings"
              :config-response="agentConfigQuery.data.value ?? null"
              @refresh-health="handleRefreshHealth"
              @change-poll="handleChangePoll"
              @config-reset="handleConfigUpdated"
            />
          </Transition>
        </section>
      </div>
    </div>
  </div>
</template>
