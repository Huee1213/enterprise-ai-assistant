<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'
import { toast } from 'vue-sonner'
import { FileJson, Loader2, Plus, Sparkles, Upload } from '@lucide/vue'
import { createAgentProfile, importAgentProfile } from '@/api/agents'
import type { AgentProfile, AgentTemplateItem } from '@/types'
import { resolveAgentColorDot, resolveAgentIcon } from './agentMeta'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    templates: AgentTemplateItem[]
    defaultModel: string
    initialTab?: 'template' | 'blank' | 'import'
  }>(),
  {
    initialTab: 'template',
  },
)

const emit = defineEmits<{
  created: [agent: AgentProfile]
}>()

const activeTab = ref<'template' | 'blank' | 'import'>('template')
const blankName = ref('')
const blankDesc = ref('')
const blankCategory = ref('通用助手')
const blankStatus = ref<'draft' | 'active'>('draft')
const importJsonText = ref('')
const submitting = ref(false)
const fileInputRef = useTemplateRef<HTMLInputElement>('fileInputRef')

watch(open, (val) => {
  if (val) {
    activeTab.value = props.initialTab
    blankName.value = ''
    blankDesc.value = ''
    blankCategory.value = '通用助手'
    blankStatus.value = 'draft'
    importJsonText.value = ''
  }
})

const hasImportText = computed(() => Boolean(importJsonText.value.trim()))

function triggerFilePick() {
  fileInputRef.value?.click()
}

async function handleFileSelected(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    importJsonText.value = await file.text()
  } catch {
    toast.error('读取 JSON 文件失败')
  }
}

async function createFromTemplate(tpl: AgentTemplateItem) {
  if (submitting.value) return
  submitting.value = true
  try {
    const created = await createAgentProfile({
      name: tpl.name,
      role_label: tpl.role_label,
      category: tpl.category,
      description: tpl.description,
      icon: tpl.icon,
      color: tpl.color,
      model: props.defaultModel,
      temperature: tpl.temperature,
      max_rounds: tpl.max_rounds,
      retrieval_mode: tpl.retrieval_mode,
      top_k: tpl.top_k,
      vector_weight: tpl.vector_weight,
      rrf_k: tpl.rrf_k,
      score_threshold: tpl.score_threshold,
      use_rerank: tpl.use_rerank,
      strict_citation: tpl.strict_citation,
      tools: [...tpl.tools],
      hitl_tools: [...tpl.hitl_tools],
      system_prompt: tpl.system_prompt,
      welcome_message: tpl.welcome_message,
      starter_prompts: [...tpl.starter_prompts],
      visibility: 'public',
      status: 'draft',
    })
    toast.success(`已基于「${tpl.name}」创建草稿`)
    emit('created', created)
    open.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '基于模板创建失败')
  } finally {
    submitting.value = false
  }
}

async function createBlank() {
  const cleanName = blankName.value.trim()
  if (!cleanName || submitting.value) return
  submitting.value = true
  try {
    const created = await createAgentProfile({
      name: cleanName,
      description: blankDesc.value.trim() || '基于企业知识库的自定义编排智能体。',
      category: blankCategory.value.trim() || '通用助手',
      icon: 'bot',
      color: 'neutral',
      model: props.defaultModel,
      temperature: 0.3,
      max_rounds: 5,
      retrieval_mode: 'hybrid',
      top_k: 8,
      vector_weight: 0.65,
      rrf_k: 60,
      use_rerank: true,
      system_prompt: '你是企业 AI 专员，请依据知识库作答并标注引用来源。',
      tools: ['knowledge_search', 'get_current_time'],
      hitl_tools: [],
      kb_ids: [],
      mcp_ids: [],
      visibility: 'public',
      status: blankStatus.value,
    })
    toast.success(blankStatus.value === 'active' ? '已创建并发布智能体' : '已新建智能体草稿')
    emit('created', created)
    open.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '创建智能体失败')
  } finally {
    submitting.value = false
  }
}

