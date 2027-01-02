<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  Check,
  Copy,
  Database,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  LogOut,
  Shield,
  Sparkles,
} from '@lucide/vue'
import {
  fetchUserKnowledgeBases,
  forceLogoutUser,
  updateAdminPermissions,
  updateUser,
} from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import { formatCompactNumber, formatDateTime } from '@/utils/format'
import { checkPasswordRules, generateSecurePassword, validatePassword } from '@/utils/password'
import type { PermissionGroup, PermissionTemplate, UserInfo, UserKBMembership } from '@/types'
import ComboboxInput from '@/components/common/ComboboxInput.vue'
import PermissionSelector from '@/components/common/PermissionSelector.vue'
import MemberDataAuditPanel from '@/components/users/MemberDataAuditPanel.vue'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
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
  user: UserInfo | null
  initialTab?: 'profile' | 'permissions' | 'data'
  departments: string[]
  workspaceQuota: number
  permissionGroups: PermissionGroup[]
  permissionTemplates: PermissionTemplate[]
  permissionsLoading?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  initialTab: 'profile',
  permissionsLoading: false,
})

const emit = defineEmits<{
  'update:open': [value: boolean]
  updated: [user: UserInfo]
}>()

const EMPLOYEE_ID_RE = /^(EMP|ADM)-\d{6}$/

const QUOTA_PRESETS = [
  { key: 'inherit', label: '继承空间' },
  { key: '500k', label: '500K' },
  { key: '2m', label: '2M' },
  { key: '10m', label: '10M' },
  { key: 'custom', label: '自定义' },
] as const

const auth = useAuthStore()
const router = useRouter()

// Local copy synced with props and immediately patched from API responses
const currentUser = ref<UserInfo | null>(null)
const activeTab = ref<'profile' | 'permissions' | 'data'>('profile')

const editName = ref('')
const editEmpId = ref('')
const editDept = ref('默认部门')
const editPhone = ref('')
const editEmail = ref('')
const editTitle = ref('')
const editRole = ref<'employee' | 'admin'>('employee')
const editActive = ref(true)
const quotaPreset = ref<'inherit' | '500k' | '2m' | '10m' | 'custom'>('inherit')
const customQuota = ref<string | number>('2000000')
const editQuotaEnforce = ref(false)
const savingProfile = ref(false)

const resetPwd = ref('')
const showResetPwd = ref(false)
const resettingPwd = ref(false)
const forcingLogout = ref(false)

const editPerms = ref<string[]>([])
const savingPerms = ref(false)
const upgradingToAdmin = ref(false)

const kbMemberships = ref<UserKBMembership[]>([])
const loadingKbs = ref(false)

const isSelf = computed(() => Boolean(currentUser.value && currentUser.value.id === auth.user?.id))
const isTargetSuperAdmin = computed(
  () => currentUser.value?.role === 'super_admin' || currentUser.value?.is_super_admin === true,
)
const isTargetAdmin = computed(() => currentUser.value?.role === 'admin')

const canEditTarget = computed(() => {
  if (!currentUser.value || !auth.hasPermission('users.edit')) return false
  if (isTargetSuperAdmin.value && !isSelf.value) return false
  if (isTargetAdmin.value && !auth.isSuperAdmin && !isSelf.value) return false
  return true
})

const canManagePerms = computed(() => auth.hasPermission('system.admins.manage'))
const canViewData = computed(() => auth.hasPermission('users.view_data'))
const canMutateData = computed(() => {
  if (!currentUser.value || !canViewData.value) return false
  if (auth.isSuperAdmin || isSelf.value) return true
  return !isTargetSuperAdmin.value && !isTargetAdmin.value
})

const userInitial = computed(() => {
  const n = currentUser.value?.display_name || currentUser.value?.username || 'U'
  return n.trim().slice(0, 1).toUpperCase()
})

const empIdError = computed(() => {
  const val = editEmpId.value.trim()
  if (!val) return ''
  return EMPLOYEE_ID_RE.test(val) ? '' : '工号格式须为 EMP-XXXXXX 或 ADM-XXXXXX（6 位数字）'
})

