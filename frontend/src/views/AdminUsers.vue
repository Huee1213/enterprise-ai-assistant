<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useIntervalFn } from '@vueuse/core'
import { toast } from 'vue-sonner'
import { batchDeleteUsers, deleteUser } from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import { useTabDirection } from '@/composables/useTabDirection'
import { useInvalidateUsers, useUsersQuery } from '@/queries/users'
import type { UserInfo } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import UserToolbar from '@/components/admin/users/UserToolbar.vue'
import UserTable from '@/components/admin/users/UserTable.vue'
import UserPagination from '@/components/admin/users/UserPagination.vue'
import UserCreateDialog from '@/components/admin/users/UserCreateDialog.vue'
import UserEditDialog from '@/components/admin/users/UserEditDialog.vue'
import UserPermissionsDialog from '@/components/admin/users/UserPermissionsDialog.vue'
import UserDataManagerDialog from '@/components/admin/users/UserDataManagerDialog.vue'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

const auth = useAuthStore()
const canLoadUsers = computed(() =>
  auth.hasAnyPermission([
    'users.view',
    'users.create',
    'users.edit',
    'users.delete',
    'users.import',
    'users.view_data',
  ]),
)

const usersQuery = useUsersQuery(canLoadUsers)
const invalidateUsers = useInvalidateUsers()

const users = computed(() => usersQuery.data.value ?? [])
const loading = computed(() => canLoadUsers.value && usersQuery.isPending.value)
const isFetching = computed(() => usersQuery.isLoading.value)
const error = computed(() =>
  usersQuery.error.value instanceof Error ? usersQuery.error.value.message : '',
)

const refreshInterval = ref(30)
const lastRefreshTime = ref('')

function stampRefreshTime() {
  lastRefreshTime.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
}

watch(
  () => usersQuery.data.value,
  (val) => {
    if (val) stampRefreshTime()
  },
  { immediate: true },
)

watch(isFetching, (fetching, prev) => {
  if (prev && !fetching && usersQuery.data.value) {
    stampRefreshTime()
  }
})

const { pause, resume } = useIntervalFn(
  () => {
    if (canLoadUsers.value && !usersQuery.isLoading.value) {
      void usersQuery.refetch()
    }
  },
  () => refreshInterval.value * 1000,
)

function updateRefreshInterval(seconds: number) {
  refreshInterval.value = seconds
  pause()
  void usersQuery.refetch()
  resume()
}

// Filters & pagination
const activeRoleTab = ref<'employee' | 'admin'>('employee')
const roleTabTransition = useTabDirection(activeRoleTab, ['employee', 'admin'] as const)
const searchQuery = ref('')
const filterStatus = ref<'all' | 'online' | 'offline'>('all')
const sortBy = ref<'created_at' | 'username' | 'employee_id'>('created_at')
const sortOrder = ref<'asc' | 'desc'>('desc')
const page = ref(1)
const pageSize = ref(15)

const selectMode = ref(false)
const selectedIds = ref<Set<string>>(new Set())

// Reset page whenever search/filter/tab changes
watch([searchQuery, filterStatus, sortBy, sortOrder, activeRoleTab], () => {
  page.value = 1
})

watch(activeRoleTab, () => {
  selectMode.value = false
  selectedIds.value = new Set()
  filterStatus.value = 'all'
  searchQuery.value = ''
})

const employeeCount = computed(() => users.value.filter((u) => u.role === 'employee').length)
const adminCount = computed(
  () => users.value.filter((u) => u.role === 'admin' || u.role === 'super_admin').length,
)

const filteredUsers = computed(() => {
  let list = users.value.filter((u) =>
    activeRoleTab.value === 'admin'
      ? u.role === 'admin' || u.role === 'super_admin'
      : u.role === 'employee',
  )
  const q = searchQuery.value.trim().toLowerCase()
  if (q) {
    list = list.filter(
      (u) =>
        u.username.toLowerCase().includes(q) ||
        u.display_name.toLowerCase().includes(q) ||
        (u.employee_id || '').toLowerCase().includes(q),
    )
  }
  if (filterStatus.value === 'online') list = list.filter((u) => u.is_online)
  else if (filterStatus.value === 'offline') list = list.filter((u) => !u.is_online)

  return [...list].sort((a, b) => {
    if (sortBy.value === 'created_at') {
      const diff = new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      return sortOrder.value === 'desc' ? diff : -diff
    }
    const va = String(a[sortBy.value] || '')
    const vb = String(b[sortBy.value] || '')
    return sortOrder.value === 'desc' ? vb.localeCompare(va) : va.localeCompare(vb)
  })
})

const selectableIds = computed(() =>
  filteredUsers.value.filter((u) => u.role !== 'super_admin').map((u) => u.id),
)

const pagedUsers = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return filteredUsers.value.slice(start, start + pageSize.value)
})

function toggleSelectMode() {
  selectMode.value = !selectMode.value
  if (!selectMode.value) selectedIds.value = new Set()
}

function toggleSelect(id: string) {
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedIds.value = next
}

