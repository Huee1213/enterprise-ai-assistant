<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Archive,
  ArrowDown,
  ArrowUp,
  ChevronRight,
  Folder as FolderIcon,
  FolderInput,
  FolderPlus,
  Inbox,
  ListChecks,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Plus,
  Search,
  Sparkles,
  Trash2,
  X,
} from '@lucide/vue'
import { reorderFolders, updateFolder } from '@/api/folders'
import { useFoldersQuery, useInvalidateFolders } from '@/queries/folders'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import { usePreferencesStore } from '@/stores/preferences'
import type { Conversation, ConversationFolder } from '@/types'
import {
  groupConversationsByTime,
  resolveFolderColorDot,
  resolveFolderIcon,
} from '@/components/folders/folderMeta'
import ArchivedConversationsSheet from '@/components/folders/ArchivedConversationsSheet.vue'
import FolderDeleteDialog from '@/components/folders/FolderDeleteDialog.vue'
import FolderFormDialog from '@/components/folders/FolderFormDialog.vue'
import SidebarConversationRow from '@/components/folders/SidebarConversationRow.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

const COLLAPSE_STORAGE_KEY = 'eai_collapsed_folders_v1'
const FOLDER_PREVIEW_LIMIT = 8
const OLDER_PREVIEW_LIMIT = 10

const props = defineProps<{
  collapsed?: boolean
}>()

const emit = defineEmits<{
  openCommandPalette: []
}>()

const auth = useAuthStore()
const chat = useChatStore()
const preferences = usePreferencesStore()
const route = useRoute()
const router = useRouter()

const foldersQuery = useFoldersQuery(computed(() => auth.isLoggedIn))
const invalidateFolders = useInvalidateFolders()

const filterOpen = ref(false)
const filterQuery = ref('')
const collapsedFilter = ref('')
const collapsedPopoverOpen = ref(false)
const filterInputRef = useTemplateRef<HTMLInputElement>('filterInputRef')

const collapsedFolders = ref<Record<string, boolean>>(loadCollapsedState())
const expandedOverflow = ref<Record<string, boolean>>({})

const formDialogOpen = ref(false)
const editingFolder = ref<ConversationFolder | null>(null)
const deleteFolderDialogOpen = ref(false)
const deletingFolder = ref<ConversationFolder | null>(null)
const archivedSheetOpen = ref(false)

const batchMode = ref(false)
const selectedConvIds = ref<string[]>([])
const batchDeleteConfirmOpen = ref(false)
const batchBusy = ref(false)

const editingConvId = ref<string | null>(null)
const regeneratingConvId = ref<string | null>(null)
const deleteConvTarget = ref<Conversation | null>(null)
const deleteConvLoading = ref(false)

const draggingConvId = ref<string | null>(null)
const draggingFolderId = ref<string | null>(null)
const dropConvTarget = ref<string | null>(null)
const dropFolderTarget = ref<string | null>(null)

