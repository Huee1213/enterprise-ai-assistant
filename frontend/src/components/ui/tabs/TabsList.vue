<script setup lang="ts">
import type { TabsListProps } from "reka-ui"
import { onBeforeUnmount, onMounted, ref, type HTMLAttributes } from "vue"
import { reactiveOmit } from "@vueuse/core"
import { cn } from "cn"
import { TabsIndicator, TabsList } from "reka-ui"

const props = defineProps<TabsListProps & { class?: HTMLAttributes["class"] }>()

const delegatedProps = reactiveOmit(props, "class")

const ready = ref(false)
let raf1 = 0
let raf2 = 0

onMounted(() => {
  raf1 = requestAnimationFrame(() => {
    raf2 = requestAnimationFrame(() => {
      ready.value = true
    })
  })
})

onBeforeUnmount(() => {
  cancelAnimationFrame(raf1)
  cancelAnimationFrame(raf2)
})
</script>

<template>
  <TabsList
    data-slot="tabs-list"
    v-bind="delegatedProps"
    :class="cn(
      'relative inline-flex h-10 w-fit items-center overflow-hidden rounded-xl border border-border/50 bg-muted/80 p-1 text-muted-foreground',
      props.class,
    )"
  >
    <TabsIndicator
      data-slot="tabs-indicator"
      :class="cn(
        'pointer-events-none absolute inset-y-1 left-0 z-0 w-(--reka-tabs-indicator-size) [transform:translateX(var(--reka-tabs-indicator-position))] rounded-lg bg-background shadow-xs ring-1 ring-border/40 dark:bg-card dark:ring-border/70',
        ready
          ? 'transition-[transform,width] duration-250 ease-[cubic-bezier(0.22,1,0.36,1)] will-change-[transform,width]'
          : 'transition-none',
      )"
    />
    <slot />
  </TabsList>
</template>
