<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Loader2, RefreshCw, Trash2 } from '@lucide/vue'
import type { ModelItem } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'

interface Props {
  modelValue: string
  models: ModelItem[]
  loading?: boolean
  isLocal?: boolean
  placeholder?: string
  deletingModelId?: string | null
}

const props = withDefaults(defineProps<Props>(), {
  loading: false,
  isLocal: false,
  placeholder: 'gpt-4o-mini',
  deletingModelId: null,
})

const emit = defineEmits<{
  'update:modelValue': [value: string]
  refresh: []
  deleteLocal: [model: ModelItem]
}>()

const open = ref(false)
const searchText = ref('')
const confirmDeleteTarget = ref<ModelItem | null>(null)

watch(
  () => props.modelValue,
  (v) => {
    searchText.value = props.isLocal ? String(v || '').replace(/^local\//, '') : String(v || '')
  },
  { immediate: true },
)

const filteredModels = computed(() => {
  const q = searchText.value
    .toLowerCase()
    .replace(/^local\//, '')
    .trim()
  if (!q) return props.models
  return props.models.filter(
    (m) =>
      m.name.toLowerCase().includes(q) ||
      m.id.toLowerCase().includes(q) ||
      (m.description || '').toLowerCase().includes(q),
  )
})

function onInput(val: string | number) {
  const str = String(val)
  searchText.value = str
  emit('update:modelValue', props.isLocal ? `local/${str.replace(/^local\//, '')}` : str)
  open.value = true
}

function selectModel(m: ModelItem) {
  emit('update:modelValue', m.id)
  searchText.value = m.name
  open.value = false
}

function onFocus() {
  if (props.isLocal && props.models.length === 0) {
    emit('refresh')
  }
  if (props.models.length > 0 || props.isLocal) {
    open.value = true
  }
}

function executeDeleteLocal() {
  const target = confirmDeleteTarget.value
  confirmDeleteTarget.value = null
  if (target) emit('deleteLocal', target)
}
</script>

<template>
  <div class="flex items-center gap-1.5">
    <Popover v-model:open="open">
      <PopoverAnchor as-child>
        <div class="relative min-w-0 flex-1">
          <Input
            :model-value="searchText"
            :title="props.modelValue"
            :placeholder="props.placeholder"
            class="h-8 text-xs"
            @update:model-value="onInput"
            @focus="onFocus"
          />
        </div>
      </PopoverAnchor>

      <PopoverContent
        align="start"
        :side-offset="4"
        class="w-[var(--reka-popover-trigger-width)] min-w-64 max-h-60 overflow-y-auto p-1"
        @open-auto-focus.prevent
      >
        <div
          v-if="props.loading"
          class="flex items-center justify-center py-4 text-xs text-muted-foreground gap-2"
        >
          <Loader2 class="size-3.5 animate-spin" />
          获取模型列表...
        </div>
        <p
          v-else-if="filteredModels.length === 0"
          class="py-4 text-center text-xs text-muted-foreground"
        >
          {{ props.models.length === 0 ? '暂无可选模型' : '无匹配模型' }}
        </p>
        <template v-else>
          <div
            v-for="m in filteredModels"
            :key="m.id"
            role="button"
            tabindex="0"
            class="flex cursor-pointer items-center justify-between gap-2 rounded-md px-2.5 py-2 text-xs transition-colors hover:bg-muted"
            :class="props.modelValue === m.id ? 'bg-primary/5 font-medium' : ''"
            @click="selectModel(m)"
            @keydown.enter="selectModel(m)"
          >
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <span class="truncate">{{ m.name }}</span>
                <Badge
                  v-if="props.isLocal && m.cached"
                  variant="outline"
                  class="border-green-500/40 bg-green-500/10 px-1 py-0 text-[9px] text-green-600 dark:text-green-400"
                >
                  已就绪
                </Badge>
              </div>
              <p v-if="props.isLocal" class="mt-0.5 truncate text-[10px] text-muted-foreground/70">
                <span v-if="m.dim">{{ m.dim }} 维</span>
                <span v-if="m.size_gb"> · {{ m.size_gb }} GB</span>
                <span v-if="m.description"> · {{ m.description }}</span>
              </p>
              <p v-else class="truncate font-mono text-[10px] text-muted-foreground/70">
                {{ m.id }}
              </p>
            </div>

            <Button
              v-if="props.isLocal && m.cached"
              type="button"
              variant="ghost"
              size="icon-xs"
              class="shrink-0 text-destructive hover:bg-destructive/10 hover:text-destructive"
              :disabled="props.deletingModelId === m.id"
              :title="`删除已下载的模型 ${m.name}`"
              @click.stop="confirmDeleteTarget = m"
            >
              <Loader2 v-if="props.deletingModelId === m.id" class="size-3 animate-spin" />
              <Trash2 v-else class="size-3" />
            </Button>
          </div>
        </template>
      </PopoverContent>
    </Popover>

    <Button
      type="button"
      variant="ghost"
      size="icon-sm"
      class="shrink-0"
      :disabled="props.loading"
      :title="props.loading ? '获取中...' : '刷新模型列表'"
      @click="emit('refresh')"
    >
      <RefreshCw class="size-3.5" :class="props.loading ? 'animate-spin' : ''" />
    </Button>

    <ConfirmDialog
      v-if="confirmDeleteTarget"
      title="删除本地模型缓存"
      :message="`确定删除本地缓存模型「${confirmDeleteTarget.name}」？删除后如需使用需重新下载并重建索引。`"
      destructive
      @confirm="executeDeleteLocal"
      @cancel="confirmDeleteTarget = null"
    />
  </div>
</template>
