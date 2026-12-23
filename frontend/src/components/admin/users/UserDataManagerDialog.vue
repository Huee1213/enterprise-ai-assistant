<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { ChevronLeft, ChevronRight, Loader2, MessageSquare, Search, X } from '@lucide/vue'
import {
  bulkDeleteUserConversations,
  bulkDeleteUserMessages,
  clearAllUserData,
  deleteUserDataItem,
  fetchUserFacts,
  fetchUserMessages,
  fetchUserStats,
  fetchUserSummaries,
  updateUserFact,
  updateUserSummary,
} from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import { useTabDirection } from '@/composables/useTabDirection'
import { formatDateTime } from '@/utils/format'
import type {
  UserDataStats,
  UserFactItem,
  UserInfo,
  UserMessageItem,
  UserSummaryItem,
} from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  user: UserInfo | null
}

const props = defineProps<Props>()
const emit = defineEmits<{
  close: []
}>()

const auth = useAuthStore()
const tab = ref<'messages' | 'facts' | 'summaries' | 'stats'>('messages')
const tabTransition = useTabDirection(tab, ['messages', 'facts', 'summaries', 'stats'] as const)
const search = ref('')
const loading = ref(false)
const totals = ref({ messages: 0, facts: 0, summaries: 0 })
const stats = ref<UserDataStats | null>(null)

const messages = ref<UserMessageItem[]>([])
const facts = ref<UserFactItem[]>([])
const summaries = ref<UserSummaryItem[]>([])

const activeConvId = ref<string | null>(null)
const editId = ref<number | null>(null)
const editText = ref('')
const expandedIds = ref<Set<string>>(new Set())

const convSelectMode = ref(false)
const selectedConvIds = ref<Set<string>>(new Set())
const msgSelectMode = ref(false)
const selectedMsgIds = ref<Set<number>>(new Set())

const confirmDeleteItem = ref<{ endpoint: string; label: string } | null>(null)
const confirmBulkDeleteConvs = ref<string[] | null>(null)
const confirmBulkDeleteMsgs = ref<number[] | null>(null)
const confirmClearAll = ref(false)

