<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue'
import { ArrowUp, BookOpen, Database, Sparkles, Square } from '@lucide/vue'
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
  agentMode: undefined,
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
const isFocused = ref(false)
const textareaRef = useTemplateRef<HTMLTextAreaElement>('textareaRef')

const kbButtonLabel = computed(() => {
  if (!props.selectedKbIds.length) return '全部知识库'
  return `知识库 (${props.selectedKbIds.length})`
})

function adjustHeight() {
  const el = textareaRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 200)}px`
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
  // Guard against IME composition (e.g. pressing Enter to confirm Chinese pinyin candidates)
  if (event.isComposing || event.keyCode === 229) return
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    void handleSubmit()
  }
}
</script>

<template>
  <div
    class="bg-gradient-to-t from-background via-background/95 to-transparent px-3 pt-2 pb-3 sm:px-4 sm:pb-4"
  >
    <div class="mx-auto max-w-3xl">
      <div
        class="relative rounded-2xl border bg-card/95 px-3.5 pt-2.5 pb-2 shadow-sm transition-all duration-200"
        :class="
          props.isStreaming
            ? 'border-primary/40 shadow-xs'
            : isFocused
              ? 'border-primary/60 shadow-md ring-2 ring-primary/15'
              : 'border-input hover:border-border/80'
        "
      >
        <textarea
          ref="textareaRef"
          v-model="input"
          rows="1"
          placeholder="输入你的问题..."
          :disabled="props.disabled || props.isStreaming"
          class="min-h-[42px] max-h-[200px] w-full resize-none bg-transparent px-1 py-1 text-sm leading-relaxed text-foreground placeholder:text-muted-foreground/75 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
          @keydown="handleKeydown"
          @input="adjustHeight"
          @focus="isFocused = true"
          @blur="isFocused = false"
        />

        <div class="mt-1.5 flex items-center justify-between gap-2">
          <div class="flex min-w-0 flex-wrap items-center gap-2">
            <button
              v-if="props.agentMode !== undefined"
              type="button"
              class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors"
              :class="
                props.agentMode
                  ? 'bg-primary/10 text-primary hover:bg-primary/15'
                  : 'bg-muted/70 text-muted-foreground hover:bg-muted hover:text-foreground'
              "
              :title="props.agentMode ? '点击切换为纯 RAG 模式' : '点击切换为 Agent 模式'"
              @click="emit('toggleAgentMode')"
            >
              <Sparkles v-if="props.agentMode" class="size-3.5 shrink-0" />
              <BookOpen v-else class="size-3.5 shrink-0" />
              <span>{{ props.agentMode ? 'Agent 模式' : '纯 RAG 模式' }}</span>
            </button>

            <Popover v-if="props.knowledgeBases.length > 0">
              <PopoverTrigger as-child>
                <button
                  type="button"
                  class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors"
                  :class="
                    props.selectedKbIds.length > 0
                      ? 'bg-primary/10 text-primary hover:bg-primary/15'
                      : 'bg-muted/70 text-muted-foreground hover:bg-muted hover:text-foreground'
                  "
                  title="选择检索知识库范围"
                >
                  <Database class="size-3.5 shrink-0" />
                  <span>{{ kbButtonLabel }}</span>
                </button>
              </PopoverTrigger>
              <PopoverContent align="start" class="w-64 p-2 space-y-1">
                <div class="flex items-center justify-between px-2 py-1">
                  <span class="text-xs font-medium text-foreground">知识库范围</span>
                  <button
                    v-if="props.selectedKbIds.length > 0"
                    type="button"
                    class="cursor-pointer text-[11px] text-primary hover:underline"
                    @click="emit('clearKbs')"
                  >
                    全部
                  </button>
                </div>
                <div class="max-h-56 overflow-y-auto space-y-0.5">
                  <label
                    v-for="kb in props.knowledgeBases"
                    :key="kb.id"
                    class="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs transition-colors hover:bg-accent"
                  >
                    <Checkbox
                      :model-value="props.selectedKbIds.includes(kb.id)"
                      @update:model-value="emit('toggleKb', kb.id)"
                    />
                    <span class="min-w-0 flex-1 truncate text-foreground">{{ kb.name }}</span>
                    <span class="shrink-0 text-[10px] tabular-nums text-muted-foreground">
                      {{ kb.doc_count }}
                    </span>
                  </label>
                </div>
                <p class="px-2 pt-1 text-[10px] text-muted-foreground">
                  不勾选时默认检索全部有权限的知识库
                </p>
              </PopoverContent>
            </Popover>

            <span class="hidden text-[11px] text-muted-foreground/60 sm:inline">
              Enter 发送 · Shift+Enter 换行
            </span>
          </div>

          <Button
            v-if="props.isStreaming"
            type="button"
            variant="destructive"
            size="icon"
            class="size-9 shrink-0 rounded-xl"
            title="停止响应"
            aria-label="停止响应"
            @click="emit('stop')"
          >
            <Square class="size-4 fill-current" />
          </Button>

          <Button
            v-else
            type="button"
            size="icon"
            class="size-9 shrink-0 rounded-xl"
            :disabled="props.disabled || !input.trim()"
            title="发送"
            aria-label="发送消息"
            @click="handleSubmit"
          >
            <ArrowUp class="size-4" />
          </Button>
        </div>
      </div>
      <p class="mt-2 text-center text-[11px] text-muted-foreground/55">
        内容由 AI 生成，重要信息请核对企业原始文档
      </p>
    </div>
  </div>
</template>
