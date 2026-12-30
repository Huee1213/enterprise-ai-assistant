<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { FileCode2, FilePlus2, Loader2, Sparkles, Upload } from '@lucide/vue'
import { createPrompt, importPrompt } from '@/api/prompts'
import type { PromptStarterTemplate, PromptsMeta, PromptTemplate } from '@/types'
import { PROMPT_VISIBILITY_OPTIONS } from './promptMeta'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  meta: PromptsMeta | null
  initialTab?: 'template' | 'blank' | 'import'
}>()

const emit = defineEmits<{
  created: [prompt: PromptTemplate]
}>()

const activeTab = ref<'template' | 'blank' | 'import'>('template')
const selectedTemplateId = ref<string>('')
const submitting = ref(false)

// Blank form
const blankName = ref('')
const blankCategory = ref('自定义')
const blankDesc = ref('')
const blankVisibility = ref<'workspace' | 'department' | 'private'>('private')
const blankSystem = ref('')
const blankUserTpl = ref('')

// JSON import
const importRaw = ref('')

const canManageShared = computed(() => Boolean(props.meta?.can_manage_shared))
const categories = computed(() => props.meta?.categories ?? ['通用写作', '制度合规', '自定义'])
const starterTemplates = computed<PromptStarterTemplate[]>(
  () => props.meta?.starter_templates ?? [],
)
const visibilityChoices = computed(() =>
  canManageShared.value
    ? PROMPT_VISIBILITY_OPTIONS
    : PROMPT_VISIBILITY_OPTIONS.filter((o) => o.key === 'private'),
)

watch(open, (isOpen) => {
  if (!isOpen) return
  activeTab.value = props.initialTab ?? 'template'
  selectedTemplateId.value = starterTemplates.value[0]?.id ?? ''
  blankName.value = ''
  blankCategory.value = '自定义'
  blankDesc.value = ''
  blankVisibility.value = canManageShared.value ? 'workspace' : 'private'
  blankSystem.value = ''
  blankUserTpl.value = ''
  importRaw.value = ''
  submitting.value = false
})

function setTab(val: string | number) {
  if (val === 'template' || val === 'blank' || val === 'import') {
    activeTab.value = val
  }
}

function selectTemplate(id: string) {
  selectedTemplateId.value = id
}

function handleCategoryChange(val: unknown) {
  if (typeof val === 'string' && val) blankCategory.value = val
}

function handleVisibilityChange(val: unknown) {
  if (val === 'workspace' || val === 'department' || val === 'private') {
    blankVisibility.value = val
  }
}

function handleCancel() {
  open.value = false
}

function handleFileUpload(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  const reader = new FileReader()
  reader.onload = () => {
    importRaw.value = typeof reader.result === 'string' ? reader.result : ''
  }
  reader.readAsText(file, 'utf-8')
  input.value = ''
}

