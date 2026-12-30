<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { ChevronDown, ChevronRight, Database, Plus, Scissors, X } from '@lucide/vue'
import { createKnowledgeBase, previewChunks, updateKnowledgeBase } from '@/api/knowledge'
import { useKbDepartmentsQuery } from '@/queries/documents'
import type { ChunkPreviewResponse, ChunkStrategy, KnowledgeBase } from '@/types'
import { CHUNK_STRATEGY_OPTIONS, VISIBILITY_OPTIONS } from './kbMeta'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

const CHUNK_PRESETS = [500, 1000, 1500, 2000]
const DEFAULT_SAMPLE_TEXT = `# 差旅报销制度

## 住宿标准
一线城市每晚住宿上限为 600 元，二线城市上限为 450 元。需提供正规增值税专用发票。

## 审批流程
单笔费用超过 5000 元需部门总监与财务复核审批。

Q: 误机改签费用能否报销？
A: 因公原因导致且附有证明材料的改签费用，经部门负责人确认后可全额报销。`

const props = defineProps<{
  open: boolean
  editingKb: KnowledgeBase | null
}>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  saved: [kb: KnowledgeBase]
}>()

const deptQuery = useKbDepartmentsQuery(computed(() => props.open))

const name = ref('')
const description = ref('')
const visibility = ref<'public' | 'department' | 'private' | 'restricted'>('public')
const allowedDepartments = ref<string[]>([])
const customDeptInput = ref('')
const chunkStrategy = ref<ChunkStrategy>('smart_markdown')
const chunkSize = ref('1000')
const chunkOverlap = ref('200')
const customSeparator = ref('')
const storageQuotaMb = ref('')
const tagInput = ref('')
const tags = ref<string[]>([])
const isArchived = ref(false)
const saving = ref(false)

const previewOpen = ref(false)
const sampleText = ref(DEFAULT_SAMPLE_TEXT)
const previewLoading = ref(false)
const previewResult = ref<ChunkPreviewResponse | null>(null)

const isEdit = computed(() => Boolean(props.editingKb))
const availableDepts = computed(() => {
  const base = new Set(deptQuery.data.value ?? ['默认部门'])
  for (const d of allowedDepartments.value) base.add(d)
  return Array.from(base)
})

const parsedChunkSize = computed(() => Math.floor(Number(chunkSize.value) || 0))
const parsedChunkOverlap = computed(() => Math.floor(Number(chunkOverlap.value) || 0))
const maxOverlap = computed(() => Math.floor(parsedChunkSize.value / 2))
const chunkInvalid = computed(
  () =>
    parsedChunkSize.value < 100 ||
    parsedChunkSize.value > 8000 ||
    parsedChunkOverlap.value < 0 ||
    parsedChunkOverlap.value > maxOverlap.value,
)

watch(
  () => [props.open, props.editingKb?.id],
  ([isOpen]) => {
    if (!isOpen) return
    const kb = props.editingKb
    previewResult.value = null
    if (kb) {
      name.value = kb.name
      description.value = kb.description || ''
      visibility.value = kb.visibility
      allowedDepartments.value = [...(kb.allowed_departments ?? [])]
      chunkStrategy.value = kb.chunk_strategy || 'smart_markdown'
      chunkSize.value = String(kb.chunk_size ?? 1000)
      chunkOverlap.value = String(kb.chunk_overlap ?? 200)
      customSeparator.value = kb.custom_separator || ''
      storageQuotaMb.value = kb.storage_quota_mb ? String(kb.storage_quota_mb) : ''
      tags.value = [...(kb.tags ?? [])]
      isArchived.value = Boolean(kb.is_archived)
    } else {
      name.value = ''
      description.value = ''
      visibility.value = 'public'
      allowedDepartments.value = []
      chunkStrategy.value = 'smart_markdown'
      chunkSize.value = '1000'
      chunkOverlap.value = '200'
      customSeparator.value = ''
      storageQuotaMb.value = ''
      tags.value = []
      isArchived.value = false
    }
    customDeptInput.value = ''
    tagInput.value = ''
  },
  { immediate: true },
)

function selectVisibility(val: 'public' | 'department' | 'private' | 'restricted') {
  visibility.value = val
}

function toggleDepartment(dept: string) {
  if (allowedDepartments.value.includes(dept)) {
    allowedDepartments.value = allowedDepartments.value.filter((d) => d !== dept)
  } else {
    allowedDepartments.value = [...allowedDepartments.value, dept]
  }
}