function toggleSelectAll() {
  if (selectedIds.value.size === selectableIds.value.length && selectableIds.value.length > 0) {
    selectedIds.value = new Set()
  } else {
    selectedIds.value = new Set(selectableIds.value)
  }
}

// Dialog states
const createOpen = ref(false)
const createMode = ref<'single' | 'import'>('single')
const editTarget = ref<UserInfo | null>(null)
const permTarget = ref<UserInfo | null>(null)
const dataTarget = ref<UserInfo | null>(null)
const confirmDeleteId = ref<string | null>(null)
const confirmDeleteIds = ref<string[] | null>(null)
const deleting = ref(false)

function openCreate(mode: 'single' | 'import') {
  createMode.value = mode
  createOpen.value = true
}

async function executeDelete() {
  const id = confirmDeleteId.value
  if (!id) return
  deleting.value = true
  try {
    await deleteUser(id)
    toast.success('用户已删除')
    confirmDeleteId.value = null
    await invalidateUsers()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
    confirmDeleteId.value = null
  } finally {
    deleting.value = false
  }
}

async function executeBatchDelete() {
  const ids = confirmDeleteIds.value
  if (!ids?.length) return
  deleting.value = true
  try {
    await batchDeleteUsers(ids)
    toast.success(`已删除 ${ids.length} 个用户`)
    selectedIds.value = new Set()
    selectMode.value = false
    confirmDeleteIds.value = null
    await invalidateUsers()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量删除失败')
    confirmDeleteIds.value = null
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="mx-auto max-w-6xl px-4 py-5 md:px-8 md:py-6 space-y-5">
    <UserToolbar
      v-model:active-role-tab="activeRoleTab"
      v-model:search-query="searchQuery"
      v-model:filter-status="filterStatus"
      v-model:sort-by="sortBy"
      :total-users="users.length"
      :employee-count="employeeCount"
      :admin-count="adminCount"
      :sort-order="sortOrder"
      :select-mode="selectMode"
      :is-fetching="isFetching"
      :refresh-interval="refreshInterval"
      :last-refresh-time="lastRefreshTime"
      @toggle-sort-order="sortOrder = sortOrder === 'asc' ? 'desc' : 'asc'"
      @toggle-select-mode="toggleSelectMode"
      @open-create="openCreate"
      @refresh="usersQuery.refetch()"
      @update:refresh-interval="updateRefreshInterval"
    />

    <p v-if="error" class="text-sm text-destructive">{{ error }}</p>

    <Transition name="panel-fade" mode="out-in">
      <Card v-if="loading" key="loading" class="gap-0 overflow-hidden py-0 shadow-xs">
        <CardContent class="space-y-3 p-5">
          <Skeleton class="h-9 w-full" />
          <Skeleton v-for="i in 5" :key="i" class="h-12 w-full" />
        </CardContent>
      </Card>

      <div v-else key="content" class="overflow-x-clip">
        <Transition :name="roleTabTransition" mode="out-in">
          <Card :key="activeRoleTab" class="gap-0 overflow-hidden py-0 shadow-xs">
            <UserTable
              :users="pagedUsers"
              :total-filtered-count="filteredUsers.length"
              :selectable-ids="selectableIds"
              :select-mode="selectMode"
              :selected-ids="selectedIds"
              @toggle-select="toggleSelect"
              @toggle-select-all="toggleSelectAll"
              @exit-select-mode="toggleSelectMode"
              @batch-delete="confirmDeleteIds = Array.from(selectedIds)"
              @open-data="dataTarget = $event"
              @open-perms="permTarget = $event"
              @open-edit="editTarget = $event"
              @confirm-delete="confirmDeleteId = $event"
            />
            <UserPagination
              v-if="filteredUsers.length > 0"
              v-model:page="page"
              v-model:page-size="pageSize"
              :total="filteredUsers.length"
              @update:page-size="page = 1"
            />
          </Card>
        </Transition>
      </div>
    </Transition>

    <UserCreateDialog
      v-model:open="createOpen"
      :role-tab="activeRoleTab"
      :initial-mode="createMode"
      @created="invalidateUsers()"
    />
    <UserEditDialog :user="editTarget" @close="editTarget = null" @saved="invalidateUsers()" />
    <UserPermissionsDialog
      :admin="permTarget"
      @close="permTarget = null"
      @saved="invalidateUsers()"
    />
    <UserDataManagerDialog :user="dataTarget" @close="dataTarget = null" />

    <ConfirmDialog
      v-if="confirmDeleteId"
      title="删除用户"
      message="确定删除此用户？该用户的所有数据将被清空，不可恢复。"
      destructive
      :loading="deleting"
      @confirm="executeDelete"
      @cancel="confirmDeleteId = null"
    />
    <ConfirmDialog
      v-if="confirmDeleteIds"
      :title="`删除 ${confirmDeleteIds.length} 个用户`"
      message="确定删除选中的用户？所有相关数据将被清空，不可恢复。"
      destructive
      :loading="deleting"
      @confirm="executeBatchDelete"
      @cancel="confirmDeleteIds = null"
    />
  </div>
</template>
