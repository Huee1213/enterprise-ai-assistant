<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Building2,
  CheckCircle2,
  Lock,
  Plus,
  RotateCcw,
  Save,
  Shield,
  ShieldAlert,
  Star,
  Trash2,
} from '@lucide/vue'
import {
  createWorkspace,
  deleteWorkspace,
  setActiveWorkspace,
  updateWorkspaceSettings,
} from '@/api/workspaces'
import type { RuntimeInfo, WorkspaceItem, WorkspacesPayload } from '@/types'
import { formatCompactNumber } from '@/utils/format'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { Switch } from '@/components/ui/switch'

const props = defineProps<{
  payload: WorkspacesPayload | null
  runtimeInfo?: RuntimeInfo
}>()

const emit = defineEmits<{
  refresh: []
}>()

const router = useRouter()

function goToUsageQuotas() {
  void router.push({ path: '/usage', query: { tab: 'quotas' } })
}

const QUOTA_PRESETS = [
  { label: '10M', value: 10_000_000 },
  { label: '50M', value: 50_000_000 },
  { label: '68M', value: 68_000_000 },
  { label: '200M', value: 200_000_000 },
  { label: '500M', value: 500_000_000 },
]

const selectedId = ref('')
const draftName = ref('')
const draftQuota = ref('68000000')
const draftBudgetUsd = ref('')
const draftAlertThreshold = ref('80')
const draftQuotaEnforce = ref(false)
const draftSso = ref(true)
const draftHitl = ref(true)
const saving = ref(false)
const switchingId = ref('')

const createDialogOpen = ref(false)
const newName = ref('')
const newSlug = ref('')
const newQuota = ref('68000000')
const newSso = ref(true)
const newHitl = ref(true)
const creating = ref(false)

const deleteTarget = ref<WorkspaceItem | null>(null)
const deleting = ref(false)

const workspaces = computed(() => props.payload?.items ?? [])
const activeWorkspaceId = computed(() => props.payload?.active_workspace_id ?? '')
const usedTokens30d = computed(() => props.payload?.quota?.used_tokens_30d ?? 0)

const selectedWorkspace = computed<WorkspaceItem | null>(() => {
  return (
    workspaces.value.find((w) => w.id === selectedId.value) ??
    workspaces.value.find((w) => w.id === activeWorkspaceId.value) ??
    workspaces.value[0] ??
    null
  )
})

function syncDraftFrom(ws: WorkspaceItem | null) {
  if (!ws) return
  draftName.value = ws.name
  draftQuota.value = String(ws.monthly_token_quota)
  draftBudgetUsd.value = ws.monthly_budget_usd != null ? String(ws.monthly_budget_usd) : ''
  draftAlertThreshold.value = String(ws.quota_alert_threshold ?? 80)
  draftQuotaEnforce.value = Boolean(ws.quota_enforce)
  draftSso.value = ws.sso_conflict_enabled
  draftHitl.value = ws.hitl_enforced
}

watch(
  () => props.payload,
  (p) => {
    if (!p?.items?.length) return
    if (!selectedId.value || !p.items.some((w) => w.id === selectedId.value)) {
      selectedId.value = p.active_workspace_id || p.items[0]!.id
    }
    syncDraftFrom(p.items.find((w) => w.id === selectedId.value) ?? p.items[0]!)
  },
  { immediate: true },
)

function selectWorkspaceCard(ws: WorkspaceItem) {
  selectedId.value = ws.id
  syncDraftFrom(ws)
}

const parsedDraftQuota = computed(() => {
  const num = Number(String(draftQuota.value).replace(/,/g, '').trim())
  if (!Number.isFinite(num)) return 0
  return Math.max(0, Math.floor(num))
})

const parsedDraftThreshold = computed(() => {
  const n = Math.floor(Number(draftAlertThreshold.value))
  if (!Number.isFinite(n)) return 80
  return Math.max(50, Math.min(99, n))
})

const quotaPercent = computed(() => {
  const limit = Math.max(
    1,
    parsedDraftQuota.value || selectedWorkspace.value?.monthly_token_quota || 68_000_000,
  )
  return Math.min(100, Math.round((usedTokens30d.value / limit) * 100))
})

const quotaBarTone = computed(() => {
  if (quotaPercent.value >= 100) return 'text-destructive'
  if (quotaPercent.value >= parsedDraftThreshold.value) return 'text-amber-600 dark:text-amber-400'
  return 'text-foreground'
})

