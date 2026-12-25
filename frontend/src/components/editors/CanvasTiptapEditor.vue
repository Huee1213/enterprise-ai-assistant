<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue'
import { useEditor, EditorContent } from '@tiptap/vue-3'
import StarterKit from '@tiptap/starter-kit'
import { TableKit } from '@tiptap/extension-table'
import { Placeholder } from '@tiptap/extensions'
import {
  Bold,
  Heading1,
  Heading2,
  Heading3,
  Italic,
  List,
  ListOrdered,
  Quote,
  Redo2,
  Table2,
  Trash2,
  Undo2,
} from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface Props {
  modelValue: string
  placeholder?: string
  showToolbar?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  placeholder: '在此直接编辑文档内容、列表或行动项表格...',
  showToolbar: true,
})

const emit = defineEmits<{
  'update:modelValue': [html: string]
}>()

const editor = useEditor({
  content: props.modelValue,
  extensions: [
    StarterKit,
    TableKit.configure({
      table: { resizable: false },
    }),
    Placeholder.configure({
      placeholder: props.placeholder,
    }),
  ],
  onUpdate({ editor: instance }) {
    emit('update:modelValue', instance.getHTML())
  },
})

watch(
  () => props.modelValue,
  (nextHtml) => {
    const instance = editor.value
    if (!instance) return
    if (instance.getHTML() !== nextHtml) {
      instance.commands.setContent(nextHtml, { emitUpdate: false })
    }
  },
)

function toggleHeading(level: 1 | 2 | 3) {
  editor.value?.chain().focus().toggleHeading({ level }).run()
}

function toggleBold() {
  editor.value?.chain().focus().toggleBold().run()
}

function toggleItalic() {
  editor.value?.chain().focus().toggleItalic().run()
}

function toggleBulletList() {
  editor.value?.chain().focus().toggleBulletList().run()
}

function toggleOrderedList() {
  editor.value?.chain().focus().toggleOrderedList().run()
}

function toggleBlockquote() {
  editor.value?.chain().focus().toggleBlockquote().run()
}

function insertTable() {
  editor.value?.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()
}

function deleteTable() {
  editor.value?.chain().focus().deleteTable().run()
}

function undo() {
  editor.value?.chain().focus().undo().run()
}

function redo() {
  editor.value?.chain().focus().redo().run()
}

onBeforeUnmount(() => {
  editor.value?.destroy()
})
</script>

<template>
  <div class="flex flex-col">
    <div
      v-if="props.showToolbar && editor"
      class="sticky top-0 z-10 mb-5 flex flex-wrap items-center gap-0.5 border-b border-border/70 bg-card/95 pb-2.5 backdrop-blur-sm"
    >
      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            :class="
              editor.isActive('heading', { level: 1 })
                ? 'bg-accent text-foreground'
                : 'text-muted-foreground'
            "
            aria-label="一级标题"
            @click="toggleHeading(1)"
          >
            <Heading1 class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">一级标题</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            :class="
              editor.isActive('heading', { level: 2 })
                ? 'bg-accent text-foreground'
                : 'text-muted-foreground'
            "
            aria-label="二级标题"
            @click="toggleHeading(2)"
          >
            <Heading2 class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">二级标题</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            :class="
              editor.isActive('heading', { level: 3 })
                ? 'bg-accent text-foreground'
                : 'text-muted-foreground'
            "
            aria-label="三级标题"
            @click="toggleHeading(3)"
          >
            <Heading3 class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">三级标题</TooltipContent>
      </Tooltip>

      <div class="mx-1 h-3.5 w-px bg-border" aria-hidden="true" />

      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            :class="editor.isActive('bold') ? 'bg-accent text-foreground' : 'text-muted-foreground'"
            aria-label="加粗"
            @click="toggleBold"
          >
            <Bold class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">加粗</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            :class="
              editor.isActive('italic') ? 'bg-accent text-foreground' : 'text-muted-foreground'
            "
            aria-label="斜体"
            @click="toggleItalic"
          >
            <Italic class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">斜体</TooltipContent>
      </Tooltip>

      <div class="mx-1 h-3.5 w-px bg-border" aria-hidden="true" />

      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            :class="
              editor.isActive('bulletList') ? 'bg-accent text-foreground' : 'text-muted-foreground'
            "
            aria-label="无序列表"
            @click="toggleBulletList"
          >
            <List class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">无序列表</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            :class="
              editor.isActive('orderedList') ? 'bg-accent text-foreground' : 'text-muted-foreground'
            "
            aria-label="有序列表"
            @click="toggleOrderedList"
          >
            <ListOrdered class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">有序列表</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            :class="
              editor.isActive('blockquote') ? 'bg-accent text-foreground' : 'text-muted-foreground'
            "
            aria-label="引用块"
            @click="toggleBlockquote"
          >
            <Quote class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">引用块</TooltipContent>
      </Tooltip>

      <div class="mx-1 h-3.5 w-px bg-border" aria-hidden="true" />

      <Tooltip>
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            class="text-muted-foreground"
            aria-label="插入表格"
            @click="insertTable"
          >
            <Table2 class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">插入 3×3 表格</TooltipContent>
      </Tooltip>
      <Tooltip v-if="editor.isActive('table')">
        <TooltipTrigger as-child>
          <Button
            variant="ghost"
            size="icon-xs"
            class="text-destructive hover:text-destructive"
            aria-label="删除表格"
            @click="deleteTable"
          >
            <Trash2 class="size-3.5" />
          </Button>
        </TooltipTrigger>
        <TooltipContent side="bottom">删除当前表格</TooltipContent>
      </Tooltip>

      <div class="ml-auto flex items-center gap-0.5">
        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              class="text-muted-foreground"
              :disabled="!editor.can().undo()"
              aria-label="撤销"
              @click="undo"
            >
              <Undo2 class="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">撤销</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger as-child>
            <Button
              variant="ghost"
              size="icon-xs"
              class="text-muted-foreground"
              :disabled="!editor.can().redo()"
              aria-label="重做"
              @click="redo"
            >
              <Redo2 class="size-3.5" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">重做</TooltipContent>
        </Tooltip>
      </div>
    </div>

    <EditorContent :editor="editor" class="tiptap-canvas" />
  </div>
</template>
