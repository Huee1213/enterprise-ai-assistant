<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  Building2,
  ChevronLeft,
  ChevronRight,
  Database,
  Gauge,
  LogOut,
  MoreHorizontal,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Shield,
  Trash2,
  Upload,
  UserCheck,
  UserCog,
  UserX,
  Users,
} from '@lucide/vue'
import {
  batchDeleteUsers,
  batchUpdateUsers,
  deleteUser,
  forceLogoutUser,
  updateUser,
} from '@/api/users'
import { useInvalidateUsers, usePermissionsCatalogQuery, useUsersQuery } from '@/queries/users'
import { useWorkspacesQuery } from '@/queries/workspaces'
import { useAuthStore } from '@/stores/auth'
import { formatCompactNumber, formatRelativeTime } from '@/utils/format'
import type { PermissionTemplate, UserInfo } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import MemberBatchEditDialog from '@/components/users/MemberBatchEditDialog.vue'
import MemberBatchImportDialog from '@/components/users/MemberBatchImportDialog.vue'
import MemberCreateDialog from '@/components/users/MemberCreateDialog.vue'
import MemberDetailSheet from '@/components/users/MemberDetailSheet.vue'
import RbacOverviewTab from '@/components/users/RbacOverviewTab.vue'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const auth = useAuthStore()
const usersQuery = useUsersQuery(true)
const permissionsQuery = usePermissionsCatalogQuery(true)
const workspacesQuery = useWorkspacesQuery(true)
const invalidateUsers = useInvalidateUsers()

const mainTab = ref('members')
const q = ref('')
const roleFilter = ref('all')
const deptFilter = ref('all')
const statusFilter = ref('all')
const sortBy = ref('last_active')
const page = ref(1)
const pageSize = ref(10)
const selectedIds = ref<string[]>([])
const refreshing = ref(false)

const createOpen = ref(false)
const createInitialRole = ref<'employee' | 'admin'>('employee')
const createInitialPerms = ref<string[]>([])

const importOpen = ref(false)
const batchEditOpen = ref(false)
const batchEditMode = ref<'department' | 'quota'>('department')

const detailOpen = ref(false)
const detailUserId = ref<string | null>(null)
const detailTab = ref<'profile' | 'permissions' | 'data'>('profile')

const deleteTarget = ref<UserInfo | null>(null)
const deleting = ref(false)
const batchDeleteOpen = ref(false)
const batchDeleting = ref(false)
const batchOperating = ref(false)

const canCreate = computed(() => auth.hasPermission('users.create') || auth.isSuperAdmin)
const canEdit = computed(() => auth.hasPermission('users.edit'))
const canDelete = computed(() => auth.hasPermission('users.delete'))
const canImport = computed(() => auth.hasPermission('users.import'))
const canViewData = computed(() => auth.hasPermission('users.view_data'))
const canManageAdminPerms = computed(() => auth.hasPermission('system.admins.manage'))

const users = computed(() => usersQuery.data.value ?? [])
const isInitialLoading = computed(
  () => (usersQuery.isPending?.value ?? false) && users.value.length === 0,
)
const permissionGroups = computed(() => permissionsQuery.data.value?.groups ?? [])
const permissionTemplates = computed(() => permissionsQuery.data.value?.templates ?? [])
const permissionsLoading = computed(() => permissionsQuery.isLoading?.value ?? false)

const hasActiveFilters = computed(
  () =>
    Boolean(q.value.trim()) ||
    roleFilter.value !== 'all' ||
    deptFilter.value !== 'all' ||
    statusFilter.value !== 'all',
)

const workspaceQuota = computed(() => {
  const data = workspacesQuery.data.value
  const active = data?.items?.find((w) => w.id === data.active_workspace_id)
  return data?.quota?.monthly_token_quota ?? active?.monthly_token_quota ?? 68_000_000
})

const departments = computed(() => {
  const set = new Set<string>(['默认部门'])
  for (const u of users.value) {
    if (u.department?.trim()) set.add(u.department.trim())
  }
  return Array.from(set).sort((a, b) => a.localeCompare(b, 'zh-CN'))
})

const activeDetailUser = computed(
  () => users.value.find((u) => u.id === detailUserId.value) ?? null,
)

function quotaRatio(u: UserInfo): number {
  const used = u.tokens_30d ?? 0
  const limit = u.monthly_token_quota ?? workspaceQuota.value
  if (!limit || limit <= 0) return 0
  return Math.round((used / limit) * 100)
}

function isQuotaWarning(u: UserInfo): boolean {
  return Boolean(u.monthly_token_quota && quotaRatio(u) >= 80)
}

function isQuotaExceeded(u: UserInfo): boolean {
  return Boolean(u.monthly_token_quota && quotaRatio(u) >= 100)
}

const kpi = computed(() => {
  const list = users.value
  const total = list.length
  const active = list.filter((u) => u.is_active !== false).length
  const disabled = total - active
  const online = list.filter((u) => u.is_online).length
  const onlinePct = total > 0 ? Math.round((online / total) * 100) : 0
  const superAdmins = list.filter((u) => u.role === 'super_admin').length
  const admins = list.filter((u) => u.role === 'admin').length
  const totalTokens30d = list.reduce((sum, u) => sum + (u.tokens_30d ?? 0), 0)
  const wsPct =
    workspaceQuota.value > 0
      ? Math.min(100, Math.round((totalTokens30d / workspaceQuota.value) * 100))
      : 0
  const warnCount = list.filter((u) => isQuotaWarning(u) && !isQuotaExceeded(u)).length
  const exceededCount = list.filter((u) => isQuotaExceeded(u)).length
  return {
    total,
    active,
    disabled,
    online,
    onlinePct,
    superAdmins,
    admins,
    totalTokens30d,
    wsPct,
    warnCount,
    exceededCount,
  }
})

