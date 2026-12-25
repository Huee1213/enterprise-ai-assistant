<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue'
import { ArrowUp, Database, Sparkles, Square } from '@lucide/vue'
import type { KnowledgeBase } from '@/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

interface Props {
  disabled?: boolean
  isStreaming?: boolean
  agentMode?: boolean
  knowledgeBases?: KnowledgeBase[]
  selectedKbIds?: string[]
}

const props = withDefaults(defineProps<Props>(), {
  disabled: false,
  isStreaming: false,
  agentMode: true,
  knowledgeBases: () => [],
  selectedKbIds: () => [],
})

const emit = defineEmits<{
  send: [message: string]
  stop: []
  toggleAgentMode: []
  toggleKb: [kbId: string]
  clearKbs: []
}>()

const input = ref('')
const textareaRef = useTemplateRef<HTMLTextAreaElement>('textareaRef')

const kbButtonLabel = computed(() => {
  if (!props.selectedKbIds.length) {
    return props.knowledgeBases.length > 0
      ? `全部知识库 (${props.knowledgeBases.length})`
      : '全部知识库'
  }
  return `已选知识库 (${props.selectedKbIds.length})`
})

function adjustHeight() {
  const el = textareaRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 180)}px`
}

async function handleSubmit() {
  const text = input.value.trim()
  if (!text || props.disabled || props.isStreaming) return
  emit('send', text)
  input.value = ''
  await nextTick()
  adjustHeight()
}

function handleKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    void handleSubmit()
  }
}

function handleToggleKb(kbId: string) {
  emit('toggleKb', kbId)
}
</script>

<template>
  <div class="shrink-0 px-5 pt-2 pb-4">
    <div class="mx-auto max-w-2xl rounded-2xl border border-border bg-surface-pill p-2.5 shadow-xs">
      <textarea
        ref="textareaRef"
        v-model="input"
        rows="2"
        placeholder="你想了解或起草什么企业内容？"
        :disabled="props.disabled || props.isStreaming"
        class="max-h-[180px] w-full resize-none bg-transparent px-1.5 text-[13.5px] leading-relaxed text-foreground placeholder:text-muted-foreground focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
        @keydown="handleKeydown"
        @input="adjustHeight"
      />
      <div class="mt-1.5 flex items-center justify-between gap-2">
        <div class="flex min-w-0 flex-wrap items-center gap-1.5">
          <Button
            variant="outline"
            size="xs"
            class="h-7 gap-1 rounded-full bg-background px-2.5 text-[11.5px]"
            @click="emit('toggleAgentMode')"
          >
            <Sparkles class="size-3" />
            {{ props.agentMode ? 'Agent 模式' : '纯 RAG 模式' }}
          </Button>

          <Popover v-if="props.knowledgeBases.length > 0">
            <PopoverTrigger as-child>
              <button
                type="button"
                class="inline-flex h-7 cursor-pointer items-center gap-1 rounded-full px-2.5 text-[11.5px] text-muted-foreground transition-colors hover:bg-background/70 hover:text-foreground"
                title="选择检索知识库范围"
              >
                <Database class="size-3 shrink-0" />
                <span>{{ kbButtonLabel }}</span>
              </button>
            </PopoverTrigger>
            <PopoverContent align="start" class="w-64 space-y-1 p-2">
              <div class="flex items-center justify-between px-2 py-1">
                <span class="text-xs font-medium text-foreground">知识库范围</span>
                <button
                  v-if="props.selectedKbIds.length > 0"
                  type="button"
                  class="cursor-pointer text-[11px] text-foreground underline underline-offset-2"
                  @click="emit('clearKbs')"
                >
                  全部
                </button>
              </div>
              <div class="max-h-56 space-y-0.5 overflow-y-auto">
                <label
                  v-for="kb in props.knowledgeBases"
                  :key="kb.id"
                  class="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs transition-colors hover:bg-accent"
                >
                  <Checkbox
                    :model-value="props.selectedKbIds.includes(kb.id)"
                    @update:model-value="handleToggleKb(kb.id)"
                  />
                  <span class="min-w-0 flex-1 truncate text-foreground">{{ kb.name }}</span>
                  <span class="shrink-0 text-[10px] tabular-nums text-muted-foreground">
                    {{ kb.doc_count }}
                  </span>
                </label>
              </div>
            </PopoverContent>
          </Popover>
          <span
            v-else
            class="inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-[11.5px] text-muted-foreground"
          >
            <Database class="size-3" />
            {{ kbButtonLabel }}
          </span>
        </div>

        <Button
          v-if="props.isStreaming"
          type="button"
          variant="destructive"
          size="icon-sm"
          class="shrink-0 rounded-full"
          title="停止响应"
          aria-label="停止响应"
          @click="emit('stop')"
        >
          <Square class="size-3.5 fill-current" />
        </Button>

        <Button
          v-else
          type="button"
          size="icon-sm"
          class="shrink-0 rounded-full"
          :disabled="props.disabled || !input.trim()"
          title="发送"
          aria-label="发送消息"
          @click="handleSubmit"
        >
          <ArrowUp class="size-4" />
        </Button>
      </div>
    </div>
    <p class="mt-2 text-center text-[10.5px] text-muted-foreground">
      内容由 AI 生成，重要信息请核对企业原始文档引用
    </p>
  </div>
</template>
