<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { Check, ChevronDown } from '@lucide/vue'
import { cn } from '@/lib/utils'
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'

export interface ComboboxOption {
  value: string
  label?: string
  description?: string
  badge?: string
}

const props = withDefaults(
  defineProps<{
    modelValue?: string
    options: ReadonlyArray<string | ComboboxOption>
    placeholder?: string
    inputClass?: HTMLAttributes['class']
    emptyText?: string
    disabled?: boolean
    mono?: boolean
    inputId?: string
  }>(),
  {
    modelValue: '',
    placeholder: '',
    inputClass: '',
    emptyText: '无匹配预设，可直接输入自定义值',
    disabled: false,
    mono: true,
    inputId: undefined,
  },
)

const emits = defineEmits<{
  'update:modelValue': [value: string]
  select: [value: string]
}>()

const open = ref(false)
const isFiltering = ref(false)
const highlightedIndex = ref(0)

const anchorRef = useTemplateRef<HTMLElement>('anchorRef')
const inputRef = useTemplateRef<HTMLInputElement>('inputRef')
const listRef = useTemplateRef<HTMLElement>('listRef')

const normalizedOptions = computed<ComboboxOption[]>(() =>
  props.options.map((opt) => (typeof opt === 'string' ? { value: opt } : opt)),
)

const filteredOptions = computed<ComboboxOption[]>(() => {
  if (!isFiltering.value) return normalizedOptions.value
  const q = props.modelValue.trim().toLowerCase()
  if (!q) return normalizedOptions.value
  return normalizedOptions.value.filter((opt) => {
    return (
      opt.value.toLowerCase().includes(q) ||
      (opt.label?.toLowerCase().includes(q) ?? false) ||
      (opt.description?.toLowerCase().includes(q) ?? false)
    )
  })
})

watch(open, (isOpen) => {
  if (!isOpen) {
    isFiltering.value = false
  }
})

watch(filteredOptions, (list) => {
  if (highlightedIndex.value >= list.length) {
    highlightedIndex.value = Math.max(0, list.length - 1)
  }
})

function syncHighlightToValue() {
  const idx = filteredOptions.value.findIndex((opt) => opt.value === props.modelValue)
  highlightedIndex.value = idx >= 0 ? idx : 0
}

function openDropdown() {
  if (props.disabled) return
  if (!open.value) {
    isFiltering.value = false
    open.value = true
    syncHighlightToValue()
    void scrollHighlightedIntoView()
  }
}

function toggleDropdown() {
  if (props.disabled) return
  if (open.value) {
    open.value = false
  } else {
    isFiltering.value = false
    open.value = true
    syncHighlightToValue()
    inputRef.value?.focus()
    void scrollHighlightedIntoView()
  }
}

function onInput(event: Event) {
  const value = (event.target as HTMLInputElement).value
  emits('update:modelValue', value)
  isFiltering.value = true
  open.value = true
  highlightedIndex.value = 0
}

function selectOption(value: string) {
  emits('update:modelValue', value)
  emits('select', value)
  isFiltering.value = false
  open.value = false
}

function acceptCustomValue() {
  const custom = props.modelValue.trim()
  if (custom) {
    emits('select', custom)
  }
  isFiltering.value = false
  open.value = false
}

function onInteractOutside(event: Event) {
  const target = event.target as Node | null
  if (target && anchorRef.value?.contains(target)) {
    event.preventDefault()
  }
}

async function scrollHighlightedIntoView() {
  await nextTick()
  const el = listRef.value?.querySelector<HTMLElement>(
    `[data-combobox-index="${highlightedIndex.value}"]`,
  )
  el?.scrollIntoView({ block: 'nearest' })
}

function onKeydown(event: KeyboardEvent) {
  if (props.disabled) return
  const list = filteredOptions.value

  if (event.key === 'ArrowDown') {
    event.preventDefault()
    if (!open.value) {
      openDropdown()
      return
    }
    if (list.length > 0) {
      highlightedIndex.value = (highlightedIndex.value + 1) % list.length
      void scrollHighlightedIntoView()
    }
    return
  }

  if (event.key === 'ArrowUp') {
    event.preventDefault()
    if (!open.value) {
      openDropdown()
      return
    }
    if (list.length > 0) {
      highlightedIndex.value = (highlightedIndex.value - 1 + list.length) % list.length
      void scrollHighlightedIntoView()
    }
    return
  }

  if (event.key === 'Enter') {
    if (open.value && list.length > 0) {
      const target = list[highlightedIndex.value]
      if (target) {
        event.preventDefault()
        selectOption(target.value)
      }
    } else if (open.value) {
      open.value = false
    }
    return
  }

  if (event.key === 'Escape') {
    if (open.value) {
      event.preventDefault()
      open.value = false
    }
    return
  }

  if (event.key === 'Tab') {
    open.value = false
  }
}
</script>