async function handleImport() {
  if (!importJsonText.value.trim() || submitting.value) return
  let parsed: Record<string, unknown>
  try {
    parsed = JSON.parse(importJsonText.value) as Record<string, unknown>
  } catch {
    toast.error('JSON 格式无效，请检查语法')
    return
  }
  submitting.value = true
  try {
    const res = await importAgentProfile(parsed)
    if (res.warnings.length > 0) {
      toast.info(`已导入「${res.agent.name}」（草稿）：${res.warnings.join('；')}`)
    } else {
      toast.success(`已导入智能体「${res.agent.name}」（草稿）`)
    }
    emit('created', res.agent)
    open.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导入智能体失败')
  } finally {
    submitting.value = false
  }
}

function setTab(val: string | number) {
  if (val === 'template' || val === 'blank' || val === 'import') {
    activeTab.value = val
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle class="text-sm font-semibold">新建智能体</DialogTitle>
        <DialogDescription class="text-xs">
          从企业角色模板快速启动、创建空白智能体，或导入导出的 JSON 配置包。
        </DialogDescription>
      </DialogHeader>

      <Tabs :model-value="activeTab" class="pt-1" @update:model-value="setTab">
        <TabsList class="grid w-full grid-cols-3">
          <TabsTrigger value="template" class="text-xs">
            <Sparkles class="mr-1.5 size-3.5" />
            从模板创建
          </TabsTrigger>
          <TabsTrigger value="blank" class="text-xs">
            <Plus class="mr-1.5 size-3.5" />
            空白新建
          </TabsTrigger>
          <TabsTrigger value="import" class="text-xs">
            <FileJson class="mr-1.5 size-3.5" />
            导入 JSON
          </TabsTrigger>
        </TabsList>

        <TabsContent value="template" class="mt-4">
          <div v-if="templates.length" class="grid gap-3 sm:grid-cols-2">
            <button
              v-for="tpl in templates"
              :key="tpl.id"
              type="button"
              :disabled="submitting"
              class="group flex cursor-pointer flex-col rounded-2xl border border-border bg-card p-4 text-left transition-all duration-150 hover:border-foreground/35 hover:bg-surface-subtle active:scale-[0.99] disabled:opacity-60"
              @click="createFromTemplate(tpl)"
            >
              <div class="flex items-center justify-between gap-2">
                <div class="flex min-w-0 items-center gap-2">
                  <div
                    class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-surface-pill"
                  >
                    <component :is="resolveAgentIcon(tpl.icon)" class="size-4 text-foreground" />
                  </div>
                  <div class="min-w-0">
                    <div class="flex items-center gap-1.5">
                      <span
                        class="size-1.5 shrink-0 rounded-full"
                        :class="resolveAgentColorDot(tpl.color)"
                      />
                      <span class="truncate text-xs font-semibold text-foreground">
                        {{ tpl.name }}
                      </span>
                    </div>
                    <span class="text-[10.5px] text-muted-foreground">{{ tpl.category }}</span>
                  </div>
                </div>
                <span
                  v-if="tpl.strict_citation"
                  class="shrink-0 rounded-full bg-surface-pill px-2 py-0.5 text-[10px] text-muted-foreground"
                >
                  严格引用
                </span>
              </div>
              <p class="mt-2.5 line-clamp-2 text-[11.5px] leading-relaxed text-muted-foreground">
                {{ tpl.description }}
              </p>
              <div
                class="mt-3 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-muted-foreground"
              >
                <span class="rounded bg-surface-pill px-1.5 py-0.5">
                  T={{ tpl.temperature.toFixed(2) }}
                </span>
                <span class="rounded bg-surface-pill px-1.5 py-0.5"> Top-{{ tpl.top_k }} </span>
                <span class="rounded bg-surface-pill px-1.5 py-0.5">
                  {{ tpl.tools.length }} 工具
                </span>
              </div>
            </button>
          </div>
          <p
            v-else
            class="rounded-2xl border border-dashed border-border py-10 text-center text-xs text-muted-foreground"
          >
            暂无可用模板，请切换到「空白新建」。
          </p>
        </TabsContent>

        <TabsContent value="blank" class="mt-4 space-y-4">
          <div class="space-y-1.5">
            <Label for="blank-agent-name" class="text-xs">智能体名称</Label>
            <Input
              id="blank-agent-name"
              v-model="blankName"
              placeholder="例如：财务制度问答专员"
              maxlength="120"
              class="h-9 text-sm"
              @keydown.enter="createBlank"
            />
          </div>
          <div class="grid gap-3 sm:grid-cols-2">
            <div class="space-y-1.5">
              <Label for="blank-agent-category" class="text-xs">业务分类</Label>
              <Input
                id="blank-agent-category"
                v-model="blankCategory"
                placeholder="通用助手"
                maxlength="60"
                class="h-9 text-xs"
              />
            </div>
            <div class="space-y-1.5">
              <Label class="text-xs">初始状态</Label>
              <div class="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  class="h-9 cursor-pointer rounded-lg border text-xs transition-colors"
                  :class="
                    blankStatus === 'draft'
                      ? 'border-foreground bg-surface-subtle font-medium text-foreground'
                      : 'border-border text-muted-foreground hover:bg-surface-subtle'
                  "
                  @click="blankStatus = 'draft'"
                >
                  保存为草稿
                </button>
                <button
                  type="button"
                  class="h-9 cursor-pointer rounded-lg border text-xs transition-colors"
                  :class="
                    blankStatus === 'active'
                      ? 'border-foreground bg-surface-subtle font-medium text-foreground'
                      : 'border-border text-muted-foreground hover:bg-surface-subtle'
                  "
                  @click="blankStatus = 'active'"
                >
                  直接发布
                </button>
              </div>
            </div>
          </div>
          <div class="space-y-1.5">
            <Label for="blank-agent-desc" class="text-xs">简介说明</Label>
            <Textarea
              id="blank-agent-desc"
              v-model="blankDesc"
              rows="3"
              placeholder="简述该智能体适用的业务场景与擅长能力..."
              class="text-xs"
            />
          </div>
          <div class="flex justify-end gap-2 pt-2">
            <Button variant="outline" size="sm" class="rounded-full text-xs" @click="open = false">
              取消
            </Button>
            <Button
              size="sm"
              class="rounded-full px-4 text-xs"
              :disabled="submitting || !blankName.trim()"
              @click="createBlank"
            >
              <Loader2 v-if="submitting" class="size-3.5 animate-spin" />
              创建智能体
            </Button>
          </div>
        </TabsContent>

        <TabsContent value="import" class="mt-4 space-y-3">
          <div class="flex items-center justify-between gap-2">
            <p class="text-xs text-muted-foreground">
              粘贴导出的 JSON 配置或上传文件。导入后将作为草稿创建，自动校验并剔除失效的知识库/MCP
              引用。
            </p>
            <Button
              variant="outline"
              size="xs"
              class="shrink-0 rounded-full text-xs"
              @click="triggerFilePick"
            >
              <Upload class="size-3.5" />
              选择文件
            </Button>
            <input
              ref="fileInputRef"
              type="file"
              accept=".json,application/json"
              class="hidden"
              @change="handleFileSelected"
            />
          </div>
          <Textarea
            v-model="importJsonText"
            rows="10"
            placeholder='{"schema_version": "1.0", "agent": {"name": "..."}}'
            class="font-mono text-[11.5px] leading-relaxed"
          />
          <div class="flex justify-end gap-2 pt-1">
            <Button variant="outline" size="sm" class="rounded-full text-xs" @click="open = false">
              取消
            </Button>
            <Button
              size="sm"
              class="rounded-full px-4 text-xs"
              :disabled="submitting || !hasImportText"
              @click="handleImport"
            >
              <Loader2 v-if="submitting" class="size-3.5 animate-spin" />
              导入为草稿
            </Button>
          </div>
        </TabsContent>
      </Tabs>
    </DialogContent>
  </Dialog>
</template>
