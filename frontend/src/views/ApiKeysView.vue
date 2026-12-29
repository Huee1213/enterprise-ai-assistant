<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  Ban,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Eye,
  KeyRound,
  Pause,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from '@lucide/vue'
import {
  batchDeleteApiKeys,
  batchRevokeApiKeys,
  deleteApiKey,
  revokeApiKey,
  toggleApiKey,
} from '@/api/apiKeys'
import { useApiKeyScopesQuery, useApiKeysPageQuery, useInvalidateApiKeys } from '@/queries/apiKeys'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import type { ApiKeyItem } from '@/types'
import ApiKeyDetailSheet from '@/components/api-keys/ApiKeyDetailSheet.vue'
import ApiKeyFormDialog from '@/components/api-keys/ApiKeyFormDialog.vue'
import ApiKeyRotateDialog from '@/components/api-keys/ApiKeyRotateDialog.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import ApiDocsDrawer from '@/components/layout/ApiDocsDrawer.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const ALL_VALUE = '__all__'

const searchText = ref('')
const debouncedSearch = ref('')
let searchTimer: number | null = null
const statusFilter = ref<string>('all')
const ownerFilter = ref<string>('all')
const scopeFilter = ref<string>(ALL_VALUE)
const page = ref(1)
const pageSize = 20

watch(searchText, (val) => {
  if (searchTimer !== null) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    debouncedSearch.value = val.trim()
    page.value = 1
    selectedIds.value = []
  }, 250)
})

onUnmounted(() => {
  if (searchTimer !== null) window.clearTimeout(searchTimer)
})

const queryParams = computed(() => ({
  q: debouncedSearch.value,
  status: statusFilter.value === 'all' ? '' : statusFilter.value,
  owner_type: ownerFilter.value === 'all' ? '' : ownerFilter.value,
  scope: scopeFilter.value === ALL_VALUE ? '' : scopeFilter.value,
  page: page.value,
  page_size: pageSize,
}))

const pageQuery = useApiKeysPageQuery(queryParams, true)
const scopesQuery = useApiKeyScopesQuery(true)
const invalidateKeys = useInvalidateApiKeys()

const items = computed(() => pageQuery.data.value?.items ?? [])
const total = computed(() => pageQuery.data.value?.total ?? 0)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const stats = computed(
  () =>
    pageQuery.data.value?.stats ?? {
      total: 0,
      active: 0,
      expiring_soon: 0,
      expired: 0,
      disabled: 0,
      revoked: 0,
      workspace_count: 0,
      personal_count: 0,
      requests_7d: 0,
      tokens_7d: 0,
    },
)
const scopeCatalog = computed(() => scopesQuery.data.value?.scopes ?? [])

// Selection
const selectedIds = ref<string[]>([])
const allSelectedOnPage = computed(
  () => items.value.length > 0 && items.value.every((i) => selectedIds.value.includes(i.id)),
)

// Dialogs & Drawers
const docsOpen = ref(false)
const formOpen = ref(false)
const formMode = ref<'create' | 'edit'>('create')
const editingKey = ref<ApiKeyItem | null>(null)
const rotateOpen = ref(false)
const rotateTarget = ref<ApiKeyItem | null>(null)
const detailOpen = ref(false)
const detailKeyId = ref<string | null>(null)

const revokeTarget = ref<ApiKeyItem | null>(null)
const revoking = ref(false)
const deleteTarget = ref<ApiKeyItem | null>(null)
const deleting = ref(false)
const batchAction = ref<'revoke' | 'delete' | null>(null)
const batchBusy = ref(false)

