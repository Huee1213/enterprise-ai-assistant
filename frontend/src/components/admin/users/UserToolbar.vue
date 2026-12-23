<script setup lang="ts">
import { ref } from 'vue'
import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  CheckSquare,
  Clock,
  Plus,
  RefreshCw,
  Search,
  Upload,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

interface Props {
  totalUsers: number
  employeeCount: number
  adminCount: number
  activeRoleTab: 'employee' | 'admin'
  searchQuery: string
  filterStatus: 'all' | 'online' | 'offline'
  sortBy: 'created_at' | 'username' | 'employee_id'
  sortOrder: 'asc' | 'desc'
  selectMode: boolean
  isFetching: boolean
  refreshInterval: number
  lastRefreshTime: string
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:activeRoleTab': [value: 'employee' | 'admin']
  'update:searchQuery': [value: string]
  'update:filterStatus': [value: 'all' | 'online' | 'offline']
  'update:sortBy': [value: 'created_at' | 'username' | 'employee_id']
  toggleSortOrder: []
  toggleSelectMode: []
  openCreate: [mode: 'single' | 'import']
  refresh: []
  'update:refreshInterval': [seconds: number]
}>()

const auth = useAuthStore()
const intervalOpen = ref(false)
const draftInterval = ref(String(props.refreshInterval))
const intervalPresets = [10, 30, 60, 120]

function onIntervalOpen(open: boolean) {
  intervalOpen.value = open
  if (open) draftInterval.value = String(props.refreshInterval)
}

function applyInterval() {
  const parsed = Number.parseInt(draftInterval.value, 10)
  const valid = Number.isFinite(parsed) ? Math.max(5, Math.min(300, parsed)) : 30
  emit('update:refreshInterval', valid)
  draftInterval.value = String(valid)
  intervalOpen.value = false
}

function selectPreset(seconds: number) {
  emit('update:refreshInterval', seconds)
  draftInterval.value = String(seconds)
  intervalOpen.value = false
}

function onRoleTabChange(val: string | number) {
  if (val === 'employee' || val === 'admin') {
    emit('update:activeRoleTab', val)
  }
}
</script>

