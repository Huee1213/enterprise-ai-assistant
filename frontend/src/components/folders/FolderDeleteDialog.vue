<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { AlertTriangle, FolderInput, Inbox, Loader2, Trash2 } from '@lucide/vue'
import { deleteFolder } from '@/api/folders'
import { useInvalidateFolders } from '@/queries/folders'
import { useChatStore } from '@/stores/chat'
import type { ConversationFolder, FolderDeleteMode } from '@/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  folder: ConversationFolder | null
  allFolders: ConversationFolder[]
}>()

const emit = defineEmits<{
  deleted: [payload: { folderId: string; mode: FolderDeleteMode; targetFolderId: string | null }]
}>()

const chat = useChatStore()
const invalidateFolders = useInvalidateFolders()

const mode = ref<FolderDeleteMode>('uncategorize')
const targetFolderId = ref('')
const deleting = ref(false)

const otherFolders = computed(() =>
  props.folder ? props.allFolders.filter((f) => f.id !== props.folder?.id) : [],
)
const activeCount = computed(() => {
  if (!props.folder) return 0
  const localCount = chat.conversations.filter((c) => c.folder_id === props.folder?.id).length
  return Math.max(localCount, props.folder.conversation_count ?? 0)
})
const archivedCount = computed(() => props.folder?.archived_count ?? 0)
const totalCount = computed(() => activeCount.value + archivedCount.value)
const canConfirm = computed(
  () => !deleting.value && (mode.value !== 'move_to_folder' || Boolean(targetFolderId.value)),
)

watch(open, (val) => {
  if (val) {
    mode.value = 'uncategorize'
    targetFolderId.value = otherFolders.value[0]?.id ?? ''
  }
})

function setMode(next: FolderDeleteMode) {
  if (next === 'move_to_folder' && !otherFolders.value.length) return
  mode.value = next
}

function handleCancel() {
  if (!deleting.value) {
    open.value = false
  }
}

async function handleConfirm() {
  const folder = props.folder
  if (!folder || !canConfirm.value) return
  deleting.value = true
  try {
    const resolvedTarget = mode.value === 'move_to_folder' ? targetFolderId.value || null : null
    await deleteFolder(folder.id, {
      mode: mode.value,
      target_folder_id: resolvedTarget,
    })
    chat.applyFolderDeletionLocally(folder.id, mode.value, resolvedTarget)
    await invalidateFolders()
    toast.success(`已删除文件夹「${folder.name}」`)
    emit('deleted', {
      folderId: folder.id,
      mode: mode.value,
      targetFolderId: resolvedTarget,
    })
    open.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除文件夹失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-sm">
      <DialogHeader>
        <DialogTitle class="flex items-center gap-2 text-sm font-semibold text-destructive">
          <AlertTriangle class="size-4" />
          删除文件夹
        </DialogTitle>
        <DialogDescription class="text-xs leading-relaxed">
          <template v-if="folder && totalCount > 0">
            「<span class="font-medium text-foreground">{{ folder.name }}</span
            >」当前包含
            <span class="font-medium tabular-nums text-foreground">{{ totalCount }}</span> 个对话
            <span v-if="archivedCount > 0" class="tabular-nums">
              （含 {{ archivedCount }} 个已归档）
            </span>
            ，请选择如何处理这些对话：
          </template>
          <template v-else-if="folder">
            确定删除空文件夹「<span class="font-medium text-foreground">{{ folder.name }}</span
            >」吗？此操作不可撤销。
          </template>
        </DialogDescription>
      </DialogHeader>

      <div v-if="totalCount > 0" class="space-y-2 py-1">
        <button
          type="button"
          class="flex w-full cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-left transition-all duration-150"
          :class="
            mode === 'uncategorize'
              ? 'border-foreground bg-accent/60'
              : 'border-border hover:bg-surface-subtle'
          "
          @click="setMode('uncategorize')"
        >
          <Inbox class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          <div class="min-w-0">
            <p class="text-xs font-medium text-foreground">移至未归类对话</p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">保留全部历史对话，仅移除分组。</p>
          </div>
        </button>

        <div
          class="rounded-xl border transition-all duration-150"
          :class="
            mode === 'move_to_folder'
              ? 'border-foreground bg-accent/60'
              : otherFolders.length
                ? 'border-border hover:bg-surface-subtle'
                : 'border-border/60 opacity-50'
          "
        >
          <button
            type="button"
            class="flex w-full items-start gap-2.5 p-3 text-left"
            :class="otherFolders.length ? 'cursor-pointer' : 'cursor-not-allowed'"
            :disabled="!otherFolders.length"
            @click="setMode('move_to_folder')"
          >
            <FolderInput class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div class="min-w-0">
              <p class="text-xs font-medium text-foreground">迁移至其他文件夹</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">
                {{
                  otherFolders.length
                    ? '将关联对话批量移入指定目标文件夹。'
                    : '暂无其他可用目标文件夹。'
                }}
              </p>
            </div>
          </button>
          <div v-if="mode === 'move_to_folder' && otherFolders.length" class="px-3 pb-3 pl-9">
            <Select v-model="targetFolderId">
              <SelectTrigger class="h-8 bg-background text-xs">
                <SelectValue placeholder="选择目标文件夹" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="f in otherFolders" :key="f.id" :value="f.id" class="text-xs">
                  {{ f.name }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <button
          type="button"
          class="flex w-full cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-left transition-all duration-150"
          :class="
            mode === 'delete_conversations'
              ? 'border-destructive/60 bg-destructive/5'
              : 'border-border hover:bg-surface-subtle'
          "
          @click="setMode('delete_conversations')"
        >
          <Trash2
            class="mt-0.5 size-4 shrink-0"
            :class="mode === 'delete_conversations' ? 'text-destructive' : 'text-muted-foreground'"
          />
          <div class="min-w-0">
            <p
              class="text-xs font-medium"
              :class="mode === 'delete_conversations' ? 'text-destructive' : 'text-foreground'"
            >
              连同对话一并删除
            </p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">
              彻底清除该组内对话与消息（已保存的画布文档将保留）。
            </p>
          </div>
        </button>
      </div>

      <div class="flex justify-end gap-2 pt-2">
        <Button variant="outline" size="sm" :disabled="deleting" @click="handleCancel">取消</Button>
        <Button
          size="sm"
          variant="destructive"
          class="rounded-full"
          :disabled="!canConfirm"
          @click="handleConfirm"
        >
          <Loader2 v-if="deleting" class="mr-1.5 size-3.5 animate-spin" />
          {{ mode === 'delete_conversations' && totalCount > 0 ? '确认彻底删除' : '确认删除' }}
        </Button>
      </div>
    </DialogContent>
  </Dialog>
</template>
