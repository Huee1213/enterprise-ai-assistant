<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { FileText, Loader2, Search, Sparkles } from '@lucide/vue'
import { usePromptsQuery } from '@/queries/prompts'
import type { PromptTemplate } from '@/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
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

const open = defineModel<boolean>('open', { default: false })

const emit = defineEmits<{
  imported: [
    payload: {
      system_prompt: string
      model?: string
      temperature?: number
      prompt_name: string
      prompt_template_id: string
    },
  ]
}>()

const promptsQuery = usePromptsQuery(open)
const searchText = ref('')
const selectedId = ref<string | null>(null)
const syncModelConfig = ref(true)

const allPrompts = computed<PromptTemplate[]>(() => promptsQuery.data.value ?? [])

const filteredPrompts = computed<PromptTemplate[]>(() => {
  const q = searchText.value.trim().toLowerCase()
  if (!q) return allPrompts.value
  return allPrompts.value.filter(
    (p) =>
      p.name.toLowerCase().includes(q) ||
      (p.category || '').toLowerCase().includes(q) ||
      (p.description || '').toLowerCase().includes(q),
  )
})

const selectedPrompt = computed<PromptTemplate | null>(() => {
  if (!filteredPrompts.value.length) return null
  if (selectedId.value) {
    const found = filteredPrompts.value.find((p) => p.id === selectedId.value)
    if (found) return found
  }
  return filteredPrompts.value[0] ?? null
})

const hasModelParams = computed(() => {
  const cfg = selectedPrompt.value?.model_config
  return Boolean(
    cfg?.model?.trim() ||
    (typeof cfg?.temperature === 'number' && Number.isFinite(cfg.temperature)),
  )
})

watch(open, (isOpen) => {
  if (isOpen) {
    searchText.value = ''
    selectedId.value = null
    syncModelConfig.value = true
  }
})

watch(filteredPrompts, (list) => {
  if (list.length && (!selectedId.value || !list.some((p) => p.id === selectedId.value))) {
    selectedId.value = list[0].id
  }
})

function selectPrompt(id: string) {
  selectedId.value = id
}

function handleCancel() {
  open.value = false
}