<template>
  <div class="space-y-4">
    <!-- Row 1: Page header & primary actions -->
    <div class="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
      <div>
        <h1 class="text-xl font-bold tracking-tight">用户管理</h1>
        <p class="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-sm text-muted-foreground">
          <span>共 {{ props.totalUsers }} 个账号</span>
          <span v-if="props.lastRefreshTime" class="text-xs text-muted-foreground/75 tabular-nums">
            · 更新于 {{ props.lastRefreshTime }}
          </span>
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <!-- Segmented refresh control pill -->
        <div
          class="inline-flex h-9 items-center divide-x divide-border/70 rounded-lg border border-border/80 bg-card shadow-2xs"
        >
          <Popover :open="intervalOpen" @update:open="onIntervalOpen">
            <PopoverTrigger as-child>
              <button
                type="button"
                class="inline-flex h-full cursor-pointer items-center gap-1.5 rounded-l-lg px-2.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                title="设置自动刷新间隔"
                aria-label="设置自动刷新间隔"
              >
                <span
                  class="size-1.5 shrink-0 rounded-full"
                  :class="props.isFetching ? 'bg-primary animate-pulse' : 'bg-emerald-500'"
                />
                <Clock class="size-3.5" />
                <span class="tabular-nums">{{ props.refreshInterval }}s</span>
              </button>
            </PopoverTrigger>
            <PopoverContent align="end" class="w-60 space-y-3 p-3">
              <div class="space-y-1.5">
                <p class="text-xs font-medium text-foreground">自动刷新间隔</p>
                <div class="grid grid-cols-4 gap-1.5">
                  <button
                    v-for="sec in intervalPresets"
                    :key="sec"
                    type="button"
                    class="h-7 cursor-pointer rounded-md border text-xs font-medium tabular-nums transition-colors"
                    :class="
                      props.refreshInterval === sec
                        ? 'border-primary/40 bg-primary/10 text-primary'
                        : 'border-border bg-background text-muted-foreground hover:bg-accent hover:text-foreground'
                    "
                    @click="selectPreset(sec)"
                  >
                    {{ sec }}s
                  </button>
                </div>
              </div>
              <form
                class="flex items-center gap-2 border-t border-border/60 pt-2.5"
                @submit.prevent="applyInterval"
              >
                <Input
                  v-model="draftInterval"
                  type="number"
                  min="5"
                  max="300"
                  placeholder="5-300"
                  class="h-8 text-center text-xs tabular-nums"
                  @keydown.escape="intervalOpen = false"
                />
                <Button type="submit" size="xs" class="h-8 px-3">应用</Button>
              </form>
            </PopoverContent>
          </Popover>

          <button
            type="button"
            class="inline-flex h-full cursor-pointer items-center gap-1.5 rounded-r-lg px-2.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50"
            title="立即刷新用户列表"
            aria-label="手动刷新用户列表"
            :disabled="props.isFetching"
            @click="emit('refresh')"
          >
            <RefreshCw
              class="size-3.5"
              :class="props.isFetching ? 'animate-spin text-primary' : ''"
            />
            <span>刷新</span>
          </button>
        </div>

        <Button
          v-if="auth.hasPermission('users.import') && props.activeRoleTab === 'employee'"
          variant="outline"
          size="sm"
          class="h-9"
          @click="emit('openCreate', 'import')"
        >
          <Upload class="size-4" />
          导入工号
        </Button>

        <Button
          v-if="auth.hasPermission('users.create')"
          size="sm"
          class="h-9"
          @click="emit('openCreate', 'single')"
        >
          <Plus class="size-4" />
          添加{{ props.activeRoleTab === 'employee' ? '员工' : '管理员' }}
        </Button>
      </div>
    </div>

    <!-- Row 2: Role tabs + unified search/filter/sort/multi-select bar -->
    <div class="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
      <div class="max-w-full overflow-x-auto">
        <Tabs :model-value="props.activeRoleTab" @update:model-value="onRoleTabChange">
          <TabsList>
            <TabsTrigger value="employee" class="gap-1.5">
              <span>员工管理</span>
              <span class="text-xs tabular-nums text-muted-foreground">
                ({{ props.employeeCount }})
              </span>
            </TabsTrigger>
            <TabsTrigger v-if="auth.isSuperAdmin" value="admin" class="gap-1.5">
              <span>管理员</span>
              <span class="text-xs tabular-nums text-muted-foreground">
                ({{ props.adminCount }})
              </span>
            </TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      <div class="flex flex-wrap items-center gap-2 text-xs">
        <div class="relative min-w-[180px] flex-1 sm:w-52 sm:flex-none">
          <Search
            class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            :model-value="props.searchQuery"
            placeholder="搜索姓名/用户名/工号..."
            class="h-9 pl-8 text-xs"
            @update:model-value="(v) => emit('update:searchQuery', String(v))"
          />
        </div>

        <Select
          :model-value="props.filterStatus"
          @update:model-value="
            (v) => emit('update:filterStatus', v as 'all' | 'online' | 'offline')
          "
        >
          <SelectTrigger class="h-9 w-28 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all" class="text-xs">全部状态</SelectItem>
            <SelectItem value="online" class="text-xs">在线</SelectItem>
            <SelectItem value="offline" class="text-xs">离线</SelectItem>
          </SelectContent>
        </Select>

        <Select
          :model-value="props.sortBy"
          @update:model-value="
            (v) => emit('update:sortBy', v as 'created_at' | 'username' | 'employee_id')
          "
        >
          <SelectTrigger class="h-9 w-28 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="created_at" class="text-xs">创建时间</SelectItem>
            <SelectItem value="username" class="text-xs">用户名</SelectItem>
            <SelectItem value="employee_id" class="text-xs">工号</SelectItem>
          </SelectContent>
        </Select>

        <Button
          variant="outline"
          size="icon"
          class="size-9"
          :title="props.sortOrder === 'asc' ? '当前升序，点击切换降序' : '当前降序，点击切换升序'"
          @click="emit('toggleSortOrder')"
        >
          <ArrowUpNarrowWide v-if="props.sortOrder === 'asc'" class="size-3.5" />
          <ArrowDownWideNarrow v-else class="size-3.5" />
        </Button>

        <Button
          :variant="props.selectMode ? 'secondary' : 'outline'"
          size="sm"
          class="h-9"
          @click="emit('toggleSelectMode')"
        >
          <CheckSquare class="size-3.5" />
          多选
        </Button>
      </div>
    </div>
  </div>
</template>
