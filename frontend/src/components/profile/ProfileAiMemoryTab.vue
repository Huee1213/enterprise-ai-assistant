<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  Bot,
  Brain,
  Check,
  Database,
  Download,
  Loader2,
  Monitor,
  Moon,
  Pencil,
  Plus,
  RotateCcw,
  Save,
  Search,
  Sparkles,
  Sun,
  Trash2,
  X,
} from '@lucide/vue'
import { createUserMemory, deleteUserMemory, updateUserMemory } from '@/api/chat'
import { clearAllUserMemoriesApi } from '@/api/profile'
import { useAgentProfilesQuery } from '@/queries/agents'
import { useChatMetaQuery, useInvalidateUserMemories, useUserMemoriesQuery } from '@/queries/chat'
import { usePreferencesStore } from '@/stores/preferences'
import { useThemeStore } from '@/stores/theme'
import type {
  AiReplyLanguage,
  AiReplyStyle,
  ProfileOverview,
  SendShortcut,
  ThemeMode,
} from '@/types'
import { formatDateTime } from '@/utils/format'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

const FOLLOW_DEFAULT = '__default__'

const props = defineProps<{
  overview: ProfileOverview | null
  exporting?: boolean
}>()

const emit = defineEmits<{
  export: []
  updated: []
}>()

const theme = useThemeStore()
const preferences = usePreferencesStore()

const agentsQuery = useAgentProfilesQuery(true)
const chatMetaQuery = useChatMetaQuery()

// Local draft for AI personalization instructions
const draftStyle = ref<AiReplyStyle>(preferences.aiReplyStyle)
const draftLanguage = ref<AiReplyLanguage>(preferences.aiReplyLanguage)
const draftInstructions = ref(preferences.aiCustomInstructions)
const draftAutoExtract = ref(preferences.memoryAutoExtract)
const savingAi = ref(false)

watch(
  () => [
    preferences.aiReplyStyle,
    preferences.aiReplyLanguage,
    preferences.aiCustomInstructions,
    preferences.memoryAutoExtract,
  ],
  () => {
    draftStyle.value = preferences.aiReplyStyle
    draftLanguage.value = preferences.aiReplyLanguage
    draftInstructions.value = preferences.aiCustomInstructions
    draftAutoExtract.value = preferences.memoryAutoExtract
  },
)

const aiDirty = computed(
  () =>
    draftStyle.value !== preferences.aiReplyStyle ||
    draftLanguage.value !== preferences.aiReplyLanguage ||
    draftInstructions.value !== preferences.aiCustomInstructions ||
    draftAutoExtract.value !== preferences.memoryAutoExtract,
)

const STYLE_OPTIONS: Array<{ value: AiReplyStyle; label: string; desc: string }> = [
  { value: 'balanced', label: '均衡默认', desc: '兼顾准确度与可读性，适配多数任务。' },
  { value: 'concise', label: '简洁直达', desc: '优先给出结论与要点，减少冗余铺垫。' },
  { value: 'detailed', label: '详尽深入', desc: '展开背景、步骤、边界条件与示例说明。' },
  { value: 'structured', label: '结构化清单', desc: '多用标题、编号列表与对比表格呈现。' },
]

const LANGUAGE_OPTIONS: Array<{ value: AiReplyLanguage; label: string }> = [
  { value: 'auto', label: '跟随提问语言' },
  { value: 'zh-CN', label: '默认简体中文' },
  { value: 'en', label: '默认 English' },
]

const INSTRUCTION_PRESETS: Array<{ label: string; text: string }> = [
  {
    label: '代码专家',
    text: '讨论技术方案时直接给出可运行代码片段与复杂度分析，指出潜在边界条件与安全隐患，避免泛泛而谈。',
  },
  {
    label: '高管摘要',
    text: '优先输出 3 条以内核心结论与行动建议，关键数据使用列表对齐，再按需展开支撑细节与风险提示。',
  },
  {
    label: '教学拆解',
    text: '面对复杂概念请先用通俗类比建立直觉，再分步骤推导细节，最后附带 1-2 个自检小例子。',
  },
]

const THEME_OPTIONS: Array<{ value: ThemeMode; label: string; icon: typeof Sun }> = [
  { value: 'system', label: '跟随系统', icon: Monitor },
  { value: 'light', label: '浅色模式', icon: Sun },
  { value: 'dark', label: '深色模式', icon: Moon },
]

