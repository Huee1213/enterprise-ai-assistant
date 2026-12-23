<script setup lang="ts">
import { HelpCircle } from '@lucide/vue'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

interface Props {
  text: string
  label?: string
}

const props = withDefaults(defineProps<Props>(), {
  label: '',
})
</script>

<template>
  <Tooltip>
    <TooltipTrigger as-child>
      <button
        type="button"
        class="inline-flex cursor-help items-center gap-1 text-left text-sm font-medium text-foreground/90 underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-sm shrink-0"
      >
        <span>{{ props.label }}</span>
        <HelpCircle class="size-3.5 text-muted-foreground/60 shrink-0" />
      </button>
    </TooltipTrigger>
    <TooltipContent side="top" :side-offset="6" class="max-w-72 text-xs leading-relaxed">
      {{ props.text }}
    </TooltipContent>
  </Tooltip>
</template>