function addCustomDepartment() {
  const val = customDeptInput.value.trim()
  if (!val) return
  if (!allowedDepartments.value.includes(val)) {
    allowedDepartments.value = [...allowedDepartments.value, val]
  }
  customDeptInput.value = ''
}

function addTag() {
  const val = tagInput.value.trim()
  if (!val) return
  if (!tags.value.includes(val)) {
    tags.value = [...tags.value, val]
  }
  tagInput.value = ''
}

function removeTag(tag: string) {
  tags.value = tags.value.filter((t) => t !== tag)
}

function selectStrategy(val: ChunkStrategy) {
  chunkStrategy.value = val
}

function applyChunkPreset(preset: number) {
  chunkSize.value = String(preset)
  if (parsedChunkOverlap.value > Math.floor(preset / 2)) {
    chunkOverlap.value = String(Math.floor(preset * 0.2))
  }
}

function togglePreview() {
  previewOpen.value = !previewOpen.value
}

async function runChunkPreview() {
  if (!sampleText.value.trim() || chunkInvalid.value || previewLoading.value) return
  previewLoading.value = true
  try {
    previewResult.value = await previewChunks({
      content: sampleText.value,
      strategy: chunkStrategy.value,
      chunk_size: parsedChunkSize.value,
      chunk_overlap: parsedChunkOverlap.value,
      custom_separator: customSeparator.value.trim(),
      is_markdown: chunkStrategy.value === 'smart_markdown',
    })
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '切分试算失败')
  } finally {
    previewLoading.value = false
  }
}

function closeDialog() {
  emit('update:open', false)
}

