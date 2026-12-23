<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { cn } from '@/lib/utils'

const props = defineProps<{
  class?: HTMLAttributes['class']
}>()
</script>

<template>
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.75"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    :class="cn('size-5', props.class)"
  >
    <path
      d="M10.5 4 Q10.5 11.5 18 11.5 Q10.5 11.5 10.5 19 Q10.5 11.5 3 11.5 Q10.5 11.5 10.5 4 Z"
      fill="currentColor"
      fill-opacity="0.14"
    />
    <path
      d="M18.5 3 Q18.5 5.5 21 5.5 Q18.5 5.5 18.5 8 Q18.5 5.5 16 5.5 Q18.5 5.5 18.5 3 Z"
      fill="currentColor"
      fill-opacity="0.22"
    />
    <circle cx="18.5" cy="17.5" r="1.2" fill="currentColor" stroke="none" />
  </svg>
</template>