const agents = computed(() => agentsQuery.data.value ?? [])
const recommendedModels = computed(() => chatMetaQuery.data.value?.recommended_models ?? [])
const selectedAgentVal = computed(() => preferences.defaultAgentId || FOLLOW_DEFAULT)
const selectedModelVal = computed(() => preferences.defaultModel || FOLLOW_DEFAULT)

function selectStyle(val: AiReplyStyle) {
  draftStyle.value = val
}

function selectLanguage(val: AiReplyLanguage) {
  draftLanguage.value = val
}

function applyPreset(text: string) {
  draftInstructions.value = text
}

function resetAiDraft() {
  draftStyle.value = preferences.aiReplyStyle
  draftLanguage.value = preferences.aiReplyLanguage
  draftInstructions.value = preferences.aiCustomInstructions
  draftAutoExtract.value = preferences.memoryAutoExtract
}

async function saveAiPersonalization() {
  if (!aiDirty.value || savingAi.value) return
  savingAi.value = true
  try {
    await preferences.savePreferences({
      ai_reply_style: draftStyle.value,
      ai_reply_language: draftLanguage.value,
      ai_custom_instructions: draftInstructions.value.trim(),
      memory_auto_extract: draftAutoExtract.value,
    })
    toast.success('AI 个性化偏好已保存，将在新对话中自动生效')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存个性化偏好失败')
  } finally {
    savingAi.value = false
  }
}

async function selectTheme(mode: ThemeMode) {
  try {
    await preferences.savePreferences({ theme_mode: mode })
    const label = mode === 'system' ? '跟随系统' : mode === 'light' ? '浅色模式' : '深色模式'
    toast.success(`外观已切换为「${label}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存外观偏好失败')
  }
}

async function selectChatMode(mode: 'agent' | 'rag') {
  try {
    await preferences.savePreferences({ default_chat_mode: mode })
    toast.success(`默认对话模式已设为「${mode === 'agent' ? 'Agent 智能体' : '纯 RAG 检索'}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存对话偏好失败')
  }
}

async function selectShortcut(shortcut: SendShortcut) {
  try {
    await preferences.savePreferences({ send_shortcut: shortcut })
    toast.success(
      `发送快捷键已设为「${shortcut === 'enter' ? 'Enter 发送' : 'Ctrl/⌘ + Enter 发送'}」`,
    )
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存快捷键偏好失败')
  }
}

async function toggleAutoCanvas(checked: boolean) {
  try {
    await preferences.savePreferences({ auto_create_canvas: checked })
    toast.success(checked ? '新建对话时将默认创建画布' : '新建对话时不再自动创建画布')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存画布偏好失败')
  }
}

async function handleDefaultAgentChange(val: unknown) {
  const v = typeof val === 'string' ? val : FOLLOW_DEFAULT
  try {
    await preferences.savePreferences({ default_agent_id: v === FOLLOW_DEFAULT ? null : v })
    toast.success('已更新默认智能体偏好')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存默认智能体失败')
  }
}

async function handleDefaultModelChange(val: unknown) {
  const v = typeof val === 'string' ? val : FOLLOW_DEFAULT
  try {
    await preferences.savePreferences({ default_model: v === FOLLOW_DEFAULT ? null : v })
    toast.success('已更新默认模型偏好')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存默认模型失败')
  }
}

// Memory management
const memSearch = ref('')
const newMemory = ref('')
const addingMemory = ref(false)
const editingId = ref<number | null>(null)
const editingContent = ref('')
const savingEdit = ref(false)
const deleteTarget = ref<{ id: number; content: string } | null>(null)
const clearAllOpen = ref(false)
const mutatingMemory = ref(false)

const memoriesQuery = useUserMemoriesQuery(memSearch, true)
const invalidateMemories = useInvalidateUserMemories()

const memories = computed(() => memoriesQuery.data.value?.items ?? [])
const memoryTotal = computed(() => memoriesQuery.data.value?.total ?? memories.value.length)
const memoryQuotaPct = computed(() => Math.min(100, Math.round((memoryTotal.value / 200) * 100)))

async function handleAddMemory() {
  const content = newMemory.value.trim()
  if (!content || addingMemory.value) return
  addingMemory.value = true
  try {
    await createUserMemory(content)
    newMemory.value = ''
    await invalidateMemories()
    toast.success('已添加长期记忆')
    emit('updated')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '添加记忆失败')
  } finally {
    addingMemory.value = false
  }
}

