<script setup lang="ts">
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'
import { Copy, Database, Download, Edit3, Play, Plus, Search, Trash2, Upload } from '@lucide/vue'
import { deleteEvalDataset, duplicateEvalDataset } from '@/api/evals'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import { formatRelativeTime } from '@/utils/format'
import type { EvalDataset } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'

const props = defineProps<{
  datasets: EvalDataset[]
}>()

const emit = defineEmits<{
  create: []
  edit: [dataset: EvalDataset]
  importCases: [dataset: EvalDataset]
  launchRun: [dataset: EvalDataset]
  changed: []
}>()

const kbQuery = useKnowledgeBasesQuery(true, true)
const kbNameMap = computed(() => {
  const m = new Map<string, string>()
  for (const kb of kbQuery.data.value ?? []) m.set(kb.id, kb.name)
  return m
})

const searchText = ref('')
const activeTag = ref('')
const deleteTarget = ref<EvalDataset | null>(null)
const deleting = ref(false)
const duplicatingId = ref<string | null>(null)

const allTags = computed(() => {
  const set = new Set<string>()
  for (const ds of props.datasets) {
    for (const t of ds.tags ?? []) {
      if (t.trim()) set.add(t.trim())
    }
  }
  return Array.from(set).sort((a, b) => a.localeCompare(b, 'zh-CN'))
})

const filteredDatasets = computed(() => {
  const q = searchText.value.trim().toLowerCase()
  const tag = activeTag.value
  return props.datasets.filter((ds) => {
    if (tag && !(ds.tags ?? []).includes(tag)) return false
    if (!q) return true
    const hay = [ds.name, ds.description, ...(ds.tags ?? [])].join(' ').toLowerCase()
    return hay.includes(q)
  })
})

function toggleTag(tag: string) {
  activeTag.value = activeTag.value === tag ? '' : tag
}

function clearTag() {
  activeTag.value = ''
}