const isDirty = computed(() => {
  const ws = selectedWorkspace.value
  if (!ws) return false
  const wsBudgetStr = ws.monthly_budget_usd != null ? String(ws.monthly_budget_usd) : ''
  return (
    draftName.value.trim() !== ws.name ||
    parsedDraftQuota.value !== ws.monthly_token_quota ||
    draftBudgetUsd.value.trim() !== wsBudgetStr ||
    parsedDraftThreshold.value !== (ws.quota_alert_threshold ?? 80) ||
    draftQuotaEnforce.value !== Boolean(ws.quota_enforce) ||
    draftSso.value !== ws.sso_conflict_enabled ||
    draftHitl.value !== ws.hitl_enforced
  )
})

function resetDraft() {
  syncDraftFrom(selectedWorkspace.value)
}

function applyQuotaPreset(value: number) {
  draftQuota.value = String(value)
}

async function handleSave() {
  const ws = selectedWorkspace.value
  if (!ws || saving.value) return
  const name = draftName.value.trim()
  if (!name) {
    toast.error('工作空间名称不能为空')
    return
  }
  const quota = parsedDraftQuota.value
  if (quota < 100_000 || quota > 1_000_000_000) {
    toast.error('月度 Token 配额须在 100,000 至 1,000,000,000 之间')
    return
  }
  const rawBudget = draftBudgetUsd.value.trim()
  let budgetVal: number | undefined
  if (rawBudget) {
    const parsed = Number(rawBudget)
    if (!Number.isFinite(parsed) || parsed < 1 || parsed > 1_000_000) {
      toast.error('月度费用预算须在 $1 至 $1,000,000 之间')
      return
    }
    budgetVal = parsed
  }
  saving.value = true
  try {
    await updateWorkspaceSettings(ws.id, {
      name,
      monthly_token_quota: quota,
      monthly_budget_usd: budgetVal,
      clear_monthly_budget_usd: !rawBudget && ws.monthly_budget_usd != null,
      quota_alert_threshold: parsedDraftThreshold.value,
      quota_enforce: draftQuotaEnforce.value,
      sso_conflict_enabled: draftSso.value,
      hitl_enforced: draftHitl.value,
    })
    emit('refresh')
    toast.success(`已保存工作空间「${name}」策略`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存工作空间策略失败')
  } finally {
    saving.value = false
  }
}

async function handleActivate(ws: WorkspaceItem) {
  if (switchingId.value || ws.id === activeWorkspaceId.value) return
  switchingId.value = ws.id
  try {
    await setActiveWorkspace(ws.id)
    emit('refresh')
    toast.success(`已切换当前激活空间：${ws.name}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '切换工作空间失败')
  } finally {
    switchingId.value = ''
  }
}

async function handleSetDefault(ws: WorkspaceItem) {
  if (ws.is_default || saving.value) return
  saving.value = true
  try {
    await updateWorkspaceSettings(ws.id, { is_default: true })
    emit('refresh')
    toast.success(`已将「${ws.name}」设为默认企业空间`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '设置默认空间失败')
  } finally {
    saving.value = false
  }
}

function openCreateDialog() {
  newName.value = ''
  newSlug.value = ''
  newQuota.value = '68000000'
  newSso.value = true
  newHitl.value = true
  createDialogOpen.value = true
}

function closeCreateDialog() {
  createDialogOpen.value = false
}

async function handleCreate() {
  const name = newName.value.trim()
  if (!name || creating.value) {
    if (!name) toast.error('请输入工作空间名称')
    return
  }
  const quota = Math.floor(Number(String(newQuota.value).replace(/,/g, '').trim()) || 68_000_000)
  if (quota < 100_000 || quota > 1_000_000_000) {
    toast.error('月度 Token 配额须在 100,000 至 1,000,000,000 之间')
    return
  }
  creating.value = true
  try {
    const created = await createWorkspace({
      name,
      slug: newSlug.value.trim() || undefined,
      monthly_token_quota: quota,
      sso_conflict_enabled: newSso.value,
      hitl_enforced: newHitl.value,
    })
    createDialogOpen.value = false
    selectedId.value = created.id
    emit('refresh')
    toast.success(`已新建工作空间「${created.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '新建工作空间失败')
  } finally {
    creating.value = false
  }
}

function askDeleteWorkspace(ws: WorkspaceItem) {
  deleteTarget.value = ws
}

function cancelDeleteWorkspace() {
  deleteTarget.value = null
}

async function confirmDeleteWorkspace() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    await deleteWorkspace(deleteTarget.value.id)
    const deletedName = deleteTarget.value.name
    deleteTarget.value = null
    selectedId.value = ''
    emit('refresh')
    toast.success(`已删除工作空间「${deletedName}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除工作空间失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="space-y-5">
    <!-- Multi-Workspace Directory -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <Building2 class="size-4" />
            企业工作空间
          </h2>
          <p class="mt-0.5 text-[11.5px] text-muted-foreground">
            管理多个隔离策略的工作空间，默认空间作为新成员回落基准。
          </p>
        </div>
        <Button size="xs" class="rounded-full px-3.5 text-xs" @click="openCreateDialog">
          <Plus class="size-3.5" />
          新建空间
        </Button>
      </div>

      <div class="grid gap-2.5 sm:grid-cols-2">
        <div
          v-for="ws in workspaces"
          :key="ws.id"
          role="button"
          tabindex="0"
          class="flex cursor-pointer flex-col justify-between gap-3 rounded-xl border p-3.5 text-left transition-all duration-150"
          :class="
            selectedWorkspace?.id === ws.id
              ? 'border-foreground/45 bg-surface-subtle shadow-xs'
              : 'border-border bg-card hover:bg-surface-subtle'
          "
          @click="selectWorkspaceCard(ws)"
          @keydown.enter="selectWorkspaceCard(ws)"
        >
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="truncate text-xs font-semibold text-foreground">{{ ws.name }}</span>
              <Badge v-if="ws.is_default" class="rounded-full px-1.5 py-0 text-[10px]">默认</Badge>
              <span
                v-if="ws.id === activeWorkspaceId"
                class="rounded-full bg-emerald-500/10 px-1.5 py-0 text-[10px] font-medium text-emerald-700 dark:text-emerald-400"
              >
                当前激活
              </span>
            </div>
            <p class="mt-1 truncate font-mono text-[10.5px] text-muted-foreground">
              {{ ws.slug }} · 月配额 {{ formatCompactNumber(ws.monthly_token_quota) }}
            </p>
          </div>
          <div class="flex flex-wrap items-center justify-end gap-1.5">
            <Button
              v-if="ws.id !== activeWorkspaceId"
              variant="outline"
              size="xs"
              class="h-6 rounded-full px-2.5 text-[11px]"
              :disabled="switchingId === ws.id"
              @click.stop="handleActivate(ws)"
            >
              切换激活
            </Button>
            <Button
              v-if="!ws.is_default"
              variant="ghost"
              size="xs"
              class="h-6 rounded-full px-2 text-[11px]"
              @click.stop="handleSetDefault(ws)"
            >
              <Star class="size-3" />
              设为默认
            </Button>
            <Button
              v-if="!ws.is_default"
              variant="ghost"
              size="icon-xs"
              class="size-6 text-muted-foreground hover:text-destructive"
              aria-label="删除工作空间"
              @click.stop="askDeleteWorkspace(ws)"
            >
              <Trash2 class="size-3" />
            </Button>
          </div>
        </div>
      </div>
    </div>

    <!-- Workspace Info & Quota -->
    <div
      v-if="selectedWorkspace"
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-sm font-semibold">空间配置 · {{ selectedWorkspace.name }}</h2>
        <span class="font-mono text-[11px] text-muted-foreground">
          ID: {{ selectedWorkspace.id }}
        </span>
      </div>

      <div class="grid gap-4 border-t border-border/60 pt-3.5 sm:grid-cols-2">
        <div class="space-y-1.5">
          <label class="text-xs font-medium">空间显示名称</label>
          <Input v-model="draftName" class="h-8 text-xs" placeholder="例如：研发中心空间" />
        </div>
        <div class="space-y-1.5">
          <label class="text-xs font-medium">月度 Token 配额上限</label>
          <Input
            v-model="draftQuota"
            type="number"
            min="100000"
            max="1000000000"
            step="1000000"
            class="h-8 text-right font-mono text-xs tabular-nums"
          />
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-1.5">
        <span class="mr-1 text-[11px] text-muted-foreground">快捷档位：</span>
        <button
          v-for="p in QUOTA_PRESETS"
          :key="p.value"
          type="button"
          class="rounded-full border px-2.5 py-0.5 text-[11px] tabular-nums transition-colors duration-150"
          :class="
            parsedDraftQuota === p.value
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
          "
          @click="applyQuotaPreset(p.value)"
        >
          {{ p.label }}
        </button>
      </div>

      <div class="grid gap-3 pt-1 sm:grid-cols-2">
        <div class="space-y-1">
          <label class="text-[11px] text-muted-foreground" for="wgt-budget">
            月度费用预算 (USD，可选)
          </label>
          <Input
            id="wgt-budget"
            v-model="draftBudgetUsd"
            type="number"
            min="1"
            max="1000000"
            step="10"
            placeholder="留空表示不限"
            class="h-8 font-mono text-xs tabular-nums"
          />
        </div>
        <div class="space-y-1">
          <label class="text-[11px] text-muted-foreground" for="wgt-threshold">
            告警阈值 (50% - 99%)
          </label>
          <Input
            id="wgt-threshold"
            v-model="draftAlertThreshold"
            type="number"
            min="50"
            max="99"
            step="1"
            class="h-8 font-mono text-xs tabular-nums"
          />
        </div>
      </div>

      <div class="flex items-center justify-between gap-4 border-t border-border/60 pt-3">
        <div>
          <p class="text-xs font-medium">空间超额硬限流</p>
          <p class="mt-0.5 text-[11px] text-muted-foreground">
            开启后，近 30 日 Token 或 USD 预算达上限将拦截非超级管理员的新调用。
          </p>
        </div>
        <Switch v-model="draftQuotaEnforce" />
      </div>

      <div class="rounded-xl border border-border/70 bg-surface-subtle p-3.5">
        <div class="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span class="text-muted-foreground">近 30 日累计消耗 / 空间配额</span>
          <span class="font-mono font-medium tabular-nums" :class="quotaBarTone">
            {{ formatCompactNumber(usedTokens30d) }} /
            {{ formatCompactNumber(parsedDraftQuota || selectedWorkspace.monthly_token_quota) }}
            ({{ quotaPercent }}%)
          </span>
        </div>
        <Progress :model-value="quotaPercent" class="h-1.5" />
        <div class="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <p class="text-muted-foreground">
            {{
              quotaPercent >= 100
                ? '已达或超过月度配额上限，请及时扩容或排查高频调用。'
                : quotaPercent >= parsedDraftThreshold
                  ? `消耗已超过 ${parsedDraftThreshold}% 预警线，建议关注用量趋势。`
                  : '当前空间配额充足，左侧导航栏同步显示实时进度。'
            }}
          </p>
          <button
            type="button"
            class="shrink-0 cursor-pointer font-medium text-foreground underline-offset-2 hover:underline"
            @click="goToUsageQuotas"
          >
            前往四层配额治理 →
          </button>
        </div>
      </div>
    </div>

    <!-- Security Governance Policies -->
    <div
      v-if="selectedWorkspace"
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <h2 class="flex items-center gap-2 text-sm font-semibold">
        <Shield class="size-4" />
        安全与治理策略
      </h2>

      <div class="flex items-center justify-between gap-4 border-t border-border/60 pt-3.5">
        <div>
          <p class="text-xs font-medium">单点登录互斥（会话冲突拦截）</p>
          <p class="mt-0.5 text-[11px] text-muted-foreground">
            按当前激活工作空间生效；开启后同账号新设备登录会提示冲突并轮换刷新令牌。
          </p>
        </div>
        <Switch v-model="draftSso" />
      </div>

      <div class="flex items-center justify-between gap-4 border-t border-border/60 pt-3.5">
        <div>
          <p class="text-xs font-medium">强制高危工具人工审批（HITL）</p>
          <p class="mt-0.5 text-[11px] text-muted-foreground">
            优先级高于运行时配置；开启后将锁定「智能体运行时」中的审批开关，不可被绕过。
          </p>
        </div>
        <Switch v-model="draftHitl" />
      </div>

      <!-- Read-only Fernet Security Baseline -->
      <div class="rounded-xl border border-border bg-surface-subtle p-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <Lock class="size-4 text-emerald-600 dark:text-emerald-400" />
            <p class="text-xs font-semibold text-foreground">Fernet 密钥加密与接口脱敏基线</p>
          </div>
          <span
            class="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10.5px] font-medium text-emerald-700 dark:text-emerald-400"
          >
            <CheckCircle2 class="size-3" />
            强制启用（只读）
          </span>
        </div>
        <p class="mt-1.5 text-[11px] leading-relaxed text-muted-foreground">
          数据库中的 LLM / Embedding / Rerank API 密钥与 MCP 自定义请求头始终经 Fernet
          对称加密存储，所有接口返回值强制掩码脱敏，不可通过后台关闭。
        </p>
        <div
          v-if="runtimeInfo"
          class="mt-2.5 flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-[11px]"
          :class="
            runtimeInfo.encryption_key_dedicated
              ? 'border-emerald-500/25 bg-emerald-500/5 text-emerald-700 dark:text-emerald-300'
              : 'border-amber-500/35 bg-amber-500/5 text-amber-700 dark:text-amber-300'
          "
        >
          <CheckCircle2 v-if="runtimeInfo.encryption_key_dedicated" class="size-3.5 shrink-0" />
          <ShieldAlert v-else class="size-3.5 shrink-0" />
          <span v-if="runtimeInfo.encryption_key_dedicated">
            已配置独立 <code class="font-mono">ENCRYPTION_KEY</code> 环境变量，与 JWT 签名密钥隔离。
          </span>
          <span v-else>
            当前正派生自 <code class="font-mono">JWT_SECRET_KEY</code>；生产环境建议配置独立的
            <code class="font-mono">ENCRYPTION_KEY</code>。
          </span>
        </div>
      </div>

      <!-- Sticky-like Dirty Bar -->
      <div
        v-if="isDirty"
        class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-foreground/20 bg-surface-subtle px-4 py-2.5"
      >
        <span class="text-xs text-foreground">当前工作空间有未保存的修改</span>
        <div class="flex items-center gap-2">
          <Button variant="ghost" size="xs" class="rounded-full px-3 text-xs" @click="resetDraft">
            <RotateCcw class="size-3.5" />
            放弃修改
          </Button>
          <Button
            size="xs"
            class="rounded-full px-3.5 text-xs"
            :disabled="saving"
            @click="handleSave"
          >
            <Save class="size-3.5" />
            保存工作空间策略
          </Button>
        </div>
      </div>
      <div v-else class="flex justify-end pt-1">
        <Button
          size="sm"
          class="rounded-full px-4 text-xs"
          :disabled="saving || !isDirty"
          @click="handleSave"
        >
          <Save class="size-3.5" />
          保存工作空间策略
        </Button>
      </div>
    </div>

    <!-- Create Workspace Dialog -->
    <Dialog v-model:open="createDialogOpen">
      <DialogContent class="sm:max-w-md">
        <DialogHeader>
          <DialogTitle class="text-sm">新建工作空间</DialogTitle>
          <DialogDescription class="text-xs">
            为不同部门或业务线配置独立的配额上限与安全治理策略。
          </DialogDescription>
        </DialogHeader>
        <div class="space-y-3 py-1">
          <div class="space-y-1">
            <label class="text-xs font-medium">空间名称</label>
            <Input v-model="newName" class="h-9 text-xs" placeholder="例如：研发中心空间" />
          </div>
          <div class="space-y-1">
            <label class="text-xs font-medium">空间标识 Slug（选填）</label>
            <Input v-model="newSlug" class="h-9 font-mono text-xs" placeholder="例如：rd-center" />
          </div>
          <div class="space-y-1">
            <label class="text-xs font-medium">月度 Token 配额</label>
            <Input
              v-model="newQuota"
              type="number"
              min="100000"
              max="1000000000"
              class="h-9 font-mono text-xs tabular-nums"
            />
          </div>
          <div class="flex items-center justify-between border-t border-border/60 pt-2.5">
            <span class="text-xs">单点登录互斥</span>
            <Switch v-model="newSso" />
          </div>
          <div class="flex items-center justify-between">
            <span class="text-xs">强制 HITL 人工审批</span>
            <Switch v-model="newHitl" />
          </div>
        </div>
        <div class="flex justify-end gap-2 pt-2">
          <Button variant="outline" size="sm" class="rounded-full" @click="closeCreateDialog">
            取消
          </Button>
          <Button
            size="sm"
            class="rounded-full px-4"
            :disabled="creating || !newName.trim()"
            @click="handleCreate"
          >
            创建空间
          </Button>
        </div>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除工作空间"
      :message="`确定删除工作空间「${deleteTarget?.name || ''}」？处于该空间的用户将自动回落到默认企业空间。`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDeleteWorkspace"
      @cancel="cancelDeleteWorkspace"
    />
  </div>
</template>
