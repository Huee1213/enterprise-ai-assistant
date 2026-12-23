<script setup lang="ts">
import { computed } from 'vue'
import { Database, Pencil, ShieldCheck, Trash2 } from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime } from '@/utils/format'
import type { UserInfo } from '@/types'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

interface Props {
  users: UserInfo[]
  totalFilteredCount: number
  selectableIds: string[]
  selectMode: boolean
  selectedIds: Set<string>
}

const props = defineProps<Props>()

const emit = defineEmits<{
  toggleSelect: [id: string]
  toggleSelectAll: []
  exitSelectMode: []
  batchDelete: []
  openData: [user: UserInfo]
  openPerms: [user: UserInfo]
  openEdit: [user: UserInfo]
  confirmDelete: [id: string]
}>()

const auth = useAuthStore()

const selectableCount = computed(() => props.selectableIds.length)
const selectedCount = computed(() => props.selectedIds.size)
const allSelected = computed(
  () => selectableCount.value > 0 && selectedCount.value === selectableCount.value,
)
const someSelected = computed(
  () => selectedCount.value > 0 && selectedCount.value < selectableCount.value,
)

function roleLabel(role: string): string {
  if (role === 'super_admin') return '系统管理员'
  if (role === 'admin') return '管理员'
  return '员工'
}

function canDelete(u: UserInfo): boolean {
  return (
    auth.hasPermission('users.delete') &&
    (u.role === 'employee' || (auth.isSuperAdmin && u.role === 'admin' && !u.is_super_admin))
  )
}

function onRowClick(u: UserInfo) {
  if (props.selectMode && u.role !== 'super_admin') {
    emit('toggleSelect', u.id)
  }
}
</script>