function csvSafe(val: string): string {
  if (val && ['=', '+', '-', '@', '\t', '\r'].includes(val[0])) return `'${val}`
  if (/[",\n\r]/.test(val)) return `"${val.replace(/"/g, '""')}"`
  return val
}

function exportDataset(ds: EvalDataset, fmt: 'csv' | 'jsonl') {
  const cases = ds.cases ?? []
  const content =
    fmt === 'csv'
      ? [
          '\uFEFF分类,问题,参考答案,判定要点,标签',
          ...cases.map((c) =>
            [
              csvSafe(c.category || ''),
              csvSafe(c.input || ''),
              csvSafe(c.expected || ''),
              csvSafe(c.context_hint || ''),
              csvSafe((c.tags ?? []).join(',')),
            ].join(','),
          ),
        ].join('\n')
      : cases.map((c) => JSON.stringify(c)).join('\n')
  const blob = new Blob([content], {
    type: fmt === 'csv' ? 'text/csv;charset=utf-8' : 'application/x-ndjson;charset=utf-8',
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${ds.name.replace(/[^\w\u4e00-\u9fff-]+/g, '_')}.${fmt}`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  toast.success(`已导出「${ds.name}」为 ${fmt.toUpperCase()}`)
}

async function handleDuplicate(ds: EvalDataset) {
  if (duplicatingId.value) return
  duplicatingId.value = ds.id
  try {
    const cloned = await duplicateEvalDataset(ds.id)
    emit('changed')
    toast.success(`已复制评测集「${cloned.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '复制评测集失败')
  } finally {
    duplicatingId.value = null
  }
}

function askDelete(ds: EvalDataset) {
  deleteTarget.value = ds
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    await deleteEvalDataset(deleteTarget.value.id)
    deleteTarget.value = null
    emit('changed')
    toast.success('已删除评测集')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除评测集失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="relative w-full sm:w-72">
        <Search
          class="pointer-events-none absolute top-2.5 left-3 size-3.5 text-muted-foreground"
        />
        <Input
          v-model="searchText"
          placeholder="搜索评测集名称、说明或标签..."
          class="h-9 pl-9 text-xs"
        />
      </div>
      <div class="flex flex-wrap items-center gap-1.5">
        <button
          v-if="allTags.length"
          type="button"
          class="cursor-pointer rounded-full border px-3 py-1 text-[11px] transition-colors"
          :class="
            !activeTag
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-background text-muted-foreground hover:bg-accent'
          "
          @click="clearTag"
        >
          全部标签
        </button>
        <button
          v-for="tag in allTags"
          :key="tag"
          type="button"
          class="cursor-pointer rounded-full border px-3 py-1 text-[11px] transition-colors"
          :class="
            activeTag === tag
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-background text-muted-foreground hover:bg-accent'
          "
          @click="toggleTag(tag)"
        >
          {{ tag }}
        </button>
      </div>
    </div>

    <div
      v-if="filteredDatasets.length"
      class="overflow-x-auto rounded-2xl border border-border bg-card"
    >
      <table class="w-full min-w-[780px] text-left text-[13px]">
        <thead
          class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
        >
          <tr>
            <th class="px-4 py-3">评测集名称</th>
            <th class="px-4 py-3">标签与知识库</th>
            <th class="px-4 py-3 text-right">样本数</th>
            <th class="px-4 py-3 text-right">评测次数</th>
            <th class="px-4 py-3">最近更新</th>
            <th class="px-4 py-3 text-right">操作</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-border/70">
          <tr
            v-for="ds in filteredDatasets"
            :key="ds.id"
            class="transition-colors duration-150 hover:bg-surface-subtle"
          >
            <td class="px-4 py-3.5">
              <p class="font-medium">{{ ds.name }}</p>
              <p v-if="ds.description" class="mt-0.5 line-clamp-1 text-xs text-muted-foreground">
                {{ ds.description }}
              </p>
            </td>
            <td class="px-4 py-3.5">
              <div class="flex flex-wrap gap-1">
                <span
                  v-for="t in ds.tags ?? []"
                  :key="t"
                  class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px] text-muted-foreground"
                >
                  {{ t }}
                </span>
                <span
                  v-for="kid in ds.default_kb_ids ?? []"
                  :key="kid"
                  class="rounded-full border border-border px-2 py-0.5 text-[10.5px] text-foreground/80"
                >
                  {{ kbNameMap.get(kid) || '知识库' }}
                </span>
                <span
                  v-if="!ds.tags?.length && !ds.default_kb_ids?.length"
                  class="text-[11px] text-muted-foreground"
                >
                  —
                </span>
              </div>
            </td>
            <td class="px-4 py-3.5 text-right font-mono text-xs tabular-nums">
              {{ ds.case_count }}
            </td>
            <td class="px-4 py-3.5 text-right font-mono text-xs tabular-nums">
              {{ ds.run_count ?? 0 }}
            </td>
            <td class="px-4 py-3.5 text-xs text-muted-foreground">
              {{ formatRelativeTime(ds.updated_at || ds.created_at) }}
            </td>
            <td class="px-4 py-3.5 text-right">
              <div class="inline-flex items-center gap-0.5">
                <Button variant="ghost" size="xs" class="text-xs" @click="emit('launchRun', ds)">
                  <Play class="size-3" />
                  评测
                </Button>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="编辑评测集"
                  title="编辑评测集"
                  @click="emit('edit', ds)"
                >
                  <Edit3 class="size-3.5" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="导入样本"
                  title="导入样本"
                  @click="emit('importCases', ds)"
                >
                  <Upload class="size-3.5" />
                </Button>
                <DropdownMenu>
                  <DropdownMenuTrigger as-child>
                    <Button variant="ghost" size="icon-xs" aria-label="导出样本" title="导出样本">
                      <Download class="size-3.5" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem @select="exportDataset(ds, 'csv')">导出 CSV</DropdownMenuItem>
                    <DropdownMenuItem @select="exportDataset(ds, 'jsonl')"
                      >导出 JSONL</DropdownMenuItem
                    >
                  </DropdownMenuContent>
                </DropdownMenu>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="复制评测集"
                  title="复制评测集"
                  :disabled="duplicatingId === ds.id"
                  @click="handleDuplicate(ds)"
                >
                  <Copy class="size-3.5" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="text-muted-foreground hover:text-destructive"
                  aria-label="删除评测集"
                  title="删除评测集"
                  @click="askDelete(ds)"
                >
                  <Trash2 class="size-3.5" />
                </Button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div
      v-else
      class="flex flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-card px-6 py-16 text-center"
    >
      <div
        class="mb-3 flex size-11 items-center justify-center rounded-2xl bg-surface-pill text-muted-foreground"
      >
        <Database class="size-5" />
      </div>
      <h2 class="text-sm font-semibold">
        {{ datasets.length ? '未找到匹配的评测集' : '暂无评测集' }}
      </h2>
      <p class="mt-1 max-w-md text-xs text-muted-foreground">
        {{
          datasets.length
            ? '请尝试调整关键字或标签筛选条件。'
            : '创建黄金问答评测集，支持手动维护、CSV/JSONL 批量导入或 AI 从知识库自动生成样本。'
        }}
      </p>
      <Button
        v-if="!datasets.length"
        size="sm"
        class="mt-5 rounded-full px-4 text-xs"
        @click="emit('create')"
      >
        <Plus class="size-3.5" />
        新建首个评测集
      </Button>
    </div>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除评测集"
      :message="`确定删除评测集「${deleteTarget?.name || ''}」？已生成的历史评测报告会保留。`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
