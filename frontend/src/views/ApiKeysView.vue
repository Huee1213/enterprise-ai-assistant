<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { Ban, Copy, KeyRound, Plus, Trash2 } from '@lucide/vue'
import { createApiKey, deleteApiKey, revokeApiKey } from '@/api/apiKeys'
import { useApiKeysQuery, useInvalidateApiKeys } from '@/queries/apiKeys'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import type { ApiKeyItem } from '@/types'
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

const keysQuery = useApiKeysQuery(true)
const invalidateKeys = useInvalidateApiKeys()

const open = ref(false)
const keyName = ref('')
const creating = ref(false)
const revealedKey = ref<string | null>(null)
const deleteTarget = ref<ApiKeyItem | null>(null)
const deleting = ref(false)

const apiKeys = computed(() => keysQuery.data.value ?? [])

function openModal() {
  keyName.value = ''
  revealedKey.value = null
  open.value = true
}

async function createKey() {
  if (!keyName.value.trim() || creating.value) return
  creating.value = true
  try {
    const res = await createApiKey({
      name: keyName.value.trim(),
      scopes: ['chat:stream', 'knowledge:read'],
      rate_limit_rpm: 120,
    })
    revealedKey.value = res.raw_key || `${res.key_prefix}••••`
    await invalidateKeys()
    toast.success('已签发 API 密钥')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '签发密钥失败')
  } finally {
    creating.value = false
  }
}

async function copyToken() {
  if (!revealedKey.value) return
  try {
    await navigator.clipboard.writeText(revealedKey.value)
    toast.success('已复制密钥')
  } catch {
    toast.info('请手动选中复制')
  }
}

async function handleRevoke(k: ApiKeyItem) {
  try {
    await revokeApiKey(k.id)
    await invalidateKeys()
    toast.success(`已吊销「${k.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '吊销失败')
  }
}

function askDelete(k: ApiKeyItem) {
  deleteTarget.value = k
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    await deleteApiKey(deleteTarget.value.id)
    deleteTarget.value = null
    await invalidateKeys()
    toast.success('已删除密钥记录')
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
          <h1 class="text-xl font-semibold tracking-tight">API 密钥</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            签发与吊销外部系统访问令牌（SHA-256 摘要存储）
          </p>
        </div>
        <Button size="sm" class="rounded-full px-4 text-xs" @click="openModal">
          <Plus class="size-3.5" />
          创建密钥
        </Button>
      </div>

      <div class="overflow-hidden rounded-2xl border border-border bg-card">
        <table class="w-full text-left text-[13px]">
          <thead
            class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
          >
            <tr>
              <th class="px-4 py-3">名称 / 前缀</th>
              <th class="px-4 py-3">权限范围</th>
              <th class="px-4 py-3">状态</th>
              <th class="px-4 py-3">最近使用</th>
              <th class="px-4 py-3">过期时间</th>
              <th class="px-4 py-3 text-right">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border/70">
            <tr
              v-for="k in apiKeys"
              :key="k.id"
              class="transition-colors duration-150 hover:bg-surface-subtle"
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
              <td class="px-4 py-3">
                <div class="flex flex-wrap gap-1">
                  <span
                    v-for="sc in k.scopes"
                    :key="sc"
                    class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
                  >
                    {{ sc }}
                  </span>
                </div>
              </td>
              <td class="px-4 py-3">
                <span
                  class="rounded-full px-2 py-0.5 text-[10.5px] font-medium transition-colors duration-200"
                  :class="
                    k.status === 'active'
                      ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                      : 'bg-muted text-muted-foreground'
                  "
                >
                  {{ k.status === 'active' ? '生效中' : '已吊销' }}
                </span>
              </td>
              <td class="px-4 py-3 text-xs text-muted-foreground">
                {{ k.last_used_at ? formatRelativeTime(k.last_used_at) : '未使用' }}
              </td>
              <td class="px-4 py-3 font-mono text-xs text-muted-foreground">
                {{
                  k.expires_at
                    ? formatDateTime(k.expires_at).split(' ')[0] ||
                      new Date(k.expires_at).toLocaleDateString('zh-CN')
                    : '长期有效'
                }}
              </td>
              <td class="px-4 py-3 text-right">
                <div class="inline-flex items-center gap-1">
                  <Button
                    v-if="k.status === 'active'"
                    variant="ghost"
                    size="xs"
                    class="text-amber-600"
                    @click="handleRevoke(k)"
                  >
                    <Ban class="size-3" />
                    吊销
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
            <tr v-if="!apiKeys.length">
              <td colspan="6" class="py-10 text-center text-xs text-muted-foreground">
                暂无 API 密钥
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <Dialog v-model:open="open">
      <DialogContent class="sm:max-w-md">
        <DialogHeader>
          <DialogTitle class="text-sm">
            {{ revealedKey ? '密钥已签发' : '创建 API 密钥' }}
          </DialogTitle>
          <DialogDescription class="text-xs">
            {{
              revealedKey
                ? '明文仅在创建时展示一次，请妥善保存。'
                : '为外部应用签发带作用域的调用令牌。'
            }}
          </DialogDescription>
        </DialogHeader>
        <Transition name="panel-fade" mode="out-in">
          <div v-if="!revealedKey" key="input" class="py-2">
            <Input
              v-model="keyName"
              placeholder="例如：OA 流程机器人集成"
              class="h-9 text-sm"
              @keydown.enter="createKey"
            />
          </div>
          <div
            v-else
            key="revealed"
            class="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/5 px-3 py-2.5"
          >
            <code class="min-w-0 flex-1 break-all font-mono text-xs">{{ revealedKey }}</code>
            <Button variant="ghost" size="icon-xs" @click="copyToken">
              <Copy class="size-3.5" />
            </Button>
          </div>
        </Transition>
        <DialogFooter>
          <Button
            v-if="!revealedKey"
            size="sm"
            class="rounded-full"
            :disabled="!keyName.trim() || creating"
            @click="createKey"
          >
            确认签发
          </Button>
          <Button v-else size="sm" class="rounded-full" @click="open = false">我已保存</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除 API 密钥"
      :message="`确定删除「${deleteTarget?.name || ''}」记录？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