function toggleExpanded(key: string) {
  const next = new Set(expandedIds.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  expandedIds.value = next
}

function cancelConvSelect() {
  convSelectMode.value = false
  selectedConvIds.value = new Set()
}

function cancelMsgSelect() {
  msgSelectMode.value = false
  selectedMsgIds.value = new Set()
}

function startEdit(id: number, text: string) {
  editId.value = id
  editText.value = text
}

const messageGroups = computed(() => {
  const map = new Map<string, UserMessageItem[]>()
  for (const m of messages.value) {
    const arr = map.get(m.conversation_id) || []
    arr.push(m)
    map.set(m.conversation_id, arr)
  }
  return Array.from(map.entries())
    .map(([id, items]) => {
      const sorted = [...items].sort(
        (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
      )
      return {
        id,
        msgs: sorted,
        count: sorted.length,
        latest: new Date(Math.max(...sorted.map((m) => new Date(m.timestamp).getTime()))),
      }
    })
    .sort((a, b) => b.latest.getTime() - a.latest.getTime())
})

const summaryGroups = computed(() => {
  const map = new Map<string, UserSummaryItem[]>()
  for (const s of summaries.value) {
    const arr = map.get(s.conv_id) || []
    arr.push(s)
    map.set(s.conv_id, arr)
  }
  return Array.from(map.entries())
    .map(([convId, items]) => {
      const sorted = [...items].sort(
        (a, b) => new Date(a.created_at || 0).getTime() - new Date(b.created_at || 0).getTime(),
      )
      return {
        convId,
        items: sorted,
        count: sorted.length,
        latest: new Date(Math.max(...sorted.map((m) => new Date(m.created_at || 0).getTime()))),
        title: sorted[0]?.title || '',
        firstContent: sorted[0]?.summary || '',
      }
    })
    .sort((a, b) => b.latest.getTime() - a.latest.getTime())
})

async function loadCounts() {
  if (!props.user) return
  try {
    const [m, f, s] = await Promise.all([
      fetchUserMessages(props.user.id, '', 1),
      fetchUserFacts(props.user.id, '', 1),
      fetchUserSummaries(props.user.id, '', 1),
    ])
    totals.value = { messages: m.total, facts: f.total, summaries: s.total }
  } catch {
    // ignore
  }
}

async function loadStats() {
  if (!props.user) return
  try {
    stats.value = await fetchUserStats(props.user.id)
  } catch {
    stats.value = null
  }
}

async function loadTab() {
  if (!props.user || tab.value === 'stats') return
  loading.value = true
  activeConvId.value = null
  editId.value = null
  try {
    if (tab.value === 'messages') {
      const res = await fetchUserMessages(props.user.id, search.value, 200)
      messages.value = res.items
    } else if (tab.value === 'facts') {
      const res = await fetchUserFacts(props.user.id, search.value, 50)
      facts.value = res.items
    } else {
      const res = await fetchUserSummaries(props.user.id, search.value, 200)
      summaries.value = res.items
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载数据失败')
  } finally {
    loading.value = false
  }
}

function resetAndLoad() {
  tab.value = 'messages'
  search.value = ''
  totals.value = { messages: 0, facts: 0, summaries: 0 }
  stats.value = null
  messages.value = []
  facts.value = []
  summaries.value = []
  activeConvId.value = null
  editId.value = null
  expandedIds.value = new Set()
  convSelectMode.value = false
  selectedConvIds.value = new Set()
  msgSelectMode.value = false
  selectedMsgIds.value = new Set()
  void Promise.all([loadTab(), loadCounts(), loadStats()])
}

watch(
  () => props.user,
  (u) => {
    if (u) resetAndLoad()
  },
  { immediate: true },
)

watch(tab, () => {
  search.value = ''
  editId.value = null
  activeConvId.value = null
  convSelectMode.value = false
  selectedConvIds.value = new Set()
  msgSelectMode.value = false
  selectedMsgIds.value = new Set()
  if (tab.value === 'stats') void loadStats()
  else void loadTab()
})

async function refreshAll() {
  await Promise.all([loadTab(), loadCounts(), loadStats()])
}

function clearSearch() {
  search.value = ''
  void loadTab()
}

async function saveEditFact(factId: number) {
  if (!props.user) return
  try {
    await updateUserFact(props.user.id, factId, editText.value)
    toast.success('记忆事实已更新')
    editId.value = null
    await loadTab()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新失败')
  }
}

async function saveEditSummary(summaryId: number) {
  if (!props.user) return
  try {
    await updateUserSummary(props.user.id, summaryId, editText.value)
    toast.success('摘要已更新')
    editId.value = null
    await loadTab()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新失败')
  }
}

async function executeDeleteItem() {
  const c = confirmDeleteItem.value
  confirmDeleteItem.value = null
  if (!c) return
  try {
    await deleteUserDataItem(c.endpoint)
    toast.success(`已删除${c.label}`)
    await refreshAll()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  }
}

function toggleConvSelect(id: string) {
  const next = new Set(selectedConvIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedConvIds.value = next
}

async function executeBulkDeleteConvs() {
  const ids = confirmBulkDeleteConvs.value
  confirmBulkDeleteConvs.value = null
  if (!ids?.length || !props.user) return
  try {
    await bulkDeleteUserConversations(props.user.id, ids)
    toast.success(`已删除 ${ids.length} 个对话`)
    selectedConvIds.value = new Set()
    convSelectMode.value = false
    await refreshAll()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除对话失败')
  }
}

function toggleMsgSelect(id: number) {
  const next = new Set(selectedMsgIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedMsgIds.value = next
}

async function executeBulkDeleteMsgs() {
  const ids = confirmBulkDeleteMsgs.value
  confirmBulkDeleteMsgs.value = null
  if (!ids?.length || !props.user) return
  try {
    await bulkDeleteUserMessages(props.user.id, ids)
    toast.success(`已删除 ${ids.length} 条消息`)
    selectedMsgIds.value = new Set()
    msgSelectMode.value = false
    await refreshAll()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除消息失败')
  }
}

async function executeClearAll() {
  confirmClearAll.value = false
  if (!props.user) return
  try {
    await clearAllUserData(props.user.id)
    toast.success('已清空该用户所有数据')
    await refreshAll()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '清空失败')
  }
}
</script>

<template>
  <Dialog :open="Boolean(props.user)" @update:open="(v) => !v && emit('close')">
    <DialogContent
      v-if="props.user"
      class="flex h-[min(540px,86vh)] max-w-2xl flex-col overflow-hidden"
    >
      <DialogHeader>
        <DialogTitle>数据管理 — {{ props.user.display_name || props.user.username }}</DialogTitle>
        <DialogDescription class="text-xs">
          查看或清理用户的对话消息、长期记忆事实与摘要数据
        </DialogDescription>
      </DialogHeader>

      <Tabs v-model="tab" class="flex min-h-0 flex-1 flex-col overflow-hidden">
        <div class="max-w-full shrink-0 overflow-x-auto">
          <TabsList>
            <TabsTrigger value="messages">
              消息 <span class="tabular-nums">({{ totals.messages }})</span>
            </TabsTrigger>
            <TabsTrigger value="facts">
              记忆事实 <span class="tabular-nums">({{ totals.facts }})</span>
            </TabsTrigger>
            <TabsTrigger value="summaries">
              摘要 <span class="tabular-nums">({{ totals.summaries }})</span>
            </TabsTrigger>
            <TabsTrigger value="stats">统计</TabsTrigger>
          </TabsList>
        </div>

        <!-- Search bar always stays visible on non-stats tabs even when results are empty -->
        <Transition name="fade">
          <div v-if="tab !== 'stats'" class="mt-3 flex shrink-0 flex-wrap gap-2">
            <div class="relative min-w-[160px] flex-1">
              <Search
                class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                v-model="search"
                placeholder="搜索内容..."
                class="h-8 pl-8 pr-7 text-xs"
                @keydown.enter="loadTab"
              />
              <button
                v-if="search"
                type="button"
                class="absolute right-2 top-1/2 -translate-y-1/2 cursor-pointer text-muted-foreground hover:text-foreground"
                aria-label="清除搜索"
                @click="clearSearch"
              >
                <X class="size-3.5" />
              </button>
            </div>
            <Button size="sm" class="h-8" @click="loadTab">搜索</Button>
            <Button
              v-if="tab === 'messages' && auth.hasPermission('users.delete')"
              variant="outline"
              size="sm"
              class="h-8 border-destructive/40 text-destructive hover:bg-destructive/10 hover:text-destructive"
              @click="confirmClearAll = true"
            >
              清空全部数据
            </Button>
            <Button
              v-if="tab === 'facts' && facts.length > 0"
              variant="outline"
              size="sm"
              class="h-8 border-destructive/40 text-destructive hover:bg-destructive/10 hover:text-destructive"
              @click="
                confirmDeleteItem = {
                  endpoint: `/auth/users/${props.user.id}/facts/bulk-delete`,
                  label: '所有记忆事实',
                }
              "
            >
              清空事实
            </Button>
            <Button
              v-if="tab === 'summaries' && summaries.length > 0"
              variant="outline"
              size="sm"
              class="h-8 border-destructive/40 text-destructive hover:bg-destructive/10 hover:text-destructive"
              @click="
                confirmDeleteItem = {
                  endpoint: `/auth/users/${props.user.id}/summaries/bulk-delete`,
                  label: '所有摘要',
                }
              "
            >
              清空摘要
            </Button>
          </div>
        </Transition>

        <div
          class="mt-3 min-h-0 flex-1 overflow-y-auto overflow-x-clip pr-1 [scrollbar-gutter:stable]"
        >
          <Transition name="fade" mode="out-in">
            <div
              v-if="loading"
              key="loading"
              class="flex min-h-[240px] items-center justify-center"
            >
              <Loader2 class="size-5 animate-spin text-primary" />
            </div>

            <div v-else key="loaded">
              <Transition :name="tabTransition" mode="out-in">
                <div v-if="tab === 'messages'" key="messages" role="tabpanel" class="space-y-2">
                  <p
                    v-if="messages.length === 0"
                    class="flex min-h-[240px] items-center justify-center text-xs text-muted-foreground"
                  >
                    暂无匹配消息
                  </p>
                  <Transition v-else name="panel-fade" mode="out-in">
                    <div v-if="!activeConvId" key="msg-list" class="space-y-1.5">
                      <div
                        class="flex items-center justify-between text-[11px] text-muted-foreground"
                      >
                        <span>{{ messageGroups.length }} 个对话</span>
                        <div class="flex items-center gap-1.5">
                          <Button
                            v-if="!convSelectMode"
                            variant="ghost"
                            size="xs"
                            @click="convSelectMode = true"
                          >
                            选择
                          </Button>
                          <template v-else>
                            <Button variant="ghost" size="xs" @click="cancelConvSelect">
                              取消
                            </Button>
                            <Button
                              variant="ghost"
                              size="xs"
                              @click="
                                selectedConvIds =
                                  selectedConvIds.size === messageGroups.length
                                    ? new Set()
                                    : new Set(messageGroups.map((g) => g.id))
                              "
                            >
                              {{
                                selectedConvIds.size === messageGroups.length ? '取消全选' : '全选'
                              }}
                            </Button>
                            <Button
                              v-if="selectedConvIds.size > 0"
                              variant="destructive"
                              size="xs"
                              @click="confirmBulkDeleteConvs = Array.from(selectedConvIds)"
                            >
                              删除 ({{ selectedConvIds.size }})
                            </Button>
                          </template>
                        </div>
                      </div>

                      <div
                        v-for="g in messageGroups"
                        :key="g.id"
                        role="button"
                        tabindex="0"
                        class="flex cursor-pointer items-center gap-2.5 rounded-lg border border-border p-2.5 transition-colors hover:bg-muted/30"
                        :class="
                          convSelectMode && selectedConvIds.has(g.id)
                            ? 'border-primary/40 bg-primary/5'
                            : ''
                        "
                        @click="convSelectMode ? toggleConvSelect(g.id) : (activeConvId = g.id)"
                      >
                        <Checkbox
                          v-if="convSelectMode"
                          :model-value="selectedConvIds.has(g.id)"
                          @click.stop
                          @update:model-value="toggleConvSelect(g.id)"
                        />
                        <MessageSquare class="size-4 shrink-0 text-muted-foreground" />
                        <div class="min-w-0 flex-1">
                          <p class="truncate text-xs font-medium">
                            {{ g.msgs[0]?.title || g.msgs[0]?.content?.slice(0, 60) || '(空对话)' }}
                          </p>
                          <p class="text-[10px] text-muted-foreground">
                            {{ g.count }} 条消息 · {{ formatDateTime(g.latest) }}
                          </p>
                        </div>
                        <ChevronRight class="size-3.5 shrink-0 text-muted-foreground/60" />
                      </div>
                    </div>

                    <div v-else key="msg-detail" class="space-y-2">
                      <div class="flex items-center justify-between">
                        <Button variant="ghost" size="xs" @click="activeConvId = null">
                          <ChevronLeft class="size-3.5" />
                          返回对话列表
                        </Button>
                        <div class="flex items-center gap-1">
                          <Button
                            v-if="!msgSelectMode"
                            variant="ghost"
                            size="xs"
                            @click="msgSelectMode = true"
                          >
                            选择
                          </Button>
                          <template v-else>
                            <Button variant="ghost" size="xs" @click="cancelMsgSelect">
                              取消
                            </Button>
                            <Button
                              v-if="selectedMsgIds.size > 0"
                              variant="destructive"
                              size="xs"
                              @click="confirmBulkDeleteMsgs = Array.from(selectedMsgIds)"
                            >
                              删除 ({{ selectedMsgIds.size }})
                            </Button>
                          </template>
                        </div>
                      </div>

                      <div
                        v-for="msg in messageGroups.find((g) => g.id === activeConvId)?.msgs || []"
                        :key="msg.id"
                        class="rounded-lg border border-border p-3 space-y-1.5"
                      >
                        <div class="flex items-center justify-between gap-2">
                          <div class="flex items-center gap-1.5">
                            <Checkbox
                              v-if="msgSelectMode"
                              :model-value="selectedMsgIds.has(msg.id)"
                              @update:model-value="toggleMsgSelect(msg.id)"
                            />
                            <Badge variant="secondary" class="font-mono text-[10px]"
                              >#{{ msg.id }}</Badge
                            >
                            <Badge
                              :variant="msg.role === 'user' ? 'default' : 'outline'"
                              class="text-[10px]"
                            >
                              {{ msg.role === 'user' ? '用户' : 'AI' }}
                            </Badge>
                          </div>
                          <Button
                            variant="ghost"
                            size="xs"
                            class="text-muted-foreground hover:text-destructive"
                            @click="
                              confirmDeleteItem = {
                                endpoint: `/auth/users/${props.user.id}/messages/${msg.id}`,
                                label: '该条消息',
                              }
                            "
                          >
                            删除
                          </Button>
                        </div>
                        <p
                          class="whitespace-pre-wrap break-words text-xs leading-relaxed text-foreground/90"
                        >
                          {{
                            expandedIds.has(`m-${msg.id}`) || (msg.content || '').length <= 300
                              ? msg.content
                              : `${msg.content.slice(0, 300)}...`
                          }}
                        </p>
                        <button
                          v-if="(msg.content || '').length > 300"
                          type="button"
                          class="text-[11px] text-primary hover:underline cursor-pointer"
                          @click="toggleExpanded(`m-${msg.id}`)"
                        >
                          {{ expandedIds.has(`m-${msg.id}`) ? '收起' : '展开全文' }}
                        </button>
                      </div>
                    </div>
                  </Transition>
                </div>

                <div v-else-if="tab === 'facts'" key="facts" role="tabpanel" class="space-y-2">
                  <p
                    v-if="facts.length === 0"
                    class="flex min-h-[240px] items-center justify-center text-xs text-muted-foreground"
                  >
                    暂无匹配记忆事实
                  </p>
                  <div
                    v-for="fact in facts"
                    :key="fact.id"
                    class="rounded-lg border border-border p-3 space-y-2"
                  >
                    <div class="flex items-center justify-between">
                      <Badge variant="secondary" class="font-mono text-[10px]"
                        >#{{ fact.id }}</Badge
                      >
                      <div class="flex items-center gap-1">
                        <Button
                          v-if="editId !== fact.id"
                          variant="ghost"
                          size="xs"
                          @click="startEdit(fact.id, fact.content)"
                        >
                          编辑
                        </Button>
                        <Button
                          variant="ghost"
                          size="xs"
                          class="text-muted-foreground hover:text-destructive"
                          @click="
                            confirmDeleteItem = {
                              endpoint: `/auth/users/${props.user.id}/facts/${fact.id}`,
                              label: '该记忆事实',
                            }
                          "
                        >
                          删除
                        </Button>
                      </div>
                    </div>
                    <template v-if="editId === fact.id">
                      <Textarea v-model="editText" rows="2" class="text-xs resize-none" />
                      <div class="flex justify-end gap-1.5">
                        <Button variant="outline" size="xs" @click="editId = null">取消</Button>
                        <Button size="xs" @click="saveEditFact(fact.id)">保存</Button>
                      </div>
                    </template>
                    <p v-else class="text-xs leading-relaxed text-foreground/90">
                      {{ fact.content }}
                    </p>
                  </div>
                </div>

                <div
                  v-else-if="tab === 'summaries'"
                  key="summaries"
                  role="tabpanel"
                  class="space-y-2"
                >
                  <p
                    v-if="summaries.length === 0"
                    class="flex min-h-[240px] items-center justify-center text-xs text-muted-foreground"
                  >
                    暂无匹配摘要
                  </p>
                  <Transition v-else name="panel-fade" mode="out-in">
                    <div v-if="!activeConvId" key="sum-list" class="space-y-1.5">
                      <div
                        v-for="g in summaryGroups"
                        :key="g.convId"
                        role="button"
                        tabindex="0"
                        class="flex cursor-pointer items-center gap-2.5 rounded-lg border border-border p-2.5 transition-colors hover:bg-muted/30"
                        @click="activeConvId = g.convId"
                      >
                        <MessageSquare class="size-4 shrink-0 text-muted-foreground" />
                        <div class="min-w-0 flex-1">
                          <p class="truncate text-xs font-medium">
                            {{ g.title || g.firstContent.slice(0, 60) || '(空)' }}
                          </p>
                          <p class="text-[10px] text-muted-foreground">
                            {{ g.count }} 条摘要 · {{ formatDateTime(g.latest) }}
                          </p>
                        </div>
                        <ChevronRight class="size-3.5 shrink-0 text-muted-foreground/60" />
                      </div>
                    </div>

                    <div v-else key="sum-detail" class="space-y-2">
                      <Button variant="ghost" size="xs" @click="activeConvId = null">
                        <ChevronLeft class="size-3.5" />
                        返回对话列表
                      </Button>
                      <div
                        v-for="sum in summaryGroups.find((g) => g.convId === activeConvId)?.items ||
                        []"
                        :key="sum.id"
                        class="rounded-lg border border-border p-3 space-y-2"
                      >
                        <div class="flex items-center justify-between">
                          <Badge variant="secondary" class="font-mono text-[10px]"
                            >#{{ sum.id }}</Badge
                          >
                          <div class="flex items-center gap-1">
                            <Button
                              v-if="editId !== sum.id"
                              variant="ghost"
                              size="xs"
                              @click="startEdit(sum.id, sum.summary)"
                            >
                              编辑
                            </Button>
                            <Button
                              variant="ghost"
                              size="xs"
                              class="text-muted-foreground hover:text-destructive"
                              @click="
                                confirmDeleteItem = {
                                  endpoint: `/auth/users/${props.user.id}/summaries/${sum.id}`,
                                  label: '该条摘要',
                                }
                              "
                            >
                              删除
                            </Button>
                          </div>
                        </div>
                        <template v-if="editId === sum.id">
                          <Textarea v-model="editText" rows="3" class="text-xs resize-none" />
                          <div class="flex justify-end gap-1.5">
                            <Button variant="outline" size="xs" @click="editId = null">取消</Button>
                            <Button size="xs" @click="saveEditSummary(sum.id)">保存</Button>
                          </div>
                        </template>
                        <template v-else>
                          <p
                            class="whitespace-pre-wrap break-words text-xs leading-relaxed text-foreground/90"
                          >
                            {{
                              expandedIds.has(`s-${sum.id}`) || (sum.summary || '').length <= 500
                                ? sum.summary
                                : `${sum.summary.slice(0, 500)}...`
                            }}
                          </p>
                          <button
                            v-if="(sum.summary || '').length > 500"
                            type="button"
                            class="text-[11px] text-primary hover:underline cursor-pointer"
                            @click="toggleExpanded(`s-${sum.id}`)"
                          >
                            {{ expandedIds.has(`s-${sum.id}`) ? '收起' : '展开全文' }}
                          </button>
                        </template>
                      </div>
                    </div>
                  </Transition>
                </div>

                <div v-else key="stats" role="tabpanel" class="space-y-4">
                  <p
                    v-if="!stats"
                    class="flex min-h-[240px] items-center justify-center text-xs text-muted-foreground"
                  >
                    暂无统计数据
                  </p>
                  <template v-else>
                    <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
                      <div class="rounded-lg bg-muted/50 p-3 text-center">
                        <p class="text-2xl font-bold tabular-nums">
                          {{ (stats.conversations || 0).toLocaleString() }}
                        </p>
                        <p class="mt-1 text-[10px] text-muted-foreground">对话数</p>
                      </div>
                      <div class="rounded-lg bg-muted/50 p-3 text-center">
                        <p class="text-2xl font-bold tabular-nums">
                          {{ (stats.messages || 0).toLocaleString() }}
                        </p>
                        <p class="mt-1 text-[10px] text-muted-foreground">消息数</p>
                      </div>
                      <div class="rounded-lg bg-muted/50 p-3 text-center">
                        <p class="text-2xl font-bold tabular-nums">
                          {{ (stats.facts || 0).toLocaleString() }}
                        </p>
                        <p class="mt-1 text-[10px] text-muted-foreground">记忆事实</p>
                      </div>
                      <div class="rounded-lg bg-muted/50 p-3 text-center">
                        <p class="text-2xl font-bold tabular-nums">
                          {{ (stats.summaries || 0).toLocaleString() }}
                        </p>
                        <p class="mt-1 text-[10px] text-muted-foreground">摘要数</p>
                      </div>
                    </div>
                    <Button
                      v-if="
                        auth.hasPermission('users.delete') &&
                        stats.conversations + stats.messages + stats.facts + stats.summaries > 0
                      "
                      variant="outline"
                      class="w-full border-destructive/40 text-destructive hover:bg-destructive/10 hover:text-destructive"
                      @click="confirmClearAll = true"
                    >
                      清空该用户所有数据
                    </Button>
                  </template>
                </div>
              </Transition>
            </div>
          </Transition>
        </div>
      </Tabs>

      <ConfirmDialog
        v-if="confirmDeleteItem"
        title="确认删除"
        :message="`确定删除${confirmDeleteItem.label}？删除后不可恢复。`"
        destructive
        @confirm="executeDeleteItem"
        @cancel="confirmDeleteItem = null"
      />
      <ConfirmDialog
        v-if="confirmBulkDeleteConvs"
        :title="`删除 ${confirmBulkDeleteConvs.length} 个对话`"
        message="确定删除选中的对话及其所有消息？删除后不可恢复。"
        destructive
        @confirm="executeBulkDeleteConvs"
        @cancel="confirmBulkDeleteConvs = null"
      />
      <ConfirmDialog
        v-if="confirmBulkDeleteMsgs"
        :title="`删除 ${confirmBulkDeleteMsgs.length} 条消息`"
        message="确定删除选中的消息？删除后不可恢复。"
        destructive
        @confirm="executeBulkDeleteMsgs"
        @cancel="confirmBulkDeleteMsgs = null"
      />
      <ConfirmDialog
        v-if="confirmClearAll"
        title="清空全部数据"
        message="确定清空该用户的所有对话记录、记忆事实和摘要？不可恢复。"
        destructive
        @confirm="executeClearAll"
        @cancel="confirmClearAll = false"
      />
    </DialogContent>
  </Dialog>
</template>