function loadCollapsedState(): Record<string, boolean> {
  try {
    const raw = localStorage.getItem(COLLAPSE_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    return parsed && typeof parsed === 'object' ? (parsed as Record<string, boolean>) : {}
  } catch {
    return {}
  }
}

function saveCollapsedState(next: Record<string, boolean>) {
  try {
    localStorage.setItem(COLLAPSE_STORAGE_KEY, JSON.stringify(next))
  } catch {
    // ignore storage errors
  }
}

watch(
  collapsedFolders,
  (val) => {
    saveCollapsedState(val)
  },
  { deep: true },
)

const folders = computed(() => foldersQuery.data.value ?? [])
const folderIdSet = computed(() => new Set(folders.value.map((f) => f.id)))
const normalizedFilter = computed(() => filterQuery.value.trim().toLowerCase())

function convsInFolder(folderId: string): Conversation[] {
  const q = normalizedFilter.value
  return chat.conversations.filter((c) => {
    if (c.folder_id !== folderId) return false
    if (!q) return true
    return c.title.toLowerCase().includes(q)
  })
}

const visibleFolders = computed(() => {
  const q = normalizedFilter.value
  if (!q) return folders.value
  return folders.value.filter((f) => {
    const nameHit =
      f.name.toLowerCase().includes(q) || (f.description || '').toLowerCase().includes(q)
    return nameHit || convsInFolder(f.id).length > 0
  })
})

const uncategorizedConvs = computed(() => {
  const q = normalizedFilter.value
  return chat.conversations.filter((c) => {
    const isUncat = !c.folder_id || !folderIdSet.value.has(c.folder_id)
    if (!isUncat) return false
    if (!q) return true
    return c.title.toLowerCase().includes(q)
  })
})

const uncategorizedBuckets = computed(() => groupConversationsByTime(uncategorizedConvs.value))

const hasNoFilterMatches = computed(
  () =>
    Boolean(normalizedFilter.value) &&
    visibleFolders.value.length === 0 &&
    uncategorizedConvs.value.length === 0,
)

const visibleConvIds = computed(() => {
  const ids: string[] = []
  for (const f of visibleFolders.value) {
    for (const c of convsInFolder(f.id)) ids.push(c.id)
  }
  for (const c of uncategorizedConvs.value) ids.push(c.id)
  return ids
})

const popoverFolders = computed(() => {
  const q = collapsedFilter.value.trim().toLowerCase()
  if (!q) return folders.value
  return folders.value.filter((f) => {
    if (f.name.toLowerCase().includes(q)) return true
    return chat.conversations.some((c) => c.folder_id === f.id && c.title.toLowerCase().includes(q))
  })
})

const popoverRecentConvs = computed(() => {
  const q = collapsedFilter.value.trim().toLowerCase()
  const base = q
    ? chat.conversations.filter((c) => c.title.toLowerCase().includes(q))
    : chat.conversations
  return base.slice(0, 8)
})

function hasFolderContext(folder: ConversationFolder): boolean {
  return Boolean(
    folder.has_instructions ||
    folder.default_mode ||
    (Array.isArray(folder.default_kb_ids) && folder.default_kb_ids.length > 0),
  )
}

function isFolderExpanded(folderId: string): boolean {
  if (normalizedFilter.value) return true
  return !collapsedFolders.value[folderId]
}

function toggleFolder(folderId: string) {
  collapsedFolders.value = {
    ...collapsedFolders.value,
    [folderId]: !collapsedFolders.value[folderId],
  }
}

function displayedFolderConvs(folderId: string): Conversation[] {
  const all = convsInFolder(folderId)
  if (normalizedFilter.value || expandedOverflow.value[folderId]) return all
  return all.slice(0, FOLDER_PREVIEW_LIMIT)
}

function hiddenFolderConvCount(folderId: string): number {
  const all = convsInFolder(folderId)
  if (normalizedFilter.value || expandedOverflow.value[folderId]) return 0
  return Math.max(0, all.length - FOLDER_PREVIEW_LIMIT)
}

function toggleFolderOverflow(folderId: string) {
  expandedOverflow.value = {
    ...expandedOverflow.value,
    [folderId]: !expandedOverflow.value[folderId],
  }
}

function displayedBucketItems(key: string, items: Conversation[]): Conversation[] {
  if (key !== 'older' || normalizedFilter.value || expandedOverflow.value.__older) return items
  return items.slice(0, OLDER_PREVIEW_LIMIT)
}

function hiddenOlderCount(items: Conversation[]): number {
  if (normalizedFilter.value || expandedOverflow.value.__older) return 0
  return Math.max(0, items.length - OLDER_PREVIEW_LIMIT)
}

function toggleOlderOverflow() {
  expandedOverflow.value = {
    ...expandedOverflow.value,
    __older: !expandedOverflow.value.__older,
  }
}

async function toggleFilter() {
  filterOpen.value = !filterOpen.value
  if (filterOpen.value) {
    await nextTick()
    filterInputRef.value?.focus()
  } else {
    filterQuery.value = ''
  }
}

function closeFilter() {
  filterOpen.value = false
  filterQuery.value = ''
}

function clearFilter() {
  filterQuery.value = ''
  filterInputRef.value?.focus()
}

function toggleBatchMode() {
  batchMode.value = !batchMode.value
  selectedConvIds.value = []
}

function toggleSelectConv(convId: string) {
  if (selectedConvIds.value.includes(convId)) {
    selectedConvIds.value = selectedConvIds.value.filter((id) => id !== convId)
  } else {
    selectedConvIds.value = [...selectedConvIds.value, convId]
  }
}

function toggleSelectAllVisible() {
  const all = visibleConvIds.value
  if (all.length && all.every((id) => selectedConvIds.value.includes(id))) {
    selectedConvIds.value = []
  } else {
    selectedConvIds.value = [...all]
  }
}

function openCreateFolder() {
  editingFolder.value = null
  collapsedPopoverOpen.value = false
  formDialogOpen.value = true
}

function openEditFolder(folder: ConversationFolder) {
  editingFolder.value = folder
  formDialogOpen.value = true
}

function openDeleteFolder(folder: ConversationFolder) {
  deletingFolder.value = folder
  deleteFolderDialogOpen.value = true
}

function openArchivedSheet() {
  collapsedPopoverOpen.value = false
  archivedSheetOpen.value = true
}

function handleCommandPaletteClick() {
  emit('openCommandPalette')
}

async function openConversation(id: string) {
  collapsedPopoverOpen.value = false
  await chat.selectConversation(id)
  void router.push('/')
}

async function openFolderLatestOrCreate(folderId: string) {
  const first = chat.conversations.find((c) => c.folder_id === folderId)
  if (first) {
    await openConversation(first.id)
    return
  }
  await createChatInFolder(folderId)
}

async function createChatInFolder(folderId: string) {
  try {
    collapsedFolders.value = { ...collapsedFolders.value, [folderId]: false }
    collapsedPopoverOpen.value = false
    await chat.createNewConversation({
      title: '新对话',
      folder_id: folderId,
      inheritFolderDefaults: true,
      create_artifact: preferences.autoCreateCanvas,
    })
    await invalidateFolders()
    await router.push('/')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '创建对话失败')
  }
}