<template>
  <Popover v-model:open="open">
    <PopoverAnchor as-child>
      <div ref="anchorRef" class="relative w-full">
        <input
          :id="inputId"
          ref="inputRef"
          type="text"
          role="combobox"
          autocomplete="off"
          spellcheck="false"
          aria-autocomplete="list"
          :aria-expanded="open"
          :value="modelValue"
          :placeholder="placeholder"
          :disabled="disabled"
          :class="
            cn(
              'placeholder:text-muted-foreground selection:bg-primary selection:text-primary-foreground dark:bg-input/30 border-input h-9 w-full min-w-0 rounded-md border bg-transparent pr-8 pl-3 py-1 text-base shadow-xs transition-[color,background-color,border-color,box-shadow] duration-150 outline-none disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50 md:text-sm',
              'focus-visible:border-foreground/40 focus-visible:ring-ring/15 focus-visible:ring-[3px]',
              mono ? 'font-mono' : '',
              inputClass,
            )
          "
          @focus="openDropdown"
          @click="openDropdown"
          @input="onInput"
          @keydown="onKeydown"
        />
        <button
          type="button"
          tabindex="-1"
          :disabled="disabled"
          aria-label="展开下拉选项"
          class="absolute top-1/2 right-1 flex size-6 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground transition-colors duration-150 hover:bg-accent hover:text-foreground disabled:pointer-events-none disabled:opacity-50"
          @mousedown.prevent
          @click="toggleDropdown"
        >
          <ChevronDown
            class="size-3.5 transition-transform duration-150"
            :class="open ? 'rotate-180' : ''"
          />
        </button>
      </div>
    </PopoverAnchor>

    <PopoverContent
      align="start"
      :side-offset="5"
      class="w-(--reka-popover-trigger-width) overflow-hidden rounded-xl border border-border bg-popover p-1 text-popover-foreground shadow-lg"
      @open-auto-focus.prevent
      @close-auto-focus.prevent
      @interact-outside="onInteractOutside"
    >
      <div ref="listRef" role="listbox" class="max-h-60 overflow-y-auto py-0.5">
        <template v-if="filteredOptions.length">
          <button
            v-for="(opt, idx) in filteredOptions"
            :key="opt.value"
            type="button"
            role="option"
            :data-combobox-index="idx"
            :aria-selected="modelValue === opt.value"
            class="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left transition-colors duration-100"
            :class="
              idx === highlightedIndex
                ? 'bg-accent text-accent-foreground'
                : 'text-foreground hover:bg-accent/70'
            "
            @mousedown.prevent
            @mouseenter="highlightedIndex = idx"
            @click="selectOption(opt.value)"
          >
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <span class="truncate text-xs font-medium" :class="mono ? 'font-mono' : ''">
                  {{ opt.label || opt.value }}
                </span>
                <span
                  v-if="opt.badge"
                  class="shrink-0 rounded-full bg-surface-pill px-1.5 py-0.5 text-[10px] font-normal text-muted-foreground"
                >
                  {{ opt.badge }}
                </span>
              </div>
              <p
                v-if="opt.description"
                class="mt-0.5 truncate text-[11px] font-normal text-muted-foreground"
              >
                {{ opt.description }}
              </p>
            </div>
            <Check v-if="modelValue === opt.value" class="size-3.5 shrink-0 text-foreground" />
          </button>
        </template>
        <div v-else class="px-2 py-2.5 text-center">
          <button
            v-if="modelValue.trim()"
            type="button"
            class="w-full rounded-lg px-2 py-1.5 text-xs text-foreground transition-colors duration-150 hover:bg-accent"
            @mousedown.prevent
            @click="acceptCustomValue"
          >
            使用自定义值「<span :class="mono ? 'font-mono' : ''">{{ modelValue.trim() }}</span
            >」
          </button>
          <p v-else class="text-[11px] text-muted-foreground">{{ emptyText }}</p>
        </div>
      </div>

      <div
        v-if="normalizedOptions.length > 5"
        class="border-t border-border/60 px-2.5 pt-1.5 pb-1 text-[10.5px] text-muted-foreground"
      >
        共 {{ filteredOptions.length }} / {{ normalizedOptions.length }} 项 · 支持直接输入自定义值
      </div>
    </PopoverContent>
  </Popover>
</template>