type KpiCardKey = 'total' | 'online' | 'admins' | 'tokens'

const isTotalCardActive = computed(
  () => mainTab.value === 'members' && !hasActiveFilters.value && sortBy.value === 'last_active',
)
const isOnlineCardActive = computed(
  () => mainTab.value === 'members' && statusFilter.value === 'online',
)
const isAdminsCardActive = computed(
  () => mainTab.value === 'members' && roleFilter.value === 'all_admins',
)
const isTokensCardActive = computed(
  () =>
    mainTab.value === 'members' &&
    (statusFilter.value === 'quota_warn' || sortBy.value === 'tokens_desc'),
)

function kpiCardClass(active: boolean): string {
  return active
    ? 'border-foreground/40 bg-surface-subtle shadow-xs ring-1 ring-foreground/10'
    : 'border-border bg-card hover:border-foreground/25 hover:bg-surface-subtle/60'
}

function selectKpiCard(card: KpiCardKey) {
  if (card === 'total') {
    mainTab.value = 'members'
    resetFilters()
    return
  }
  if (card === 'online') {
    if (
      mainTab.value === 'members' &&
      statusFilter.value === 'online' &&
      roleFilter.value === 'all' &&
      deptFilter.value === 'all' &&
      !q.value.trim()
    ) {
      statusFilter.value = 'all'
    } else {
      mainTab.value = 'members'
      q.value = ''
      roleFilter.value = 'all'
      deptFilter.value = 'all'
      statusFilter.value = 'online'
    }
    return
  }
  if (card === 'admins') {
    if (
      mainTab.value === 'members' &&
      roleFilter.value === 'all_admins' &&
      statusFilter.value === 'all' &&
      deptFilter.value === 'all' &&
      !q.value.trim()
    ) {
      roleFilter.value = 'all'
    } else {
      mainTab.value = 'members'
      q.value = ''
      statusFilter.value = 'all'
      deptFilter.value = 'all'
      roleFilter.value = 'all_admins'
    }
    return
  }
  if (
    mainTab.value === 'members' &&
    sortBy.value === 'tokens_desc' &&
    statusFilter.value !== 'quota_warn' &&
    roleFilter.value === 'all' &&
    deptFilter.value === 'all' &&
    !q.value.trim()
  ) {
    sortBy.value = 'last_active'
  } else {
    mainTab.value = 'members'
    q.value = ''
    roleFilter.value = 'all'
    deptFilter.value = 'all'
    statusFilter.value = 'all'
    sortBy.value = 'tokens_desc'
  }
}

function toggleQuotaWarnFromCard() {
  if (mainTab.value === 'members' && statusFilter.value === 'quota_warn') {
    statusFilter.value = 'all'
    sortBy.value = 'last_active'
  } else {
    mainTab.value = 'members'
    q.value = ''
    roleFilter.value = 'all'
    deptFilter.value = 'all'
    statusFilter.value = 'quota_warn'
    sortBy.value = 'tokens_desc'
  }
}

const filtered = computed(() => {
  const kw = q.value.trim().toLowerCase()
  const list = users.value.filter((u) => {
    if (roleFilter.value === 'all_admins') {
      if (u.role !== 'super_admin' && u.role !== 'admin') return false
    } else if (roleFilter.value !== 'all' && u.role !== roleFilter.value) {
      return false
    }
    if (deptFilter.value !== 'all' && (u.department || '默认部门') !== deptFilter.value) {
      return false
    }
    if (statusFilter.value === 'active' && u.is_active === false) return false
    if (statusFilter.value === 'disabled' && u.is_active !== false) return false
    if (statusFilter.value === 'online' && !u.is_online) return false
    if (statusFilter.value === 'quota_warn' && !isQuotaWarning(u)) return false
    if (kw) {
      const hit =
        (u.display_name || '').toLowerCase().includes(kw) ||
        u.username.toLowerCase().includes(kw) ||
        (u.employee_id || '').toLowerCase().includes(kw) ||
        (u.department || '').toLowerCase().includes(kw)
      if (!hit) return false
    }
    return true
  })

  return [...list].sort((a, b) => {
    if (sortBy.value === 'tokens_desc') return (b.tokens_30d ?? 0) - (a.tokens_30d ?? 0)
    if (sortBy.value === 'name_asc') {
      return (a.display_name || a.username).localeCompare(b.display_name || b.username, 'zh-CN')
    }
    if (sortBy.value === 'created_desc') {
      return new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime()
    }
    const ta = new Date(a.last_login_at || a.created_at || 0).getTime()
    const tb = new Date(b.last_login_at || b.created_at || 0).getTime()
    return tb - ta
  })
})

const totalPages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value)))

const pagedUsers = computed(() => {
  const safePage = Math.min(page.value, totalPages.value)
  const start = (safePage - 1) * pageSize.value
  return filtered.value.slice(start, start + pageSize.value)
})

const selectablePageUsers = computed(() => pagedUsers.value.filter((u) => canSelectUser(u)))

const allPageSelected = computed(
  () =>
    selectablePageUsers.value.length > 0 &&
    selectablePageUsers.value.every((u) => selectedIds.value.includes(u.id)),
)

const selectedUsers = computed(() => users.value.filter((u) => selectedIds.value.includes(u.id)))