async function handleToggleFolderPin(folder: ConversationFolder) {
  try {
    await updateFolder(folder.id, { is_pinned: !folder.is_pinned })
    await invalidateFolders()
    toast.success(folder.is_pinned ? '已取消置顶文件夹' : '已置顶文件夹')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新文件夹失败')
  }
}

async function moveFolderByOffset(folderId: string, delta: -1 | 1) {
  const list = [...folders.value]
  const idx = list.findIndex((f) => f.id === folderId)
  if (idx === -1) return
  const targetIdx = idx + delta
  if (targetIdx < 0 || targetIdx >= list.length) return
  if (Boolean(list[idx].is_pinned) !== Boolean(list[targetIdx].is_pinned)) return
  const [moved] = list.splice(idx, 1)
  list.splice(targetIdx, 0, moved)
  try {
    await reorderFolders(list.map((f) => f.id))
    await invalidateFolders()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '调整顺序失败')
  }
}

function canMoveFolder(folderId: string, delta: -1 | 1): boolean {
  const list = folders.value
  const idx = list.findIndex((f) => f.id === folderId)
  const targetIdx = idx + delta
  if (idx === -1 || targetIdx < 0 || targetIdx >= list.length) return false
  return Boolean(list[idx].is_pinned) === Boolean(list[targetIdx].is_pinned)
}

function startRenameConv(convId: string) {
  editingConvId.value = convId
}

function cancelRenameConv() {
  editingConvId.value = null
}

async function commitRenameConv(convId: string, title: string) {
  editingConvId.value = null
  try {
    await chat.renameConversation(convId, title)
    toast.success('已重命名对话')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重命名失败')
  }
}

async function handleTogglePinConv(convId: string) {
  try {
    const pinned = await chat.togglePinConversation(convId)
    toast.success(pinned ? '已置顶对话' : '已取消置顶')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新置顶状态失败')
  }
}

