<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { FileText, Search, Sparkles } from '@lucide/vue'
import type { PromptTemplate } from '@/types'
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
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  open: boolean
  prompts: PromptTemplate[]
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  apply: [
    payload: {
      prompt: PromptTemplate
      text: string
      variables: Record<string, string>
      bindToConversation: boolean
    },
  ]
}>()

const search = ref('')
const selectedId = ref<string | null>(null)
const varValues = ref<Record<string, string>>({})

const filteredPrompts = computed(() => {
  const q = search.value.trim().toLowerCase()
  const active = props.prompts.filter((p) => p.status !== 'archived')
  if (!q) return active
  return active.filter(
    (p) =>
      p.name.toLowerCase().includes(q) ||
      (p.description || '').toLowerCase().includes(q) ||
      (p.category || '').toLowerCase().includes(q),
  )
})

const selectedPrompt = computed<PromptTemplate | null>(() => {
  if (!selectedId.value) return filteredPrompts.value[0] ?? null
  return (
    filteredPrompts.value.find((p) => p.id === selectedId.value) ?? filteredPrompts.value[0] ?? null
  )
})

const variableNames = computed<string[]>(() => {
  const p = selectedPrompt.value
  if (!p) return []
  const names = new Set<string>(p.variables ?? [])
  const templateText = `${p.user_template || ''}\n${p.system_message || ''}`
  const regex = /\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g
  let m: RegExpExecArray | null
  while ((m = regex.exec(templateText)) !== null) {
    if (m[1]) names.add(m[1])
  }
  return Array.from(names)
})

const renderedPreview = computed(() => {
  const p = selectedPrompt.value
  if (!p) return ''
  const base =
    (p.user_template || '').trim() ||
    (p.description || '').trim() ||
    (p.system_message || '').trim()
  return base.replace(/\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g, (_full, name: string) => {
    const val = (varValues.value[name] ?? '').trim()
    return val || `{{${name}}}`
  })
})

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) {
      search.value = ''
      selectedId.value = props.prompts.find((p) => p.status !== 'archived')?.id ?? null
    }
  },
)

watch(
  selectedPrompt,
  (p) => {
    if (!p) {
      varValues.value = {}
      return
    }
    const defaults: Record<string, string> = {}
    const saved = p.variable_values ?? {}
    for (const spec of p.variable_schema ?? []) {
      if (spec.name && spec.default) defaults[spec.name] = spec.default
    }
    for (const [k, v] of Object.entries(saved)) {
      if (v) defaults[k] = String(v)
    }
    varValues.value = defaults
  },
  { immediate: true },
)

function selectPrompt(id: string) {
  selectedId.value = id
}

function handleApply(bindToConversation: boolean) {
  const p = selectedPrompt.value
  if (!p) return
  emit('apply', {
    prompt: p,
    text: renderedPreview.value,
    variables: { ...varValues.value },
    bindToConversation,
  })
  emit('update:open', false)
}
</script>

<template>
  <Dialog :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent class="flex max-h-[82vh] flex-col gap-0 p-0 sm:max-w-2xl">
      <DialogHeader class="border-b border-border px-5 py-4">
        <DialogTitle class="flex items-center gap-2 text-sm font-semibold">
          <Sparkles class="size-4 text-muted-foreground" />
          快捷插入提示词模板
        </DialogTitle>
        <DialogDescription class="text-xs">
          从提示词库选择模板并填写变量，可直接填入输入框或绑定至当前对话系统指令。
        </DialogDescription>
      </DialogHeader>

      <div class="grid min-h-[340px] flex-1 grid-cols-1 overflow-hidden sm:grid-cols-12">
        <!-- Left List -->
        <div class="flex flex-col border-b border-border sm:col-span-5 sm:border-r sm:border-b-0">
          <div class="p-3 pb-2">
            <div class="relative">
              <Search class="absolute top-2 left-2.5 size-3.5 text-muted-foreground" />
              <Input v-model="search" placeholder="搜索模板..." class="h-7.5 pl-8 text-xs" />
            </div>
          </div>
          <div class="flex-1 space-y-1 overflow-y-auto px-2 pb-3">
            <div
              v-if="!filteredPrompts.length"
              class="px-3 py-8 text-center text-xs text-muted-foreground"
            >
              暂无匹配的提示词模板
            </div>
            <button
              v-for="p in filteredPrompts"
              :key="p.id"
              type="button"
              class="flex w-full cursor-pointer flex-col gap-1 rounded-xl px-3 py-2 text-left transition-colors"
              :class="
                selectedPrompt?.id === p.id
                  ? 'bg-accent text-foreground'
                  : 'text-foreground/85 hover:bg-surface-subtle'
              "
              @click="selectPrompt(p.id)"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="truncate text-xs font-medium">{{ p.name }}</span>
                <span
                  class="shrink-0 rounded-full bg-surface-pill px-1.5 py-0.5 text-[10px] text-muted-foreground"
                >
                  {{ p.category || '通用' }}
                </span>
              </div>
              <p class="line-clamp-1 text-[11px] text-muted-foreground">
                {{ p.description || p.system_message }}
              </p>
            </button>
          </div>
        </div>

        <!-- Right Variables & Preview -->
        <div class="flex flex-col space-y-3 overflow-y-auto p-4 sm:col-span-7">
          <template v-if="selectedPrompt">
            <div class="flex items-center gap-2">
              <FileText class="size-4 shrink-0 text-muted-foreground" />
              <span class="truncate text-sm font-semibold text-foreground">
                {{ selectedPrompt.name }}
              </span>
            </div>

            <div v-if="variableNames.length" class="space-y-2.5">
              <p class="text-[11px] font-medium text-muted-foreground">模板变量</p>
              <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <div v-for="name in variableNames" :key="name" class="space-y-1">
                  <Label class="font-mono text-[11px] text-muted-foreground">
                    {{ '{' + '{' + name + '}' + '}' }}
                  </Label>
                  <Input
                    v-model="varValues[name]"
                    :placeholder="`输入 ${name}`"
                    class="h-7.5 text-xs"
                  />
                </div>
              </div>
            </div>

            <div class="space-y-1.5">
              <p class="text-[11px] font-medium text-muted-foreground">填入预览</p>
              <Textarea
                :model-value="renderedPreview"
                readonly
                rows="6"
                class="text-xs leading-relaxed"
              />
            </div>
          </template>
          <div v-else class="flex flex-1 items-center justify-center text-xs text-muted-foreground">
            请从左侧选择一个模板
          </div>
        </div>
      </div>

      <DialogFooter class="gap-2 border-t border-border px-5 py-3 sm:gap-2">
        <Button
          variant="outline"
          size="sm"
          class="rounded-full text-xs"
          :disabled="!selectedPrompt"
          @click="handleApply(false)"
        >
          仅填入输入框
        </Button>
        <Button
          size="sm"
          class="rounded-full text-xs"
          :disabled="!selectedPrompt"
          @click="handleApply(true)"
        >
          绑定对话并填入
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
