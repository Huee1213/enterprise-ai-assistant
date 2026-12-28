<script setup lang="ts">
import { Moon, Sun } from '@lucide/vue'
import { useThemeStore } from '@/stores/theme'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const theme = useThemeStore()
</script>

<template>
  <Tooltip>
    <TooltipTrigger as-child>
      <Button
        variant="ghost"
        size="icon"
        :aria-label="theme.isDark ? '切换至浅色模式' : '切换至深色模式'"
        @click="theme.toggle()"
      >
        <Transition name="icon-swap" mode="out-in">
          <Sun v-if="theme.isDark" key="sun" class="size-4" />
          <Moon v-else key="moon" class="size-4" />
        </Transition>
      </Button>
    </TooltipTrigger>
    <TooltipContent side="bottom">
      {{ theme.isDark ? '切换至浅色模式' : '切换至深色模式' }}
    </TooltipContent>
  </Tooltip>
</template>
