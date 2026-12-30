<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Archive, ArchiveRestore, Loader2, Search, Trash2 } from '@lucide/vue'
import { fetchConversations } from '@/api/chat'
import { useInvalidateFolders } from '@/queries/folders'
import { useChatStore } from '@/stores/chat'
import type { ConversationFolder, ConversationSummaryItem } from '@/types'
import { formatRelativeTime } from '@/utils/format'
import { resolveFolderColorDot } from '@/components/folders/folderMeta'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  folders: ConversationFolder[]
}>()

const chat = useChatStore()
const invalidateFolders = useInvalidateFolders()

const items = ref<ConversationSummaryItem[]>([])
const loading = ref(false)
const busy = ref(false)
const query = ref('')
const selectedIds = ref<string[]>([])
const deleteTargets = ref<string[] | null>(null)

const folderMap = computed(() => new Map(props.folders.map((f) => [f.id, f])))

const filteredItems = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return items.value
  return items.value.filter((item) => item.title.toLowerCase().includes(q))
})

const allSelected = computed(
  () =>
    filteredItems.value.length > 0 &&
    filteredItems.value.every((i) => selectedIds.value.includes(i.conversation_id)),
)

async function loadArchived() {
  loading.value = true
  try {
    items.value = await fetchConversations({ archived: 'archived' })
    selectedIds.value = []
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载已归档对话失败')
  } finally {
    loading.value = false
  }
}

watch(open, (val) => {
  if (val) {
    query.value = ''
    void loadArchived()
  }
})

function folderOf(folderId?: string | null): ConversationFolder | undefined {
  if (!folderId) return undefined
  return folderMap.value.get(folderId)
}

function toggleSelect(id: string) {
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter((x) => x !== id)
  } else {
    selectedIds.value = [...selectedIds.value, id]
  }
}

function toggleSelectAll() {
  if (allSelected.value) {
    selectedIds.value = []
  } else {
    selectedIds.value = filteredItems.value.map((i) => i.conversation_id)
  }
}

async function handleRestoreOne(id: string) {
  if (busy.value) return
  busy.value = true
  try {
    await chat.unarchiveConversation(id)
    items.value = items.value.filter((i) => i.conversation_id !== id)
    selectedIds.value = selectedIds.value.filter((x) => x !== id)
    await invalidateFolders()
    toast.success('已恢复至对话列表')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '恢复对话失败')
  } finally {
    busy.value = false
  }
}