const passwordRules = computed(() => checkPasswordRules(resetPwd.value))
const passwordError = computed(() => (resetPwd.value ? validatePassword(resetPwd.value) : ''))

const resolvedQuota = computed<number | null>(() => {
  if (quotaPreset.value === 'inherit') return null
  if (quotaPreset.value === '500k') return 500_000
  if (quotaPreset.value === '2m') return 2_000_000
  if (quotaPreset.value === '10m') return 10_000_000
  const raw = String(customQuota.value ?? '').trim()
  if (!/^\d+$/.test(raw)) return -1
  const parsed = Number.parseInt(raw, 10)
  if (!Number.isFinite(parsed) || parsed < 1_000 || parsed > 1_000_000_000) return -1
  return parsed
})

const usagePercent = computed(() => {
  const used = currentUser.value?.tokens_30d ?? 0
  const limit = currentUser.value?.monthly_token_quota ?? props.workspaceQuota
  if (!limit || limit <= 0) return 0
  return Math.round((used / limit) * 100)
})

const usageBarClass = computed(() => {
  if (!currentUser.value?.monthly_token_quota) return 'bg-foreground/60'
  if (usagePercent.value >= 100) return 'bg-destructive'
  if (usagePercent.value >= 80) return 'bg-amber-500'
  return 'bg-emerald-500'
})

const hasUnsavedPerms = computed(() => {
  if (!currentUser.value) return false
  const orig = new Set(currentUser.value.permissions ?? [])
  if (orig.size !== editPerms.value.length) return true
  return editPerms.value.some((p) => !orig.has(p))
})

function syncFromUser(u: UserInfo) {
  currentUser.value = u
  editName.value = u.display_name || ''
  editEmpId.value = u.employee_id || ''
  editDept.value = u.department || '默认部门'
  editPhone.value = u.phone || ''
  editEmail.value = u.email || ''
  editTitle.value = u.title || ''
  editRole.value = u.role === 'admin' ? 'admin' : 'employee'
  editActive.value = u.is_active !== false
  editQuotaEnforce.value = Boolean(u.quota_enforce)
  if (u.monthly_token_quota == null) {
    quotaPreset.value = 'inherit'
    customQuota.value = '2000000'
  } else if (u.monthly_token_quota === 500_000) {
    quotaPreset.value = '500k'
  } else if (u.monthly_token_quota === 2_000_000) {
    quotaPreset.value = '2m'
  } else if (u.monthly_token_quota === 10_000_000) {
    quotaPreset.value = '10m'
  } else {
    quotaPreset.value = 'custom'
    customQuota.value = String(u.monthly_token_quota)
  }
  editPerms.value = [...(u.permissions ?? [])]
  resetPwd.value = ''
  showResetPwd.value = false
}

async function loadKbs(userId: string) {
  loadingKbs.value = true
  try {
    kbMemberships.value = await fetchUserKnowledgeBases(userId)
  } catch {
    kbMemberships.value = []
  } finally {
    loadingKbs.value = false
  }
}

watch(
  () => [props.open, props.user?.id, props.initialTab] as const,
  ([isOpen, userId, tab]) => {
    if (isOpen && props.user && userId) {
      activeTab.value = tab === 'data' && !canViewData.value ? 'profile' : tab
      syncFromUser(props.user)
      void loadKbs(userId)
    }
  },
  { immediate: true },
)

watch(
  () => props.user,
  (next) => {
    if (props.open && next && (!currentUser.value || currentUser.value.id !== next.id)) {
      syncFromUser(next)
    } else if (props.open && next && currentUser.value?.id === next.id) {
      // Keep live fields such as is_online/tokens_30d synced without clobbering unsaved edits
      currentUser.value = {
        ...currentUser.value,
        is_online: next.is_online,
        tokens_30d: next.tokens_30d,
      }
    }
  },
)

function roleLabel(role: string) {
  if (role === 'super_admin') return '超级管理员'
  if (role === 'admin') return '授权管理员'
  return '普通成员'
}

