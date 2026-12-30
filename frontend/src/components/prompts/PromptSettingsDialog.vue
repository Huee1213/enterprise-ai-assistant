<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Loader2, Settings2 } from '@lucide/vue'
import { updatePrompt } from '@/api/prompts'
import type { PromptsMeta, PromptTemplate } from '@/types'
import { normalizePromptVisibility, PROMPT_VISIBILITY_OPTIONS } from './promptMeta'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  prompt: PromptTemplate | null
  meta: PromptsMeta | null
}>()

const emit = defineEmits<{
  saved: [prompt: PromptTemplate]
}>()

const name = ref('')
const category = ref('自定义')
const description = ref('')
const tagsText = ref('')
const visibility = ref<'workspace' | 'department' | 'private'>('private')
const allowedDepartments = ref<string[]>([])
const isPinned = ref(false)
const saving = ref(false)

const canManageShared = computed(() => Boolean(props.meta?.can_manage_shared))
const categories = computed(() => props.meta?.categories ?? ['通用写作', '制度合规', '自定义'])
const departments = computed(() => props.meta?.departments ?? [])
const visibilityChoices = computed(() =>
  canManageShared.value
    ? PROMPT_VISIBILITY_OPTIONS
    : PROMPT_VISIBILITY_OPTIONS.filter((o) => o.key === 'private'),
)

watch(open, (isOpen) => {
  if (!isOpen || !props.prompt) return
  name.value = props.prompt.name || ''
  category.value = props.prompt.category || '自定义'
  description.value = props.prompt.description || ''
  tagsText.value = (props.prompt.tags ?? []).join(', ')
  visibility.value = normalizePromptVisibility(props.prompt.visibility)
  allowedDepartments.value = [...(props.prompt.allowed_departments ?? [])]
  isPinned.value = Boolean(props.prompt.is_pinned)
  saving.value = false
})

function handleCategoryChange(val: unknown) {
  if (typeof val === 'string' && val) category.value = val
}

function handleVisibilityChange(val: unknown) {
  if (val === 'workspace' || val === 'department' || val === 'private') {
    visibility.value = val
  }
}

function toggleDepartment(dept: string, checked: boolean | 'indeterminate') {
  if (checked === true) {
    if (!allowedDepartments.value.includes(dept)) {
      allowedDepartments.value = [...allowedDepartments.value, dept]
    }
  } else {
    allowedDepartments.value = allowedDepartments.value.filter((d) => d !== dept)
  }
}

function handleCancel() {
  open.value = false
}

async function handleSave() {
  if (!props.prompt || saving.value) return
  if (!name.value.trim()) {
    toast.warning('模板名称不能为空')
    return
  }
  saving.value = true
  try {
    const tags = tagsText.value
      .split(/[,，\s]+/)
      .map((t) => t.trim())
      .filter(Boolean)
    const updated = await updatePrompt(props.prompt.id, {
      name: name.value.trim(),
      category: category.value,
      description: description.value.trim(),
      tags,
      is_pinned: isPinned.value,
      ...(canManageShared.value
        ? {
            visibility: visibility.value,
            allowed_departments: visibility.value === 'department' ? allowedDepartments.value : [],
          }
        : {}),
    })
    toast.success('已保存模板设置')
    emit('saved', updated)
    open.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存设置失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[86vh] overflow-y-auto sm:max-w-md">
      <DialogHeader>
        <DialogTitle class="flex items-center gap-2 text-sm font-semibold">
          <Settings2 class="size-4 text-muted-foreground" />
          模板基础信息与可见性
        </DialogTitle>
        <DialogDescription class="text-xs">
          维护模板名称、分类标签、置顶状态与部门访问控制范围。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-1.5">
          <Label for="pmt-set-name" class="text-xs">模板名称 *</Label>
          <Input id="pmt-set-name" v-model="name" class="h-8 text-xs" />
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label class="text-xs">分类</Label>
            <Select :model-value="category" @update:model-value="handleCategoryChange">
              <SelectTrigger class="h-8 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="c in categories" :key="c" :value="c" class="text-xs">
                  {{ c }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="space-y-1.5">
            <Label class="text-xs">可见性</Label>
            <Select :model-value="visibility" @update:model-value="handleVisibilityChange">
              <SelectTrigger class="h-8 text-xs" :disabled="!canManageShared">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem
                  v-for="opt in visibilityChoices"
                  :key="opt.key"
                  :value="opt.key"
                  class="text-xs"
                >
                  {{ opt.label }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <div
          v-if="visibility === 'department' && canManageShared"
          class="space-y-2 rounded-xl border border-border bg-surface-subtle p-3"
        >
          <span class="text-[11px] font-medium text-muted-foreground">允许访问的部门</span>
          <div v-if="departments.length" class="flex flex-wrap gap-3">
            <label
              v-for="dept in departments"
              :key="dept"
              class="flex cursor-pointer items-center gap-1.5 text-xs"
            >
              <Checkbox
                :model-value="allowedDepartments.includes(dept)"
                @update:model-value="toggleDepartment(dept, $event)"
              />
              <span>{{ dept }}</span>
            </label>
          </div>
          <p v-else class="text-[11px] text-muted-foreground">暂无可选部门列表</p>
        </div>

        <div class="space-y-1.5">
          <Label for="pmt-set-desc" class="text-xs">描述说明</Label>
          <Textarea id="pmt-set-desc" v-model="description" rows="2" class="text-xs" />
        </div>

        <div class="space-y-1.5">
          <Label for="pmt-set-tags" class="text-xs">标签（逗号或空格分隔）</Label>
          <Input
            id="pmt-set-tags"
            v-model="tagsText"
            placeholder="例如：RAG, 合规, 生产"
            class="h-8 text-xs"
          />
        </div>

        <div class="flex items-center justify-between rounded-xl border border-border px-3 py-2.5">
          <div>
            <p class="text-xs font-medium text-foreground">在模板中心置顶</p>
            <p class="text-[11px] text-muted-foreground">置顶模板将优先展示在列表最前。</p>
          </div>
          <Switch v-model="isPinned" />
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" size="sm" class="rounded-full text-xs" @click="handleCancel">
          取消
        </Button>
        <Button size="sm" class="rounded-full text-xs" :disabled="saving" @click="handleSave">
          <Loader2 v-if="saving" class="size-3.5 animate-spin" />
          保存设置
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