async function handleBatchRestore() {
  if (!selectedIds.value.length || busy.value) return
  busy.value = true
  try {
    const ids = [...selectedIds.value]
    await chat.bulkActionConversations(ids, 'unarchive')
    const idSet = new Set(ids)
    items.value = items.value.filter((i) => !idSet.has(i.conversation_id))
    selectedIds.value = []
    await invalidateFolders()
    toast.success(`已恢复 ${ids.length} 个对话`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量恢复失败')
  } finally {
    busy.value = false
  }
}

function requestDeleteOne(id: string) {
  deleteTargets.value = [id]
}

function requestBatchDelete() {
  if (!selectedIds.value.length) return
  deleteTargets.value = [...selectedIds.value]
}

function cancelDelete() {
  if (!busy.value) deleteTargets.value = null
}

async function confirmDelete() {
  const ids = deleteTargets.value
  if (!ids?.length || busy.value) return
  busy.value = true
  try {
    await chat.bulkActionConversations(ids, 'delete')
    const idSet = new Set(ids)
    items.value = items.value.filter((i) => !idSet.has(i.conversation_id))
    selectedIds.value = selectedIds.value.filter((x) => !idSet.has(x))
    chat.archivedCount = items.value.length
    await invalidateFolders()
    toast.success(`已彻底删除 ${ids.length} 个归档对话`)
    deleteTargets.value = null
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent class="flex w-[90vw] flex-col gap-0 p-0 sm:max-w-md">
      <SheetHeader class="border-b border-border px-5 py-4">
        <SheetTitle class="flex items-center gap-2 text-sm font-semibold">
          <Archive class="size-4 text-muted-foreground" />
          已归档对话
          <span class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] tabular-nums">
            {{ items.length }}
          </span>
        </SheetTitle>
        <SheetDescription class="text-xs">
          归档的历史对话不会出现在侧栏，可随时恢复或彻底清理。
        </SheetDescription>
      </SheetHeader>

      <div class="space-y-2.5 border-b border-border/70 px-5 py-3">
        <div class="relative">
          <Search
            class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            v-model="query"
            placeholder="搜索已归档对话..."
            class="h-8 rounded-full bg-surface-subtle pl-8 text-xs"
          />
        </div>

        <div
          v-if="filteredItems.length"
          class="flex items-center justify-between text-[11.5px] text-muted-foreground"
        >
          <label class="flex cursor-pointer items-center gap-2">
            <Checkbox :model-value="allSelected" @update:model-value="toggleSelectAll" />
            <span>{{ selectedIds.length ? `已选 ${selectedIds.length} 项` : '全选' }}</span>
          </label>
          <div v-if="selectedIds.length" class="flex items-center gap-1.5">
            <Button
              variant="outline"
              size="xs"
              class="h-6 gap-1 rounded-full px-2.5 text-[11px]"
              :disabled="busy"
              @click="handleBatchRestore"
            >
              <ArchiveRestore class="size-3" />
              批量恢复
            </Button>
            <Button
              variant="ghost"
              size="xs"
              class="h-6 gap-1 rounded-full px-2 text-[11px] text-destructive hover:bg-destructive/10 hover:text-destructive"
              :disabled="busy"
              @click="requestBatchDelete"
            >
              <Trash2 class="size-3" />
              删除
            </Button>
          </div>
        </div>
      </div>

      <div class="flex-1 overflow-y-auto px-3 py-3">
        <div
          v-if="loading"
          class="flex items-center justify-center py-12 text-xs text-muted-foreground"
        >
          <Loader2 class="mr-2 size-4 animate-spin" />
          加载中...
        </div>

        <div
          v-else-if="!filteredItems.length"
          class="flex flex-col items-center justify-center py-16 text-center"
        >
          <div class="mb-3 flex size-10 items-center justify-center rounded-xl bg-surface-pill">
            <Archive class="size-4 text-muted-foreground" />
          </div>
          <p class="text-xs font-medium text-foreground">
            {{ query.trim() ? '未找到匹配的归档对话' : '暂无已归档对话' }}
          </p>
          <p class="mt-1 text-[11px] text-muted-foreground">
            可在侧栏对话操作菜单或批量整理中归档历史会话。
          </p>
        </div>

        <div v-else class="space-y-1.5">
          <div
            v-for="item in filteredItems"
            :key="item.conversation_id"
            class="group flex items-center gap-2.5 rounded-xl border border-border/70 bg-card px-3 py-2.5 transition-colors hover:bg-surface-subtle"
          >
            <Checkbox
              :model-value="selectedIds.includes(item.conversation_id)"
              @update:model-value="toggleSelect(item.conversation_id)"
            />
            <div class="min-w-0 flex-1">
              <p class="truncate text-xs font-medium text-foreground">{{ item.title }}</p>
              <div
                class="mt-1 flex flex-wrap items-center gap-2 text-[10.5px] text-muted-foreground"
              >
                <span v-if="folderOf(item.folder_id)" class="inline-flex items-center gap-1">
                  <span
                    class="size-1.5 rounded-full"
                    :class="resolveFolderColorDot(folderOf(item.folder_id)?.color)"
                  />
                  {{ folderOf(item.folder_id)?.name }}
                </span>
                <span v-else>未归类</span>
                <span v-if="item.message_count" class="tabular-nums">
                  {{ item.message_count }} 条消息
                </span>
                <span v-if="item.archived_at">
                  归档于 {{ formatRelativeTime(item.archived_at) }}
                </span>
              </div>
            </div>
            <div class="flex shrink-0 items-center gap-1">
              <Button
                variant="ghost"
                size="icon-xs"
                aria-label="恢复对话"
                title="恢复对话"
                :disabled="busy"
                @click="handleRestoreOne(item.conversation_id)"
              >
                <ArchiveRestore class="size-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                aria-label="彻底删除"
                title="彻底删除"
                class="text-muted-foreground hover:text-destructive"
                :disabled="busy"
                @click="requestDeleteOne(item.conversation_id)"
              >
                <Trash2 class="size-3.5" />
              </Button>
            </div>
          </div>
        </div>
      </div>
    </SheetContent>
  </Sheet>

  <ConfirmDialog
    :open="Boolean(deleteTargets?.length)"
    title="彻底删除归档对话"
    :message="`确定彻底删除选中的 ${deleteTargets?.length ?? 0} 个归档对话吗？关联消息将被清空且无法恢复。`"
    confirm-text="确认删除"
    destructive
    :loading="busy"
    @confirm="confirmDelete"
    @cancel="cancelDelete"
  />
</template>