function kbRoleLabel(role: string) {
  if (role === 'super_admin') return '全权访问'
  if (role === 'owner') return '所有者'
  if (role === 'editor') return '可编辑'
  if (role === 'viewer') return '只读成员'
  return '公共可见'
}

function kbVisibilityLabel(vis: string) {
  if (vis === 'public') return '公开库'
  if (vis === 'department') return '部门库'
  if (vis === 'private') return '私有库'
  return '受限库'
}

function selectQuotaPreset(key: (typeof QUOTA_PRESETS)[number]['key']) {
  quotaPreset.value = key
  if (key === 'inherit') editQuotaEnforce.value = false
}

async function notifyUpdated(updated: UserInfo) {
  syncFromUser(updated)
  emit('updated', updated)
  if (updated.id === auth.user?.id) {
    await auth.fetchMe()
  }
}

async function saveProfileAndQuota() {
  if (!currentUser.value || !canEditTarget.value || savingProfile.value) return
  if (resolvedQuota.value === -1 || empIdError.value) return
  savingProfile.value = true
  try {
    const quota = resolvedQuota.value
    const payload: Parameters<typeof updateUser>[1] = {
      display_name: editName.value.trim(),
      employee_id: editEmpId.value.trim() || undefined,
      department: editDept.value.trim() || '默认部门',
      phone: editPhone.value.trim(),
      email: editEmail.value.trim(),
      title: editTitle.value.trim(),
    }
    if (!isTargetSuperAdmin.value && !isSelf.value) {
      payload.is_active = editActive.value
    }
    if (auth.isSuperAdmin && !isTargetSuperAdmin.value) {
      payload.role = editRole.value
    }
    if (quota === null) {
      payload.clear_monthly_token_quota = true
    } else {
      payload.monthly_token_quota = quota
      payload.quota_enforce = editQuotaEnforce.value
    }
    const updated = await updateUser(currentUser.value.id, payload)
    await notifyUpdated(updated)
    toast.success('已保存成员资料与配额设置')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存失败')
  } finally {
    savingProfile.value = false
  }
}

function fillResetPassword() {
  resetPwd.value = generateSecurePassword(12)
  showResetPwd.value = true
}

function toggleShowResetPwd() {
  showResetPwd.value = !showResetPwd.value
}

async function copyResetPassword() {
  if (!resetPwd.value) return
  try {
    await navigator.clipboard.writeText(resetPwd.value)
    toast.success('已复制新密码')
  } catch {
    toast.info('请手动选中复制')
  }
}

async function handleResetPassword() {
  if (
    !currentUser.value ||
    !canEditTarget.value ||
    !passwordRules.value.allValid ||
    resettingPwd.value
  ) {
    return
  }
  resettingPwd.value = true
  try {
    const updated = await updateUser(currentUser.value.id, { password: resetPwd.value })
    await notifyUpdated(updated)
    toast.success('已重置成员登录密码')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重置密码失败')
  } finally {
    resettingPwd.value = false
  }
}

