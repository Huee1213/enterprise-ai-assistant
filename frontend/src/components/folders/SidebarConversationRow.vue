<script setup lang="ts">
import { nextTick, ref, useTemplateRef, watch } from 'vue'
import {
  Archive,
  FolderInput,
  Inbox,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Sparkles,
  Trash2,
} from '@lucide/vue'
import type { Conversation, ConversationFolder } from '@/types'
import { resolveFolderColorDot } from '@/components/folders/folderMeta'
import { Checkbox } from '@/components/ui/checkbox'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'

const props = defineProps<{
  conv: Conversation
  active: boolean
  folders: ConversationFolder[]
  batchMode: boolean
  selected: boolean
  editing: boolean
  regenerating: boolean
}>()

const emit = defineEmits<{
  select: [convId: string]
  toggleSelect: [convId: string]
  startEdit: [convId: string]
  commitEdit: [convId: string, title: string]
  cancelEdit: []
  togglePin: [convId: string]
  regenerateTitle: [convId: string]
  move: [convId: string, folderId: string | null]
  archive: [convId: string]
  delete: [convId: string]
  dragStart: [convId: string, event: DragEvent]
  dragEnd: []
}>()

const draftTitle = ref('')
const inputRef = useTemplateRef<HTMLInputElement>('inputRef')
let composing = false

watch(
  () => props.editing,
  async (val) => {
    if (val) {
      draftTitle.value = props.conv.title
      await nextTick()
      inputRef.value?.focus()
      inputRef.value?.select()
    }
  },
)

function handleRowClick() {
  if (props.editing) return
  if (props.batchMode) {
    emit('toggleSelect', props.conv.id)
    return
  }
  emit('select', props.conv.id)
}

function handleDoubleClick() {
  if (!props.batchMode) {
    emit('startEdit', props.conv.id)
  }
}

function handleCompositionStart() {
  composing = true
}

function handleCompositionEnd() {
  composing = false
}

function handleKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229 || composing) return
  if (event.key === 'Enter') {
    event.preventDefault()
    submitEdit()
  } else if (event.key === 'Escape') {
    event.preventDefault()
    emit('cancelEdit')
  }
}

function submitEdit() {
  const next = draftTitle.value.trim()
  if (!next || next === props.conv.title) {
    emit('cancelEdit')
    return
  }
  emit('commitEdit', props.conv.id, next)
}

function handleDragStart(event: DragEvent) {
  if (props.batchMode || props.editing) {
    event.preventDefault()
    return
  }
  emit('dragStart', props.conv.id, event)
}

function handleToggleCheck() {
  emit('toggleSelect', props.conv.id)
}

function handleStartEdit() {
  emit('startEdit', props.conv.id)
}

function handleTogglePin() {
  emit('togglePin', props.conv.id)
}

function handleRegenerate() {
  emit('regenerateTitle', props.conv.id)
}

function handleMove(folderId: string | null) {
  emit('move', props.conv.id, folderId)
}

function handleArchive() {
  emit('archive', props.conv.id)
}

function handleDelete() {
  emit('delete', props.conv.id)
}
</script>

<template>
  <div
    class="group/conv flex items-center gap-1 rounded-lg px-1.5 py-1 transition-all duration-150"
    :class="
      props.active && !props.batchMode
        ? 'bg-accent font-medium text-foreground'
        : 'text-muted-foreground hover:bg-accent/50 hover:text-foreground'
    "
    :draggable="!props.batchMode && !props.editing"
    @dragstart="handleDragStart"
    @dragend="emit('dragEnd')"
  >
    <Checkbox
      v-if="props.batchMode"
      :model-value="props.selected"
      class="mr-1 shrink-0"
      :aria-label="`选择对话 ${props.conv.title}`"
      @update:model-value="handleToggleCheck"
    />

    <input
      v-if="props.editing"
      ref="inputRef"
      v-model="draftTitle"
      type="text"
      maxlength="200"
      class="h-6 min-w-0 flex-1 rounded border border-foreground/40 bg-background px-1.5 text-[12.5px] font-normal text-foreground outline-none focus:ring-2 focus:ring-ring/20"
      @compositionstart="handleCompositionStart"
      @compositionend="handleCompositionEnd"
      @keydown="handleKeydown"
      @blur="submitEdit"
    />

    <button
      v-else
      type="button"
      class="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5 text-left text-[12.5px] active:scale-[0.99]"
      :title="props.conv.title"
      @click="handleRowClick"
      @dblclick="handleDoubleClick"
    >
      <Pin v-if="props.conv.is_pinned" class="size-2.5 shrink-0 text-muted-foreground" />
      <span class="truncate">{{ props.conv.title }}</span>
    </button>

    <DropdownMenu v-if="!props.batchMode && !props.editing">
      <DropdownMenuTrigger as-child>
        <button
          type="button"
          :aria-label="`管理对话 ${props.conv.title}`"
          class="flex size-5 shrink-0 cursor-pointer items-center justify-center rounded text-muted-foreground opacity-0 transition-all duration-150 group-hover/conv:opacity-100 hover:bg-background/80 hover:text-foreground data-[state=open]:opacity-100"
          :class="props.active ? 'opacity-70' : ''"
        >
          <MoreHorizontal class="size-3.5" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" side="right" class="w-44">
        <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleTogglePin">
          <PinOff v-if="props.conv.is_pinned" class="size-3.5" />
          <Pin v-else class="size-3.5" />
          {{ props.conv.is_pinned ? '取消置顶' : '置顶对话' }}
        </DropdownMenuItem>
        <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleStartEdit">
          <Pencil class="size-3.5" />
          重命名
        </DropdownMenuItem>
        <DropdownMenuItem
          class="cursor-pointer gap-2 text-xs"
          :disabled="props.regenerating"
          @click="handleRegenerate"
        >
          <Sparkles class="size-3.5" />
          AI 生成标题
        </DropdownMenuItem>
        <DropdownMenuSub>
          <DropdownMenuSubTrigger class="cursor-pointer gap-2 text-xs">
            <FolderInput class="size-3.5" />
            移动至文件夹
          </DropdownMenuSubTrigger>
          <DropdownMenuSubContent class="max-h-56 w-44 overflow-y-auto">
            <DropdownMenuItem
              class="cursor-pointer gap-2 text-xs"
              :disabled="!props.conv.folder_id"
              @click="handleMove(null)"
            >
              <Inbox class="size-3.5 text-muted-foreground" />
              <span class="truncate">未归类对话</span>
            </DropdownMenuItem>
            <DropdownMenuSeparator v-if="props.folders.length" />
            <DropdownMenuItem
              v-for="f in props.folders"
              :key="f.id"
              class="cursor-pointer gap-2 text-xs"
              :disabled="props.conv.folder_id === f.id"
              @click="handleMove(f.id)"
            >
              <span
                class="size-1.5 shrink-0 rounded-full"
                :class="resolveFolderColorDot(f.color)"
              />
              <span class="truncate">{{ f.name }}</span>
            </DropdownMenuItem>
          </DropdownMenuSubContent>
        </DropdownMenuSub>
        <DropdownMenuSeparator />
        <DropdownMenuItem class="cursor-pointer gap-2 text-xs" @click="handleArchive">
          <Archive class="size-3.5" />
          归档对话
        </DropdownMenuItem>
        <DropdownMenuItem
          class="cursor-pointer gap-2 text-xs text-destructive focus:text-destructive"
          @click="handleDelete"
        >
          <Trash2 class="size-3.5" />
          删除对话
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  </div>
</template>
