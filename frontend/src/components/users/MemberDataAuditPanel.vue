<script setup lang="ts">
import { ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Check, Pencil, RefreshCw, Trash2, X } from '@lucide/vue'
import {
  bulkDeleteUserFacts,
  bulkDeleteUserMessages,
  bulkDeleteUserSummaries,
  clearAllUserData,
  deleteUserFact,
  deleteUserMessage,
  deleteUserSummary,
  fetchUserFacts,
  fetchUserMessages,
  fetchUserStats,
  fetchUserSummaries,
  updateUserFact,
  updateUserSummary,
} from '@/api/users'
import { formatDateTime } from '@/utils/format'
import type { UserDataStats, UserFactItem, UserMessageItem, UserSummaryItem } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  userId: string
  displayName: string
  readOnly?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  readOnly: false,
})

const activeSubTab = ref<'messages' | 'facts' | 'summaries'>('messages')
const search = ref('')
const loading = ref(false)
const stats = ref<UserDataStats>({ conversations: 0, messages: 0, facts: 0, summaries: 0 })

const messages = ref<UserMessageItem[]>([])
const facts = ref<UserFactItem[]>([])
const summaries = ref<UserSummaryItem[]>([])

const selectedMsgIds = ref<number[]>([])
const selectedFactIds = ref<number[]>([])
const selectedSummaryIds = ref<number[]>([])

const editingFactId = ref<number | null>(null)
const editingFactText = ref('')
const editingSummaryId = ref<number | null>(null)
const editingSummaryText = ref('')

const confirmClearOpen = ref(false)
const clearingAll = ref(false)
const deleteTarget = ref<{
  kind: 'msg' | 'fact' | 'summary' | 'bulk-msg' | 'bulk-fact' | 'bulk-summary'
  id?: number
  label: string
} | null>(null)
const deleting = ref(false)

async function loadStats() {
  try {
    stats.value = await fetchUserStats(props.userId)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载数据统计失败')
  }
}