async function submitForm() {
  const trimmedName = name.value.trim()
  if (!trimmedName || chunkInvalid.value || saving.value) return
  const quotaRaw = storageQuotaMb.value.trim()
  const parsedQuota = quotaRaw ? Math.max(0, Math.floor(Number(quotaRaw))) : null
  if (quotaRaw && (!Number.isFinite(Number(quotaRaw)) || Number(quotaRaw) < 0)) {
    toast.error('存储配额必须为非负整数（MB）')
    return
  }

  saving.value = true
  try {
    const payload = {
      name: trimmedName,
      description: description.value.trim(),
      visibility: visibility.value,
      allowed_departments: visibility.value === 'department' ? allowedDepartments.value : [],
      chunk_size: parsedChunkSize.value,
      chunk_overlap: parsedChunkOverlap.value,
      chunk_strategy: chunkStrategy.value,
      custom_separator: customSeparator.value.trim(),
      storage_quota_mb: parsedQuota && parsedQuota > 0 ? parsedQuota : isEdit.value ? 0 : null,
      tags: tags.value,
    }
    const saved = props.editingKb
      ? await updateKnowledgeBase(props.editingKb.id, {
          ...payload,
          is_archived: isArchived.value,
        })
      : await createKnowledgeBase(payload)
    toast.success(isEdit.value ? `已更新知识库「${saved.name}」` : `已创建知识库「${saved.name}」`)
    emit('saved', saved)
    emit('update:open', false)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存知识库失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="closeDialog">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <div class="flex items-center gap-2">
          <Database class="size-4 text-muted-foreground" />
          <DialogTitle class="text-base">{{
            isEdit ? '编辑知识库配置' : '新建知识库'
          }}</DialogTitle>
        </div>
        <DialogDescription class="text-xs">
          配置隔离权限、部门可见范围、文档切分策略与单库存储配额。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5 sm:col-span-2">
            <Label for="kb-name" class="text-xs">知识库名称 *</Label>
            <Input
              id="kb-name"
              v-model="name"
              placeholder="例如：研发架构规范库"
              class="h-9 text-sm"
            />
          </div>
          <div class="space-y-1.5 sm:col-span-2">
            <Label for="kb-desc" class="text-xs">描述说明</Label>
            <Textarea
              id="kb-desc"
              v-model="description"
              rows="2"
              placeholder="简要说明适用业务范围与维护团队（可选）"
              class="text-xs"
            />
          </div>
        </div>

        <!-- Visibility & Departments -->
        <div class="space-y-2">
          <Label class="text-xs">访问可见性</Label>
          <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <button
              v-for="opt in VISIBILITY_OPTIONS"
              :key="opt.value"
              type="button"
              class="cursor-pointer rounded-xl border px-3 py-2 text-left transition-all duration-150 active:scale-[0.98]"
              :class="
                visibility === opt.value
                  ? 'border-foreground bg-foreground text-background'
                  : 'border-border bg-card hover:bg-surface-subtle'
              "
              @click="selectVisibility(opt.value)"
            >
              <p class="text-xs font-medium">{{ opt.label }}</p>
              <p
                class="mt-0.5 line-clamp-2 text-[10px]"
                :class="visibility === opt.value ? 'text-background/75' : 'text-muted-foreground'"
              >
                {{ opt.description }}
              </p>
            </button>
          </div>

          <div
            v-if="visibility === 'department'"
            class="space-y-2 rounded-xl border border-border bg-surface-subtle p-3"
          >
            <p class="text-[11px] font-medium text-muted-foreground">
              允许访问的部门（留空时默认创建者所属部门）
            </p>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="dept in availableDepts"
                :key="dept"
                type="button"
                class="cursor-pointer rounded-full border px-2.5 py-0.5 text-[11px] transition-colors"
                :class="
                  allowedDepartments.includes(dept)
                    ? 'border-foreground bg-foreground text-background'
                    : 'border-border bg-card text-muted-foreground hover:text-foreground'
                "
                @click="toggleDepartment(dept)"
              >
                {{ dept }}
              </button>
            </div>
            <div class="flex gap-1.5">
              <Input
                v-model="customDeptInput"
                placeholder="输入其他部门名称回车添加..."
                class="h-8 text-xs"
                @keydown.enter.prevent="addCustomDepartment"
              />
              <Button
                variant="outline"
                size="sm"
                class="h-8 rounded-full px-3 text-xs"
                @click="addCustomDepartment"
              >
                <Plus class="size-3.5" />
                添加
              </Button>
            </div>
          </div>
        </div>

        <!-- Chunk Strategy -->
        <div class="space-y-2">
          <Label class="text-xs">默认切分策略</Label>
          <div class="grid gap-2 sm:grid-cols-2">
            <button
              v-for="opt in CHUNK_STRATEGY_OPTIONS"
              :key="opt.value"
              type="button"
              class="cursor-pointer rounded-xl border px-3 py-2 text-left transition-all duration-150"
              :class="
                chunkStrategy === opt.value
                  ? 'border-foreground/60 bg-surface-subtle'
                  : 'border-border bg-card hover:bg-surface-subtle'
              "
              @click="selectStrategy(opt.value)"
            >
              <p class="text-xs font-semibold">{{ opt.label }}</p>
              <p class="mt-0.5 text-[10.5px] text-muted-foreground">{{ opt.description }}</p>
            </button>
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-3">
          <div class="space-y-1.5">
            <Label for="kb-chunk-size" class="text-xs">切片长度（字符）</Label>
            <Input
              id="kb-chunk-size"
              v-model="chunkSize"
              type="number"
              class="h-9 font-mono text-xs tabular-nums"
            />
            <div class="flex flex-wrap gap-1">
              <button
                v-for="preset in CHUNK_PRESETS"
                :key="preset"
                type="button"
                class="cursor-pointer rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10px] text-muted-foreground hover:text-foreground"
                @click="applyChunkPreset(preset)"
              >
                {{ preset }}
              </button>
            </div>
          </div>
          <div class="space-y-1.5">
            <Label for="kb-chunk-overlap" class="text-xs">重叠长度（≤ {{ maxOverlap }}）</Label>
            <Input
              id="kb-chunk-overlap"
              v-model="chunkOverlap"
              type="number"
              class="h-9 font-mono text-xs tabular-nums"
            />
            <p v-if="chunkInvalid" class="text-[10.5px] text-destructive">
              须满足 100 ≤ 长度 ≤ 8000 且重叠 ≤ 长度/2
            </p>
          </div>
          <div class="space-y-1.5">
            <Label for="kb-quota" class="text-xs">存储配额（MB）</Label>
            <Input
              id="kb-quota"
              v-model="storageQuotaMb"
              type="number"
              placeholder="留空不限"
              class="h-9 font-mono text-xs tabular-nums"
            />
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label for="kb-sep" class="text-xs">自定义分隔符（可选）</Label>
            <Input
              id="kb-sep"
              v-model="customSeparator"
              placeholder="如 --- 或 \n\n"
              class="h-9 font-mono text-xs"
            />
          </div>
          <div class="space-y-1.5">
            <Label class="text-xs">知识库标签</Label>
            <div class="flex gap-1.5">
              <Input
                v-model="tagInput"
                placeholder="输入标签回车..."
                class="h-9 text-xs"
                @keydown.enter.prevent="addTag"
              />
              <Button
                variant="outline"
                size="sm"
                class="h-9 rounded-full px-3 text-xs"
                @click="addTag"
              >
                添加
              </Button>
            </div>
            <div v-if="tags.length" class="flex flex-wrap gap-1 pt-0.5">
              <Badge
                v-for="tag in tags"
                :key="tag"
                variant="secondary"
                class="gap-1 rounded-full text-[10.5px]"
              >
                {{ tag }}
                <button
                  type="button"
                  class="cursor-pointer hover:text-destructive"
                  :aria-label="`移除标签 ${tag}`"
                  @click="removeTag(tag)"
                >
                  <X class="size-2.5" />
                </button>
              </Badge>
            </div>
          </div>
        </div>

        <div
          v-if="isEdit"
          class="flex items-center justify-between rounded-xl border border-border bg-surface-subtle px-3.5 py-2.5"
        >
          <div>
            <p class="text-xs font-medium">归档该知识库</p>
            <p class="text-[11px] text-muted-foreground">
              归档后默认不再参与对话与混合检索，可随时恢复
            </p>
          </div>
          <Switch
            :model-value="isArchived"
            @update:model-value="(v) => (isArchived = Boolean(v))"
          />
        </div>

        <!-- Collapsible Chunk Preview -->
        <div class="rounded-xl border border-border bg-surface-subtle">
          <button
            type="button"
            class="flex w-full cursor-pointer items-center justify-between px-3.5 py-2.5 text-left text-xs font-medium"
            @click="togglePreview"
          >
            <span class="flex items-center gap-1.5">
              <Scissors class="size-3.5 text-muted-foreground" />
              实时切分试算预览
            </span>
            <ChevronDown v-if="previewOpen" class="size-3.5 text-muted-foreground" />
            <ChevronRight v-else class="size-3.5 text-muted-foreground" />
          </button>
          <div v-if="previewOpen" class="space-y-2.5 border-t border-border p-3">
            <Textarea
              v-model="sampleText"
              rows="5"
              placeholder="粘贴样本文本测试当前切分策略..."
              class="bg-card font-mono text-[11.5px]"
            />
            <div class="flex items-center justify-between">
              <span class="text-[11px] text-muted-foreground">
                <template v-if="previewResult">
                  共 {{ previewResult.total_chunks }} 片 · 总
                  {{ previewResult.total_tokens }} tokens · 均值 {{ previewResult.avg_tokens }}
                </template>
                <template v-else>调整参数后点击右侧按钮试算</template>
              </span>
              <Button
                variant="outline"
                size="sm"
                class="h-7 rounded-full px-3 text-[11px]"
                :disabled="previewLoading || chunkInvalid || !sampleText.trim()"
                @click="runChunkPreview"
              >
                {{ previewLoading ? '试算中...' : '试算切分' }}
              </Button>
            </div>
            <div
              v-if="previewResult?.chunks?.length"
              class="max-h-48 space-y-2 overflow-y-auto pr-1"
            >
              <div
                v-for="ch in previewResult.chunks"
                :key="ch.index"
                class="rounded-lg border border-border bg-card p-2.5 text-[11.5px]"
              >
                <div
                  class="mb-1 flex items-center justify-between font-mono text-[10px] text-muted-foreground"
                >
                  <span>#{{ ch.index }}</span>
                  <span>{{ ch.char_count }} 字 · {{ ch.token_count }} tokens</span>
                </div>
                <p class="whitespace-pre-wrap leading-relaxed text-foreground/85">
                  {{ ch.content }}
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>

      <DialogFooter class="gap-2">
        <Button variant="outline" size="sm" class="rounded-full" @click="closeDialog">取消</Button>
        <Button
          size="sm"
          class="rounded-full px-5"
          :disabled="!name.trim() || chunkInvalid || saving"
          @click="submitForm"
        >
          {{ saving ? '保存中...' : isEdit ? '保存配置' : '创建知识库' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
