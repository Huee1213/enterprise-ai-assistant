<script setup lang="ts">
import ConfigTooltip from '@/components/common/ConfigTooltip.vue'

interface Props {
  label: string
  description: string
  modified?: boolean
  stacked?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  modified: false,
  stacked: false,
})
</script>

<template>
  <div
    class="py-3.5"
    :class="
      props.stacked
        ? 'flex flex-col gap-2'
        : 'flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-4'
    "
  >
    <div class="flex min-w-0 flex-1 items-center gap-2">
      <ConfigTooltip :label="props.label" :text="props.description" />
      <span
        v-if="props.modified"
        class="size-1.5 shrink-0 rounded-full bg-amber-500"
        title="已修改（未保存）"
      />
    </div>
    <div :class="props.stacked ? 'w-full' : 'w-full sm:w-72 shrink-0'">
      <slot />
    </div>
  </div>
</template>