async function loadCurrentTab() {
  if (!props.userId) return
  loading.value = true
  try {
    const kw = search.value.trim()
    if (activeSubTab.value === 'messages') {
      const res = await fetchUserMessages(props.userId, kw, 100)
      messages.value = res.items
      selectedMsgIds.value = []
    } else if (activeSubTab.value === 'facts') {
      const res = await fetchUserFacts(props.userId, kw, 100)
      facts.value = res.items
      selectedFactIds.value = []
    } else {
      const res = await fetchUserSummaries(props.userId, kw, 100)
      summaries.value = res.items
      selectedSummaryIds.value = []
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载成员数据失败')
  } finally {
    loading.value = false
  }
}

async function reloadAll() {
  editingFactId.value = null
  editingSummaryId.value = null
  await Promise.all([loadStats(), loadCurrentTab()])
}

watch(
  () => props.userId,
  () => {
    search.value = ''
    void reloadAll()
  },
  { immediate: true },
)

watch(activeSubTab, () => {
  editingFactId.value = null
  editingSummaryId.value = null
  void loadCurrentTab()
})

function toggleSelection(list: number[], id: number, checked: boolean | 'indeterminate') {
  const isChecked = checked === true
  const idx = list.indexOf(id)
  if (isChecked && idx < 0) list.push(id)
  if (!isChecked && idx >= 0) list.splice(idx, 1)
}

function startEditFact(item: UserFactItem) {
  editingFactId.value = item.id
  editingFactText.value = item.content
}

function cancelEditFact() {
  editingFactId.value = null
  editingFactText.value = ''
}

async function saveFact(item: UserFactItem) {
  const next = editingFactText.value.trim()
  if (!next) return
  try {
    await updateUserFact(props.userId, item.id, next)
    item.content = next
    cancelEditFact()
    toast.success('已更新记忆事实')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存失败')
  }
}

function startEditSummary(item: UserSummaryItem) {
  editingSummaryId.value = item.id
  editingSummaryText.value = item.summary
}

function cancelEditSummary() {
  editingSummaryId.value = null
  editingSummaryText.value = ''
}

async function saveSummary(item: UserSummaryItem) {
  const next = editingSummaryText.value.trim()
  if (!next) return
  try {
    await updateUserSummary(props.userId, item.id, next)
    item.summary = next
    cancelEditSummary()
    toast.success('已更新对话摘要')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存失败')
  }
}

function askDeleteMessage(id: number) {
  deleteTarget.value = { kind: 'msg', id, label: '该条对话消息' }
}

function askDeleteFact(id: number) {
  deleteTarget.value = { kind: 'fact', id, label: '该条记忆事实' }
}

function askDeleteSummary(id: number) {
  deleteTarget.value = { kind: 'summary', id, label: '该条对话摘要' }
}

function askBulkDeleteCurrent() {
  if (activeSubTab.value === 'messages' && selectedMsgIds.value.length > 0) {
    deleteTarget.value = {
      kind: 'bulk-msg',
      label: `选中的 ${selectedMsgIds.value.length} 条对话消息`,
    }
  } else if (activeSubTab.value === 'facts' && selectedFactIds.value.length > 0) {
    deleteTarget.value = {
      kind: 'bulk-fact',
      label: `选中的 ${selectedFactIds.value.length} 条记忆事实`,
    }
  } else if (activeSubTab.value === 'summaries' && selectedSummaryIds.value.length > 0) {
    deleteTarget.value = {
      kind: 'bulk-summary',
      label: `选中的 ${selectedSummaryIds.value.length} 条对话摘要`,
    }
  }
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    const target = deleteTarget.value
    if (target.kind === 'msg' && target.id !== undefined) {
      await deleteUserMessage(props.userId, target.id)
    } else if (target.kind === 'fact' && target.id !== undefined) {
      await deleteUserFact(props.userId, target.id)
    } else if (target.kind === 'summary' && target.id !== undefined) {
      await deleteUserSummary(props.userId, target.id)
    } else if (target.kind === 'bulk-msg') {
      await bulkDeleteUserMessages(props.userId, selectedMsgIds.value)
    } else if (target.kind === 'bulk-fact') {
      await bulkDeleteUserFacts(props.userId, selectedFactIds.value)
    } else if (target.kind === 'bulk-summary') {
      await bulkDeleteUserSummaries(props.userId, selectedSummaryIds.value)
    }
    deleteTarget.value = null
    toast.success('已清理选定数据')
    await reloadAll()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}

function askClearAll() {
  confirmClearOpen.value = true
}

function cancelClearAll() {
  confirmClearOpen.value = false
}

async function confirmClearAll() {
  if (clearingAll.value) return
  clearingAll.value = true
  try {
    await clearAllUserData(props.userId)
    confirmClearOpen.value = false
    toast.success(`已清空「${props.displayName}」的全部对话与记忆数据`)
    await reloadAll()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '清空失败')
  } finally {
    clearingAll.value = false
  }
}
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="grid flex-1 grid-cols-4 gap-2">
        <div class="rounded-xl border border-border bg-surface-subtle px-3 py-2">
          <p class="text-[10.5px] text-muted-foreground">对话</p>
          <p class="mt-0.5 text-sm font-semibold tabular-nums">{{ stats.conversations }}</p>
        </div>
        <div class="rounded-xl border border-border bg-surface-subtle px-3 py-2">
          <p class="text-[10.5px] text-muted-foreground">消息</p>
          <p class="mt-0.5 text-sm font-semibold tabular-nums">{{ stats.messages }}</p>
        </div>
        <div class="rounded-xl border border-border bg-surface-subtle px-3 py-2">
          <p class="text-[10.5px] text-muted-foreground">记忆事实</p>
          <p class="mt-0.5 text-sm font-semibold tabular-nums">{{ stats.facts }}</p>
        </div>
        <div class="rounded-xl border border-border bg-surface-subtle px-3 py-2">
          <p class="text-[10.5px] text-muted-foreground">摘要</p>
          <p class="mt-0.5 text-sm font-semibold tabular-nums">{{ stats.summaries }}</p>
        </div>
      </div>
    </div>

    <div class="flex items-center justify-between gap-2">
      <p class="text-[11px] text-muted-foreground">
        {{
          props.readOnly
            ? '只读审计模式（受保护账号数据不可修改）'
            : '合规审计视图：支持检索、修正记忆事实与摘要或按需清理数据。'
        }}
      </p>
      <Button
        v-if="!props.readOnly"
        type="button"
        variant="outline"
        size="xs"
        class="shrink-0 rounded-full text-destructive hover:bg-destructive/10 hover:text-destructive"
        @click="askClearAll"
      >
        <Trash2 class="size-3" />
        清空全部数据
      </Button>
    </div>

    <Tabs v-model="activeSubTab">
      <TabsList class="h-9">
        <TabsTrigger value="messages" class="text-xs">对话消息</TabsTrigger>
        <TabsTrigger value="facts" class="text-xs">记忆事实</TabsTrigger>
        <TabsTrigger value="summaries" class="text-xs">对话摘要</TabsTrigger>
      </TabsList>

      <div class="mt-3 flex items-center gap-2">
        <Input
          id="member-data-audit-search"
          v-model="search"
          name="auditSearch"
          aria-label="搜索成员数据关键词"
          placeholder="搜索内容关键词，回车查询..."
          class="h-8 flex-1 text-xs"
          @keydown.enter="loadCurrentTab"
        />
        <Button
          type="button"
          variant="outline"
          size="icon-sm"
          class="size-8 shrink-0"
          aria-label="刷新数据"
          title="刷新数据"
          @click="reloadAll"
        >
          <RefreshCw class="size-3.5" :class="{ 'animate-spin': loading }" />
        </Button>
        <Button
          v-if="
            !props.readOnly &&
            ((activeSubTab === 'messages' && selectedMsgIds.length > 0) ||
              (activeSubTab === 'facts' && selectedFactIds.length > 0) ||
              (activeSubTab === 'summaries' && selectedSummaryIds.length > 0))
          "
          type="button"
          variant="destructive"
          size="xs"
          class="h-8 shrink-0 rounded-full px-3"
          @click="askBulkDeleteCurrent"
        >
          删除所选
        </Button>
      </div>

      <TabsContent value="messages" class="mt-3 space-y-2">
        <div
          v-if="!messages.length"
          class="rounded-xl border border-border bg-surface-subtle py-8 text-center text-xs text-muted-foreground"
        >
          {{ loading ? '加载中...' : '暂无对话消息记录' }}
        </div>
        <div
          v-for="m in messages"
          :key="m.id"
          class="flex items-start gap-2.5 rounded-xl border border-border bg-card p-3 text-xs"
        >
          <Checkbox
            v-if="!props.readOnly"
            class="mt-0.5"
            :model-value="selectedMsgIds.includes(m.id)"
            @update:model-value="(val) => toggleSelection(selectedMsgIds, m.id, val)"
          />
          <div class="min-w-0 flex-1 space-y-1">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10px]">
                {{ m.role === 'user' ? '用户' : m.role === 'assistant' ? '助手' : m.role }}
              </span>
              <span class="font-mono text-[10px] text-muted-foreground">
                {{ formatDateTime(m.timestamp) }}
              </span>
            </div>
            <p class="line-clamp-3 break-words leading-5 text-foreground">{{ m.content }}</p>
          </div>
          <Button
            v-if="!props.readOnly"
            type="button"
            variant="ghost"
            size="icon-xs"
            class="shrink-0 text-muted-foreground hover:text-destructive"
            aria-label="删除消息"
            title="删除消息"
            @click="askDeleteMessage(m.id)"
          >
            <Trash2 class="size-3.5" />
          </Button>
        </div>
      </TabsContent>

      <TabsContent value="facts" class="mt-3 space-y-2">
        <div
          v-if="!facts.length"
          class="rounded-xl border border-border bg-surface-subtle py-8 text-center text-xs text-muted-foreground"
        >
          {{ loading ? '加载中...' : '暂无长期记忆事实' }}
        </div>
        <div
          v-for="f in facts"
          :key="f.id"
          class="flex items-start gap-2.5 rounded-xl border border-border bg-card p-3 text-xs"
        >
          <Checkbox
            v-if="!props.readOnly"
            class="mt-0.5"
            :model-value="selectedFactIds.includes(f.id)"
            @update:model-value="(val) => toggleSelection(selectedFactIds, f.id, val)"
          />
          <div class="min-w-0 flex-1">
            <div v-if="!props.readOnly && editingFactId === f.id" class="space-y-2">
              <Textarea v-model="editingFactText" rows="2" class="text-xs" />
              <div class="flex items-center gap-1.5">
                <Button type="button" size="xs" class="rounded-full" @click="saveFact(f)">
                  <Check class="size-3" />
                  保存
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="xs"
                  class="rounded-full"
                  @click="cancelEditFact"
                >
                  <X class="size-3" />
                  取消
                </Button>
              </div>
            </div>
            <div v-else class="space-y-1">
              <p class="break-words leading-5 text-foreground">{{ f.content }}</p>
              <p class="font-mono text-[10px] text-muted-foreground">
                {{ formatDateTime(f.created_at) }}
              </p>
            </div>
          </div>
          <div
            v-if="!props.readOnly && editingFactId !== f.id"
            class="flex shrink-0 items-center gap-0.5"
          >
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              class="text-muted-foreground hover:text-foreground"
              aria-label="编辑记忆"
              title="编辑记忆"
              @click="startEditFact(f)"
            >
              <Pencil class="size-3.5" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              class="text-muted-foreground hover:text-destructive"
              aria-label="删除记忆"
              title="删除记忆"
              @click="askDeleteFact(f.id)"
            >
              <Trash2 class="size-3.5" />
            </Button>
          </div>
        </div>
      </TabsContent>

      <TabsContent value="summaries" class="mt-3 space-y-2">
        <div
          v-if="!summaries.length"
          class="rounded-xl border border-border bg-surface-subtle py-8 text-center text-xs text-muted-foreground"
        >
          {{ loading ? '加载中...' : '暂无对话摘要记录' }}
        </div>
        <div
          v-for="s in summaries"
          :key="s.id"
          class="flex items-start gap-2.5 rounded-xl border border-border bg-card p-3 text-xs"
        >
          <Checkbox
            v-if="!props.readOnly"
            class="mt-0.5"
            :model-value="selectedSummaryIds.includes(s.id)"
            @update:model-value="(val) => toggleSelection(selectedSummaryIds, s.id, val)"
          />
          <div class="min-w-0 flex-1">
            <div v-if="!props.readOnly && editingSummaryId === s.id" class="space-y-2">
              <Textarea v-model="editingSummaryText" rows="3" class="text-xs" />
              <div class="flex items-center gap-1.5">
                <Button type="button" size="xs" class="rounded-full" @click="saveSummary(s)">
                  <Check class="size-3" />
                  保存
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="xs"
                  class="rounded-full"
                  @click="cancelEditSummary"
                >
                  <X class="size-3" />
                  取消
                </Button>
              </div>
            </div>
            <div v-else class="space-y-1">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10px]">
                  会话 {{ s.conv_id.slice(0, 8) }}
                </span>
                <span class="font-mono text-[10px] text-muted-foreground">
                  {{ formatDateTime(s.created_at) }}
                </span>
              </div>
              <p class="break-words leading-5 text-foreground">{{ s.summary }}</p>
            </div>
          </div>
          <div
            v-if="!props.readOnly && editingSummaryId !== s.id"
            class="flex shrink-0 items-center gap-0.5"
          >
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              class="text-muted-foreground hover:text-foreground"
              aria-label="编辑摘要"
              title="编辑摘要"
              @click="startEditSummary(s)"
            >
              <Pencil class="size-3.5" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              class="text-muted-foreground hover:text-destructive"
              aria-label="删除摘要"
              title="删除摘要"
              @click="askDeleteSummary(s.id)"
            >
              <Trash2 class="size-3.5" />
            </Button>
          </div>
        </div>
      </TabsContent>
    </Tabs>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="确认删除"
      :message="`确定删除${deleteTarget?.label || ''}？操作不可恢复。`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />

    <ConfirmDialog
      :open="confirmClearOpen"
      title="清空成员数据"
      :message="`确定清空「${props.displayName}」的全部对话、消息、记忆事实与摘要？此操作不可撤销。`"
      confirm-text="确认清空"
      destructive
      :loading="clearingAll"
      @confirm="confirmClearAll"
      @cancel="cancelClearAll"
    />
  </div>
</template>