watch([q, roleFilter, deptFilter, statusFilter, sortBy, pageSize], () => {
  page.value = 1
})

watch(totalPages, (tp) => {
  if (page.value > tp) page.value = tp
})

watch(users, (list) => {
  const valid = new Set(list.map((u) => u.id))
  selectedIds.value = selectedIds.value.filter((id) => valid.has(id))
})

function roleLabel(role: string) {
  if (role === 'super_admin') return '超级管理员'
  if (role === 'admin') return '管理员'
  return '普通成员'
}

function roleBadgeClass(role: string) {
  if (role === 'super_admin') return 'bg-primary text-primary-foreground font-medium'
  if (role === 'admin') return 'border border-border bg-secondary text-foreground font-medium'
  return 'bg-surface-pill text-muted-foreground'
}

function userInitial(u: UserInfo) {
  return (u.display_name || u.username || 'U').trim().slice(0, 1).toUpperCase()
}

function canEditTarget(u: UserInfo): boolean {
  if (!canEdit.value) return false
  if (u.role === 'super_admin' || u.is_super_admin) return false
  if (u.role === 'admin' && !auth.isSuperAdmin) return false
  return true
}

function canDeleteTarget(u: UserInfo): boolean {
  if (!canDelete.value) return false
  if (u.id === auth.user?.id || u.role === 'super_admin' || u.is_super_admin) return false
  if (u.role === 'admin' && !auth.isSuperAdmin) return false
  return true
}

function canSelectUser(u: UserInfo): boolean {
  if (u.id === auth.user?.id || u.role === 'super_admin' || u.is_super_admin) return false
  if (u.role === 'admin' && !auth.isSuperAdmin) return false
  return canEdit.value || canDelete.value
}

function usageBarClass(u: UserInfo): string {
  if (!u.monthly_token_quota) return 'bg-foreground/55'
  const pct = quotaRatio(u)
  if (pct >= 100) return 'bg-destructive'
  if (pct >= 80) return 'bg-amber-500'
  return 'bg-emerald-500'
}

function resetFilters() {
  q.value = ''
  roleFilter.value = 'all'
  deptFilter.value = 'all'
  statusFilter.value = 'all'
  sortBy.value = 'last_active'
}

function handlePageSizeChange(val: unknown) {
  const n = Number(val)
  if (Number.isFinite(n) && n > 0) pageSize.value = n
}

function toggleSelectAll(checked: boolean | 'indeterminate') {
  const pageIds = selectablePageUsers.value.map((u) => u.id)
  if (checked === true) {
    const set = new Set([...selectedIds.value, ...pageIds])
    selectedIds.value = Array.from(set)
  } else {
    const remove = new Set(pageIds)
    selectedIds.value = selectedIds.value.filter((id) => !remove.has(id))
  }
}

function toggleSelectRow(id: string, checked: boolean | 'indeterminate') {
  const isChecked = checked === true
  if (isChecked && !selectedIds.value.includes(id)) {
    selectedIds.value.push(id)
  } else if (!isChecked) {
    selectedIds.value = selectedIds.value.filter((x) => x !== id)
  }
}

function clearSelection() {
  selectedIds.value = []
}

async function handleRefresh() {
  refreshing.value = true
  try {
    await invalidateUsers()
  } finally {
    refreshing.value = false
  }
}

function openCreateDefault() {
  createInitialRole.value = 'employee'
  createInitialPerms.value = []
  createOpen.value = true
}

function openCreateFromTemplate(tpl: PermissionTemplate) {
  createInitialRole.value = 'admin'
  createInitialPerms.value = [...tpl.permissions]
  createOpen.value = true
}

function openDetail(u: UserInfo, tab: 'profile' | 'permissions' | 'data' = 'profile') {
  detailUserId.value = u.id
  detailTab.value = tab
  detailOpen.value = true
}

function inspectAdminFromMatrix(u: UserInfo) {
  openDetail(u, 'permissions')
}

function openBatchDepartment() {
  batchEditMode.value = 'department'
  batchEditOpen.value = true
}

function openBatchQuota() {
  batchEditMode.value = 'quota'
  batchEditOpen.value = true
}

async function handleBatchActive(active: boolean) {
  if (!selectedIds.value.length || batchOperating.value) return
  batchOperating.value = true
  try {
    const res = await batchUpdateUsers({
      user_ids: selectedIds.value,
      is_active: active,
    })
    toast.success(`已批量${active ? '启用' : '停用'} ${res.updated} 名成员`)
    selectedIds.value = []
    await invalidateUsers()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量操作失败')
  } finally {
    batchOperating.value = false
  }
}

function askBatchDelete() {
  if (!selectedIds.value.length) return
  batchDeleteOpen.value = true
}

function cancelBatchDelete() {
  batchDeleteOpen.value = false
}