function startEditMemory(item: { id: number; content: string }) {
  editingId.value = item.id
  editingContent.value = item.content
}

function cancelEditMemory() {
  editingId.value = null
  editingContent.value = ''
}

async function saveEditMemory() {
  if (editingId.value === null || !editingContent.value.trim() || savingEdit.value) return
  savingEdit.value = true
  try {
    await updateUserMemory(editingId.value, editingContent.value.trim())
    editingId.value = null
    editingContent.value = ''
    await invalidateMemories()
    toast.success('记忆内容已更新')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '更新记忆失败')
  } finally {
    savingEdit.value = false
  }
}

function askDeleteMemory(item: { id: number; content: string }) {
  deleteTarget.value = item
}

function cancelDeleteMemory() {
  deleteTarget.value = null
}

async function confirmDeleteMemory() {
  if (!deleteTarget.value || mutatingMemory.value) return
  mutatingMemory.value = true
  try {
    await deleteUserMemory(deleteTarget.value.id)
    deleteTarget.value = null
    await invalidateMemories()
    toast.success('已删除该条记忆')
    emit('updated')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除记忆失败')
  } finally {
    mutatingMemory.value = false
  }
}

function askClearAllMemories() {
  clearAllOpen.value = true
}

function cancelClearAllMemories() {
  clearAllOpen.value = false
}

async function confirmClearAllMemories() {
  if (mutatingMemory.value) return
  mutatingMemory.value = true
  try {
    const res = await clearAllUserMemoriesApi()
    clearAllOpen.value = false
    await invalidateMemories()
    toast.success(`已清空 ${res.deleted_count} 条长期记忆`)
    emit('updated')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '清空记忆失败')
  } finally {
    mutatingMemory.value = false
  }
}

function triggerExport() {
  emit('export')
}

const assets = computed(() => props.overview?.assets)
</script>

