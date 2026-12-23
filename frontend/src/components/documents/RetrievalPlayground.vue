<script setup lang="ts">
import { ref } from 'vue'
import { toast } from 'vue-sonner'
import { FileText, Loader2, Search } from '@lucide/vue'
import { testRetrieval } from '@/api/knowledge'
import type { KnowledgeBase, RetrievalHit } from '@/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'

interface Props {
  knowledgeBases: KnowledgeBase[]
  activeKbId?: string
}

const props = withDefaults(defineProps<Props>(), {
  activeKbId: '',
})

const query = ref('')
const scope = ref<'active' | 'all'>('active')
const mode = ref<'hybrid' | 'vector' | 'keyword'>('hybrid')
const topK = ref(5)
const useRerank = ref(true)
const loading = ref(false)
const searched = ref(false)
const hits = ref<RetrievalHit[]>([])

async function runTest() {
  const q = query.value.trim()
  if (!q) {
    toast.error('请输入测试查询语句')
    return
  }
  loading.value = true
  searched.value = true
  try {
    const kbIds = scope.value === 'active' && props.activeKbId ? [props.activeKbId] : []
    hits.value = await testRetrieval({
      query: q,
      kb_ids: kbIds,
      mode: mode.value,
      top_k: Math.max(1, Math.min(50, Number(topK.value) || 5)),
      use_rerank: useRerank.value,
    })
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '检索测试失败')
    hits.value = []
  } finally {
    loading.value = false
  }
}

function matchTypeLabel(mt: string): string {
  if (mt === 'vector') return '向量'
  if (mt === 'keyword') return '关键词'
  return '混合'
}
</script>

<template>
  <Card class="gap-0 overflow-hidden py-0 shadow-xs">
    <CardHeader class="border-b border-border/60 bg-muted/30 px-5 py-3.5 [.border-b]:pb-3.5">
      <CardTitle class="text-sm font-semibold">检索测试</CardTitle>
      <CardDescription class="text-xs">
        对比混合检索（RRF）、纯向量与关键词全文检索的召回结果与打分明细
      </CardDescription>
    </CardHeader>

    <CardContent class="space-y-4 p-5">
      <form class="space-y-3" @submit.prevent="runTest">
        <div class="flex flex-col gap-2 sm:flex-row">
          <div class="relative flex-1">
            <Search
              class="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground/60"
            />
            <Input
              v-model="query"
              placeholder="输入测试问题或关键词，例如：年假申请流程"
              class="h-9 pl-9 text-sm"
            />
          </div>
          <Button type="submit" :disabled="loading" class="h-9 shrink-0">
            <Loader2 v-if="loading" class="size-4 animate-spin" />
            <Search v-else class="size-4" />
            开始测试
          </Button>
        </div>

        <div class="flex flex-wrap items-center gap-4 text-xs">
          <div class="flex items-center gap-2">
            <Label class="text-xs text-muted-foreground">范围</Label>
            <Select
              :model-value="scope"
              @update:model-value="(v) => (scope = v === 'all' ? 'all' : 'active')"
            >
              <SelectTrigger class="h-8 w-32 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="active" class="text-xs" :disabled="!props.activeKbId">
                  当前知识库
                </SelectItem>
                <SelectItem value="all" class="text-xs">全部知识库</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div class="flex items-center gap-2">
            <Label class="text-xs text-muted-foreground">模式</Label>
            <Select
              :model-value="mode"
              @update:model-value="
                (v) => (mode = v === 'vector' ? 'vector' : v === 'keyword' ? 'keyword' : 'hybrid')
              "
            >
              <SelectTrigger class="h-8 w-32 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="hybrid" class="text-xs">混合检索 (RRF)</SelectItem>
                <SelectItem value="vector" class="text-xs">纯向量检索</SelectItem>
                <SelectItem value="keyword" class="text-xs">关键词检索</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div class="flex items-center gap-2">
            <Label class="text-xs text-muted-foreground">Top-K</Label>
            <Input
              v-model.number="topK"
              type="number"
              min="1"
              max="50"
              class="h-8 w-16 text-center text-xs tabular-nums"
            />
          </div>

          <label class="flex cursor-pointer items-center gap-2">
            <Switch
              :model-value="useRerank"
              @update:model-value="(v) => (useRerank = Boolean(v))"
            />
            <span class="text-xs text-muted-foreground">启用重排</span>
          </label>
        </div>
      </form>

      <div v-if="loading" class="flex justify-center py-10">
        <Loader2 class="size-6 animate-spin text-primary" />
      </div>

      <p
        v-else-if="searched && hits.length === 0"
        class="rounded-lg border border-dashed border-border py-10 text-center text-sm text-muted-foreground"
      >
        未命中相关文本块，请尝试调整关键词或切换检索模式
      </p>

      <div v-else-if="hits.length > 0" class="space-y-2.5">
        <p class="text-xs text-muted-foreground">
          命中 <strong class="tabular-nums text-foreground">{{ hits.length }}</strong> 条结果
        </p>

        <div
          v-for="(hit, idx) in hits"
          :key="`${hit.doc_id}-${hit.chunk_index}-${idx}`"
          class="space-y-2 rounded-lg border border-border p-3.5"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex min-w-0 items-center gap-2">
              <Badge variant="secondary" class="font-mono text-[10px]">#{{ idx + 1 }}</Badge>
              <Badge variant="outline" class="text-[10px]">{{ hit.kb_name }}</Badge>
              <span class="inline-flex min-w-0 items-center gap-1 truncate text-xs font-medium">
                <FileText class="size-3.5 shrink-0 text-primary" />
                <span class="truncate">{{ hit.source }}</span>
              </span>
              <span class="text-[11px] text-muted-foreground">块 #{{ hit.chunk_index }}</span>
            </div>
            <Badge class="font-mono text-[10px] tabular-nums">
              {{ matchTypeLabel(hit.match_type) }} · {{ hit.score.toFixed(4) }}
            </Badge>
          </div>

          <div class="flex flex-wrap gap-1.5 text-[10px] tabular-nums text-muted-foreground">
            <Badge variant="outline" class="font-mono text-[10px]">
              vec {{ hit.vec_score.toFixed(4) }}
            </Badge>
            <Badge variant="outline" class="font-mono text-[10px]">
              lex {{ hit.lex_score.toFixed(4) }}
            </Badge>
            <Badge variant="outline" class="font-mono text-[10px]">
              rrf {{ hit.rrf_score.toFixed(4) }}
            </Badge>
            <Badge
              v-if="hit.rerank_score !== null && hit.rerank_score !== undefined"
              variant="outline"
              class="border-primary/40 font-mono text-[10px] text-primary"
            >
              rerank {{ hit.rerank_score.toFixed(4) }}
            </Badge>
          </div>

          <p class="whitespace-pre-wrap text-xs leading-relaxed text-foreground/85">
            {{ hit.content }}
          </p>
        </div>
      </div>
    </CardContent>
  </Card>
</template>
