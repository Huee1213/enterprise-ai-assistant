<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  Brain,
  Database,
  FileText,
  Folder,
  Layers,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Settings2,
  ShieldAlert,
  Sparkles,
  Trash2,
} from '@lucide/vue'
import {
  createUserMemory,
  deleteUserMemory,
  fetchConversationContext,
  refreshConversationSummary,
  updateUserMemory,
} from '@/api/chat'
import { useInvalidateUserMemories, useUserMemoriesQuery } from '@/queries/chat'
import type {
  ChatMeta,
  ChatRuntimeConfig,
  Conversation,
  ConversationContextResponse,
} from '@/types'
import { formatUsdMicros } from '@/components/chat/chatMeta'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const FOLLOW_DEFAULT = '__default__'

interface Props {
  open: boolean
  initialTab?: 'params' | 'context' | 'memory'
  conversation: Conversation | null
  meta: ChatMeta | null
}

const props = withDefaults(defineProps<Props>(), {
  initialTab: 'params',
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  updateRuntimeConfig: [patch: ChatRuntimeConfig | null]
}>()

const activeTab = ref<'params' | 'context' | 'memory'>(props.initialTab)
const contextData = ref<ConversationContextResponse | null>(null)
const loadingContext = ref(false)
const refreshingSummary = ref(false)

// Memory management
const memSearch = ref('')
const newMemory = ref('')
const savingMemory = ref(false)
const editingFactId = ref<number | null>(null)
const editingFactContent = ref('')
const memoriesQuery = useUserMemoriesQuery(
  computed(() => memSearch.value),
  computed(() => props.open),
)
const invalidateMemories = useInvalidateUserMemories()

const isOpen = computed({
  get: () => props.open,
  set: (v: boolean) => emit('update:open', v),
})

const rc = computed<ChatRuntimeConfig>(() => props.conversation?.runtime_config ?? {})
const memories = computed(() => memoriesQuery.data.value?.items ?? [])
const recommendedModels = computed(() => props.meta?.recommended_models ?? [])

const selectedModelVal = computed(() => rc.value.model || FOLLOW_DEFAULT)
const temperatureVal = computed(() =>
  typeof rc.value.temperature === 'number' ? String(rc.value.temperature) : '',
)
const maxTokensVal = computed(() =>
  typeof rc.value.max_tokens === 'number' ? String(rc.value.max_tokens) : '',
)
const webSearchEnabled = computed(() =>
  typeof rc.value.enable_web_search === 'boolean'
    ? rc.value.enable_web_search
    : Boolean(props.meta?.enable_web_search ?? true),
)
const strictCitationEnabled = computed(() => Boolean(rc.value.strict_citation))
const memoryEnabled = computed(() => rc.value.enable_memory !== false)
const canvasContextEnabled = computed(() => Boolean(rc.value.include_canvas_context))

async function loadContext() {
  if (!props.conversation?.id) {
    contextData.value = null
    return
  }
  loadingContext.value = true
  try {
    contextData.value = await fetchConversationContext(props.conversation.id)
  } catch {
    contextData.value = null
  } finally {
    loadingContext.value = false
  }
}

watch(
  () => [props.open, props.conversation?.id, props.initialTab],
  ([opened]) => {
    if (opened) {
      activeTab.value = props.initialTab
      void loadContext()
    }
  },
)

function handleTabChange(val: string | number) {
  const s = String(val)
  if (s === 'params' || s === 'context' || s === 'memory') {
    activeTab.value = s
  }
}

function handleModelChange(val: unknown) {
  const v = typeof val === 'string' ? val : FOLLOW_DEFAULT
  emit('updateRuntimeConfig', { model: v === FOLLOW_DEFAULT ? null : v })
}

function handleTempBlur(ev: Event) {
  const raw = (ev.target as HTMLInputElement).value.trim()
  if (!raw) {
    emit('updateRuntimeConfig', { temperature: null })
    return
  }
  const num = Number(raw)
  if (Number.isFinite(num)) {
    emit('updateRuntimeConfig', { temperature: Math.max(0, Math.min(2, num)) })
  }
}

function handleMaxTokensBlur(ev: Event) {
  const raw = (ev.target as HTMLInputElement).value.trim()
  if (!raw) {
    emit('updateRuntimeConfig', { max_tokens: null })
    return
  }
  const num = Math.round(Number(raw))
  if (Number.isFinite(num)) {
    emit('updateRuntimeConfig', { max_tokens: Math.max(64, Math.min(128000, num)) })
  }
}

function handleWebSearchToggle(val: boolean) {
  emit('updateRuntimeConfig', { enable_web_search: val })
}

function handleStrictCitationToggle(val: boolean) {
  emit('updateRuntimeConfig', { strict_citation: val })
}

function handleMemoryToggle(val: boolean) {
  emit('updateRuntimeConfig', { enable_memory: val })
}

function handleCanvasToggle(val: boolean) {
  emit('updateRuntimeConfig', { include_canvas_context: val })
}

function handleResetParams() {
  emit('updateRuntimeConfig', null)
}

async function handleRefreshSummary() {
  if (!props.conversation?.id || refreshingSummary.value) return
  refreshingSummary.value = true
  try {
    const res = await refreshConversationSummary(props.conversation.id)
    if (contextData.value) {
      contextData.value = {
        ...contextData.value,
        summary: { id: res.id, summary: res.summary, updated_at: res.updated_at },
      }
    }
    toast.success('已刷新对话摘要')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '刷新摘要失败')
  } finally {
    refreshingSummary.value = false
  }
}

