<script setup lang="ts">
import { nextTick, ref, useTemplateRef } from 'vue'
import { Eye, EyeOff } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

interface Props {
  modelValue: string
  placeholder?: string
}

const props = withDefaults(defineProps<Props>(), {
  placeholder: 'sk-...',
})

const emit = defineEmits<{
  'update:modelValue': [value: string]
}>()

const editing = ref(false)
const visible = ref(false)
const original = ref('')
const inputRef = useTemplateRef<InstanceType<typeof Input>>('inputRef')

function startEdit() {
  original.value = props.modelValue
  editing.value = true
  visible.value = false
  void nextTick(() => {
    const el = inputRef.value?.$el as HTMLInputElement | undefined
    el?.focus()
  })
}

function handleBlur() {
  if (!props.modelValue.trim() || props.modelValue === original.value) {
    emit('update:modelValue', original.value)
    editing.value = false
    visible.value = false
  }
}

const isMaskedValue = () => !props.modelValue || props.modelValue.includes('•')
</script>

<template>
  <div class="flex items-center gap-1.5">
    <div class="relative min-w-0 flex-1">
      <Input
        v-if="editing || !isMaskedValue()"
        ref="inputRef"
        :model-value="props.modelValue"
        :type="visible ? 'text' : 'password'"
        :placeholder="props.placeholder"
        class="h-8 pr-8 text-xs font-mono"
        @update:model-value="(v) => emit('update:modelValue', String(v))"
        @blur="handleBlur"
      />
      <button
        v-else
        type="button"
        class="flex h-8 w-full cursor-pointer items-center truncate rounded-md border border-border bg-muted/40 px-3 text-left text-xs font-mono text-muted-foreground transition-colors hover:bg-muted/60"
        title="点击修改 API Key"
        @click="startEdit"
      >
        {{ props.modelValue || '未配置' }}
      </button>

      <!-- @mousedown.prevent stops blur from closing edit mode before click fires -->
      <button
        v-if="editing || !isMaskedValue()"
        type="button"
        class="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
        tabindex="-1"
        :aria-label="visible ? '隐藏密钥' : '显示密钥'"
        @mousedown.prevent
        @click="visible = !visible"
      >
        <EyeOff v-if="visible" class="size-3.5" />
        <Eye v-else class="size-3.5" />
      </button>
    </div>

    <Button
      v-if="!editing && props.modelValue && props.modelValue.includes('•')"
      type="button"
      variant="ghost"
      size="xs"
      class="shrink-0 text-xs text-muted-foreground"
      @click="startEdit"
    >
      修改
    </Button>
  </div>
</template>