async function handleSubmit() {
  if (submitting.value) return
  submitting.value = true
  try {
    let created: PromptTemplate
    if (activeTab.value === 'template') {
      const tpl = starterTemplates.value.find((t) => t.id === selectedTemplateId.value)
      if (!tpl) {
        toast.warning('请先选择一个场景模板')
        submitting.value = false
        return
      }
      created = await createPrompt({
        name: tpl.name,
        category: tpl.category,
        description: tpl.description,
        visibility: canManageShared.value ? 'workspace' : 'private',
        tags: [...(tpl.tags ?? [])],
        system_message: tpl.system_message,
        user_template: tpl.user_template,
        variable_schema: tpl.variable_schema,
        variable_values: { ...tpl.variable_values },
        model_config: {
          ...tpl.model_config,
          model: props.meta?.default_model || tpl.model_config.model || 'gpt-4.1',
        },
        test_cases: tpl.test_cases ?? [],
      })
    } else if (activeTab.value === 'blank') {
      if (!blankName.value.trim()) {
        toast.warning('请输入提示词名称')
        submitting.value = false
        return
      }
      created = await createPrompt({
        name: blankName.value.trim(),
        category: blankCategory.value,
        description: blankDesc.value.trim(),
        visibility: canManageShared.value ? blankVisibility.value : 'private',
        system_message: blankSystem.value,
        user_template: blankUserTpl.value,
      })
    } else {
      let parsed: Record<string, unknown>
      try {
        const obj = JSON.parse(importRaw.value.trim())
        if (!obj || typeof obj !== 'object' || Array.isArray(obj)) {
          throw new Error('JSON 根必须是对象')
        }
        parsed = obj as Record<string, unknown>
      } catch (err) {
        toast.error(err instanceof Error ? `JSON 格式无效：${err.message}` : 'JSON 格式无效')
        submitting.value = false
        return
      }
      created = await importPrompt(parsed)
    }
    toast.success(`已创建提示词「${created.name}」`)
    emit('created', created)
    open.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '创建提示词失败')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="flex max-h-[88vh] flex-col gap-0 p-0 sm:max-w-2xl">
      <DialogHeader class="border-b border-border px-5 py-4">
        <DialogTitle class="flex items-center gap-2 text-sm font-semibold">
          <FilePlus2 class="size-4 text-muted-foreground" />
          新建 / 导入提示词模板
        </DialogTitle>
        <DialogDescription class="text-xs">
          从企业最佳实践场景起步、创建空白模板或导入已有 JSON 配置文件。
        </DialogDescription>
      </DialogHeader>

      <div class="flex-1 overflow-y-auto px-5 py-4">
        <Tabs :model-value="activeTab" class="w-full" @update:model-value="setTab">
          <TabsList class="grid w-full grid-cols-3">
            <TabsTrigger value="template" class="text-xs">
              <Sparkles class="mr-1.5 size-3.5" />
              场景模板
            </TabsTrigger>
            <TabsTrigger value="blank" class="text-xs">
              <FileCode2 class="mr-1.5 size-3.5" />
              空白模板
            </TabsTrigger>
            <TabsTrigger value="import" class="text-xs">
              <Upload class="mr-1.5 size-3.5" />
              JSON 导入
            </TabsTrigger>
          </TabsList>

          <TabsContent value="template" class="mt-4">
            <div v-if="starterTemplates.length" class="grid gap-2.5 sm:grid-cols-2">
              <button
                v-for="tpl in starterTemplates"
                :key="tpl.id"
                type="button"
                class="flex cursor-pointer flex-col gap-1.5 rounded-2xl border p-3.5 text-left transition-colors"
                :class="
                  selectedTemplateId === tpl.id
                    ? 'border-foreground/50 bg-accent/60'
                    : 'border-border bg-card hover:bg-surface-subtle'
                "
                @click="selectTemplate(tpl.id)"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="text-xs font-semibold text-foreground">{{ tpl.name }}</span>
                  <span
                    class="shrink-0 rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
                  >
                    {{ tpl.category }}
                  </span>
                </div>
                <p class="line-clamp-2 text-[11.5px] leading-relaxed text-muted-foreground">
                  {{ tpl.description }}
                </p>
                <div class="mt-1 flex flex-wrap gap-1">
                  <span
                    v-if="tpl.model_config?.format && tpl.model_config.format !== 'text'"
                    class="rounded-full bg-surface-pill px-1.5 py-0.5 font-mono text-[10px] text-foreground"
                  >
                    {{ tpl.model_config.format }}
                  </span>
                  <span
                    v-for="tg in tpl.tags.slice(0, 3)"
                    :key="tg"
                    class="rounded-full border border-border px-1.5 py-0.5 text-[10px] text-muted-foreground"
                  >
                    {{ tg }}
                  </span>
                </div>
              </button>
            </div>
            <p v-else class="py-10 text-center text-xs text-muted-foreground">暂无内置场景模板</p>
          </TabsContent>

          <TabsContent value="blank" class="mt-4 space-y-3.5">
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="space-y-1.5">
                <Label for="prompt-new-name" class="text-xs">模板名称 *</Label>
                <Input
                  id="prompt-new-name"
                  v-model="blankName"
                  placeholder="例如：采购审批解读助手"
                  class="h-8 text-xs"
                />
              </div>
              <div class="space-y-1.5">
                <Label class="text-xs">业务分类</Label>
                <Select :model-value="blankCategory" @update:model-value="handleCategoryChange">
                  <SelectTrigger class="h-8 text-xs">
                    <SelectValue placeholder="选择分类" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem v-for="c in categories" :key="c" :value="c" class="text-xs">
                      {{ c }}
                    </SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div class="grid gap-3 sm:grid-cols-2">
              <div class="space-y-1.5">
                <Label for="prompt-new-desc" class="text-xs">用途描述</Label>
                <Input
                  id="prompt-new-desc"
                  v-model="blankDesc"
                  placeholder="简要说明适用场景与输出目标"
                  class="h-8 text-xs"
                />
              </div>
              <div class="space-y-1.5">
                <Label class="text-xs">可见性</Label>
                <Select :model-value="blankVisibility" @update:model-value="handleVisibilityChange">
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

            <p
              v-if="!canManageShared"
              class="rounded-xl border border-border bg-surface-subtle px-3 py-2 text-[11px] text-muted-foreground"
            >
              当前账号为普通成员，新建模板将默认设为「仅自己私有」；共享发布需具备 prompts.manage
              权限。
            </p>

            <div class="space-y-1.5">
              <Label for="prompt-new-sys" class="text-xs">系统提示词（System Prompt）</Label>
              <Textarea
                id="prompt-new-sys"
                v-model="blankSystem"
                rows="4"
                placeholder="定义角色、工作流与约束，支持 {{variable}} 变量..."
                class="font-mono text-xs"
              />
            </div>

            <div class="space-y-1.5">
              <Label for="prompt-new-usr" class="text-xs">用户模板（可选 User Template）</Label>
              <Textarea
                id="prompt-new-usr"
                v-model="blankUserTpl"
                rows="2"
                placeholder="例如：请分析以下输入：\n{{input}}"
                class="font-mono text-xs"
              />
            </div>
          </TabsContent>

          <TabsContent value="import" class="mt-4 space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs text-muted-foreground">粘贴导出的提示词 JSON 或选择文件</span>
              <label
                class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-background px-3 py-1 text-[11px] font-medium transition-colors hover:bg-accent"
              >
                <Upload class="size-3" />
                上传 JSON 文件
                <input
                  type="file"
                  accept=".json,application/json"
                  class="hidden"
                  @change="handleFileUpload"
                />
              </label>
            </div>
            <Textarea
              v-model="importRaw"
              rows="9"
              placeholder='{"schema_version": "2.5", "prompt": {"name": "...", "system_message": "..."}}'
              class="font-mono text-[11.5px]"
            />
          </TabsContent>
        </Tabs>
      </div>

      <DialogFooter class="border-t border-border px-5 py-3">
        <Button variant="outline" size="sm" class="rounded-full text-xs" @click="handleCancel">
          取消
        </Button>
        <Button size="sm" class="rounded-full text-xs" :disabled="submitting" @click="handleSubmit">
          <Loader2 v-if="submitting" class="size-3.5 animate-spin" />
          {{ activeTab === 'import' ? '校验并导入' : '创建并进入工作室' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