async function handleAddMemory() {
  const content = newMemory.value.trim()
  if (!content || savingMemory.value) return
  savingMemory.value = true
  try {
    await createUserMemory(content)
    newMemory.value = ''
    await invalidateMemories()
    void loadContext()
    toast.success('已添加长期记忆')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '添加失败')
  } finally {
    savingMemory.value = false
  }
}

function startEditMemory(id: number, content: string) {
  editingFactId.value = id
  editingFactContent.value = content
}

function cancelEditMemory() {
  editingFactId.value = null
  editingFactContent.value = ''
}

async function saveEditMemory(id: number) {
  const content = editingFactContent.value.trim()
  if (!content) return
  try {
    await updateUserMemory(id, content)
    editingFactId.value = null
    await invalidateMemories()
    void loadContext()
    toast.success('已更新记忆')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新失败')
  }
}

async function handleDeleteMemory(id: number) {
  try {
    await deleteUserMemory(id)
    await invalidateMemories()
    void loadContext()
    toast.success('已删除记忆')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  }
}
</script>

<template>
  <Sheet v-model:open="isOpen">
    <SheetContent side="right" class="flex w-[92vw] flex-col p-0 sm:max-w-lg">
      <SheetHeader class="border-b border-border px-5 py-4">
        <SheetTitle class="flex items-center gap-2 text-sm font-semibold">
          <Settings2 class="size-4 text-muted-foreground" />
          会话参数、上下文与记忆
        </SheetTitle>
        <SheetDescription class="text-xs">
          查看当前生效的指令与资源层级，调整单会话运行参数并管理个人长期记忆。
        </SheetDescription>
      </SheetHeader>

      <Tabs
        :model-value="activeTab"
        class="flex min-h-0 flex-1 flex-col"
        @update:model-value="handleTabChange"
      >
        <div class="border-b border-border px-5 pt-3 pb-2">
          <TabsList class="grid w-full grid-cols-3">
            <TabsTrigger value="params" class="gap-1.5 text-xs">
              <Settings2 class="size-3.5" />
              会话参数
            </TabsTrigger>
            <TabsTrigger value="context" class="gap-1.5 text-xs">
              <Layers class="size-3.5" />
              生效上下文
            </TabsTrigger>
            <TabsTrigger value="memory" class="gap-1.5 text-xs">
              <Brain class="size-3.5" />
              记忆与摘要
            </TabsTrigger>
          </TabsList>
        </div>

        <!-- Tab 1: Runtime Params -->
        <TabsContent value="params" class="mt-0 flex-1 space-y-5 overflow-y-auto px-5 py-4">
          <div v-if="!props.conversation" class="py-10 text-center text-xs text-muted-foreground">
            发送首条消息或创建对话后即可配置单会话参数覆盖。
          </div>
          <template v-else>
            <div class="space-y-1.5">
              <Label class="text-xs">模型覆盖</Label>
              <Select :model-value="selectedModelVal" @update:model-value="handleModelChange">
                <SelectTrigger class="h-8 text-xs">
                  <SelectValue placeholder="跟随智能体 / 全局默认" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem :value="FOLLOW_DEFAULT" class="text-xs">
                    跟随智能体 / 全局默认（{{ props.meta?.default_model || '默认' }}）
                  </SelectItem>
                  <SelectItem
                    v-for="m in recommendedModels"
                    :key="m.id"
                    :value="m.id"
                    class="text-xs font-mono"
                  >
                    {{ m.display_name }}
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div class="grid grid-cols-2 gap-3">
              <div class="space-y-1.5">
                <Label class="text-xs">温度（0 ~ 2）</Label>
                <Input
                  :model-value="temperatureVal"
                  type="number"
                  min="0"
                  max="2"
                  step="0.1"
                  placeholder="跟随默认"
                  class="h-8 font-mono text-xs tabular-nums"
                  @blur="handleTempBlur"
                />
              </div>
              <div class="space-y-1.5">
                <Label class="text-xs">最大输出 Token</Label>
                <Input
                  :model-value="maxTokensVal"
                  type="number"
                  min="64"
                  max="128000"
                  step="128"
                  placeholder="跟随默认"
                  class="h-8 font-mono text-xs tabular-nums"
                  @blur="handleMaxTokensBlur"
                />
              </div>
            </div>

            <div class="space-y-2.5 rounded-2xl border border-border bg-surface-subtle p-3.5">
              <div class="flex items-center justify-between gap-3">
                <div>
                  <p class="text-xs font-medium text-foreground">启用联网搜索</p>
                  <p class="text-[11px] text-muted-foreground">
                    允许 Agent 调用 SearXNG 检索实时网页
                  </p>
                </div>
                <Switch
                  :model-value="webSearchEnabled"
                  @update:model-value="handleWebSearchToggle"
                />
              </div>
              <div class="flex items-center justify-between gap-3 border-t border-border/60 pt-2.5">
                <div>
                  <p class="text-xs font-medium text-foreground">严格依据知识库引用</p>
                  <p class="text-[11px] text-muted-foreground">无命中片段时如实声明，抑制幻觉</p>
                </div>
                <Switch
                  :model-value="strictCitationEnabled"
                  @update:model-value="handleStrictCitationToggle"
                />
              </div>
              <div class="flex items-center justify-between gap-3 border-t border-border/60 pt-2.5">
                <div>
                  <p class="text-xs font-medium text-foreground">注入个人长期记忆</p>
                  <p class="text-[11px] text-muted-foreground">
                    关闭后本会话不读取也不自动提取记忆
                  </p>
                </div>
                <Switch :model-value="memoryEnabled" @update:model-value="handleMemoryToggle" />
              </div>
              <div class="flex items-center justify-between gap-3 border-t border-border/60 pt-2.5">
                <div>
                  <p class="text-xs font-medium text-foreground">提问时附带协作画布正文</p>
                  <p class="text-[11px] text-muted-foreground">
                    让左侧 AI 直接参考右侧文档进行修改解答
                  </p>
                </div>
                <Switch
                  :model-value="canvasContextEnabled"
                  @update:model-value="handleCanvasToggle"
                />
              </div>
            </div>

            <div class="flex justify-end">
              <Button
                variant="outline"
                size="xs"
                class="gap-1.5 rounded-full text-xs"
                @click="handleResetParams"
              >
                <RotateCcw class="size-3" />
                重置为全局与智能体默认
              </Button>
            </div>
          </template>
        </TabsContent>

        <!-- Tab 2: Effective Context Stack -->
        <TabsContent value="context" class="mt-0 flex-1 space-y-3 overflow-y-auto px-5 py-4">
          <div
            v-if="loadingContext"
            class="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground"
          >
            <Loader2 class="size-4 animate-spin" />
            正在汇总生效上下文...
          </div>
          <div v-else-if="!contextData" class="py-10 text-center text-xs text-muted-foreground">
            暂无可检视的对话上下文。
          </div>
          <template v-else>
            <!-- Usage Summary -->
            <div class="grid grid-cols-3 gap-2">
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[10.5px] text-muted-foreground">消息总数</p>
                <p class="mt-1 text-base font-semibold tabular-nums text-foreground">
                  {{ contextData.stats.message_count }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[10.5px] text-muted-foreground">累计 Token</p>
                <p class="mt-1 text-base font-semibold tabular-nums text-foreground">
                  {{ contextData.stats.total_tokens.toLocaleString() }}
                </p>
              </div>
              <div class="rounded-xl border border-border bg-surface-subtle p-3">
                <p class="text-[10.5px] text-muted-foreground">估算费用</p>
                <p class="mt-1 font-mono text-base font-semibold tabular-nums text-foreground">
                  {{ formatUsdMicros(contextData.stats.cost_usd_micros) }}
                </p>
              </div>
            </div>

            <!-- Context Stack Cards -->
            <div class="space-y-2 text-xs">
              <div class="rounded-xl border border-border bg-card p-3">
                <div class="flex items-center justify-between">
                  <span class="inline-flex items-center gap-1.5 font-medium text-foreground">
                    <ShieldAlert class="size-3.5 text-muted-foreground" />
                    工作空间策略
                  </span>
                  <span class="rounded-full bg-surface-pill px-2 py-0.5 text-[10.5px]">
                    {{ contextData.workspace_policy.hitl_enforced ? '强制 HITL 审批' : '常规策略' }}
                  </span>
                </div>
                <p class="mt-1 text-[11px] text-muted-foreground">
                  {{ contextData.workspace_policy.name }} · Checkpointer Epoch #{{
                    contextData.checkpoint_epoch
                  }}
                </p>
              </div>

              <div v-if="contextData.agent" class="rounded-xl border border-border bg-card p-3">
                <div class="flex items-center justify-between">
                  <span class="inline-flex items-center gap-1.5 font-medium text-foreground">
                    <Sparkles class="size-3.5 text-muted-foreground" />
                    当前智能体
                  </span>
                  <span class="font-mono text-[10.5px] text-muted-foreground">
                    {{ contextData.agent.model || contextData.global_defaults.model }}
                  </span>
                </div>
                <p class="mt-1 text-[11px] text-muted-foreground">{{ contextData.agent.name }}</p>
              </div>

              <div v-if="contextData.folder" class="rounded-xl border border-border bg-card p-3">
                <div class="flex items-center justify-between">
                  <span class="inline-flex items-center gap-1.5 font-medium text-foreground">
                    <Folder class="size-3.5 text-muted-foreground" />
                    所属文件夹指令
                  </span>
                  <span class="text-[11px] text-muted-foreground">{{
                    contextData.folder.name
                  }}</span>
                </div>
                <p
                  v-if="contextData.folder.has_instructions"
                  class="mt-1.5 line-clamp-3 rounded-lg bg-surface-subtle p-2 text-[11px] leading-relaxed text-muted-foreground"
                >
                  {{ contextData.folder.system_prompt }}
                </p>
              </div>

              <div v-if="contextData.prompt" class="rounded-xl border border-border bg-card p-3">
                <div class="flex items-center justify-between">
                  <span class="inline-flex items-center gap-1.5 font-medium text-foreground">
                    <FileText class="size-3.5 text-muted-foreground" />
                    绑定提示词模板
                  </span>
                  <span class="font-mono text-[10.5px] text-muted-foreground">
                    v{{ contextData.prompt.current_version }}
                  </span>
                </div>
                <p class="mt-1 text-[11px] text-muted-foreground">{{ contextData.prompt.name }}</p>
              </div>

              <div class="rounded-xl border border-border bg-card p-3">
                <span class="inline-flex items-center gap-1.5 font-medium text-foreground">
                  <Database class="size-3.5 text-muted-foreground" />
                  检索知识库范围
                </span>
                <div v-if="contextData.knowledge_bases.length" class="mt-2 flex flex-wrap gap-1.5">
                  <span
                    v-for="kb in contextData.knowledge_bases"
                    :key="kb.id"
                    class="rounded-full bg-surface-pill px-2.5 py-0.5 text-[11px] text-foreground/85"
                  >
                    {{ kb.name }}
                  </span>
                </div>
                <p v-else class="mt-1 text-[11px] text-muted-foreground">全部有权限的企业知识库</p>
              </div>

              <div
                v-if="contextData.active_attachments.length"
                class="rounded-xl border border-border bg-card p-3"
              >
                <p class="font-medium text-foreground">
                  活跃临时附件（{{ contextData.active_attachments.length }}）
                </p>
                <ul class="mt-1.5 space-y-1 text-[11px] text-muted-foreground">
                  <li v-for="att in contextData.active_attachments" :key="att.id" class="truncate">
                    · {{ att.relative_path || att.filename }}
                  </li>
                </ul>
              </div>
            </div>
          </template>
        </TabsContent>

        <!-- Tab 3: Memory & Summary -->
        <TabsContent value="memory" class="mt-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <!-- Conversation Summary -->
          <div class="rounded-2xl border border-border bg-surface-subtle p-3.5">
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-semibold text-foreground">当前对话摘要</span>
              <Button
                variant="outline"
                size="xs"
                class="h-6 gap-1 rounded-full px-2.5 text-[11px]"
                :disabled="!props.conversation || refreshingSummary"
                @click="handleRefreshSummary"
              >
                <RefreshCw class="size-3" :class="refreshingSummary ? 'animate-spin' : ''" />
                刷新摘要
              </Button>
            </div>
            <p
              v-if="contextData?.summary?.summary"
              class="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-foreground/90"
            >
              {{ contextData.summary.summary }}
            </p>
            <p v-else class="mt-2 text-[11.5px] text-muted-foreground">
              暂无摘要（对话满 6 条自动生成，或点击右上角手动生成）。
            </p>
          </div>

          <!-- Personal Memories Self-Service -->
          <div class="space-y-3">
            <div class="flex items-center justify-between">
              <span class="text-xs font-semibold text-foreground">个人长期记忆</span>
              <span class="text-[11px] tabular-nums text-muted-foreground">
                共 {{ memories.length }} 条
              </span>
            </div>

            <div class="flex gap-2">
              <Input
                v-model="newMemory"
                placeholder="手动添加一条偏好或背景事实..."
                class="h-8 text-xs"
              />
              <Button
                size="xs"
                class="h-8 shrink-0 gap-1 rounded-full px-3 text-xs"
                :disabled="!newMemory.trim() || savingMemory"
                @click="handleAddMemory"
              >
                <Plus class="size-3.5" />
                添加
              </Button>
            </div>

            <div class="relative">
              <Search class="absolute top-2 left-2.5 size-3.5 text-muted-foreground" />
              <Input v-model="memSearch" placeholder="搜索个人记忆..." class="h-7.5 pl-8 text-xs" />
            </div>

            <div class="space-y-2">
              <div
                v-if="!memories.length"
                class="rounded-xl border border-dashed border-border py-8 text-center text-xs text-muted-foreground"
              >
                暂无个人记忆记录
              </div>
              <div
                v-for="fact in memories"
                :key="fact.id"
                class="rounded-xl border border-border bg-card p-3 text-xs"
              >
                <template v-if="editingFactId === fact.id">
                  <Input v-model="editingFactContent" class="h-7.5 text-xs" />
                  <div class="mt-2 flex justify-end gap-1.5">
                    <Button
                      variant="outline"
                      size="xs"
                      class="rounded-full text-[11px]"
                      @click="cancelEditMemory"
                    >
                      取消
                    </Button>
                    <Button
                      size="xs"
                      class="rounded-full text-[11px]"
                      @click="saveEditMemory(fact.id)"
                    >
                      保存
                    </Button>
                  </div>
                </template>
                <div v-else class="flex items-start justify-between gap-2">
                  <p class="min-w-0 flex-1 leading-relaxed text-foreground/90">
                    {{ fact.content }}
                  </p>
                  <div class="flex shrink-0 items-center gap-1">
                    <Button
                      variant="ghost"
                      size="icon-xs"
                      class="size-6 rounded-full text-muted-foreground hover:text-foreground"
                      aria-label="编辑记忆"
                      @click="startEditMemory(fact.id, fact.content)"
                    >
                      <Settings2 class="size-3" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon-xs"
                      class="size-6 rounded-full text-muted-foreground hover:text-destructive"
                      aria-label="删除记忆"
                      @click="handleDeleteMemory(fact.id)"
                    >
                      <Trash2 class="size-3" />
                    </Button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </SheetContent>
  </Sheet>
</template>