function handleConfirm() {
  const prompt = selectedPrompt.value
  if (!prompt) return
  const payload: {
    system_prompt: string
    model?: string
    temperature?: number
    prompt_name: string
    prompt_template_id: string
  } = {
    system_prompt: prompt.system_message || '',
    prompt_name: prompt.name,
    prompt_template_id: prompt.id,
  }
  if (syncModelConfig.value && prompt.model_config) {
    if (prompt.model_config.model?.trim()) {
      payload.model = prompt.model_config.model.trim()
    }
    if (
      typeof prompt.model_config.temperature === 'number' &&
      Number.isFinite(prompt.model_config.temperature)
    ) {
      payload.temperature = Math.max(0, Math.min(2, prompt.model_config.temperature))
    }
  }
  emit('imported', payload)
  open.value = false
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="flex max-h-[86vh] flex-col gap-0 p-0 sm:max-w-2xl">
      <DialogHeader class="border-b border-border px-5 py-4">
        <DialogTitle class="flex items-center gap-2 text-sm font-semibold">
          <Sparkles class="size-4 text-muted-foreground" />
          从提示词库导入
        </DialogTitle>
        <DialogDescription class="text-xs">
          选择提示词工作台中的模板，将系统指令及可选模型参数同步到当前智能体草稿。
        </DialogDescription>
      </DialogHeader>

      <div class="grid min-h-[320px] flex-1 grid-cols-1 overflow-hidden sm:grid-cols-12">
        <!-- Left prompt selector -->
        <div class="flex flex-col border-b border-border sm:col-span-5 sm:border-r sm:border-b-0">
          <div class="border-b border-border/70 p-3">
            <div class="relative">
              <Search
                class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                v-model="searchText"
                placeholder="搜索模板名称或分类..."
                class="h-8 pl-8 text-xs"
              />
            </div>
          </div>

          <div class="max-h-56 flex-1 overflow-y-auto p-2 sm:max-h-[360px]">
            <div
              v-if="promptsQuery.isLoading.value && !allPrompts.length"
              class="flex items-center justify-center gap-2 py-10 text-xs text-muted-foreground"
            >
              <Loader2 class="size-3.5 animate-spin" />
              正在加载提示词模板...
            </div>
            <div
              v-else-if="!filteredPrompts.length"
              class="py-10 text-center text-xs text-muted-foreground"
            >
              暂无匹配的提示词模板
            </div>
            <button
              v-for="item in filteredPrompts"
              :key="item.id"
              type="button"
              class="mb-1 flex w-full cursor-pointer flex-col gap-1 rounded-xl border px-3 py-2 text-left transition-colors"
              :class="
                selectedPrompt?.id === item.id
                  ? 'border-foreground/35 bg-accent/70'
                  : 'border-transparent hover:bg-surface-subtle'
              "
              @click="selectPrompt(item.id)"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="truncate text-xs font-medium text-foreground">{{ item.name }}</span>
                <span
                  class="shrink-0 rounded-full bg-surface-pill px-1.5 py-0 font-mono text-[10px] text-muted-foreground"
                >
                  v{{ item.current_version }}
                </span>
              </div>
              <div class="flex items-center gap-1.5 text-[10.5px] text-muted-foreground">
                <span>{{ item.category || '通用' }}</span>
                <span v-if="item.model_config?.model" class="truncate font-mono">
                  · {{ item.model_config.model }}
                </span>
              </div>
            </button>
          </div>
        </div>

        <!-- Right preview pane -->
        <div class="flex flex-col justify-between overflow-hidden p-4 sm:col-span-7">
          <div v-if="selectedPrompt" class="flex min-h-0 flex-1 flex-col space-y-3">
            <div class="space-y-1">
              <div class="flex flex-wrap items-center gap-1.5">
                <FileText class="size-3.5 text-muted-foreground" />
                <span class="text-xs font-semibold text-foreground">
                  {{ selectedPrompt.name }}
                </span>
                <span
                  class="rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
                >
                  {{ selectedPrompt.status === 'published' ? '已发布' : '草稿' }}
                </span>
              </div>
              <p v-if="selectedPrompt.description" class="text-[11.5px] text-muted-foreground">
                {{ selectedPrompt.description }}
              </p>
            </div>

            <div
              class="min-h-[160px] flex-1 overflow-y-auto rounded-xl border border-border bg-surface-subtle p-3 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap text-foreground/90"
            >
              {{ selectedPrompt.system_message || '（该模板尚未填写系统指令）' }}
            </div>

            <div
              v-if="hasModelParams"
              class="flex items-start gap-2 rounded-xl border border-border/80 bg-background px-3 py-2.5"
            >
              <Checkbox id="sync-prompt-model-config" v-model="syncModelConfig" class="mt-0.5" />
              <Label for="sync-prompt-model-config" class="cursor-pointer space-y-0.5 text-xs">
                <span class="block font-medium text-foreground">同步导入模型与温度参数</span>
                <span class="block font-mono text-[10.5px] text-muted-foreground">
                  <template v-if="selectedPrompt.model_config?.model">
                    模型：{{ selectedPrompt.model_config.model }}
                  </template>
                  <template
                    v-if="
                      selectedPrompt.model_config?.model &&
                      typeof selectedPrompt.model_config?.temperature === 'number'
                    "
                  >
                    ·
                  </template>
                  <template v-if="typeof selectedPrompt.model_config?.temperature === 'number'">
                    温度：{{ selectedPrompt.model_config.temperature }}
                  </template>
                </span>
              </Label>
            </div>
          </div>

          <div v-else class="flex flex-1 items-center justify-center text-xs text-muted-foreground">
            请在左侧选择一个模板进行预览
          </div>
        </div>
      </div>

      <DialogFooter class="border-t border-border px-5 py-3">
        <Button variant="outline" size="sm" class="rounded-full text-xs" @click="handleCancel">
          取消
        </Button>
        <Button
          size="sm"
          class="rounded-full text-xs"
          :disabled="!selectedPrompt"
          @click="handleConfirm"
        >
          导入到草稿
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