function statusMeta(item: ApiKeyItem) {
  const eff = item.effective_status || item.status
  if (eff === 'active') {
    return { label: '生效中', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  }
  if (eff === 'expiring_soon') {
    const suffix = item.days_until_expiry != null ? ` (${item.days_until_expiry}d)` : ''
    return {
      label: `即将过期${suffix}`,
      cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
    }
  }
  if (eff === 'expired') {
    return { label: '已过期', cls: 'bg-destructive/10 text-destructive' }
  }
  if (eff === 'disabled') {
    return { label: '已暂停', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  return { label: '已吊销', cls: 'bg-muted text-muted-foreground' }
}

function setStatusFilter(val: string) {
  statusFilter.value = statusFilter.value === val && val !== 'all' ? 'all' : val
  page.value = 1
  selectedIds.value = []
}

function setOwnerFilter(val: string) {
  ownerFilter.value = val
  page.value = 1
  selectedIds.value = []
}

function handleScopeChange(val: unknown) {
  scopeFilter.value = typeof val === 'string' ? val : ALL_VALUE
  page.value = 1
  selectedIds.value = []
}

function clearFilters() {
  if (searchTimer !== null) {
    window.clearTimeout(searchTimer)
    searchTimer = null
  }
  searchText.value = ''
  debouncedSearch.value = ''
  statusFilter.value = 'all'
  ownerFilter.value = 'all'
  scopeFilter.value = ALL_VALUE
  page.value = 1
  selectedIds.value = []
}

const hasActiveFilter = computed(
  () =>
    statusFilter.value !== 'all' ||
    ownerFilter.value !== 'all' ||
    scopeFilter.value !== ALL_VALUE ||
    Boolean(searchText.value.trim()),
)

function toggleSelectAll() {
  if (allSelectedOnPage.value) {
    selectedIds.value = []
  } else {
    selectedIds.value = items.value.map((i) => i.id)
  }
}

function toggleSelectOne(id: string) {
  const idx = selectedIds.value.indexOf(id)
  if (idx >= 0) {
    selectedIds.value.splice(idx, 1)
  } else {
    selectedIds.value.push(id)
  }
}

function openCreate() {
  formMode.value = 'create'
  editingKey.value = null
  formOpen.value = true
}

function openEdit(item: ApiKeyItem) {
  formMode.value = 'edit'
  editingKey.value = item
  formOpen.value = true
}

function openRotate(item: ApiKeyItem) {
  rotateTarget.value = item
  rotateOpen.value = true
}

function openDetail(item: ApiKeyItem) {
  detailKeyId.value = item.id
  detailOpen.value = true
}

function openDocs() {
  docsOpen.value = true
}

function askRevoke(item: ApiKeyItem) {
  revokeTarget.value = item
}

function cancelRevoke() {
  revokeTarget.value = null
}

function askDelete(item: ApiKeyItem) {
  deleteTarget.value = item
}

function cancelDelete() {
  deleteTarget.value = null
}

function askBatchRevoke() {
  batchAction.value = 'revoke'
}

function askBatchDelete() {
  batchAction.value = 'delete'
}

function cancelBatch() {
  batchAction.value = null
}

async function handleSaved() {
  await invalidateKeys()
}

async function handleToggle(item: ApiKeyItem) {
  const nextEnabled = item.status === 'disabled'
  try {
    await toggleApiKey(item.id, nextEnabled)
    await invalidateKeys()
    toast.success(nextEnabled ? `已恢复「${item.name}」` : `已暂停「${item.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '切换状态失败')
  }
}

async function confirmRevoke() {
  if (!revokeTarget.value || revoking.value) return
  revoking.value = true
  try {
    const name = revokeTarget.value.name
    await revokeApiKey(revokeTarget.value.id)
    revokeTarget.value = null
    await invalidateKeys()
    toast.success(`已吊销「${name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '吊销失败')
  } finally {
    revoking.value = false
  }
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    await deleteApiKey(deleteTarget.value.id)
    selectedIds.value = selectedIds.value.filter((id) => id !== deleteTarget.value?.id)
    deleteTarget.value = null
    await invalidateKeys()
    toast.success('已删除密钥记录')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}

async function confirmBatch() {
  if (!batchAction.value || !selectedIds.value.length || batchBusy.value) return
  batchBusy.value = true
  try {
    if (batchAction.value === 'revoke') {
      const res = await batchRevokeApiKeys(selectedIds.value)
      toast.success(`已批量吊销 ${res.revoked_count} 个密钥`)
    } else {
      const res = await batchDeleteApiKeys(selectedIds.value)
      toast.success(`已批量删除 ${res.deleted_count} 个密钥记录`)
    }
    selectedIds.value = []
    batchAction.value = null
    await invalidateKeys()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量操作失败')
  } finally {
    batchBusy.value = false
  }
}

function prevPage() {
  if (page.value > 1) page.value -= 1
}

function nextPage() {
  if (page.value < totalPages.value) page.value += 1
}

function formatCompactTokens(val: number): string {
  if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`
  if (val >= 1_000) return `${(val / 1_000).toFixed(1)}K`
  return String(val)
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <!-- Page Header -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">API 密钥</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            管理外部访问令牌、最小权限 Scope、RPM 限流、IP/知识库边界与 OpenAI 兼容接入
          </p>
        </div>
        <div class="flex items-center gap-2">
          <Button variant="outline" size="sm" class="rounded-full px-4 text-xs" @click="openDocs">
            <BookOpen class="size-3.5" />
            接入文档
          </Button>
          <Button size="sm" class="rounded-full px-4 text-xs" @click="openCreate">
            <Plus class="size-3.5" />
            创建密钥
          </Button>
        </div>
      </div>

      <!-- Clickable KPI Cards -->
      <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <button
          type="button"
          class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          :class="statusFilter === 'all' ? 'border-foreground/50' : 'border-border'"
          @click="setStatusFilter('all')"
        >
          <p class="text-[11.5px] text-muted-foreground">全部密钥</p>
          <p class="mt-1 text-2xl font-bold tracking-tight tabular-nums">{{ stats.total }}</p>
          <p class="mt-0.5 text-[11px] text-muted-foreground tabular-nums">
            空间 {{ stats.workspace_count }} · 个人 {{ stats.personal_count }}
          </p>
        </button>

        <button
          type="button"
          class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          :class="statusFilter === 'active_group' ? 'border-emerald-500/60' : 'border-border'"
          @click="setStatusFilter('active_group')"
        >
          <p class="text-[11.5px] text-muted-foreground">生效中</p>
          <p
            class="mt-1 text-2xl font-bold tracking-tight text-emerald-700 tabular-nums dark:text-emerald-400"
          >
            {{ stats.active }}
          </p>
          <p class="mt-0.5 text-[11px] text-muted-foreground">可正常鉴权调用</p>
        </button>

        <button
          type="button"
          class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          :class="statusFilter === 'expiring_or_expired' ? 'border-amber-500/60' : 'border-border'"
          @click="setStatusFilter('expiring_or_expired')"
        >
          <p class="text-[11.5px] text-muted-foreground">临期 / 已过期</p>
          <p
            class="mt-1 text-2xl font-bold tracking-tight text-amber-700 tabular-nums dark:text-amber-300"
          >
            {{ stats.expiring_soon + stats.expired }}
          </p>
          <p class="mt-0.5 text-[11px] text-muted-foreground tabular-nums">
            临期 {{ stats.expiring_soon }} · 过期 {{ stats.expired }}
          </p>
        </button>

        <button
          type="button"
          class="rounded-2xl border bg-card p-4 text-left transition-colors hover:bg-surface-subtle"
          :class="statusFilter === 'inactive' ? 'border-foreground/50' : 'border-border'"
          @click="setStatusFilter('inactive')"
        >
          <p class="text-[11.5px] text-muted-foreground">已暂停 / 已吊销</p>
          <p class="mt-1 text-2xl font-bold tracking-tight tabular-nums">
            {{ stats.disabled + stats.revoked }}
          </p>
          <p class="mt-0.5 text-[11px] text-muted-foreground tabular-nums">
            暂停 {{ stats.disabled }} · 吊销 {{ stats.revoked }}
          </p>
        </button>

        <div class="rounded-2xl border border-border bg-card p-4 text-left">
          <p class="text-[11.5px] text-muted-foreground">近 7 日调用量</p>
          <p class="mt-1 text-2xl font-bold tracking-tight tabular-nums">
            {{ stats.requests_7d.toLocaleString() }}
          </p>
          <p class="mt-0.5 font-mono text-[11px] text-muted-foreground tabular-nums">
            {{ formatCompactTokens(stats.tokens_7d) }} Tokens
          </p>
        </div>
      </div>

      <!-- Filters & Batch Bar -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex flex-wrap items-center gap-2">
          <div class="relative w-56">
            <Search
              class="pointer-events-none absolute top-2.5 left-3 size-3.5 text-muted-foreground"
            />
            <Input
              v-model="searchText"
              placeholder="搜索名称、前缀或签发人..."
              class="h-8.5 pl-8 text-xs"
            />
          </div>

          <div class="flex items-center gap-1 rounded-full bg-muted p-0.5">
            <button
              v-for="ot in [
                { id: 'all', label: '全部来源' },
                { id: 'workspace', label: '空间' },
                { id: 'personal', label: '个人' },
              ]"
              :key="ot.id"
              type="button"
              class="rounded-full px-2.5 py-1 text-[11.5px] transition-colors"
              :class="
                ownerFilter === ot.id
                  ? 'bg-card font-medium text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              "
              @click="setOwnerFilter(ot.id)"
            >
              {{ ot.label }}
            </button>
          </div>

          <Select :model-value="scopeFilter" @update:model-value="handleScopeChange">
            <SelectTrigger class="h-8.5 w-40 text-xs">
              <SelectValue placeholder="全部 Scope" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem :value="ALL_VALUE" class="text-xs">全部 Scope</SelectItem>
              <SelectItem v-for="sc in scopeCatalog" :key="sc.key" :value="sc.key" class="text-xs">
                <span class="font-mono">{{ sc.key }}</span>
              </SelectItem>
            </SelectContent>
          </Select>

          <Button
            v-if="hasActiveFilter"
            variant="ghost"
            size="xs"
            class="text-muted-foreground"
            @click="clearFilters"
          >
            重置筛选
          </Button>
        </div>

        <div
          v-if="selectedIds.length > 0"
          class="flex items-center gap-2 rounded-full border border-border bg-surface-subtle px-3 py-1"
        >
          <span class="text-xs text-muted-foreground tabular-nums">
            已选 {{ selectedIds.length }} 项
          </span>
          <Button variant="ghost" size="xs" class="text-amber-600" @click="askBatchRevoke">
            <Ban class="size-3" />
            批量吊销
          </Button>
          <Button variant="ghost" size="xs" class="text-destructive" @click="askBatchDelete">
            <Trash2 class="size-3" />
            批量删除
          </Button>
        </div>
      </div>

      <!-- Data Table -->
      <div class="overflow-x-auto rounded-2xl border border-border bg-card">
        <table class="w-full min-w-[860px] text-left text-[13px]">
          <thead
            class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
          >
            <tr>
              <th class="w-10 px-4 py-3">
                <Checkbox
                  :model-value="allSelectedOnPage"
                  aria-label="全选当前页"
                  @update:model-value="toggleSelectAll"
                />
              </th>
              <th class="px-3 py-3">名称 / 前缀</th>
              <th class="px-3 py-3">权限范围</th>
              <th class="px-3 py-3">限流 / 月配额</th>
              <th class="px-3 py-3">状态</th>
              <th class="px-3 py-3">近 7 日调用 / 最近使用</th>
              <th class="px-3 py-3">过期时间</th>
              <th class="px-4 py-3 text-right">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border/70">
            <tr
              v-for="k in items"
              :key="k.id"
              class="cursor-pointer transition-colors duration-150 hover:bg-surface-subtle"
              @click="openDetail(k)"
            >
              <td class="px-4 py-3" @click.stop>
                <Checkbox
                  :model-value="selectedIds.includes(k.id)"
                  :aria-label="`选择 ${k.name}`"
                  @update:model-value="toggleSelectOne(k.id)"
                />
              </td>
              <td class="px-3 py-3">
                <div class="flex items-start gap-2">
                  <KeyRound class="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                  <div class="min-w-0">
                    <div class="flex items-center gap-1.5">
                      <p class="truncate font-medium text-foreground">{{ k.name }}</p>
                      <span
                        class="shrink-0 rounded-full bg-surface-pill px-1.5 py-0 text-[10px] text-muted-foreground"
                      >
                        {{ k.owner_type === 'personal' ? '个人' : '空间' }}
                      </span>
                    </div>
                    <p class="font-mono text-[11px] text-muted-foreground">{{ k.key_prefix }}</p>
                  </div>
                </div>
              </td>
              <td class="px-3 py-3">
                <div class="flex max-w-[200px] flex-wrap gap-1">
                  <span
                    v-for="sc in k.scopes.slice(0, 2)"
                    :key="sc"
                    class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
                  >
                    {{ sc }}
                  </span>
                  <span
                    v-if="k.scopes.length > 2"
                    class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
                    :title="k.scopes.join(', ')"
                  >
                    +{{ k.scopes.length - 2 }}
                  </span>
                </div>
              </td>
              <td class="px-3 py-3">
                <p class="font-mono text-xs tabular-nums">{{ k.rate_limit_rpm }} RPM</p>
                <div v-if="k.monthly_token_quota != null" class="mt-1 w-28">
                  <Progress :model-value="k.quota_percent ?? 0" class="h-1.5" />
                  <p class="mt-0.5 font-mono text-[10px] text-muted-foreground tabular-nums">
                    {{ k.quota_percent ?? 0 }}% · {{ formatCompactTokens(k.monthly_token_quota) }}
                  </p>
                </div>
                <p v-else class="text-[10.5px] text-muted-foreground">配额不限</p>
              </td>
              <td class="px-3 py-3">
                <span
                  class="inline-flex rounded-full px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap"
                  :class="statusMeta(k).cls"
                >
                  {{ statusMeta(k).label }}
                </span>
              </td>
              <td class="px-3 py-3 text-xs">
                <p class="font-mono tabular-nums text-foreground">
                  {{ (k.requests_7d ?? 0).toLocaleString() }} 次 ·
                  {{ formatCompactTokens(k.tokens_7d ?? 0) }} tok
                </p>
                <p class="text-[11px] text-muted-foreground">
                  {{ k.last_used_at ? formatRelativeTime(k.last_used_at) : '未使用' }}
                  <span v-if="k.last_used_ip" class="font-mono"> · {{ k.last_used_ip }}</span>
                </p>
              </td>
              <td class="px-3 py-3 font-mono text-xs text-muted-foreground">
                {{
                  k.expires_at
                    ? formatDateTime(k.expires_at).split(' ')[0] || k.expires_at.slice(0, 10)
                    : '长期有效'
                }}
              </td>
              <td class="px-4 py-3 text-right" @click.stop>
                <div class="inline-flex items-center gap-0.5">
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label="查看详情"
                    title="详情与用量"
                    @click="openDetail(k)"
                  >
                    <Eye class="size-3.5" />
                  </Button>
                  <Button
                    v-if="k.status !== 'revoked'"
                    variant="ghost"
                    size="icon-xs"
                    aria-label="编辑密钥"
                    title="编辑"
                    @click="openEdit(k)"
                  >
                    <Pencil class="size-3.5" />
                  </Button>
                  <Button
                    v-if="k.status !== 'revoked'"
                    variant="ghost"
                    size="icon-xs"
                    :aria-label="k.status === 'disabled' ? '恢复密钥' : '暂停密钥'"
                    :title="k.status === 'disabled' ? '恢复' : '暂停'"
                    @click="handleToggle(k)"
                  >
                    <Play v-if="k.status === 'disabled'" class="size-3.5 text-emerald-600" />
                    <Pause v-else class="size-3.5 text-amber-600" />
                  </Button>
                  <Button
                    v-if="k.status !== 'revoked'"
                    variant="ghost"
                    size="icon-xs"
                    aria-label="轮换密钥"
                    title="平滑轮换"
                    @click="openRotate(k)"
                  >
                    <RefreshCw class="size-3.5" />
                  </Button>
                  <Button
                    v-if="k.status !== 'revoked'"
                    variant="ghost"
                    size="icon-xs"
                    class="text-amber-600 hover:text-amber-700"
                    aria-label="吊销密钥"
                    title="吊销"
                    @click="askRevoke(k)"
                  >
                    <Ban class="size-3.5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    class="text-muted-foreground hover:text-destructive"
                    aria-label="删除密钥"
                    title="删除"
                    @click="askDelete(k)"
                  >
                    <Trash2 class="size-3.5" />
                  </Button>
                </div>
              </td>
            </tr>
            <tr v-if="!items.length">
              <td colspan="8" class="py-12 text-center text-xs text-muted-foreground">
                {{
                  hasActiveFilter
                    ? '未找到符合筛选条件的 API 密钥'
                    : '暂无 API 密钥，点击右上角「创建密钥」开始接入'
                }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Pagination -->
      <div
        v-if="total > pageSize"
        class="flex items-center justify-between text-xs text-muted-foreground"
      >
        <span class="tabular-nums">共 {{ total }} 条 · 第 {{ page }} / {{ totalPages }} 页</span>
        <div class="flex items-center gap-1">
          <Button variant="outline" size="xs" :disabled="page <= 1" @click="prevPage">
            <ChevronLeft class="size-3.5" />
            上一页
          </Button>
          <Button variant="outline" size="xs" :disabled="page >= totalPages" @click="nextPage">
            下一页
            <ChevronRight class="size-3.5" />
          </Button>
        </div>
      </div>
    </div>

    <ApiKeyFormDialog
      v-model:open="formOpen"
      :mode="formMode"
      :editing-key="editingKey"
      @saved="handleSaved"
    />

    <ApiKeyRotateDialog
      v-model:open="rotateOpen"
      :target-key="rotateTarget"
      @rotated="handleSaved"
    />

    <ApiKeyDetailSheet
      v-model:open="detailOpen"
      :key-id="detailKeyId"
      @edit="openEdit"
      @rotate="openRotate"
    />

    <ApiDocsDrawer v-model:open="docsOpen" />

    <ConfirmDialog
      :open="!!revokeTarget"
      title="吊销 API 密钥"
      :message="`确定立即吊销「${revokeTarget?.name || ''}」？吊销不可逆，依赖该密钥的外部调用将立即返回 401。`"
      confirm-text="确认吊销"
      destructive
      :loading="revoking"
      @confirm="confirmRevoke"
      @cancel="cancelRevoke"
    />

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除 API 密钥记录"
      :message="`确定永久删除「${deleteTarget?.name || ''}」记录？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />

    <ConfirmDialog
      :open="!!batchAction"
      :title="batchAction === 'revoke' ? '批量吊销 API 密钥' : '批量删除 API 密钥'"
      :message="
        batchAction === 'revoke'
          ? `确定立即吊销选中的 ${selectedIds.length} 个 API 密钥？该操作不可逆。`
          : `确定永久删除选中的 ${selectedIds.length} 个 API 密钥记录？`
      "
      :confirm-text="batchAction === 'revoke' ? '确认吊销' : '确认删除'"
      destructive
      :loading="batchBusy"
      @confirm="confirmBatch"
      @cancel="cancelBatch"
    />
  </div>
</template>
