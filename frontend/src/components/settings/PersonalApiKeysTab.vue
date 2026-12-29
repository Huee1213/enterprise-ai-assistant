<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { Ban, Eye, KeyRound, Pause, Pencil, Play, Plus, RefreshCw, Trash2 } from '@lucide/vue'
import { deleteMyApiKey, revokeMyApiKey, toggleMyApiKey } from '@/api/apiKeys'
import { useApiKeyScopesQuery, useInvalidateApiKeys, useMyApiKeysQuery } from '@/queries/apiKeys'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import type { ApiKeyItem } from '@/types'
import ApiKeyDetailSheet from '@/components/api-keys/ApiKeyDetailSheet.vue'
import ApiKeyFormDialog from '@/components/api-keys/ApiKeyFormDialog.vue'
import ApiKeyRotateDialog from '@/components/api-keys/ApiKeyRotateDialog.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'

const queryParams = computed(() => ({ page: 1, page_size: 50 }))
const myKeysQuery = useMyApiKeysQuery(queryParams, true)
const scopesQuery = useApiKeyScopesQuery(true)
const invalidateKeys = useInvalidateApiKeys()

const items = computed(() => myKeysQuery.data.value?.items ?? [])
const stats = computed(() => myKeysQuery.data.value?.stats)
const maxActive = computed(() => scopesQuery.data.value?.personal_max_active_keys ?? 5)
const maxRpm = computed(() => scopesQuery.data.value?.personal_max_rpm ?? 60)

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