async function confirmBatchDelete() {
  if (!selectedIds.value.length || batchDeleting.value) return
  batchDeleting.value = true
  try {
    const res = await batchDeleteUsers(selectedIds.value)
    batchDeleteOpen.value = false
    selectedIds.value = []
    await invalidateUsers()
    toast.success(`已批量删除 ${res.deleted} 名成员`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量删除失败')
  } finally {
    batchDeleting.value = false
  }
}

async function toggleActive(u: UserInfo, val: boolean) {
  try {
    await updateUser(u.id, { is_active: val })
    await invalidateUsers()
    toast.success(`已${val ? '启用' : '停用'} ${u.display_name || u.username}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新状态失败')
  }
}

async function handleForceLogout(u: UserInfo) {
  try {
    await forceLogoutUser(u.id)
    await invalidateUsers()
    toast.success(`已强制下线 ${u.display_name || u.username}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '强制下线失败')
  }
}

function askDelete(u: UserInfo) {
  deleteTarget.value = u
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    const deletedId = deleteTarget.value.id
    await deleteUser(deletedId)
    deleteTarget.value = null
    selectedIds.value = selectedIds.value.filter((id) => id !== deletedId)
    if (detailUserId.value === deletedId) {
      detailOpen.value = false
      detailUserId.value = null
    }
    await invalidateUsers()
    toast.success('已删除成员账号')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}

async function handleDataChanged() {
  await invalidateUsers()
}

async function handleDetailUpdated(updated: UserInfo) {
  await invalidateUsers()
  if (updated.id === auth.user?.id) {
    await auth.fetchMe()
  }
}

async function handleBatchUpdated() {
  selectedIds.value = []
  await invalidateUsers()
}

function prevPage() {
  if (page.value > 1) page.value -= 1
}

function nextPage() {
  if (page.value < totalPages.value) page.value += 1
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <!-- Page header -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">成员与权限</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            RBAC 角色授权、部门归属与 30 日调用配额追踪
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Button
            v-if="canImport"
            variant="outline"
            size="sm"
            class="rounded-full px-4 text-xs"
            @click="importOpen = true"
          >
            <Upload class="size-3.5" />
            批量导入
          </Button>
          <Button
            v-if="canCreate"
            size="sm"
            class="rounded-full px-4 text-xs"
            @click="openCreateDefault"
          >
            <Plus class="size-3.5" />
            添加成员
          </Button>
        </div>
      </div>

      <!-- KPI Overview Cards -->
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <button
          type="button"
          data-testid="kpi-card-total"
          :aria-pressed="isTotalCardActive"
          title="点击查看全部成员并重置筛选"
          class="group cursor-pointer rounded-2xl border p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xs focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none active:scale-[0.99]"
          :class="kpiCardClass(isTotalCardActive)"
          @click="selectKpiCard('total')"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span
              class="transition-colors group-hover:text-foreground"
              :class="isTotalCardActive ? 'font-medium text-foreground' : ''"
            >
              成员总数
            </span>
            <Users class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">{{ kpi.total }}</p>
          <div class="mt-1 flex items-center justify-between gap-2 text-[11.5px]">
            <span class="truncate text-muted-foreground tabular-nums">
              正常 {{ kpi.active }} · 已停用 {{ kpi.disabled }}
            </span>
            <span
              v-if="!isTotalCardActive"
              class="shrink-0 text-[10.5px] text-muted-foreground/80 opacity-0 transition-opacity duration-150 group-hover:opacity-100"
            >
              查看全部
            </span>
          </div>
        </button>

        <button
          type="button"
          data-testid="kpi-card-online"
          :aria-pressed="isOnlineCardActive"
          title="点击筛选当前在线成员"
          class="group cursor-pointer rounded-2xl border p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xs focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none active:scale-[0.99]"
          :class="kpiCardClass(isOnlineCardActive)"
          @click="selectKpiCard('online')"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span
              class="transition-colors group-hover:text-foreground"
              :class="isOnlineCardActive ? 'font-medium text-foreground' : ''"
            >
              当前在线
            </span>
            <span class="size-2 rounded-full bg-emerald-500" />
          </div>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">{{ kpi.online }}</p>
          <div class="mt-1 flex items-center justify-between gap-2 text-[11.5px]">
            <span class="truncate text-muted-foreground tabular-nums">
              实时在线率 {{ kpi.onlinePct }}%
            </span>
            <span
              v-if="isOnlineCardActive"
              class="shrink-0 rounded-full bg-foreground/10 px-1.5 py-0 text-[10px] font-medium text-foreground"
            >
              已筛选
            </span>
            <span
              v-else
              class="shrink-0 text-[10.5px] text-muted-foreground/80 opacity-0 transition-opacity duration-150 group-hover:opacity-100"
            >
              仅看在线
            </span>
          </div>
        </button>

        <button
          type="button"
          data-testid="kpi-card-admins"
          :aria-pressed="isAdminsCardActive"
          title="点击筛选全部管理员（超管与授权管理员）"
          class="group cursor-pointer rounded-2xl border p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xs focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none active:scale-[0.99]"
          :class="kpiCardClass(isAdminsCardActive)"
          @click="selectKpiCard('admins')"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span
              class="transition-colors group-hover:text-foreground"
              :class="isAdminsCardActive ? 'font-medium text-foreground' : ''"
            >
              管理员数量
            </span>
            <Shield class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
            {{ kpi.superAdmins + kpi.admins }}
          </p>
          <div class="mt-1 flex items-center justify-between gap-2 text-[11.5px]">
            <span class="truncate text-muted-foreground tabular-nums">
              超管 {{ kpi.superAdmins }} · 授权管理员 {{ kpi.admins }}
            </span>
            <span
              v-if="isAdminsCardActive"
              class="shrink-0 rounded-full bg-foreground/10 px-1.5 py-0 text-[10px] font-medium text-foreground"
            >
              已筛选
            </span>
            <span
              v-else
              class="shrink-0 text-[10.5px] text-muted-foreground/80 opacity-0 transition-opacity duration-150 group-hover:opacity-100"
            >
              筛选管理员
            </span>
          </div>
        </button>

        <div
          role="button"
          tabindex="0"
          data-testid="kpi-card-tokens"
          :aria-pressed="isTokensCardActive"
          title="点击按 30 日用量降序排序"
          class="group cursor-pointer rounded-2xl border p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xs focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none active:scale-[0.99]"
          :class="kpiCardClass(isTokensCardActive)"
          @click="selectKpiCard('tokens')"
          @keydown.enter.prevent="selectKpiCard('tokens')"
          @keydown.space.prevent="selectKpiCard('tokens')"
        >
          <div class="flex items-center justify-between text-xs text-muted-foreground">
            <span
              class="transition-colors group-hover:text-foreground"
              :class="isTokensCardActive ? 'font-medium text-foreground' : ''"
            >
              30 日累计 Token
            </span>
            <Gauge class="size-3.5" />
          </div>
          <p class="mt-2 text-2xl font-bold tracking-tight tabular-nums">
            {{ formatCompactNumber(kpi.totalTokens30d) }}
          </p>
          <div class="mt-1 flex items-center justify-between gap-2 text-[11.5px]">
            <div class="flex min-w-0 flex-wrap items-center gap-1.5 text-muted-foreground">
              <span class="tabular-nums">占空间配额 {{ kpi.wsPct }}%</span>
              <button
                v-if="kpi.exceededCount > 0"
                type="button"
                data-testid="kpi-quota-warn-badge"
                title="点击筛选配额预警/超额成员"
                class="inline-flex cursor-pointer items-center gap-0.5 rounded-full bg-destructive/10 px-1.5 py-0 text-[10px] font-medium text-destructive tabular-nums transition-colors hover:bg-destructive/20"
                @click.stop="toggleQuotaWarnFromCard"
              >
                <AlertTriangle class="size-2.5" />
                超额 {{ kpi.exceededCount }}
              </button>
              <button
                v-else-if="kpi.warnCount > 0"
                type="button"
                data-testid="kpi-quota-warn-badge"
                title="点击筛选配额预警/超额成员"
                class="cursor-pointer rounded-full bg-amber-500/15 px-1.5 py-0 text-[10px] font-medium text-amber-700 tabular-nums transition-colors hover:bg-amber-500/25 dark:text-amber-300"
                @click.stop="toggleQuotaWarnFromCard"
              >
                预警 {{ kpi.warnCount }}
              </button>
            </div>
            <span
              v-if="mainTab === 'members' && statusFilter === 'quota_warn'"
              class="shrink-0 rounded-full bg-foreground/10 px-1.5 py-0 text-[10px] font-medium text-foreground"
            >
              配额异常
            </span>
            <span
              v-else-if="mainTab === 'members' && sortBy === 'tokens_desc'"
              class="shrink-0 rounded-full bg-foreground/10 px-1.5 py-0 text-[10px] font-medium text-foreground"
            >
              用量排序
            </span>
            <span
              v-else
              class="shrink-0 text-[10.5px] text-muted-foreground/80 opacity-0 transition-opacity duration-150 group-hover:opacity-100"
            >
              按用量排序
            </span>
          </div>
        </div>
      </div>

      <!-- Main Tabs -->
      <Tabs v-model="mainTab">
        <TabsList>
          <TabsTrigger value="members" class="text-xs">成员管理</TabsTrigger>
          <TabsTrigger value="rbac" class="text-xs">RBAC 角色与权限</TabsTrigger>
        </TabsList>

        <TabsContent value="members" class="mt-4 space-y-3">
          <!-- Filters & Sort Toolbar -->
          <div class="flex flex-wrap items-center gap-2">
            <div class="relative min-w-[200px] flex-1 sm:max-w-xs">
              <Search
                class="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                id="admin-users-search"
                v-model="q"
                name="search"
                aria-label="搜索成员"
                placeholder="搜索姓名、账号、工号或部门..."
                class="h-9 pl-8 text-xs"
              />
            </div>

            <Select v-model="roleFilter">
              <SelectTrigger class="h-9 w-[124px] text-xs">
                <SelectValue placeholder="全部角色" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部角色</SelectItem>
                <SelectItem value="all_admins">全部管理员</SelectItem>
                <SelectItem value="super_admin">超级管理员</SelectItem>
                <SelectItem value="admin">管理员</SelectItem>
                <SelectItem value="employee">普通成员</SelectItem>
              </SelectContent>
            </Select>

            <Select v-model="deptFilter">
              <SelectTrigger class="h-9 w-[132px] text-xs [&>span]:truncate">
                <SelectValue placeholder="全部部门" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部部门</SelectItem>
                <SelectItem v-for="dept in departments" :key="dept" :value="dept">
                  {{ dept }}
                </SelectItem>
              </SelectContent>
            </Select>

            <Select v-model="statusFilter">
              <SelectTrigger class="h-9 w-[132px] text-xs">
                <SelectValue placeholder="全部状态" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部状态</SelectItem>
                <SelectItem value="active">正常</SelectItem>
                <SelectItem value="online">当前在线</SelectItem>
                <SelectItem value="disabled">已停用</SelectItem>
                <SelectItem value="quota_warn">配额预警/超额</SelectItem>
              </SelectContent>
            </Select>

            <Select v-model="sortBy">
              <SelectTrigger class="h-9 w-[136px] text-xs">
                <SelectValue placeholder="排序方式" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="last_active">按最近活跃</SelectItem>
                <SelectItem value="tokens_desc">按 30 日用量</SelectItem>
                <SelectItem value="created_desc">按创建日期</SelectItem>
                <SelectItem value="name_asc">按姓名排序</SelectItem>
              </SelectContent>
            </Select>

            <Button
              v-if="hasActiveFilters"
              type="button"
              variant="ghost"
              size="sm"
              class="h-9 rounded-full px-3 text-xs text-muted-foreground hover:text-foreground"
              @click="resetFilters"
            >
              <RotateCcw class="size-3.5" />
              重置筛选
            </Button>

            <Button
              type="button"
              variant="outline"
              size="icon"
              class="size-9 shrink-0"
              aria-label="刷新成员列表"
              title="刷新成员列表"
              @click="handleRefresh"
            >
              <RefreshCw class="size-3.5" :class="{ 'animate-spin': refreshing }" />
            </Button>
          </div>

          <!-- Contextual Batch Action Bar -->
          <Transition name="slide-down">
            <div
              v-if="selectedIds.length > 0"
              class="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-surface-subtle px-4 py-2.5 text-xs"
            >
              <span class="font-medium tabular-nums">已选择 {{ selectedIds.length }} 名成员</span>
              <div class="flex flex-wrap items-center gap-1.5">
                <Button
                  v-if="canEdit"
                  type="button"
                  variant="outline"
                  size="xs"
                  class="rounded-full"
                  :disabled="batchOperating"
                  @click="openBatchDepartment"
                >
                  <Building2 class="size-3" />
                  调部门
                </Button>
                <Button
                  v-if="canEdit"
                  type="button"
                  variant="outline"
                  size="xs"
                  class="rounded-full"
                  :disabled="batchOperating"
                  @click="openBatchQuota"
                >
                  <Gauge class="size-3" />
                  设配额
                </Button>
                <Button
                  v-if="canEdit"
                  type="button"
                  variant="outline"
                  size="xs"
                  class="rounded-full"
                  :disabled="batchOperating"
                  @click="handleBatchActive(true)"
                >
                  <UserCheck class="size-3" />
                  启用
                </Button>
                <Button
                  v-if="canEdit"
                  type="button"
                  variant="outline"
                  size="xs"
                  class="rounded-full"
                  :disabled="batchOperating"
                  @click="handleBatchActive(false)"
                >
                  <UserX class="size-3" />
                  停用
                </Button>
                <Button
                  v-if="canDelete"
                  type="button"
                  variant="destructive"
                  size="xs"
                  class="rounded-full"
                  @click="askBatchDelete"
                >
                  <Trash2 class="size-3" />
                  删除
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="xs"
                  class="rounded-full text-muted-foreground"
                  @click="clearSelection"
                >
                  取消
                </Button>
              </div>
            </div>
          </Transition>

          <!-- Members Table -->
          <div class="overflow-x-auto rounded-2xl border border-border bg-card">
            <table class="w-full min-w-[1040px] table-fixed text-left text-[13px]">
              <colgroup>
                <col class="w-12" />
                <col />
                <col class="w-[124px]" />
                <col class="w-[176px]" />
                <col class="w-[120px]" />
                <col class="w-52" />
                <col class="w-28" />
                <col class="w-[72px]" />
              </colgroup>
              <thead
                class="border-b border-border bg-surface-subtle text-[11.5px] font-medium whitespace-nowrap text-muted-foreground"
              >
                <tr>
                  <th class="px-4 py-3 text-center align-middle">
                    <div class="flex items-center justify-center">
                      <Checkbox
                        :model-value="allPageSelected"
                        :disabled="!selectablePageUsers.length"
                        aria-label="全选当前页"
                        @update:model-value="toggleSelectAll"
                      />
                    </div>
                  </th>
                  <th class="px-4 py-3 text-left align-middle whitespace-nowrap">成员</th>
                  <th class="px-4 py-3 text-center align-middle whitespace-nowrap">部门</th>
                  <th class="px-4 py-3 text-center align-middle whitespace-nowrap">角色与权限</th>
                  <th class="px-4 py-3 text-center align-middle whitespace-nowrap">状态</th>
                  <th class="px-4 py-3 text-left align-middle whitespace-nowrap">
                    30 日用量 / 配额
                  </th>
                  <th class="px-4 py-3 text-center align-middle whitespace-nowrap">最近活跃</th>
                  <th class="px-4 py-3 text-center align-middle whitespace-nowrap">操作</th>
                </tr>
              </thead>
              <tbody v-if="isInitialLoading" class="divide-y divide-border/70">
                <tr v-for="i in 3" :key="i">
                  <td class="px-4 py-3.5 align-middle">
                    <Skeleton class="mx-auto size-4 rounded" />
                  </td>
                  <td class="px-4 py-3.5 align-middle">
                    <div class="flex items-center gap-2.5">
                      <Skeleton class="size-8 shrink-0 rounded-full" />
                      <div class="space-y-1.5">
                        <Skeleton class="h-3.5 w-24" />
                        <Skeleton class="h-2.5 w-32" />
                      </div>
                    </div>
                  </td>
                  <td class="px-4 py-3.5 align-middle">
                    <Skeleton class="mx-auto h-3.5 w-16" />
                  </td>
                  <td class="px-4 py-3.5 align-middle">
                    <Skeleton class="mx-auto h-5 w-16 rounded-full" />
                  </td>
                  <td class="px-4 py-3.5 align-middle">
                    <Skeleton class="mx-auto h-5 w-12 rounded-full" />
                  </td>
                  <td class="px-4 py-3.5 align-middle">
                    <Skeleton class="h-6 w-full rounded" />
                  </td>
                  <td class="px-4 py-3.5 align-middle">
                    <Skeleton class="mx-auto h-3.5 w-14" />
                  </td>
                  <td class="px-4 py-3.5 align-middle">
                    <Skeleton class="mx-auto size-6 rounded-md" />
                  </td>
                </tr>
              </tbody>
              <tbody v-else class="divide-y divide-border/70">
                <tr
                  v-for="u in pagedUsers"
                  :key="u.id"
                  class="cursor-pointer transition-colors duration-150 hover:bg-surface-subtle"
                  @click="openDetail(u, 'profile')"
                >
                  <td class="px-4 py-3 text-center align-middle" @click.stop>
                    <div class="flex items-center justify-center">
                      <Checkbox
                        v-if="canSelectUser(u)"
                        :model-value="selectedIds.includes(u.id)"
                        :aria-label="`选择 ${u.display_name || u.username}`"
                        @update:model-value="(val) => toggleSelectRow(u.id, val)"
                      />
                      <span
                        v-else
                        class="select-none text-xs text-muted-foreground/45"
                        title="受保护或无权批量操作的账号"
                      >
                        —
                      </span>
                    </div>
                  </td>

                  <td class="px-4 py-3 align-middle">
                    <div class="flex items-center gap-2.5">
                      <div class="relative shrink-0">
                        <Avatar class="size-8 border border-border">
                          <AvatarImage v-if="u.avatar_url" :src="u.avatar_url" />
                          <AvatarFallback class="bg-surface-pill text-[11px] font-semibold">
                            {{ userInitial(u) }}
                          </AvatarFallback>
                        </Avatar>
                        <span
                          class="absolute right-0 bottom-0 size-2 rounded-full ring-2 ring-card"
                          :class="u.is_online ? 'bg-emerald-500' : 'bg-muted-foreground/30'"
                          :title="u.is_online ? '在线' : '离线'"
                        />
                      </div>
                      <div class="min-w-0">
                        <p class="truncate font-medium text-foreground">
                          {{ u.display_name || u.username }}
                        </p>
                        <p class="truncate font-mono text-[11px] text-muted-foreground">
                          {{ u.username }}
                          <span v-if="u.employee_id"> · {{ u.employee_id }}</span>
                        </p>
                      </div>
                    </div>
                  </td>

                  <td
                    class="px-4 py-3 text-center align-middle text-xs whitespace-nowrap text-muted-foreground"
                  >
                    <span class="block truncate" :title="u.department || '默认部门'">
                      {{ u.department || '默认部门' }}
                    </span>
                  </td>

                  <td class="px-4 py-3 text-center align-middle whitespace-nowrap">
                    <div class="flex flex-nowrap items-center justify-center gap-1.5">
                      <span
                        class="rounded-full px-2.5 py-0.5 text-[10.5px] whitespace-nowrap"
                        :class="roleBadgeClass(u.role)"
                      >
                        {{ roleLabel(u.role) }}
                      </span>
                      <button
                        v-if="u.role === 'admin'"
                        type="button"
                        class="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] whitespace-nowrap text-muted-foreground tabular-nums transition-colors hover:border-foreground/30 hover:text-foreground"
                        @click.stop="openDetail(u, 'permissions')"
                      >
                        {{ (u.permissions ?? []).length }} 项权限
                      </button>
                    </div>
                  </td>

                  <td class="px-4 py-3 text-center align-middle whitespace-nowrap" @click.stop>
                    <div class="flex items-center justify-center gap-2">
                      <span
                        class="rounded-full px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap transition-colors duration-200"
                        :class="
                          u.is_active !== false
                            ? 'bg-emerald-500/10 text-emerald-700 ring-1 ring-emerald-500/20 ring-inset dark:text-emerald-400'
                            : 'bg-muted text-muted-foreground ring-1 ring-border/80 ring-inset'
                        "
                      >
                        {{ u.is_active !== false ? '正常' : '已停用' }}
                      </span>
                      <Switch
                        v-if="canEditTarget(u) && u.id !== auth.user?.id"
                        :model-value="u.is_active !== false"
                        @update:model-value="(val) => toggleActive(u, val)"
                      />
                    </div>
                  </td>

                  <td class="px-4 py-3 align-middle">
                    <div data-testid="usage-quota-block" class="w-full space-y-1">
                      <div class="flex items-center justify-between gap-1.5">
                        <span class="font-mono text-xs font-medium text-foreground tabular-nums">
                          {{ formatCompactNumber(u.tokens_30d ?? 0) }}
                        </span>
                        <span
                          v-if="u.monthly_token_quota && isQuotaExceeded(u)"
                          class="rounded-full bg-destructive/10 px-1.5 py-0 text-[9.5px] font-medium whitespace-nowrap text-destructive"
                        >
                          超额
                        </span>
                        <span
                          v-else-if="u.monthly_token_quota && isQuotaWarning(u)"
                          class="rounded-full bg-amber-500/15 px-1.5 py-0 text-[9.5px] font-medium whitespace-nowrap text-amber-700 dark:text-amber-300"
                        >
                          预警
                        </span>
                        <span
                          v-else
                          class="font-mono text-[10px] text-muted-foreground tabular-nums"
                        >
                          {{ quotaRatio(u) }}%
                        </span>
                      </div>
                      <div class="h-1.5 overflow-hidden rounded-full bg-surface-pill">
                        <div
                          class="h-full rounded-full transition-all duration-300"
                          :class="usageBarClass(u)"
                          :style="{ width: `${Math.min(100, quotaRatio(u))}%` }"
                        />
                      </div>
                      <p class="truncate font-mono text-[10px] text-muted-foreground tabular-nums">
                        {{
                          u.monthly_token_quota
                            ? `上限 ${formatCompactNumber(u.monthly_token_quota)} · ${u.quota_enforce ? '硬限流' : '软预警'}`
                            : `继承空间 · ${formatCompactNumber(workspaceQuota)}`
                        }}
                      </p>
                    </div>
                  </td>

                  <td
                    class="px-4 py-3 text-center align-middle text-xs whitespace-nowrap text-muted-foreground tabular-nums"
                  >
                    {{ formatRelativeTime(u.last_login_at || u.created_at) }}
                  </td>

                  <td class="px-4 py-3 text-center align-middle whitespace-nowrap" @click.stop>
                    <div class="flex items-center justify-center">
                      <DropdownMenu>
                        <DropdownMenuTrigger as-child>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon-xs"
                            class="text-muted-foreground hover:text-foreground"
                            aria-label="更多操作"
                            title="更多操作"
                          >
                            <MoreHorizontal class="size-3.5" />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" class="w-40">
                          <DropdownMenuItem @click="openDetail(u, 'profile')">
                            <UserCog class="size-3.5" />
                            查看 / 编辑资料
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            v-if="u.role === 'admin' || canManageAdminPerms"
                            @click="openDetail(u, 'permissions')"
                          >
                            <Shield class="size-3.5" />
                            RBAC 权限配置
                          </DropdownMenuItem>
                          <DropdownMenuItem v-if="canViewData" @click="openDetail(u, 'data')">
                            <Database class="size-3.5" />
                            数据与记忆审计
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            v-if="u.is_online && canEditTarget(u) && u.id !== auth.user?.id"
                            @click="handleForceLogout(u)"
                          >
                            <LogOut class="size-3.5" />
                            强制下线
                          </DropdownMenuItem>
                          <DropdownMenuSeparator v-if="canDeleteTarget(u)" />
                          <DropdownMenuItem
                            v-if="canDeleteTarget(u)"
                            class="text-destructive focus:text-destructive"
                            @click="askDelete(u)"
                          >
                            <Trash2 class="size-3.5" />
                            删除成员
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  </td>
                </tr>
                <tr v-if="!pagedUsers.length">
                  <td colspan="8" class="py-12 text-center text-xs text-muted-foreground">
                    暂无匹配成员
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- Pagination -->
          <div
            class="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground"
          >
            <span class="tabular-nums">
              {{
                hasActiveFilters
                  ? `筛选 ${filtered.length} / 共 ${users.length} 名成员`
                  : `共 ${filtered.length} 名成员`
              }}
            </span>
            <div class="flex items-center gap-2">
              <Select :model-value="String(pageSize)" @update:model-value="handlePageSizeChange">
                <SelectTrigger class="h-8 w-[96px] text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="10">10 / 页</SelectItem>
                  <SelectItem value="20">20 / 页</SelectItem>
                  <SelectItem value="50">50 / 页</SelectItem>
                </SelectContent>
              </Select>
              <span class="tabular-nums">第 {{ page }} / {{ totalPages }} 页</span>
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                class="size-8"
                :disabled="page <= 1"
                aria-label="上一页"
                title="上一页"
                @click="prevPage"
              >
                <ChevronLeft class="size-3.5" />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                class="size-8"
                :disabled="page >= totalPages"
                aria-label="下一页"
                title="下一页"
                @click="nextPage"
              >
                <ChevronRight class="size-3.5" />
              </Button>
            </div>
          </div>
        </TabsContent>

        <TabsContent value="rbac" class="mt-4">
          <RbacOverviewTab
            :users="users"
            :groups="permissionGroups"
            :templates="permissionTemplates"
            :loading="permissionsLoading"
            @create-from-template="openCreateFromTemplate"
            @inspect-admin="inspectAdminFromMatrix"
          />
        </TabsContent>
      </Tabs>
    </div>

    <!-- Dialogs & Sheet -->
    <MemberCreateDialog
      v-model:open="createOpen"
      :departments="departments"
      :permission-groups="permissionGroups"
      :permission-templates="permissionTemplates"
      :permissions-loading="permissionsLoading"
      :initial-role="createInitialRole"
      :initial-permissions="createInitialPerms"
      @created="handleDataChanged"
    />

    <MemberDetailSheet
      v-model:open="detailOpen"
      :user="activeDetailUser"
      :initial-tab="detailTab"
      :departments="departments"
      :workspace-quota="workspaceQuota"
      :permission-groups="permissionGroups"
      :permission-templates="permissionTemplates"
      :permissions-loading="permissionsLoading"
      @updated="handleDetailUpdated"
    />

    <MemberBatchImportDialog v-model:open="importOpen" @imported="handleDataChanged" />

    <MemberBatchEditDialog
      v-model:open="batchEditOpen"
      :mode="batchEditMode"
      :selected-users="selectedUsers"
      :departments="departments"
      @updated="handleBatchUpdated"
    />

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除成员"
      :message="`确定删除「${deleteTarget?.display_name || deleteTarget?.username || ''}」？操作不可撤销。`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />

    <ConfirmDialog
      :open="batchDeleteOpen"
      title="批量删除成员"
      :message="`确定删除选中的 ${selectedIds.length} 名成员账号？超级管理员及无权限项将被自动跳过。`"
      confirm-text="确认删除"
      destructive
      :loading="batchDeleting"
      @confirm="confirmBatchDelete"
      @cancel="cancelBatchDelete"
    />
  </div>
</template>
