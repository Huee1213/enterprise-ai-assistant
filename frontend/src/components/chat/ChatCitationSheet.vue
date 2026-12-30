<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Database,
  ExternalLink,
  Globe,
  Paperclip,
} from '@lucide/vue'
import type { Source } from '@/types'
import {
  formatSourceScore,
  resolveSourceType,
  resolveSourceTypeLabel,
} from '@/components/chat/chatMeta'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

interface Props {
  open: boolean
  sources: Source[]
  activeIndex: number
  highlightQuery?: string
}

const props = withDefaults(defineProps<Props>(), {
  highlightQuery: '',
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  'update:activeIndex': [idx: number]
}>()

const router = useRouter()
const copied = ref(false)

const isOpen = computed({
  get: () => props.open,
  set: (v: boolean) => emit('update:open', v),
})

const safeIndex = computed(() => {
  if (!props.sources.length) return 0
  return Math.max(0, Math.min(props.sources.length - 1, props.activeIndex))
})

const activeCitation = computed<Source | null>(() => props.sources[safeIndex.value] ?? null)
const sourceKind = computed(() => resolveSourceType(activeCitation.value))

const scoreBreakdown = computed(() => {
  const s = activeCitation.value
  if (!s || sourceKind.value !== 'kb') return []
  const items: { label: string; value: number }[] = []
  if (typeof s.vec_score === 'number' && s.vec_score > 0) {
    items.push({ label: '向量语义', value: Math.min(1, s.vec_score) })
  }
  if (typeof s.lex_score === 'number' && s.lex_score > 0) {
    items.push({ label: '关键词 BM25', value: Math.min(1, s.lex_score) })
  }
  if (typeof s.rrf_score === 'number' && s.rrf_score > 0) {
    items.push({ label: 'RRF 融合', value: Math.min(1, s.rrf_score * 10) })
  }
  if (typeof s.rerank_score === 'number' && s.rerank_score > 0) {
    items.push({ label: '重排得分', value: Math.min(1, s.rerank_score) })
  }
  return items
})

function goPrev() {
  if (safeIndex.value > 0) emit('update:activeIndex', safeIndex.value - 1)
}

function goNext() {
  if (safeIndex.value < props.sources.length - 1) {
    emit('update:activeIndex', safeIndex.value + 1)
  }
}

async function copyContent() {
  const text = activeCitation.value?.content || ''
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    copied.value = true
    toast.success('已复制引用原文')
    window.setTimeout(() => {
      copied.value = false
    }, 1800)
  } catch {
    toast.error('复制失败')
  }
}

function openKnowledgeBase() {
  emit('update:open', false)
  void router.push('/documents')
}

function formatScorePct(val: number): string {
  return `${Math.round(Math.max(0, Math.min(1, val)) * 100)}%`
}
</script>