function statusMeta(item: ApiKeyItem) {
  const eff = item.effective_status || item.status
  if (eff === 'active') {
    return { label: '生效中', cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400' }
  }
  if (eff === 'expiring_soon') {
    return { label: '即将过期', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  if (eff === 'expired') {
    return { label: '已过期', cls: 'bg-destructive/10 text-destructive' }
  }
  if (eff === 'disabled') {
    return { label: '已暂停', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300' }
  }
  return { label: '已吊销', cls: 'bg-muted text-muted-foreground' }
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

async function handleSaved() {
  await invalidateKeys()
}

async function handleToggle(item: ApiKeyItem) {
  const nextEnabled = item.status === 'disabled'
  try {
    await toggleMyApiKey(item.id, nextEnabled)
    await invalidateKeys()
    toast.success(nextEnabled ? `已恢复「${item.name}」` : `已暂停「${item.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '操作失败')
  }
}

async function confirmRevoke() {
  if (!revokeTarget.value || revoking.value) return
  revoking.value = true
  try {
    await revokeMyApiKey(revokeTarget.value.id)
    revokeTarget.value = null
    await invalidateKeys()
    toast.success('已吊销个人密钥')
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
    await deleteMyApiKey(deleteTarget.value.id)
    deleteTarget.value = null
    await invalidateKeys()
    toast.success('已删除个人密钥记录')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="space-y-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 class="text-base font-semibold tracking-tight">我的 API 密钥</h2>
        <p class="mt-0.5 text-xs text-muted-foreground">
          自助签发个人低权限访问令牌（上限 {{ maxActive }} 个生效密钥、最高
          {{ maxRpm }} RPM，仅开放非管理类业务 Scope）
        </p>
      </div>
      <Button size="sm" class="rounded-full px-4 text-xs" @click="openCreate">
        <Plus class="size-3.5" />
        新建个人密钥
      </Button>
    </div>

    <div class="grid grid-cols-3 gap-3">
      <div class="rounded-2xl border border-border bg-card p-3.5">
        <p class="text-[11px] text-muted-foreground">生效中 / 上限</p>
        <p class="mt-1 text-xl font-bold tabular-nums">
          {{ stats?.active ?? 0 }} / {{ maxActive }}
        </p>
      </div>
      <div class="rounded-2xl border border-border bg-card p-3.5">
        <p class="text-[11px] text-muted-foreground">近 7 日调用</p>
        <p class="mt-1 text-xl font-bold tabular-nums">
          {{ (stats?.requests_7d ?? 0).toLocaleString() }}
        </p>
      </div>
      <div class="rounded-2xl border border-border bg-card p-3.5">
        <p class="text-[11px] text-muted-foreground">近 7 日 Token</p>
        <p class="mt-1 text-xl font-bold tabular-nums">
          {{ (stats?.tokens_7d ?? 0).toLocaleString() }}
        </p>
      </div>
    </div>

    <div class="overflow-hidden rounded-2xl border border-border bg-card">
      <table class="w-full text-left text-[13px]">
        <thead
          class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
        >
          <tr>
            <th class="px-4 py-3">名称 / 前缀</th>
            <th class="px-3 py-3">权限范围</th>
            <th class="px-3 py-3">状态</th>
            <th class="px-3 py-3">最近使用</th>
            <th class="px-3 py-3">过期时间</th>
            <th class="px-4 py-3 text-right">操作</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-border/70">
          <tr
            v-for="k in items"
            :key="k.id"
            class="cursor-pointer transition-colors hover:bg-surface-subtle"
            @click="openDetail(k)"
          >
            <td class="px-4 py-3">
              <div class="flex items-center gap-2">
                <KeyRound class="size-3.5 text-muted-foreground" />
                <div>
                  <p class="font-medium">{{ k.name }}</p>
                  <p class="font-mono text-[11px] text-muted-foreground">{{ k.key_prefix }}</p>
                </div>
              </div>
            </td>
            <td class="px-3 py-3">
              <div class="flex flex-wrap gap-1">
                <span
                  v-for="sc in k.scopes.slice(0, 3)"
                  :key="sc"
                  class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
                >
                  {{ sc }}
                </span>
                <span
                  v-if="k.scopes.length > 3"
                  class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
                >
                  +{{ k.scopes.length - 3 }}
                </span>
              </div>
            </td>
            <td class="px-3 py-3">
              <span
                class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                :class="statusMeta(k).cls"
              >
                {{ statusMeta(k).label }}
              </span>
            </td>
            <td class="px-3 py-3 text-xs text-muted-foreground">
              {{ k.last_used_at ? formatRelativeTime(k.last_used_at) : '未使用' }}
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
                <Button variant="ghost" size="icon-xs" aria-label="查看详情" @click="openDetail(k)">
                  <Eye class="size-3.5" />
                </Button>
                <Button
                  v-if="k.status !== 'revoked'"
                  variant="ghost"
                  size="icon-xs"
                  aria-label="编辑密钥"
                  @click="openEdit(k)"
                >
                  <Pencil class="size-3.5" />
                </Button>
                <Button
                  v-if="k.status !== 'revoked'"
                  variant="ghost"
                  size="icon-xs"
                  :aria-label="k.status === 'disabled' ? '恢复密钥' : '暂停密钥'"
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
                  @click="openRotate(k)"
                >
                  <RefreshCw class="size-3.5" />
                </Button>
                <Button
                  v-if="k.status !== 'revoked'"
                  variant="ghost"
                  size="icon-xs"
                  class="text-amber-600"
                  aria-label="吊销密钥"
                  @click="askRevoke(k)"
                >
                  <Ban class="size-3.5" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="text-muted-foreground hover:text-destructive"
                  aria-label="删除密钥"
                  @click="askDelete(k)"
                >
                  <Trash2 class="size-3.5" />
                </Button>
              </div>
            </td>
          </tr>
          <tr v-if="!items.length">
            <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
              暂无个人 API 密钥
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <ApiKeyFormDialog
      v-model:open="formOpen"
      :mode="formMode"
      personal-mode
      :editing-key="editingKey"
      @saved="handleSaved"
    />

    <ApiKeyRotateDialog
      v-model:open="rotateOpen"
      personal-mode
      :target-key="rotateTarget"
      @rotated="handleSaved"
    />

    <ApiKeyDetailSheet
      v-model:open="detailOpen"
      personal-mode
      :key-id="detailKeyId"
      @edit="openEdit"
      @rotate="openRotate"
    />

    <ConfirmDialog
      :open="!!revokeTarget"
      title="吊销个人 API 密钥"
      :message="`确定吊销「${revokeTarget?.name || ''}」？吊销后将立即失效且不可恢复。`"
      confirm-text="吊销"
      destructive
      :loading="revoking"
      @confirm="confirmRevoke"
      @cancel="cancelRevoke"
    />

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除个人 API 密钥"
      :message="`确定删除「${deleteTarget?.name || ''}」记录？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
