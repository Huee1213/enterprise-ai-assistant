<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from '@lucide/vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

interface Props {
  total: number
  page: number
  pageSize: number
}

const props = defineProps<Props>()
const emit = defineEmits<{
  'update:page': [page: number]
  'update:pageSize': [size: number]
}>()

const jumpPageInput = ref('')

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))
const rangeStart = computed(() => (props.total === 0 ? 0 : (props.page - 1) * props.pageSize + 1))
const rangeEnd = computed(() => Math.min(props.page * props.pageSize, props.total))

const pageItems = computed<(number | 'ellipsis')[]>(() => {
  const total = totalPages.value
  const cur = props.page
  const result: (number | 'ellipsis')[] = []
  for (let p = 1; p <= total; p++) {
    if (p === 1 || p === total || Math.abs(p - cur) <= 2) {
      result.push(p)
    } else if (p === cur - 3 || p === cur + 3) {
      result.push('ellipsis')
    }
  }
  return result
})

function goPage(p: number) {
  emit('update:page', Math.max(1, Math.min(p, totalPages.value)))
}

function jumpToPage() {
  const parsed = Number.parseInt(jumpPageInput.value, 10)
  if (Number.isFinite(parsed) && parsed >= 1 && parsed <= totalPages.value) {
    emit('update:page', parsed)
    jumpPageInput.value = ''
  }
}
</script>

<template>
  <div
    class="flex flex-wrap items-center justify-between gap-2 border-t border-border px-5 py-3 text-xs text-muted-foreground"
  >
    <div class="flex items-center gap-3">
      <span>共 {{ props.total }} 条</span>
      <span v-if="props.total > 0" class="tabular-nums text-muted-foreground/70">
        {{ rangeStart }}-{{ rangeEnd }} 条
      </span>
      <div class="flex items-center gap-1.5">
        <span>每页</span>
        <Select
          :model-value="String(props.pageSize)"
          @update:model-value="(v) => emit('update:pageSize', Number(v))"
        >
          <SelectTrigger class="h-7 w-16 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="15" class="text-xs">15</SelectItem>
            <SelectItem value="30" class="text-xs">30</SelectItem>
            <SelectItem value="50" class="text-xs">50</SelectItem>
            <SelectItem value="100" class="text-xs">100</SelectItem>
          </SelectContent>
        </Select>
        <span>条</span>
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-1">
      <Button
        variant="ghost"
        size="icon-xs"
        :disabled="props.page <= 1"
        aria-label="首页"
        @click="goPage(1)"
      >
        <ChevronsLeft class="size-3.5" />
      </Button>
      <Button
        variant="ghost"
        size="icon-xs"
        :disabled="props.page <= 1"
        aria-label="上一页"
        @click="goPage(props.page - 1)"
      >
        <ChevronLeft class="size-3.5" />
      </Button>

      <template v-for="(item, idx) in pageItems" :key="`${item}-${idx}`">
        <span v-if="item === 'ellipsis'" class="px-1">…</span>
        <Button
          v-else
          :variant="item === props.page ? 'default' : 'ghost'"
          size="xs"
          class="min-w-7 px-2 tabular-nums"
          @click="goPage(item)"
        >
          {{ item }}
        </Button>
      </template>

      <Button
        variant="ghost"
        size="icon-xs"
        :disabled="props.page >= totalPages"
        aria-label="下一页"
        @click="goPage(props.page + 1)"
      >
        <ChevronRight class="size-3.5" />
      </Button>
      <Button
        variant="ghost"
        size="icon-xs"
        :disabled="props.page >= totalPages"
        aria-label="末页"
        @click="goPage(totalPages)"
      >
        <ChevronsRight class="size-3.5" />
      </Button>

      <form class="ml-2 flex items-center gap-1" @submit.prevent="jumpToPage">
        <Input
          v-model="jumpPageInput"
          type="text"
          inputmode="numeric"
          placeholder="页码"
          class="h-7 w-16 px-2 text-center text-xs tabular-nums"
        />
        <Button type="submit" variant="secondary" size="xs" :disabled="!jumpPageInput">
          跳转
        </Button>
      </form>
    </div>
  </div>
</template>