<template>
  <Sheet v-model:open="isOpen">
    <SheetContent side="right" class="flex w-[92vw] flex-col p-0 sm:max-w-md">
      <SheetHeader class="border-b border-border px-5 py-4">
        <div class="flex items-center justify-between gap-2 pr-6">
          <span
            class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] font-medium text-muted-foreground"
          >
            <Globe v-if="sourceKind === 'web'" class="size-3" />
            <Paperclip v-else-if="sourceKind === 'attachment'" class="size-3" />
            <Database v-else class="size-3" />
            {{ resolveSourceTypeLabel(sourceKind) }}
          </span>
          <div v-if="props.sources.length > 1" class="flex items-center gap-1">
            <Button
              variant="outline"
              size="icon-xs"
              class="size-6 rounded-full"
              :disabled="safeIndex <= 0"
              aria-label="上一条引用"
              @click="goPrev"
            >
              <ChevronLeft class="size-3.5" />
            </Button>
            <span
              class="min-w-[40px] text-center font-mono text-[11px] tabular-nums text-muted-foreground"
            >
              {{ safeIndex + 1 }} / {{ props.sources.length }}
            </span>
            <Button
              variant="outline"
              size="icon-xs"
              class="size-6 rounded-full"
              :disabled="safeIndex >= props.sources.length - 1"
              aria-label="下一条引用"
              @click="goNext"
            >
              <ChevronRight class="size-3.5" />
            </Button>
          </div>
        </div>
        <SheetTitle class="mt-2 truncate text-sm font-semibold">
          {{ activeCitation?.title || activeCitation?.source || '引用详情' }}
        </SheetTitle>
        <SheetDescription class="flex flex-wrap items-center gap-2 text-xs">
          <span>{{ activeCitation?.kb_name || activeCitation?.kb_id || '企业知识库' }}</span>
          <span
            v-if="sourceKind === 'kb' && activeCitation?.chunk_index !== undefined"
            class="rounded bg-surface-pill px-1.5 py-0.5 font-mono text-[10px] tabular-nums"
          >
            切片 #{{ activeCitation.chunk_index }}
          </span>
          <span v-if="activeCitation?.match_type" class="font-mono text-[10px]">
            {{ activeCitation.match_type }}
          </span>
        </SheetDescription>
      </SheetHeader>

      <div v-if="activeCitation" class="flex-1 space-y-4 overflow-y-auto px-5 py-4">
        <!-- Score Panel -->
        <div class="rounded-xl border border-border bg-surface-subtle p-3.5">
          <div class="flex items-center justify-between text-xs">
            <span class="text-muted-foreground">综合相关度得分</span>
            <span class="font-mono text-sm font-semibold tabular-nums text-foreground">
              {{ formatSourceScore(activeCitation) }}
            </span>
          </div>
          <div v-if="scoreBreakdown.length" class="mt-3 space-y-2 border-t border-border/70 pt-3">
            <div v-for="item in scoreBreakdown" :key="item.label" class="space-y-1">
              <div class="flex items-center justify-between text-[11px]">
                <span class="text-muted-foreground">{{ item.label }}</span>
                <span class="font-mono tabular-nums text-foreground/85">
                  {{ formatScorePct(item.value) }}
                </span>
              </div>
              <div class="h-1.5 overflow-hidden rounded-full bg-border/60">
                <div
                  class="h-full rounded-full bg-foreground/80 transition-all duration-300"
                  :style="{ width: formatScorePct(item.value) }"
                />
              </div>
            </div>
          </div>
        </div>

        <!-- Web URL -->
        <a
          v-if="activeCitation.url"
          :href="activeCitation.url"
          target="_blank"
          rel="noopener noreferrer"
          class="flex items-center justify-between gap-2 rounded-xl border border-border bg-card px-3.5 py-2.5 text-xs text-foreground transition-colors hover:bg-surface-subtle"
        >
          <span class="truncate font-mono text-[11px] text-muted-foreground">
            {{ activeCitation.url }}
          </span>
          <ExternalLink class="size-3.5 shrink-0 text-muted-foreground" />
        </a>

        <!-- Content -->
        <div class="space-y-2">
          <div class="flex items-center justify-between">
            <span class="text-[11.5px] font-medium text-muted-foreground">命中原文片段</span>
            <Button
              variant="ghost"
              size="xs"
              class="h-6 gap-1 rounded-full px-2 text-[11px]"
              @click="copyContent"
            >
              <Check v-if="copied" class="size-3 text-emerald-600 dark:text-emerald-400" />
              <Copy v-else class="size-3" />
              {{ copied ? '已复制' : '复制' }}
            </Button>
          </div>
          <div
            class="whitespace-pre-wrap rounded-xl border border-border bg-card p-4 text-[13px] leading-relaxed text-foreground"
          >
            {{ activeCitation.content || '（无正文摘录）' }}
          </div>
        </div>
      </div>

      <div
        v-if="activeCitation && sourceKind === 'kb'"
        class="flex items-center justify-end border-t border-border px-5 py-3"
      >
        <Button
          variant="outline"
          size="sm"
          class="gap-1.5 rounded-full text-xs"
          @click="openKnowledgeBase"
        >
          <Database class="size-3.5" />
          前往知识库查看文档
        </Button>
      </div>
    </SheetContent>
  </Sheet>
</template>