<template>
  <div class="space-y-5">
    <!-- AI Personalization Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <Sparkles class="size-4" />
            AI 个性化回复指令
          </h2>
          <p class="mt-0.5 text-[11.5px] text-muted-foreground">
            在不违背企业规则与知识库事实的前提下，自动注入到你的 Agent / RAG 对话系统提示词。
          </p>
        </div>
        <Badge v-if="aiDirty" variant="secondary" class="rounded-full text-[10.5px]">
          待保存
        </Badge>
      </div>

      <div class="space-y-2 border-t border-border/60 pt-4">
        <p class="text-xs font-medium">回复风格</p>
        <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <button
            v-for="opt in STYLE_OPTIONS"
            :key="opt.value"
            type="button"
            class="rounded-xl border p-3 text-left transition-all duration-150 active:scale-[0.98]"
            :class="
              draftStyle === opt.value
                ? 'border-foreground/45 bg-surface-subtle shadow-xs'
                : 'border-border bg-card hover:bg-surface-subtle'
            "
            @click="selectStyle(opt.value)"
          >
            <p class="text-xs font-medium">{{ opt.label }}</p>
            <p class="mt-1 text-[11px] leading-relaxed text-muted-foreground">{{ opt.desc }}</p>
          </button>
        </div>
      </div>

      <div
        class="flex flex-wrap items-center justify-between gap-3 border-t border-border/60 pt-3.5"
      >
        <p class="text-xs font-medium">默认回复语言</p>
        <div class="flex flex-wrap gap-1 rounded-full border border-border bg-surface-subtle p-0.5">
          <button
            v-for="opt in LANGUAGE_OPTIONS"
            :key="opt.value"
            type="button"
            class="rounded-full px-3 py-1 text-[11.5px] font-medium transition-all"
            :class="
              draftLanguage === opt.value
                ? 'bg-primary text-primary-foreground'
                : 'text-muted-foreground hover:text-foreground'
            "
            @click="selectLanguage(opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>
      </div>

      <div class="space-y-2 border-t border-border/60 pt-3.5">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <Label class="text-xs font-medium">个人自定义指令</Label>
          <div class="flex flex-wrap items-center gap-1.5">
            <span class="text-[11px] text-muted-foreground">快捷模板：</span>
            <button
              v-for="preset in INSTRUCTION_PRESETS"
              :key="preset.label"
              type="button"
              class="rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] text-muted-foreground transition-colors hover:border-foreground/30 hover:text-foreground"
              @click="applyPreset(preset.text)"
            >
              {{ preset.label }}
            </button>
          </div>
        </div>
        <Textarea
          v-model="draftInstructions"
          maxlength="1000"
          rows="3"
          placeholder="例如：我是后端工程师，分析排查方案时请优先列出日志关键词与 SQL 诊断语句..."
          class="resize-none text-xs"
        />
        <div class="flex items-center justify-between text-[11px] text-muted-foreground">
          <span>留空表示仅使用默认系统与文件夹指令。</span>
          <span class="font-mono tabular-nums">{{ draftInstructions.length }} / 1000</span>
        </div>
      </div>

      <div class="flex items-center justify-between gap-4 border-t border-border/60 pt-3.5">
        <div>
          <p class="text-xs font-medium">对话后自动提取长期记忆</p>
          <p class="text-[11px] text-muted-foreground">
            关闭后不再自动沉淀新事实，但仍保留并可手动管理已有长期记忆。
          </p>
        </div>
        <Switch v-model="draftAutoExtract" />
      </div>

      <div class="flex justify-end gap-2 border-t border-border/60 pt-3.5">
        <Button
          type="button"
          variant="outline"
          size="sm"
          class="rounded-full text-xs"
          :disabled="!aiDirty || savingAi"
          @click="resetAiDraft"
        >
          <RotateCcw class="size-3.5" />
          重置
        </Button>
        <Button
          type="button"
          size="sm"
          class="rounded-full px-5 text-xs"
          :disabled="!aiDirty || savingAi"
          @click="saveAiPersonalization"
        >
          <Loader2 v-if="savingAi" class="size-3.5 animate-spin" />
          <Save v-else class="size-3.5" />
          保存偏好
        </Button>
      </div>
    </div>

    <!-- Appearance & Default Context Preferences -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div>
        <h2 class="text-sm font-semibold">外观与默认对话上下文</h2>
        <p class="mt-0.5 text-[11.5px] text-muted-foreground">
          即时保存并同步至云端账号，新开对话时自动继承默认智能体与模型偏好。
        </p>
      </div>

      <div
        class="flex flex-wrap items-center justify-between gap-3 border-t border-border/60 pt-3.5"
      >
        <p class="text-xs font-medium">界面主题</p>
        <div class="flex gap-1 rounded-full border border-border bg-surface-subtle p-0.5">
          <button
            v-for="opt in THEME_OPTIONS"
            :key="opt.value"
            type="button"
            class="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11.5px] font-medium transition-all"
            :class="
              theme.mode === opt.value
                ? 'bg-primary text-primary-foreground'
                : 'text-muted-foreground hover:text-foreground'
            "
            @click="selectTheme(opt.value)"
          >
            <component :is="opt.icon" class="size-3.5" />
            {{ opt.label }}
          </button>
        </div>
      </div>

      <div class="grid gap-3 border-t border-border/60 pt-3.5 sm:grid-cols-2">
        <div class="space-y-1.5">
          <Label class="text-xs">默认智能体</Label>
          <Select :model-value="selectedAgentVal" @update:model-value="handleDefaultAgentChange">
            <SelectTrigger class="text-xs">
              <SelectValue placeholder="跟随系统默认智能体" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem :value="FOLLOW_DEFAULT" class="text-xs">跟随系统默认</SelectItem>
              <SelectItem v-for="ag in agents" :key="ag.id" :value="ag.id" class="text-xs">
                {{ ag.name }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div class="space-y-1.5">
          <Label class="text-xs">默认模型</Label>
          <Select :model-value="selectedModelVal" @update:model-value="handleDefaultModelChange">
            <SelectTrigger class="text-xs">
              <SelectValue placeholder="跟随空间/智能体默认" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem :value="FOLLOW_DEFAULT" class="text-xs">跟随空间 / 智能体默认</SelectItem>
              <SelectItem v-for="m in recommendedModels" :key="m.id" :value="m.id" class="text-xs">
                {{ m.display_name || m.id }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <div class="grid gap-2 border-t border-border/60 pt-3.5 sm:grid-cols-2">
        <button
          type="button"
          class="flex items-start gap-2.5 rounded-xl border p-3 text-left transition-all"
          :class="
            preferences.defaultChatMode === 'agent'
              ? 'border-foreground/45 bg-surface-subtle shadow-xs'
              : 'border-border bg-card hover:bg-surface-subtle'
          "
          @click="selectChatMode('agent')"
        >
          <Bot class="mt-0.5 size-4 shrink-0" />
          <div>
            <p class="text-xs font-medium">Agent 智能体模式</p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">自主规划调用知识库、搜索与 MCP。</p>
          </div>
        </button>
        <button
          type="button"
          class="flex items-start gap-2.5 rounded-xl border p-3 text-left transition-all"
          :class="
            preferences.defaultChatMode === 'rag'
              ? 'border-foreground/45 bg-surface-subtle shadow-xs'
              : 'border-border bg-card hover:bg-surface-subtle'
          "
          @click="selectChatMode('rag')"
        >
          <Database class="mt-0.5 size-4 shrink-0" />
          <div>
            <p class="text-xs font-medium">纯 RAG 知识库模式</p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">直接基于知识库检索，响应更快。</p>
          </div>
        </button>
      </div>

      <div
        class="flex flex-wrap items-center justify-between gap-3 border-t border-border/60 pt-3.5"
      >
        <p class="text-xs font-medium">发送快捷键（自动守卫中文输入法）</p>
        <div
          class="flex items-center gap-1 rounded-full border border-border bg-surface-subtle p-0.5"
        >
          <button
            type="button"
            class="rounded-full px-3 py-1 text-[11.5px] font-medium transition-all"
            :class="
              preferences.sendShortcut === 'enter'
                ? 'bg-primary text-primary-foreground'
                : 'text-muted-foreground hover:text-foreground'
            "
            @click="selectShortcut('enter')"
          >
            Enter 发送
          </button>
          <button
            type="button"
            class="rounded-full px-3 py-1 text-[11.5px] font-medium transition-all"
            :class="
              preferences.sendShortcut === 'ctrl_enter'
                ? 'bg-primary text-primary-foreground'
                : 'text-muted-foreground hover:text-foreground'
            "
            @click="selectShortcut('ctrl_enter')"
          >
            Ctrl/⌘ + Enter
          </button>
        </div>
      </div>

      <div class="flex items-center justify-between gap-4 border-t border-border/60 pt-3.5">
        <div>
          <p class="text-xs font-medium">新建对话时默认创建协作画布</p>
          <p class="text-[11px] text-muted-foreground">自动关联可编辑 Tiptap 文档画布。</p>
        </div>
        <Switch
          :model-value="preferences.autoCreateCanvas"
          @update:model-value="toggleAutoCanvas"
        />
      </div>
    </div>

    <!-- Personal Long-term Memory Center -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <Brain class="size-4" />
            个人长期记忆中心
          </h2>
          <p class="mt-0.5 text-[11.5px] text-muted-foreground">
            管理助手为你记住的稳定偏好与背景事实（上限 200 条）。
          </p>
        </div>
        <div class="flex items-center gap-2">
          <span class="font-mono text-xs text-muted-foreground tabular-nums">
            {{ memoryTotal }} / 200
          </span>
          <Button
            type="button"
            variant="outline"
            size="xs"
            class="rounded-full text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
            :disabled="memoryTotal === 0 || mutatingMemory"
            @click="askClearAllMemories"
          >
            <Trash2 class="size-3.5" />
            清空全部
          </Button>
        </div>
      </div>

      <Progress :model-value="memoryQuotaPct" class="h-1.5" />

      <div class="grid gap-2 sm:grid-cols-12">
        <div class="relative sm:col-span-5">
          <Search
            class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <Input v-model="memSearch" placeholder="搜索记忆内容..." class="pl-8 text-xs" />
        </div>
        <div class="flex gap-2 sm:col-span-7">
          <Input
            v-model="newMemory"
            maxlength="200"
            placeholder="新增记忆，例如：我负责企业财务合规审计报告..."
            class="flex-1 text-xs"
            @keydown.enter="handleAddMemory"
          />
          <Button
            type="button"
            size="sm"
            class="shrink-0 rounded-full px-4 text-xs"
            :disabled="!newMemory.trim() || addingMemory"
            @click="handleAddMemory"
          >
            <Loader2 v-if="addingMemory" class="size-3.5 animate-spin" />
            <Plus v-else class="size-3.5" />
            添加
          </Button>
        </div>
      </div>

      <div
        v-if="!memories.length"
        class="rounded-xl border border-dashed border-border py-8 text-center text-xs text-muted-foreground"
      >
        暂无长期记忆记录
      </div>
      <div v-else class="overflow-hidden rounded-xl border border-border">
        <div class="divide-y divide-border/70">
          <div
            v-for="item in memories"
            :key="item.id"
            class="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs hover:bg-surface-subtle"
          >
            <template v-if="editingId === item.id">
              <Input
                v-model="editingContent"
                maxlength="200"
                class="flex-1 text-xs"
                @keydown.enter="saveEditMemory"
              />
              <div class="flex items-center gap-1">
                <Button
                  type="button"
                  size="icon-xs"
                  variant="ghost"
                  aria-label="保存记忆修改"
                  :disabled="savingEdit"
                  @click="saveEditMemory"
                >
                  <Check class="size-3.5 text-emerald-600" />
                </Button>
                <Button
                  type="button"
                  size="icon-xs"
                  variant="ghost"
                  aria-label="取消编辑"
                  @click="cancelEditMemory"
                >
                  <X class="size-3.5" />
                </Button>
              </div>
            </template>
            <template v-else>
              <div class="min-w-0 flex-1">
                <p class="break-words text-foreground">{{ item.content }}</p>
                <p class="mt-0.5 text-[10.5px] text-muted-foreground tabular-nums">
                  更新于 {{ formatDateTime(item.updated_at) }}
                </p>
              </div>
              <div class="flex shrink-0 items-center gap-1">
                <Button
                  type="button"
                  size="icon-xs"
                  variant="ghost"
                  aria-label="编辑记忆"
                  @click="startEditMemory(item)"
                >
                  <Pencil class="size-3.5 text-muted-foreground" />
                </Button>
                <Button
                  type="button"
                  size="icon-xs"
                  variant="ghost"
                  aria-label="删除记忆"
                  @click="askDeleteMemory(item)"
                >
                  <Trash2 class="size-3.5 text-muted-foreground hover:text-destructive" />
                </Button>
              </div>
            </template>
          </div>
        </div>
      </div>
    </div>

    <!-- Personal Data Summary & Export -->
    <div
      class="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border bg-card p-5"
    >
      <div class="space-y-1">
        <h2 class="text-sm font-semibold">我的对话与数据资产</h2>
        <p class="text-[11.5px] text-muted-foreground tabular-nums">
          对话 {{ assets?.conversation_count ?? 0 }} · 消息 {{ assets?.message_count ?? 0 }} · 摘要
          {{ assets?.summary_count ?? 0 }} · 文件夹 {{ assets?.folder_count ?? 0 }} · 画布
          {{ assets?.artifact_count ?? 0 }} · 提示词 {{ assets?.prompt_count ?? 0 }}
        </p>
      </div>
      <Button
        type="button"
        variant="outline"
        size="sm"
        class="rounded-full px-4 text-xs"
        :disabled="exporting"
        @click="triggerExport"
      >
        <Loader2 v-if="exporting" class="size-3.5 animate-spin" />
        <Download v-else class="size-3.5" />
        导出个人数据 JSON
      </Button>
    </div>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除长期记忆"
      :message="`确定删除记忆「${deleteTarget?.content || ''}」？`"
      confirm-text="确认删除"
      destructive
      :loading="mutatingMemory"
      @confirm="confirmDeleteMemory"
      @cancel="cancelDeleteMemory"
    />

    <ConfirmDialog
      :open="clearAllOpen"
      title="清空全部长期记忆"
      :message="`确定永久清空你的全部 ${memoryTotal} 条长期记忆？此操作无法撤销。`"
      confirm-text="确认清空"
      destructive
      :loading="mutatingMemory"
      @confirm="confirmClearAllMemories"
      @cancel="cancelClearAllMemories"
    />
  </div>
</template>