<template>
  <div>
    <!-- Single responsive multi-select bar (fixes duplicate mobile bar) -->
    <div
      v-if="props.selectMode && props.totalFilteredCount > 0"
      class="flex flex-wrap items-center justify-between gap-2 border-b border-primary/20 bg-primary/5 px-5 py-2.5"
    >
      <label class="flex cursor-pointer select-none items-center gap-2 text-sm font-medium">
        <Checkbox
          :model-value="allSelected ? true : someSelected ? 'indeterminate' : false"
          @update:model-value="emit('toggleSelectAll')"
        />
        <span>
          {{
            selectedCount > 0
              ? `已选 ${selectedCount} 人`
              : selectableCount > 0
                ? `全选 ${selectableCount} 人`
                : '无可选用户'
          }}
        </span>
      </label>
      <div class="flex items-center gap-2">
        <Button
          v-if="selectedCount > 0 && auth.hasPermission('users.delete')"
          variant="destructive"
          size="xs"
          @click="emit('batchDelete')"
        >
          <Trash2 class="size-3.5" />
          删除选中
        </Button>
        <Button variant="ghost" size="xs" @click="emit('exitSelectMode')">退出多选</Button>
      </div>
    </div>

    <div
      v-if="props.totalFilteredCount === 0"
      class="py-12 text-center text-sm text-muted-foreground"
    >
      无匹配用户
    </div>

    <template v-else>
      <!-- Desktop table -->
      <div class="hidden sm:block">
        <Table class="min-w-[740px]">
          <TableHeader>
            <TableRow class="bg-muted/40 hover:bg-muted/40">
              <TableHead v-if="props.selectMode" class="w-11 pl-5 pr-0">
                <Checkbox
                  v-if="selectableCount > 0"
                  :model-value="allSelected ? true : someSelected ? 'indeterminate' : false"
                  aria-label="全选"
                  @update:model-value="emit('toggleSelectAll')"
                />
              </TableHead>
              <TableHead class="w-[96px]" :class="props.selectMode ? 'pl-3' : 'pl-5'">
                状态
              </TableHead>
              <TableHead class="min-w-[200px]">用户</TableHead>
              <TableHead class="w-[148px]">工号</TableHead>
              <TableHead class="w-[112px]">角色</TableHead>
              <TableHead class="w-[176px]">创建时间</TableHead>
              <TableHead class="w-[216px] pr-5 text-right">操作</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow
              v-for="u in props.users"
              :key="u.id"
              :class="[
                props.selectMode && u.role !== 'super_admin' ? 'cursor-pointer' : '',
                props.selectMode && props.selectedIds.has(u.id) ? 'bg-primary/5' : '',
              ]"
              @click="onRowClick(u)"
            >
              <TableCell v-if="props.selectMode" class="w-11 py-3 pl-5 pr-0">
                <Checkbox
                  v-if="u.role !== 'super_admin'"
                  :model-value="props.selectedIds.has(u.id)"
                  @click.stop
                  @update:model-value="emit('toggleSelect', u.id)"
                />
              </TableCell>
              <TableCell class="py-3" :class="props.selectMode ? 'pl-3' : 'pl-5'">
                <span
                  class="inline-flex items-center gap-1.5 text-xs font-medium"
                  :class="
                    u.is_online ? 'text-emerald-600 dark:text-emerald-400' : 'text-muted-foreground'
                  "
                >
                  <span
                    class="size-1.5 shrink-0 rounded-full"
                    :class="
                      u.is_online
                        ? 'bg-emerald-500 shadow-[0_0_0_2px_rgba(16,185,129,0.2)]'
                        : 'bg-muted-foreground/40'
                    "
                  />
                  {{ u.is_online ? '在线' : '离线' }}
                </span>
              </TableCell>
              <TableCell class="py-3">
                <div class="flex items-center gap-2.5">
                  <Avatar class="size-8 shrink-0">
                    <AvatarImage v-if="u.avatar_url" :src="u.avatar_url" />
                    <AvatarFallback class="bg-primary/10 text-xs font-bold text-primary">
                      {{ (u.display_name || u.username)[0] }}
                    </AvatarFallback>
                  </Avatar>
                  <div class="min-w-0">
                    <p class="truncate text-sm font-medium leading-tight text-foreground">
                      {{ u.display_name }}
                    </p>
                    <p class="mt-0.5 truncate text-xs leading-tight text-muted-foreground">
                      @{{ u.username }}
                    </p>
                  </div>
                </div>
              </TableCell>
              <TableCell class="py-3 font-mono text-xs text-muted-foreground">
                {{ u.employee_id || '—' }}
              </TableCell>
              <TableCell class="py-3">
                <Badge
                  :variant="
                    u.role === 'super_admin'
                      ? 'outline'
                      : u.role === 'admin'
                        ? 'default'
                        : 'secondary'
                  "
                  :class="[
                    'rounded-md px-2 py-0.5 text-xs font-medium',
                    u.role === 'super_admin'
                      ? 'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-400'
                      : '',
                  ]"
                >
                  {{ roleLabel(u.role) }}
                </Badge>
              </TableCell>
              <TableCell class="py-3 text-xs text-muted-foreground tabular-nums">
                {{ formatDateTime(u.created_at) }}
              </TableCell>
              <TableCell class="py-3 pr-5 text-right">
                <div class="-mr-1.5 inline-flex items-center justify-end gap-0.5" @click.stop>
                  <Button
                    v-if="auth.hasPermission('users.view_data')"
                    variant="ghost"
                    size="xs"
                    @click="emit('openData', u)"
                  >
                    <Database class="size-3.5" />
                    数据
                  </Button>
                  <Button
                    v-if="auth.isSuperAdmin && u.role === 'admin' && !u.is_super_admin"
                    variant="ghost"
                    size="xs"
                    @click="emit('openPerms', u)"
                  >
                    <ShieldCheck class="size-3.5" />
                    权限
                  </Button>
                  <Button
                    v-if="auth.hasPermission('users.edit')"
                    variant="ghost"
                    size="xs"
                    @click="emit('openEdit', u)"
                  >
                    <Pencil class="size-3.5" />
                    编辑
                  </Button>
                  <Button
                    v-if="canDelete(u)"
                    variant="ghost"
                    size="xs"
                    class="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                    @click="emit('confirmDelete', u.id)"
                  >
                    <Trash2 class="size-3.5" />
                    删除
                  </Button>
                </div>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </div>

      <!-- Mobile card list -->
      <div class="divide-y divide-border sm:hidden">
        <div
          v-for="u in props.users"
          :key="u.id"
          class="space-y-2 p-4"
          :class="props.selectMode && props.selectedIds.has(u.id) ? 'bg-primary/5' : ''"
          @click="onRowClick(u)"
        >
          <div class="flex items-center gap-2.5">
            <Checkbox
              v-if="props.selectMode && u.role !== 'super_admin'"
              :model-value="props.selectedIds.has(u.id)"
              @click.stop
              @update:model-value="emit('toggleSelect', u.id)"
            />
            <Avatar class="size-8">
              <AvatarImage v-if="u.avatar_url" :src="u.avatar_url" />
              <AvatarFallback class="bg-primary/10 text-xs font-bold text-primary">
                {{ (u.display_name || u.username)[0] }}
              </AvatarFallback>
            </Avatar>
            <div class="min-w-0 flex-1">
              <p class="flex items-center gap-1.5 text-sm font-medium">
                <span class="truncate">{{ u.display_name }}</span>
                <span
                  class="block size-1.5 shrink-0 rounded-full"
                  :class="u.is_online ? 'bg-green-500' : 'bg-muted-foreground/30'"
                />
              </p>
              <p class="text-xs text-muted-foreground">
                {{ u.employee_id || u.username }} · {{ roleLabel(u.role) }}
              </p>
            </div>
          </div>
          <p class="text-[10px] text-muted-foreground/70">{{ formatDateTime(u.created_at) }}</p>
          <div class="flex flex-wrap items-center gap-1 pt-0.5" @click.stop>
            <Button
              v-if="auth.hasPermission('users.view_data')"
              variant="ghost"
              size="xs"
              @click="emit('openData', u)"
            >
              <Database class="size-3.5" />
              数据
            </Button>
            <Button
              v-if="auth.isSuperAdmin && u.role === 'admin' && !u.is_super_admin"
              variant="ghost"
              size="xs"
              @click="emit('openPerms', u)"
            >
              <ShieldCheck class="size-3.5" />
              权限
            </Button>
            <Button
              v-if="auth.hasPermission('users.edit')"
              variant="ghost"
              size="xs"
              @click="emit('openEdit', u)"
            >
              <Pencil class="size-3.5" />
              编辑
            </Button>
            <Button
              v-if="canDelete(u)"
              variant="ghost"
              size="xs"
              class="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
              @click="emit('confirmDelete', u.id)"
            >
              <Trash2 class="size-3.5" />
              删除
            </Button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
