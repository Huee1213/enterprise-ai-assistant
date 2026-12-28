<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { Plus, Trash2 } from '@lucide/vue'
import { createEmployee, deleteUser, updateUser } from '@/api/users'
import { useInvalidateUsers, useUsersQuery } from '@/queries/users'
import { useAuthStore } from '@/stores/auth'
import { formatCompactNumber, formatRelativeTime } from '@/utils/format'
import type { UserInfo } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'

const auth = useAuthStore()
const usersQuery = useUsersQuery(true)
const invalidateUsers = useInvalidateUsers()

const q = ref('')
const inviteOpen = ref(false)
const creating = ref(false)
const newName = ref('')
const newUsername = ref('')
const newEmpId = ref('')
const newDept = ref('默认部门')
const newPassword = ref('')

const deleteTarget = ref<UserInfo | null>(null)
const deleting = ref(false)

const filtered = computed(() => {
  const list = usersQuery.data.value ?? []
  const kw = q.value.trim().toLowerCase()
  if (!kw) return list
  return list.filter(
    (u) =>
      (u.display_name || '').toLowerCase().includes(kw) ||
      u.username.toLowerCase().includes(kw) ||
      (u.department || '').toLowerCase().includes(kw),
  )
})

function roleLabel(role: string) {
  if (role === 'super_admin') return '超级管理员'
  if (role === 'admin') return '管理员'
  return '普通成员'
}

function openInvite() {
  newName.value = ''
  newUsername.value = ''
  newEmpId.value = ''
  newDept.value = '默认部门'
  newPassword.value = ''
  inviteOpen.value = true
}

async function inviteMember() {
  if (!newName.value.trim() || !newUsername.value.trim() || !newPassword.value || creating.value) {
    return
  }
  creating.value = true
  try {
    await createEmployee({
      display_name: newName.value.trim(),
      username: newUsername.value.trim(),
      employee_id: newEmpId.value.trim() || `EMP-${Date.now().toString().slice(-6)}`,
      department: newDept.value.trim() || '默认部门',
      password: newPassword.value,
      role: 'employee',
    })
    inviteOpen.value = false
    await invalidateUsers()
    toast.success('已添加成员账号')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '添加成员失败')
  } finally {
    creating.value = false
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
    await deleteUser(deleteTarget.value.id)
    deleteTarget.value = null
    await invalidateUsers()
    toast.success('已删除成员账号')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">成员与权限</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            RBAC 角色授权、部门归属与 30 日调用配额追踪
          </p>
        </div>
        <Button size="sm" class="rounded-full px-4 text-xs" @click="openInvite">
          <Plus class="size-3.5" />
          添加成员
        </Button>
      </div>

      <Input v-model="q" placeholder="搜索姓名、账号或部门..." class="h-9 max-w-xs text-xs" />

      <div class="overflow-hidden rounded-2xl border border-border bg-card">
        <table class="w-full text-left text-[13px]">
          <thead
            class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
          >
            <tr>
              <th class="px-4 py-3">成员</th>
              <th class="px-4 py-3">部门</th>
              <th class="px-4 py-3">角色</th>
              <th class="px-4 py-3">状态</th>
              <th class="px-4 py-3 text-right">30 日 Token</th>
              <th class="px-4 py-3 text-right">最近活跃 / 操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border/70">
            <tr
              v-for="u in filtered"
              :key="u.id"
              class="transition-colors duration-150 hover:bg-surface-subtle"
            >
              <td class="px-4 py-3">
                <p class="font-medium">{{ u.display_name || u.username }}</p>
                <p class="font-mono text-[11px] text-muted-foreground">{{ u.username }}</p>
              </td>
              <td class="px-4 py-3 text-xs text-muted-foreground">
                {{ u.department || '默认部门' }}
              </td>
              <td class="px-4 py-3">
                <span class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px]">
                  {{ roleLabel(u.role) }}
                </span>
              </td>
              <td class="px-4 py-3">
                <div class="flex items-center gap-2">
                  <span
                    class="rounded-full px-2 py-0.5 text-[10.5px] font-medium transition-colors duration-200"
                    :class="
                      u.is_active !== false
                        ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                        : 'bg-muted text-muted-foreground'
                    "
                  >
                    {{ u.is_active !== false ? '正常' : '已停用' }}
                  </span>
                  <Switch
                    v-if="u.id !== auth.user?.id && !u.is_super_admin"
                    :model-value="u.is_active !== false"
                    @update:model-value="(val) => toggleActive(u, val)"
                  />
                </div>
              </td>
              <td class="px-4 py-3 text-right font-mono text-xs tabular-nums">
                {{ formatCompactNumber(u.tokens_30d ?? 0) }}
              </td>
              <td class="px-4 py-3 text-right">
                <div class="inline-flex items-center gap-2">
                  <span class="text-xs text-muted-foreground">
                    {{ formatRelativeTime(u.last_login_at || u.created_at) }}
                  </span>
                  <Button
                    v-if="
                      u.id !== auth.user?.id &&
                      !u.is_super_admin &&
                      (auth.isSuperAdmin || u.role !== 'admin')
                    "
                    variant="ghost"
                    size="icon-xs"
                    class="text-muted-foreground hover:text-destructive"
                    aria-label="删除成员"
                    @click="askDelete(u)"
                  >
                    <Trash2 class="size-3.5" />
                  </Button>
                </div>
              </td>
            </tr>
            <tr v-if="!filtered.length">
              <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
                暂无匹配成员
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <Dialog v-model:open="inviteOpen">
      <DialogContent class="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle class="text-sm">添加成员</DialogTitle>
          <DialogDescription class="text-xs">创建成员账号并分配所属部门。</DialogDescription>
        </DialogHeader>
        <div class="space-y-3 py-2">
          <Input v-model="newName" placeholder="姓名" class="h-9 text-sm" />
          <Input v-model="newUsername" placeholder="登录账号" class="h-9 font-mono text-xs" />
          <Input
            v-model="newEmpId"
            placeholder="工号（留空自动生成，如 EMP-001024）"
            class="h-9 font-mono text-xs"
          />
          <Input v-model="newDept" placeholder="所属部门" class="h-9 text-sm" />
          <Input
            v-model="newPassword"
            type="password"
            placeholder="初始密码（含大小写字母、数字及特殊字符）"
            class="h-9 font-mono text-xs"
          />
        </div>
        <DialogFooter>
          <Button
            size="sm"
            class="rounded-full"
            :disabled="!newName.trim() || !newUsername.trim() || !newPassword || creating"
            @click="inviteMember"
          >
            确认添加
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除成员"
      :message="`确定删除「${deleteTarget?.display_name || deleteTarget?.username || ''}」？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
