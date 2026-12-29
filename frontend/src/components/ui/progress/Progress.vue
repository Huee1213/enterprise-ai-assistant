<script setup lang="ts">
import type { ProgressRootProps } from "reka-ui"
import type { HTMLAttributes } from "vue"
import { reactiveOmit } from "@vueuse/core"
import { cn } from "cn"
import {
  ProgressIndicator,
  ProgressRoot,
} from "reka-ui"

const props = withDefaults(
  defineProps<
    ProgressRootProps & {
      class?: HTMLAttributes["class"]
      indicatorClass?: HTMLAttributes["class"]
    }
  >(),
  {
    modelValue: 0,
    class: undefined,
    indicatorClass: undefined,
  },
)

const delegatedProps = reactiveOmit(props, "class", "indicatorClass")
</script>

<template>
  <ProgressRoot
    data-slot="progress"
    v-bind="delegatedProps"
    :class="
      cn(
        'bg-primary/20 relative h-2 w-full overflow-hidden rounded-full',
        props.class,
      )
    "
  >
    <ProgressIndicator
      data-slot="progress-indicator"
      :class="
        cn(
          'bg-primary h-full w-full flex-1 transition-transform duration-350 ease-[cubic-bezier(0.22,1,0.36,1)]',
          props.indicatorClass,
        )
      "
      :style="`transform: translateX(-${100 - (props.modelValue ?? 0)}%);`"
    />
  </ProgressRoot>
</template>