async function handleRegenerateTitle(convId: string) {
  if (regeneratingConvId.value) return
  regeneratingConvId.value = convId
  try {
    const next = await chat.regenerateTitle(convId)
    toast.success(`已更新标题：${next}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '生成标题失败')
  } finally {
    regeneratingConvId.value = null
  }
}

async function handleMoveConv(convId: string, folderId: string | null) {
  try {
    await chat.moveConversation(convId, folderId)
    await invalidateFolders()
    toast.success(folderId ? '已移入目标文件夹' : '已移至未归类对话')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '移动对话失败')
  }
}

async function handleArchiveConv(convId: string) {
  try {
    await chat.archiveConversation(convId)
    await invalidateFolders()
    toast.success('已归档对话')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '归档失败')
  }
}

function requestDeleteConv(convId: string) {
  deleteConvTarget.value = chat.conversations.find((c) => c.id === convId) ?? null
}

function cancelDeleteConv() {
  if (!deleteConvLoading.value) deleteConvTarget.value = null
}

async function confirmDeleteConv() {
  const target = deleteConvTarget.value
  if (!target || deleteConvLoading.value) return
  deleteConvLoading.value = true
  try {
    await chat.deleteConversation(target.id)
    await invalidateFolders()
    toast.success('已删除对话')
    deleteConvTarget.value = null
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除对话失败')
  } finally {
    deleteConvLoading.value = false
  }
}

async function handleBatchMove(folderId: string | null) {
  if (!selectedConvIds.value.length || batchBusy.value) return
  batchBusy.value = true
  try {
    const ids = [...selectedConvIds.value]
    await chat.bulkActionConversations(ids, 'move', folderId)
    await invalidateFolders()
    toast.success(`已移动 ${ids.length} 个对话`)
    selectedConvIds.value = []
    batchMode.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量移动失败')
  } finally {
    batchBusy.value = false
  }
}

async function handleBatchArchive() {
  if (!selectedConvIds.value.length || batchBusy.value) return
  batchBusy.value = true
  try {
    const ids = [...selectedConvIds.value]
    await chat.bulkActionConversations(ids, 'archive')
    await invalidateFolders()
    toast.success(`已归档 ${ids.length} 个对话`)
    selectedConvIds.value = []
    batchMode.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量归档失败')
  } finally {
    batchBusy.value = false
  }
}

function cancelBatchDelete() {
  if (!batchBusy.value) batchDeleteConfirmOpen.value = false
}

async function confirmBatchDelete() {
  if (!selectedConvIds.value.length || batchBusy.value) return
  batchBusy.value = true
  try {
    const ids = [...selectedConvIds.value]
    await chat.bulkActionConversations(ids, 'delete')
    await invalidateFolders()
    toast.success(`已删除 ${ids.length} 个对话`)
    selectedConvIds.value = []
    batchDeleteConfirmOpen.value = false
    batchMode.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量删除失败')
  } finally {
    batchBusy.value = false
  }
}

// ── Drag & Drop ───────────────────────────────────────────────────────────

function handleConvDragStart(convId: string, event: DragEvent) {
  draggingConvId.value = convId
  draggingFolderId.value = null
  event.dataTransfer?.setData('application/x-eai-conv', convId)
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
  }
}

function handleFolderDragStart(folderId: string, event: DragEvent) {
  if (batchMode.value) {
    event.preventDefault()
    return
  }
  draggingFolderId.value = folderId
  draggingConvId.value = null
  event.dataTransfer?.setData('application/x-eai-folder', folderId)
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
  }
}

function clearDragState() {
  draggingConvId.value = null
  draggingFolderId.value = null
  dropConvTarget.value = null
  dropFolderTarget.value = null
}

function handleFolderDragOver(folderId: string, event: DragEvent) {
  if (draggingConvId.value) {
    event.preventDefault()
    dropConvTarget.value = folderId
    dropFolderTarget.value = null
  } else if (draggingFolderId.value && draggingFolderId.value !== folderId) {
    const src = folders.value.find((f) => f.id === draggingFolderId.value)
    const dst = folders.value.find((f) => f.id === folderId)
    if (src && dst && Boolean(src.is_pinned) === Boolean(dst.is_pinned)) {
      event.preventDefault()
      dropFolderTarget.value = folderId
      dropConvTarget.value = null
    }
  }
}

function handleFolderDragLeave(folderId: string) {
  if (dropConvTarget.value === folderId) dropConvTarget.value = null
  if (dropFolderTarget.value === folderId) dropFolderTarget.value = null
}

async function handleFolderDrop(folderId: string, event: DragEvent) {
  event.preventDefault()
  const convId = draggingConvId.value || event.dataTransfer?.getData('application/x-eai-conv') || ''
  const srcFolderId =
    draggingFolderId.value || event.dataTransfer?.getData('application/x-eai-folder') || ''
  clearDragState()

  if (convId) {
    const conv = chat.conversations.find((c) => c.id === convId)
    if (conv && conv.folder_id !== folderId) {
      collapsedFolders.value = { ...collapsedFolders.value, [folderId]: false }
      await handleMoveConv(convId, folderId)
    }
    return
  }

  if (srcFolderId && srcFolderId !== folderId) {
    const list = [...folders.value]
    const fromIdx = list.findIndex((f) => f.id === srcFolderId)
    const toIdx = list.findIndex((f) => f.id === folderId)
    if (
      fromIdx === -1 ||
      toIdx === -1 ||
      Boolean(list[fromIdx].is_pinned) !== Boolean(list[toIdx].is_pinned)
    ) {
      return
    }
    const [moved] = list.splice(fromIdx, 1)
    list.splice(toIdx, 0, moved)
    try {
      await reorderFolders(list.map((f) => f.id))
      await invalidateFolders()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '排序保存失败')
    }
  }
}

function handleUncatDragOver(event: DragEvent) {
  if (!draggingConvId.value) return
  event.preventDefault()
  dropConvTarget.value = '__uncategorized'
}

function handleUncatDragLeave() {
  if (dropConvTarget.value === '__uncategorized') {
    dropConvTarget.value = null
  }
}

async function handleUncatDrop(event: DragEvent) {
  event.preventDefault()
  const convId = draggingConvId.value || event.dataTransfer?.getData('application/x-eai-conv') || ''
  clearDragState()
  if (!convId) return
  const conv = chat.conversations.find((c) => c.id === convId)
  if (conv && conv.folder_id) {
    await handleMoveConv(convId, null)
  }
}
</script>

<template>
  <!-- Collapsed sidebar Popover trigger -->
  <div v-if="props.collapsed" class="flex justify-center">
    <Popover v-model:open="collapsedPopoverOpen">
      <PopoverTrigger as-child>
        <button
          type="button"
          aria-label="对话文件夹"
          title="对话文件夹"
          class="mx-auto flex size-9 cursor-pointer items-center justify-center rounded-lg text-muted-foreground transition-all duration-150 hover:bg-accent/60 hover:text-foreground active:scale-[0.98]"
        >
          <FolderIcon class="size-4" />
        </button>
      </PopoverTrigger>
      <PopoverContent side="right" align="start" :side-offset="10" class="w-72 p-0">
        <div class="flex items-center justify-between border-b border-border px-3 py-2.5">
          <span class="text-xs font-semibold text-foreground">对话文件夹</span>
          <div class="flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="新建文件夹"
              title="新建文件夹"
              @click="openCreateFolder"
            >
              <FolderPlus class="size-3.5" />
            </Button>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="已归档对话"
              title="已归档对话"
              @click="openArchivedSheet"
            >
              <Archive class="size-3.5" />
            </Button>
          </div>
        </div>

        <div class="border-b border-border/70 px-3 py-2">
          <div class="relative">
            <Search
              class="pointer-events-none absolute top-1/2 left-2.5 size-3 -translate-y-1/2 text-muted-foreground"
            />
            <input
              v-model="collapsedFilter"
              type="text"
              placeholder="快速查找文件夹或对话..."
              class="h-7 w-full rounded-lg border border-border/80 bg-surface-subtle pr-2 pl-7 text-xs text-foreground placeholder:text-muted-foreground/75 outline-none focus:border-foreground/35"
            />
          </div>
        </div>

        <div class="max-h-80 space-y-3 overflow-y-auto p-2">
          <div v-if="popoverFolders.length" class="space-y-0.5">
            <p class="px-2 pb-1 text-[10.5px] font-medium text-muted-foreground">文件夹</p>
            <button
              v-for="folder in popoverFolders"
              :key="folder.id"
              type="button"
              class="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-xs text-foreground/85 transition-colors hover:bg-accent"
              @click="openFolderLatestOrCreate(folder.id)"
            >
              <span
                class="size-1.5 shrink-0 rounded-full"
                :class="resolveFolderColorDot(folder.color)"
              />
              <component
                :is="resolveFolderIcon(folder.icon)"
                class="size-3.5 shrink-0 text-muted-foreground"
              />
              <span class="min-w-0 flex-1 truncate">{{ folder.name }}</span>
              <span class="text-[10.5px] tabular-nums text-muted-foreground">
                {{ convsInFolder(folder.id).length }}
              </span>
            </button>
          </div>

          <div v-if="popoverRecentConvs.length" class="space-y-0.5">
            <p class="px-2 pb-1 text-[10.5px] font-medium text-muted-foreground">最近对话</p>
            <button
              v-for="conv in popoverRecentConvs"
              :key="conv.id"
              type="button"
              class="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-left text-xs transition-colors"
              :class="
                route.path === '/' && chat.activeConversationId === conv.id
                  ? 'bg-accent font-medium text-foreground'
                  : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground'
              "
              @click="openConversation(conv.id)"
            >
              <Pin v-if="conv.is_pinned" class="size-2.5 shrink-0" />
              <span class="truncate">{{ conv.title }}</span>
            </button>
          </div>

          <p
            v-if="!popoverFolders.length && !popoverRecentConvs.length"
            class="py-6 text-center text-[11px] text-muted-foreground"
          >
            暂无匹配结果
          </p>
        </div>
      </PopoverContent>
    </Popover>
  </div>

  <!-- Expanded sidebar folders tree -->
  <div v-else class="space-y-0.5">
    <!-- Section header -->
    <div class="flex items-center justify-between px-2 pb-1">
      <span class="text-[11px] font-medium text-muted-foreground">文件夹</span>
      <div class="flex items-center gap-0.5">
        <button
          type="button"
          class="cursor-pointer rounded p-0.5 text-muted-foreground transition-all duration-150 hover:bg-accent hover:text-foreground active:scale-95"
          aria-label="新建文件夹"
          title="新建文件夹"
          @click="openCreateFolder"
        >
          <FolderPlus class="size-3.5" />
        </button>
        <button
          type="button"
          class="cursor-pointer rounded p-0.5 transition-all duration-150 active:scale-95"
          :class="
            filterOpen || filterQuery.trim()
              ? 'bg-accent text-foreground'
              : 'text-muted-foreground hover:bg-accent hover:text-foreground'
          "
          aria-label="筛选对话"
          title="筛选对话"
          @click="toggleFilter"
        >
          <Search class="size-3.5" />
        </button>
        <button
          type="button"
          class="cursor-pointer rounded p-0.5 transition-all duration-150 active:scale-95"
          :class="
            batchMode
              ? 'bg-accent text-foreground'
              : 'text-muted-foreground hover:bg-accent hover:text-foreground'
          "
          aria-label="批量整理对话"
          title="批量整理对话"
          @click="toggleBatchMode"
        >
          <ListChecks class="size-3.5" />
        </button>
        <button
          type="button"
          class="relative cursor-pointer rounded p-0.5 text-muted-foreground transition-all duration-150 hover:bg-accent hover:text-foreground active:scale-95"
          aria-label="已归档对话"
          title="已归档对话"
          @click="openArchivedSheet"
        >
          <Archive class="size-3.5" />
          <span
            v-if="chat.archivedCount > 0"
            class="absolute -top-0.5 -right-0.5 size-1.5 rounded-full bg-foreground/65"
          />
        </button>
      </div>
    </div>

    <!-- Collapsible Filter Input -->
    <div class="collapse-grid" :data-open="filterOpen">
      <div class="collapse-inner">
        <div class="px-1.5 pt-0.5 pb-1.5">
          <div class="relative">
            <Search
              class="pointer-events-none absolute top-1/2 left-2.5 size-3 -translate-y-1/2 text-muted-foreground"
            />
            <input
              ref="filterInputRef"
              v-model="filterQuery"
              type="text"
              placeholder="筛选文件夹或对话..."
              class="h-7 w-full rounded-lg border border-border/80 bg-background/90 pr-6 pl-7 text-xs text-foreground placeholder:text-muted-foreground/75 transition-[color,background-color,border-color,box-shadow] duration-150 outline-none focus:border-foreground/35 focus:bg-background focus:ring-2 focus:ring-ring/12"
              @keydown.esc="closeFilter"
            />
            <Transition name="scale-fade">
              <button
                v-if="filterQuery"
                type="button"
                aria-label="清空筛选"
                class="absolute top-1/2 right-1.5 flex size-4 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full text-muted-foreground transition-colors duration-150 hover:bg-accent hover:text-foreground"
                @click="clearFilter"
              >
                <X class="size-3" />
              </button>
            </Transition>
          </div>
        </div>
      </div>
    </div>

    <!-- Batch Actions Bar -->
    <div class="collapse-grid" :data-open="batchMode">
      <div class="collapse-inner">
        <div
          class="mx-1 mb-1.5 flex items-center justify-between gap-1 rounded-xl border border-border bg-surface-subtle px-2 py-1.5"
        >
          <button
            type="button"
            class="cursor-pointer text-[11px] font-medium text-foreground/85 hover:text-foreground"
            @click="toggleSelectAllVisible"
          >
            {{ selectedConvIds.length ? `已选 ${selectedConvIds.length}` : '全选' }}
          </button>
          <div class="flex items-center gap-0.5">
            <DropdownMenu>
              <DropdownMenuTrigger as-child>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="批量移动"
                  title="批量移动"
                  :disabled="!selectedConvIds.length || batchBusy"
                >
                  <FolderInput class="size-3.5" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" class="w-44">
                <DropdownMenuItem
                  class="cursor-pointer gap-2 text-xs"
                  @click="handleBatchMove(null)"
                >
                  <Inbox class="size-3.5 text-muted-foreground" />
                  未归类对话
                </DropdownMenuItem>
                <DropdownMenuSeparator v-if="folders.length" />
                <DropdownMenuItem
                  v-for="f in folders"
                  :key="f.id"
                  class="cursor-pointer gap-2 text-xs"
                  @click="handleBatchMove(f.id)"
                >
                  <span
                    class="size-1.5 shrink-0 rounded-full"
                    :class="resolveFolderColorDot(f.color)"
                  />
                  <span class="truncate">{{ f.name }}</span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="批量归档"
              title="批量归档"
              :disabled="!selectedConvIds.length || batchBusy"
              @click="handleBatchArchive"
            >
              <Archive class="size-3.5" />
            </Button>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="批量删除"
              title="批量删除"
              class="text-muted-foreground hover:text-destructive"
              :disabled="!selectedConvIds.length || batchBusy"
              @click="batchDeleteConfirmOpen = true"
            >
              <Trash2 class="size-3.5" />
            </Button>
          </div>
        </div>
      </div>
    </div>

    <!-- Folder Tree -->
    <div v-for="folder in visibleFolders" :key="folder.id" class="space-y-0.5">
      <div
        class="group/folder flex items-center gap-1 rounded-lg px-2 py-1.5 text-[13px] transition-all duration-150"
        :class="[
          dropConvTarget === folder.id
            ? 'bg-accent ring-1 ring-foreground/40'
            : 'text-foreground/85 hover:bg-accent/60',
          dropFolderTarget === folder.id
            ? 'border-t-2 border-foreground'
            : 'border-t-2 border-transparent',
        ]"
        :draggable="!batchMode"
        @dragstart="handleFolderDragStart(folder.id, $event)"
        @dragend="clearDragState"
        @dragover="handleFolderDragOver(folder.id, $event)"
        @dragleave="handleFolderDragLeave(folder.id)"
        @drop="handleFolderDrop(folder.id, $event)"
      >
        <button
          type="button"
          class="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5 text-left active:scale-[0.99]"
          :title="folder.description || folder.name"
          @click="toggleFolder(folder.id)"
        >
          <ChevronRight
            class="size-3 shrink-0 text-muted-foreground transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]"
            :class="isFolderExpanded(folder.id) ? 'rotate-90' : ''"
          />
          <span
            class="size-1.5 shrink-0 rounded-full"
            :class="resolveFolderColorDot(folder.color)"
          />
          <component
            :is="resolveFolderIcon(folder.icon)"
            class="size-3.5 shrink-0 text-muted-foreground"
          />
          <span class="min-w-0 flex-1 truncate">{{ folder.name }}</span>
          <Pin v-if="folder.is_pinned" class="size-2.5 shrink-0 text-muted-foreground/80" />
          <Sparkles
            v-if="hasFolderContext(folder)"
            class="size-2.5 shrink-0 text-muted-foreground/75"
          />
        </button>

        <span
          class="min-w-4 text-right text-[10.5px] tabular-nums text-muted-foreground/80 transition-opacity group-hover/folder:hidden group-focus-within/folder:hidden group-has-[[data-state=open]]/folder:hidden"
        >
          {{ convsInFolder(folder.id).length }}
        </span>

        <div
          class="hidden shrink-0 items-center gap-0.5 group-hover/folder:flex group-focus-within/folder:flex group-has-[[data-state=open]]/folder:flex"
        >
          <button
            type="button"
            :aria-label="`在 ${folder.name} 内新建对话`"
            title="在此文件夹新建对话"
            class="flex size-5 cursor-pointer items-center justify-center rounded text-muted-foreground hover:bg-background/80 hover:text-foreground"
            @click="createChatInFolder(folder.id)"
          >
            <Plus class="size-3" />
          </button>
          <DropdownMenu>
            <DropdownMenuTrigger as-child>
              <button
                type="button"
                :aria-label="`管理文件夹 ${folder.name}`"
                class="flex size-5 cursor-pointer items-center justify-center rounded text-muted-foreground hover:bg-background/80 hover:text-foreground"
              >
                <MoreHorizontal class="size-3.5" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" side="right" class="w-44">
              <DropdownMenuItem
                class="cursor-pointer gap-2 text-xs"
                @click="createChatInFolder(folder.id)"
              >
                <Plus class="size-3.5" />
                新建对话
              </DropdownMenuItem>
              <DropdownMenuItem
                class="cursor-pointer gap-2 text-xs"
                @click="openEditFolder(folder)"
              >
                <Pencil class="size-3.5" />
                编辑与上下文
              </DropdownMenuItem>
              <DropdownMenuItem
                class="cursor-pointer gap-2 text-xs"
                @click="handleToggleFolderPin(folder)"
              >
                <PinOff v-if="folder.is_pinned" class="size-3.5" />
                <Pin v-else class="size-3.5" />
                {{ folder.is_pinned ? '取消置顶' : '置顶文件夹' }}
              </DropdownMenuItem>
              <DropdownMenuItem
                class="cursor-pointer gap-2 text-xs"
                :disabled="!canMoveFolder(folder.id, -1)"
                @click="moveFolderByOffset(folder.id, -1)"
              >
                <ArrowUp class="size-3.5" />
                上移
              </DropdownMenuItem>
              <DropdownMenuItem
                class="cursor-pointer gap-2 text-xs"
                :disabled="!canMoveFolder(folder.id, 1)"
                @click="moveFolderByOffset(folder.id, 1)"
              >
                <ArrowDown class="size-3.5" />
                下移
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                class="cursor-pointer gap-2 text-xs text-destructive focus:text-destructive"
                @click="openDeleteFolder(folder)"
              >
                <Trash2 class="size-3.5" />
                删除文件夹
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      <div class="collapse-grid" :data-open="isFolderExpanded(folder.id)">
        <div class="collapse-inner">
          <div class="space-y-0.5 pl-5">
            <SidebarConversationRow
              v-for="conv in displayedFolderConvs(folder.id)"
              :key="conv.id"
              :conv="conv"
              :active="route.path === '/' && chat.activeConversationId === conv.id"
              :folders="folders"
              :batch-mode="batchMode"
              :selected="selectedConvIds.includes(conv.id)"
              :editing="editingConvId === conv.id"
              :regenerating="regeneratingConvId === conv.id"
              @select="openConversation"
              @toggle-select="toggleSelectConv"
              @start-edit="startRenameConv"
              @commit-edit="commitRenameConv"
              @cancel-edit="cancelRenameConv"
              @toggle-pin="handleTogglePinConv"
              @regenerate-title="handleRegenerateTitle"
              @move="handleMoveConv"
              @archive="handleArchiveConv"
              @delete="requestDeleteConv"
              @drag-start="handleConvDragStart"
              @drag-end="clearDragState"
            />
            <button
              v-if="hiddenFolderConvCount(folder.id) > 0"
              type="button"
              class="w-full cursor-pointer rounded-lg px-2 py-1 text-left text-[11px] text-muted-foreground/80 hover:bg-accent/40 hover:text-foreground"
              @click="toggleFolderOverflow(folder.id)"
            >
              展开剩余 {{ hiddenFolderConvCount(folder.id) }} 条对话
            </button>
            <button
              v-else-if="
                expandedOverflow[folder.id] &&
                convsInFolder(folder.id).length > FOLDER_PREVIEW_LIMIT &&
                !normalizedFilter
              "
              type="button"
              class="w-full cursor-pointer rounded-lg px-2 py-1 text-left text-[11px] text-muted-foreground/80 hover:bg-accent/40 hover:text-foreground"
              @click="toggleFolderOverflow(folder.id)"
            >
              收起部分对话
            </button>
            <p
              v-if="!convsInFolder(folder.id).length && !normalizedFilter"
              class="px-2 py-1 text-[11px] text-muted-foreground/65"
            >
              拖入对话或点击 + 新建
            </p>
          </div>
        </div>
      </div>
    </div>

    <!-- Uncategorized Conversations with Time Buckets -->
    <div
      v-if="uncategorizedConvs.length || draggingConvId"
      class="space-y-0.5 rounded-lg pt-1 transition-all"
      :class="dropConvTarget === '__uncategorized' ? 'bg-accent/70 ring-1 ring-foreground/35' : ''"
      @dragover="handleUncatDragOver"
      @dragleave="handleUncatDragLeave"
      @drop="handleUncatDrop"
    >
      <button
        type="button"
        class="flex w-full cursor-pointer items-center justify-between rounded-lg px-2 py-1.5 text-[13px] text-foreground/80 transition-all duration-150 hover:bg-accent/60 active:scale-[0.99]"
        @click="toggleFolder('__uncategorized')"
      >
        <span class="flex min-w-0 items-center gap-1.5">
          <ChevronRight
            class="size-3 shrink-0 text-muted-foreground transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]"
            :class="isFolderExpanded('__uncategorized') ? 'rotate-90' : ''"
          />
          <Inbox class="size-3.5 shrink-0 text-muted-foreground" />
          <span class="truncate">未归类对话</span>
        </span>
        <span class="text-[10.5px] tabular-nums text-muted-foreground/80">
          {{ uncategorizedConvs.length }}
        </span>
      </button>

      <div class="collapse-grid" :data-open="isFolderExpanded('__uncategorized')">
        <div class="collapse-inner">
          <div class="space-y-2 pl-4">
            <div v-for="bucket in uncategorizedBuckets" :key="bucket.key" class="space-y-0.5">
              <p class="px-2 pt-0.5 text-[10px] font-medium text-muted-foreground/75">
                {{ bucket.label }}
              </p>
              <SidebarConversationRow
                v-for="conv in displayedBucketItems(bucket.key, bucket.items)"
                :key="conv.id"
                :conv="conv"
                :active="route.path === '/' && chat.activeConversationId === conv.id"
                :folders="folders"
                :batch-mode="batchMode"
                :selected="selectedConvIds.includes(conv.id)"
                :editing="editingConvId === conv.id"
                :regenerating="regeneratingConvId === conv.id"
                @select="openConversation"
                @toggle-select="toggleSelectConv"
                @start-edit="startRenameConv"
                @commit-edit="commitRenameConv"
                @cancel-edit="cancelRenameConv"
                @toggle-pin="handleTogglePinConv"
                @regenerate-title="handleRegenerateTitle"
                @move="handleMoveConv"
                @archive="handleArchiveConv"
                @delete="requestDeleteConv"
                @drag-start="handleConvDragStart"
                @drag-end="clearDragState"
              />
              <button
                v-if="bucket.key === 'older' && hiddenOlderCount(bucket.items) > 0"
                type="button"
                class="w-full cursor-pointer rounded-lg px-2 py-1 text-left text-[11px] text-muted-foreground/80 hover:bg-accent/40 hover:text-foreground"
                @click="toggleOlderOverflow"
              >
                展开剩余 {{ hiddenOlderCount(bucket.items) }} 条对话
              </button>
              <button
                v-else-if="
                  bucket.key === 'older' &&
                  expandedOverflow.__older &&
                  bucket.items.length > OLDER_PREVIEW_LIMIT &&
                  !normalizedFilter
                "
                type="button"
                class="w-full cursor-pointer rounded-lg px-2 py-1 text-left text-[11px] text-muted-foreground/80 hover:bg-accent/40 hover:text-foreground"
                @click="toggleOlderOverflow"
              >
                收起较早对话
              </button>
            </div>
            <p
              v-if="!uncategorizedConvs.length && draggingConvId"
              class="px-2 py-2 text-center text-[11px] text-muted-foreground"
            >
              松开以移出文件夹
            </p>
          </div>
        </div>
      </div>
    </div>

    <!-- Filter Empty State -->
    <div v-if="hasNoFilterMatches" class="px-2 py-3 text-center">
      <p class="text-[11px] text-muted-foreground">未找到匹配的文件夹或标题</p>
      <button
        type="button"
        class="mt-1 cursor-pointer text-[11px] font-medium text-foreground underline-offset-2 hover:underline"
        @click="handleCommandPaletteClick"
      >
        用 ⌘K 搜索历史消息正文
      </button>
    </div>

    <!-- Empty initial hint -->
    <p
      v-if="!folders.length && !uncategorizedConvs.length && !normalizedFilter"
      class="px-2 py-2 text-[11px] text-muted-foreground/70"
    >
      点击上方新建文件夹或开始对话
    </p>
  </div>

  <!-- Dialogs & Drawers -->
  <FolderFormDialog v-model:open="formDialogOpen" :folder="editingFolder" />
  <FolderDeleteDialog
    v-model:open="deleteFolderDialogOpen"
    :folder="deletingFolder"
    :all-folders="folders"
  />
  <ArchivedConversationsSheet v-model:open="archivedSheetOpen" :folders="folders" />

  <ConfirmDialog
    :open="Boolean(deleteConvTarget)"
    title="删除对话"
    :message="`确定删除对话「${deleteConvTarget?.title ?? ''}」吗？相关历史消息将被清空且无法恢复。`"
    confirm-text="确认删除"
    destructive
    :loading="deleteConvLoading"
    @confirm="confirmDeleteConv"
    @cancel="cancelDeleteConv"
  />

  <ConfirmDialog
    :open="batchDeleteConfirmOpen"
    title="批量删除对话"
    :message="`确定删除选中的 ${selectedConvIds.length} 个对话吗？相关历史消息将被清空且无法恢复。`"
    confirm-text="确认删除"
    destructive
    :loading="batchBusy"
    @confirm="confirmBatchDelete"
    @cancel="cancelBatchDelete"
  />
</template>