async function handleForceLogout() {
  if (!currentUser.value || !canEditTarget.value || isSelf.value || forcingLogout.value) return
  forcingLogout.value = true
  try {
    const name = currentUser.value.display_name || currentUser.value.username
    await forceLogoutUser(currentUser.value.id)
    const next: UserInfo = { ...currentUser.value, is_online: false }
    currentUser.value = next
    emit('updated', next)
    toast.success(`已强制下线「${name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '强制下线失败')
  } finally {
    forcingLogout.value = false
  }
}

function applyTemplate(tpl: PermissionTemplate) {
  if (!canManagePerms.value) return
  editPerms.value = [...tpl.permissions]
}

function clearPerms() {
  if (!canManagePerms.value) return
  editPerms.value = []
}

function isTemplateActive(tpl: PermissionTemplate): boolean {
  if (editPerms.value.length !== tpl.permissions.length) return false
  const cur = new Set(editPerms.value)
  return tpl.permissions.every((p) => cur.has(p))
}

async function saveAdminPermissions() {
  if (!currentUser.value || !canManagePerms.value || savingPerms.value || !hasUnsavedPerms.value) {
    return
  }
  savingPerms.value = true
  try {
    const updated = await updateAdminPermissions(currentUser.value.id, editPerms.value)
    await notifyUpdated(updated)
    toast.success('已更新管理员权限，即时生效')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存权限失败')
  } finally {
    savingPerms.value = false
  }
}

async function upgradeMemberToAdmin() {
  if (!currentUser.value || !auth.isSuperAdmin || upgradingToAdmin.value) return
  upgradingToAdmin.value = true
  try {
    const updated = await updateUser(currentUser.value.id, { role: 'admin' })
    await notifyUpdated(updated)
    toast.success('已升级为授权管理员，请在下方选择权限模板或具体权限')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '升级失败')
  } finally {
    upgradingToAdmin.value = false
  }
}

function goToStorage() {
  emit('update:open', false)
  void router.push('/storage')
}
</script>

<template>
  <Sheet :open="props.open" @update:open="emit('update:open', $event)">
    <SheetContent side="right" class="flex w-[92vw] flex-col gap-0 p-0 sm:max-w-xl">
      <SheetHeader v-if="currentUser" class="border-b border-border px-6 py-4 pr-12">
        <div class="flex items-start justify-between gap-3">
          <div class="flex min-w-0 items-center gap-3">
            <div class="relative shrink-0">
              <Avatar class="size-10 border border-border">
                <AvatarImage v-if="currentUser.avatar_url" :src="currentUser.avatar_url" />
                <AvatarFallback class="bg-surface-pill text-sm font-semibold">
                  {{ userInitial }}
                </AvatarFallback>
              </Avatar>
              <span
                class="absolute right-0 bottom-0 size-2.5 rounded-full ring-2 ring-background"
                :class="currentUser.is_online ? 'bg-emerald-500' : 'bg-muted-foreground/35'"
                :title="currentUser.is_online ? '在线' : '离线'"
              />
            </div>
            <div class="min-w-0">
              <SheetTitle class="truncate text-sm font-semibold">
                {{ currentUser.display_name || currentUser.username }}
              </SheetTitle>
              <SheetDescription class="truncate font-mono text-[11px]">
                {{ currentUser.username }}
                <span v-if="currentUser.employee_id"> · {{ currentUser.employee_id }}</span>
              </SheetDescription>
              <div class="mt-1.5 flex flex-wrap items-center gap-1.5">
                <span class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px]">
                  {{ roleLabel(currentUser.role) }}
                </span>
                <span
                  class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                  :class="
                    currentUser.is_active !== false
                      ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                      : 'bg-muted text-muted-foreground'
                  "
                >
                  {{ currentUser.is_active !== false ? '正常' : '已停用' }}
                </span>
                <span
                  v-if="currentUser.is_online"
                  class="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10.5px] text-emerald-700 dark:text-emerald-400"
                >
                  在线
                </span>
              </div>
            </div>
          </div>

          <Button
            v-if="currentUser.is_online && canEditTarget && !isSelf && !isTargetSuperAdmin"
            type="button"
            variant="outline"
            size="xs"
            class="shrink-0 rounded-full text-amber-700 dark:text-amber-300"
            :disabled="forcingLogout"
            @click="handleForceLogout"
          >
            <LogOut class="size-3" />
            强制下线
          </Button>
        </div>
      </SheetHeader>

      <div v-if="currentUser" class="flex-1 overflow-y-auto px-6 py-4">
        <Tabs v-model="activeTab">
          <TabsList class="h-9">
            <TabsTrigger value="profile" class="text-xs">资料与配额</TabsTrigger>
            <TabsTrigger value="permissions" class="text-xs">RBAC 权限</TabsTrigger>
            <TabsTrigger v-if="canViewData" value="data" class="text-xs">数据与记忆</TabsTrigger>
          </TabsList>

          <TabsContent value="profile" class="mt-4 space-y-5">
            <div class="space-y-3 rounded-2xl border border-border bg-card p-4">
              <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div class="space-y-1.5">
                  <Label for="member-detail-name" class="text-[11.5px] text-muted-foreground"
                    >姓名</Label
                  >
                  <Input
                    id="member-detail-name"
                    v-model="editName"
                    name="displayName"
                    :disabled="!canEditTarget"
                    class="h-9 text-sm"
                  />
                </div>
                <div class="space-y-1.5">
                  <Label for="member-detail-emp-id" class="text-[11.5px] text-muted-foreground"
                    >工号</Label
                  >
                  <Input
                    id="member-detail-emp-id"
                    v-model="editEmpId"
                    name="employeeId"
                    :disabled="!canEditTarget"
                    placeholder="EMP-XXXXXX"
                    class="h-9 font-mono text-xs"
                  />
                  <p v-if="empIdError" class="text-[11px] text-destructive">{{ empIdError }}</p>
                </div>
                <div class="space-y-1.5">
                  <Label for="member-detail-dept" class="text-[11.5px] text-muted-foreground"
                    >所属部门</Label
                  >
                  <ComboboxInput
                    v-model="editDept"
                    input-id="member-detail-dept"
                    :options="props.departments"
                    :disabled="!canEditTarget"
                    placeholder="选择或输入部门"
                    :mono="false"
                  />
                </div>
                <div class="space-y-1.5">
                  <Label for="member-detail-phone" class="text-[11.5px] text-muted-foreground"
                    >手机号</Label
                  >
                  <Input
                    id="member-detail-phone"
                    v-model="editPhone"
                    name="phone"
                    :disabled="!canEditTarget"
                    class="h-9 font-mono text-xs"
                  />
                </div>
                <div class="space-y-1.5">
                  <Label for="member-detail-email" class="text-[11.5px] text-muted-foreground"
                    >企业邮箱</Label
                  >
                  <Input
                    id="member-detail-email"
                    v-model="editEmail"
                    name="email"
                    type="email"
                    :disabled="!canEditTarget"
                    placeholder="选填"
                    class="h-9 text-xs"
                  />
                </div>
                <div class="space-y-1.5">
                  <Label for="member-detail-title" class="text-[11.5px] text-muted-foreground"
                    >职位 / 头衔</Label
                  >
                  <Input
                    id="member-detail-title"
                    v-model="editTitle"
                    name="title"
                    :disabled="!canEditTarget"
                    placeholder="选填"
                    class="h-9 text-xs"
                  />
                </div>
              </div>

              <div
                v-if="!isTargetSuperAdmin"
                class="flex flex-wrap items-center justify-between gap-3 border-t border-border/70 pt-3"
              >
                <div class="flex items-center gap-2.5">
                  <Switch v-model="editActive" :disabled="!canEditTarget || isSelf" />
                  <div>
                    <p class="text-xs font-medium">账号启用状态</p>
                    <p class="text-[10.5px] text-muted-foreground">
                      停用后立即踢出在线会话并禁止登录
                    </p>
                  </div>
                </div>

                <div v-if="auth.isSuperAdmin" class="flex items-center gap-1.5">
                  <button
                    type="button"
                    class="rounded-full border px-2.5 py-1 text-[11px] transition-colors"
                    :class="
                      editRole === 'employee'
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-border bg-surface-subtle text-muted-foreground'
                    "
                    @click="editRole = 'employee'"
                  >
                    普通成员
                  </button>
                  <button
                    type="button"
                    class="rounded-full border px-2.5 py-1 text-[11px] transition-colors"
                    :class="
                      editRole === 'admin'
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-border bg-surface-subtle text-muted-foreground'
                    "
                    @click="editRole = 'admin'"
                  >
                    授权管理员
                  </button>
                </div>
              </div>

              <div
                v-if="auth.isSuperAdmin && isTargetAdmin && editRole === 'employee'"
                class="flex items-start gap-2 rounded-xl border border-amber-500/35 bg-amber-500/5 px-3 py-2 text-[11px] text-amber-700 dark:text-amber-300"
              >
                <AlertTriangle class="mt-0.5 size-3.5 shrink-0" />
                <span>保存后将降级为普通成员，并自动清空其全部细粒度管理权限。</span>
              </div>

              <div class="space-y-3 border-t border-border/70 pt-3">
                <div class="flex items-center justify-between gap-2 text-xs">
                  <span class="font-medium text-foreground">30 日 Token 用量与个人配额</span>
                  <span class="font-mono text-muted-foreground tabular-nums">
                    {{ formatCompactNumber(currentUser.tokens_30d ?? 0) }} /
                    {{
                      currentUser.monthly_token_quota
                        ? formatCompactNumber(currentUser.monthly_token_quota)
                        : `空间 ${formatCompactNumber(props.workspaceQuota)}`
                    }}
                    （{{ usagePercent }}%）
                  </span>
                </div>
                <div class="h-2 overflow-hidden rounded-full bg-surface-pill">
                  <div
                    class="h-full rounded-full transition-all duration-300"
                    :class="usageBarClass"
                    :style="{ width: `${Math.min(100, usagePercent)}%` }"
                  />
                </div>
                <div class="flex flex-wrap gap-1.5">
                  <button
                    v-for="preset in QUOTA_PRESETS"
                    :key="preset.key"
                    type="button"
                    :disabled="!canEditTarget"
                    class="rounded-full border px-2.5 py-1 text-[11px] transition-colors disabled:opacity-50"
                    :class="
                      quotaPreset === preset.key
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
                    "
                    @click="selectQuotaPreset(preset.key)"
                  >
                    {{ preset.label }}
                  </button>
                </div>
                <div v-if="quotaPreset === 'custom'" class="space-y-1">
                  <Input
                    id="member-detail-custom-quota"
                    v-model="customQuota"
                    name="customQuota"
                    aria-label="自定义月度 Token 配额"
                    type="number"
                    min="1000"
                    max="1000000000"
                    :disabled="!canEditTarget"
                    class="h-8 font-mono text-xs tabular-nums"
                  />
                  <p v-if="resolvedQuota === -1" class="text-[11px] text-destructive">
                    请输入 1,000 至 1,000,000,000 之间的整数
                  </p>
                </div>
                <div
                  v-if="quotaPreset !== 'inherit'"
                  class="flex items-center justify-between rounded-xl bg-surface-subtle px-3 py-2"
                >
                  <div>
                    <p class="text-xs font-medium">超额硬限流</p>
                    <p class="text-[10.5px] text-muted-foreground">
                      {{
                        isTargetSuperAdmin
                          ? '超级管理员始终豁免硬限流拦截（仅显示进度预警）'
                          : '开启后超额对话将返回 429 QUOTA_EXCEEDED'
                      }}
                    </p>
                  </div>
                  <Switch v-model="editQuotaEnforce" :disabled="!canEditTarget" />
                </div>
              </div>

              <div v-if="canEditTarget" class="flex items-center justify-between pt-2">
                <span class="text-[10.5px] text-muted-foreground">
                  创建于 {{ formatDateTime(currentUser.created_at) }}
                </span>
                <Button
                  type="button"
                  size="sm"
                  class="rounded-full px-5"
                  :disabled="savingProfile || resolvedQuota === -1 || !!empIdError"
                  @click="saveProfileAndQuota"
                >
                  {{ savingProfile ? '保存中...' : '保存资料与配额' }}
                </Button>
              </div>
            </div>

            <div
              v-if="canEditTarget"
              class="space-y-3 rounded-2xl border border-border bg-card p-4"
            >
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-1.5">
                  <KeyRound class="size-3.5 text-muted-foreground" />
                  <h3 class="text-xs font-semibold">重置登录密码</h3>
                </div>
                <div class="flex items-center gap-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="xs"
                    class="h-6 rounded-full px-2 text-[11px]"
                    @click="fillResetPassword"
                  >
                    <Sparkles class="size-3" />
                    随机生成
                  </Button>
                  <Button
                    v-if="resetPwd"
                    type="button"
                    variant="ghost"
                    size="icon-xs"
                    aria-label="复制新密码"
                    title="复制新密码"
                    @click="copyResetPassword"
                  >
                    <Copy class="size-3" />
                  </Button>
                </div>
              </div>
              <div class="flex gap-2">
                <div class="relative flex-1">
                  <Input
                    id="member-detail-reset-pwd"
                    v-model="resetPwd"
                    name="resetPassword"
                    aria-label="重置登录密码"
                    autocomplete="new-password"
                    :type="showResetPwd ? 'text' : 'password'"
                    placeholder="输入新密码（含大小写字母、数字与特殊字符）"
                    class="h-8 pr-8 font-mono text-xs"
                  />
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-xs"
                    class="absolute top-1 right-1 text-muted-foreground"
                    :aria-label="showResetPwd ? '隐藏新密码' : '显示新密码'"
                    :title="showResetPwd ? '隐藏新密码' : '显示新密码'"
                    @click="toggleShowResetPwd"
                  >
                    <EyeOff v-if="showResetPwd" class="size-3.5" />
                    <Eye v-else class="size-3.5" />
                  </Button>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  class="h-8 shrink-0 rounded-full px-4 text-xs"
                  :disabled="!passwordRules.allValid || resettingPwd"
                  @click="handleResetPassword"
                >
                  {{ resettingPwd ? '重置中...' : '确认重置' }}
                </Button>
              </div>
              <div v-if="resetPwd" class="flex flex-wrap gap-1.5 text-[10.5px]">
                <span
                  class="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
                  :class="
                    passwordRules.longEnough
                      ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                      : 'bg-muted text-muted-foreground'
                  "
                >
                  <Check v-if="passwordRules.longEnough" class="size-2.5" />
                  8-128 位
                </span>
                <span
                  class="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
                  :class="
                    passwordRules.upper && passwordRules.lower
                      ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                      : 'bg-muted text-muted-foreground'
                  "
                >
                  <Check v-if="passwordRules.upper && passwordRules.lower" class="size-2.5" />
                  大小写字母
                </span>
                <span
                  class="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
                  :class="
                    passwordRules.digit
                      ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                      : 'bg-muted text-muted-foreground'
                  "
                >
                  <Check v-if="passwordRules.digit" class="size-2.5" />
                  数字
                </span>
                <span
                  class="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
                  :class="
                    passwordRules.special
                      ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                      : 'bg-muted text-muted-foreground'
                  "
                >
                  <Check v-if="passwordRules.special" class="size-2.5" />
                  特殊字符
                </span>
              </div>
              <p
                v-if="passwordError && !passwordRules.allValid"
                class="text-[11px] text-destructive"
              >
                {{ passwordError }}
              </p>
            </div>

            <div class="space-y-3 rounded-2xl border border-border bg-card p-4">
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-1.5">
                  <Database class="size-3.5 text-muted-foreground" />
                  <h3 class="text-xs font-semibold">关联知识库权限（ACL 只读）</h3>
                </div>
                <Button
                  v-if="auth.hasGroupPermission('knowledge')"
                  type="button"
                  variant="ghost"
                  size="xs"
                  class="h-6 rounded-full text-[11px]"
                  @click="goToStorage"
                >
                  管理知识库
                  <ExternalLink class="size-3" />
                </Button>
              </div>
              <div v-if="loadingKbs" class="py-4 text-center text-xs text-muted-foreground">
                正在读取知识库权限...
              </div>
              <div
                v-else-if="!kbMemberships.length"
                class="rounded-xl bg-surface-subtle py-4 text-center text-xs text-muted-foreground"
              >
                暂无关联知识库
              </div>
              <div v-else class="divide-y divide-border/70 rounded-xl border border-border">
                <div
                  v-for="kb in kbMemberships"
                  :key="kb.kb_id"
                  class="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                >
                  <div class="min-w-0">
                    <p class="truncate font-medium text-foreground">{{ kb.kb_name }}</p>
                    <p class="font-mono text-[10.5px] text-muted-foreground">
                      {{ kbVisibilityLabel(kb.visibility) }} · {{ kb.doc_count }} 篇文档
                    </p>
                  </div>
                  <span
                    class="shrink-0 rounded-full px-2 py-0.5 text-[10.5px]"
                    :class="
                      kb.role === 'owner' || kb.role === 'super_admin'
                        ? 'bg-primary text-primary-foreground'
                        : kb.role === 'editor'
                          ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                          : 'bg-surface-pill text-muted-foreground'
                    "
                  >
                    {{ kbRoleLabel(kb.role) }}
                  </span>
                </div>
              </div>
            </div>
          </TabsContent>

          <TabsContent value="permissions" class="mt-4 space-y-4">
            <div
              v-if="isTargetSuperAdmin"
              class="rounded-2xl border border-border bg-surface-subtle p-4 text-xs leading-6 text-muted-foreground"
            >
              <p class="font-semibold text-foreground">超级管理员拥有全部系统权限</p>
              <p class="mt-1">
                默认持有全部 11 组 / 21 项管理权限，不可降级或收紧，以保障系统管理安全底线。
              </p>
            </div>

            <div
              v-else-if="!isTargetAdmin"
              class="space-y-3 rounded-2xl border border-border bg-surface-subtle p-4 text-xs"
            >
              <div class="flex items-start gap-2">
                <Shield class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                <div>
                  <p class="font-semibold text-foreground">当前为普通成员</p>
                  <p class="mt-1 leading-5 text-muted-foreground">
                    普通成员仅可访问智能问答、提示词工作台与已授权知识库，无后台管理权限。
                  </p>
                </div>
              </div>
              <Button
                v-if="auth.isSuperAdmin"
                type="button"
                size="sm"
                class="rounded-full px-4 text-xs"
                :disabled="upgradingToAdmin"
                @click="upgradeMemberToAdmin"
              >
                {{ upgradingToAdmin ? '升级中...' : '升级为授权管理员并配置权限' }}
              </Button>
            </div>

            <div v-else class="space-y-4">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <p class="text-[11.5px] text-muted-foreground">
                  变更保存后实时生效，目标管理员无需重新登录。
                </p>
                <Button
                  v-if="canManagePerms && editPerms.length > 0"
                  type="button"
                  variant="ghost"
                  size="xs"
                  class="h-6 rounded-full text-[11px] text-muted-foreground"
                  @click="clearPerms"
                >
                  清空已选
                </Button>
              </div>

              <div v-if="props.permissionTemplates.length" class="flex flex-wrap gap-1.5">
                <button
                  v-for="tpl in props.permissionTemplates"
                  :key="tpl.key"
                  type="button"
                  :disabled="!canManagePerms"
                  class="rounded-full border px-2.5 py-1 text-[11px] transition-colors disabled:opacity-50"
                  :class="
                    isTemplateActive(tpl)
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-border bg-surface-pill text-foreground hover:bg-accent'
                  "
                  :title="tpl.description"
                  @click="applyTemplate(tpl)"
                >
                  {{ tpl.label }}
                  <span class="ml-0.5 font-mono text-[10px] opacity-75">
                    {{ tpl.permissions.length }}
                  </span>
                </button>
              </div>

              <div class="rounded-2xl border border-border bg-card p-3.5">
                <PermissionSelector
                  v-model="editPerms"
                  :groups="props.permissionGroups"
                  :loading="props.permissionsLoading"
                  :columns="2"
                  :disabled="!canManagePerms"
                  show-code
                />
              </div>

              <div v-if="canManagePerms" class="flex items-center justify-end gap-2">
                <span
                  v-if="hasUnsavedPerms"
                  class="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-medium text-amber-700 dark:text-amber-300"
                >
                  有未保存更改
                </span>
                <Button
                  type="button"
                  size="sm"
                  class="rounded-full px-5"
                  :disabled="savingPerms || !hasUnsavedPerms"
                  @click="saveAdminPermissions"
                >
                  {{ savingPerms ? '保存中...' : '保存权限' }}
                </Button>
              </div>
            </div>
          </TabsContent>

          <TabsContent v-if="canViewData" value="data" class="mt-4">
            <MemberDataAuditPanel
              :user-id="currentUser.id"
              :display-name="currentUser.display_name || currentUser.username"
              :read-only="!canMutateData"
            />
          </TabsContent>
        </Tabs>
      </div>
    </SheetContent>
  </Sheet>
</template>
