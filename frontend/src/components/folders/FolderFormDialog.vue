<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Bot, Database, Loader2, Sparkles } from '@lucide/vue'
import { createFolder, updateFolder } from '@/api/folders'
import { useAgentProfilesQuery } from '@/queries/agents'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import { useInvalidateFolders } from '@/queries/folders'
import type { ConversationFolder, FolderColorKey, FolderIconKey } from '@/types'
import { FOLDER_COLOR_OPTIONS, FOLDER_ICON_OPTIONS } from '@/components/folders/folderMeta'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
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

const INHERIT_AGENT = '__inherit__'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  folder?: ConversationFolder | null
}>()

const emit = defineEmits<{
  saved: [folder: ConversationFolder]
}>()

const invalidateFolders = useInvalidateFolders()
const kbQuery = useKnowledgeBasesQuery(false)
const agentsQuery = useAgentProfilesQuery(open, 'available')

const name = ref('')
const description = ref('')
const icon = ref<FolderIconKey>('folder')
const color = ref<FolderColorKey>('neutral')
const isPinned = ref(false)
const defaultMode = ref<'inherit' | 'agent' | 'rag'>('inherit')
const defaultAgentId = ref<string>(INHERIT_AGENT)
const defaultKbIds = ref<string[]>([])
const systemPrompt = ref('')
const saving = ref(false)

const isEditing = computed(() => Boolean(props.folder?.id))
const knowledgeBases = computed(() => kbQuery.data.value ?? [])
const availableAgents = computed(() => agentsQuery.data.value ?? [])
const promptLength = computed(() => systemPrompt.value.length)

function syncFromProps() {
  const f = props.folder
  if (f) {
    name.value = f.name || ''
    description.value = f.description || ''
    icon.value = f.icon || 'folder'
    color.value = f.color || 'neutral'
    isPinned.value = Boolean(f.is_pinned)
    defaultMode.value =
      f.default_mode === 'agent' || f.default_mode === 'rag' ? f.default_mode : 'inherit'
    defaultAgentId.value = f.default_agent_id || INHERIT_AGENT
    defaultKbIds.value = Array.isArray(f.default_kb_ids) ? [...f.default_kb_ids] : []
    systemPrompt.value = f.system_prompt || ''
  } else {
    name.value = ''
    description.value = ''
    icon.value = 'folder'
    color.value = 'neutral'
    isPinned.value = false
    defaultMode.value = 'inherit'
    defaultAgentId.value = INHERIT_AGENT
    defaultKbIds.value = []
    systemPrompt.value = ''
  }
}

watch(open, (val) => {
  if (val) {
    syncFromProps()
  }
})

function toggleKb(kbId: string) {
  if (defaultKbIds.value.includes(kbId)) {
    defaultKbIds.value = defaultKbIds.value.filter((id) => id !== kbId)
  } else {
    defaultKbIds.value = [...defaultKbIds.value, kbId]
  }
}

function setDefaultMode(mode: 'inherit' | 'agent' | 'rag') {
  defaultMode.value = mode
}

function handleDefaultAgentChange(val: unknown) {
  defaultAgentId.value = typeof val === 'string' && val ? val : INHERIT_AGENT
}

function handleCancel() {
  if (!saving.value) {
    open.value = false
  }
}

async function handleSubmit() {
  const cleanName = name.value.trim()
  if (!cleanName || saving.value) return
  saving.value = true
  try {
    const payload = {
      name: cleanName,
      description: description.value.trim(),
      icon: icon.value,
      color: color.value,
      is_pinned: isPinned.value,
      default_mode: defaultMode.value === 'inherit' ? null : defaultMode.value,
      default_agent_id: defaultAgentId.value === INHERIT_AGENT ? null : defaultAgentId.value,
      default_kb_ids: [...defaultKbIds.value],
      system_prompt: systemPrompt.value.trim(),
    }
    const result = props.folder?.id
      ? await updateFolder(props.folder.id, payload)
      : await createFolder(payload)
    await invalidateFolders()
    toast.success(isEditing.value ? '已更新文件夹设置' : '已创建文件夹')
    emit('saved', result)
    open.value = false
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存文件夹失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-md">
      <DialogHeader>
        <DialogTitle class="text-sm font-semibold">
          {{ isEditing ? '编辑文件夹与默认上下文' : '新建对话文件夹' }}
        </DialogTitle>
        <DialogDescription class="text-xs">
          按业务主题归档对话，可选配置默认模式、知识库与专属系统指令。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 pt-1">
        <!-- Basic info -->
        <div class="space-y-3">
          <div class="space-y-1.5">
            <Label for="folder-name-input" class="text-xs">文件夹名称</Label>
            <Input
              id="folder-name-input"
              v-model="name"
              placeholder="例如：Q3 预算评审"
              maxlength="120"
              class="h-9 text-sm"
              @keydown.enter="handleSubmit"
            />
          </div>

          <div class="space-y-1.5">
            <Label for="folder-desc-input" class="text-xs text-muted-foreground">
              备注说明（可选）
            </Label>
            <Input
              id="folder-desc-input"
              v-model="description"
              placeholder="简述该分组的主题或适用范围"
              maxlength="500"
              class="h-8.5 text-xs"
            />
          </div>

          <div class="space-y-1.5">
            <Label class="text-xs text-muted-foreground">图标</Label>
            <div class="grid grid-cols-6 gap-1.5">
              <button
                v-for="item in FOLDER_ICON_OPTIONS"
                :key="item.key"
                type="button"
                :title="item.label"
                :aria-label="item.label"
                class="flex h-8 cursor-pointer items-center justify-center rounded-lg border transition-all duration-150 active:scale-95"
                :class="
                  icon === item.key
                    ? 'border-foreground bg-accent text-foreground'
                    : 'border-border/80 bg-background text-muted-foreground hover:bg-accent/60 hover:text-foreground'
                "
                @click="icon = item.key"
              >
                <component :is="item.component" class="size-3.5" />
              </button>
            </div>
          </div>

          <div class="flex items-center justify-between gap-3">
            <div class="space-y-1.5">
              <Label class="text-xs text-muted-foreground">微色点标记</Label>
              <div class="flex items-center gap-1.5">
                <button
                  v-for="item in FOLDER_COLOR_OPTIONS"
                  :key="item.key"
                  type="button"
                  :title="item.label"
                  :aria-label="item.label"
                  class="flex size-6 cursor-pointer items-center justify-center rounded-full border transition-all duration-150 active:scale-95"
                  :class="
                    color === item.key
                      ? 'border-foreground bg-accent'
                      : 'border-transparent hover:border-border'
                  "
                  @click="color = item.key"
                >
                  <span class="size-2.5 rounded-full" :class="item.dotClass" />
                </button>
              </div>
            </div>

            <div class="flex items-center gap-2 pt-4">
              <Label for="folder-pin-switch" class="text-xs text-muted-foreground">置顶</Label>
              <Switch id="folder-pin-switch" v-model="isPinned" />
            </div>
          </div>
        </div>

        <!-- Project-lite Context Config -->
        <div class="space-y-3 rounded-xl border border-border/80 bg-surface-subtle p-3.5">
          <div class="flex items-center gap-1.5 text-xs font-medium text-foreground">
            <Sparkles class="size-3.5 text-muted-foreground" />
            默认上下文（可选）
          </div>

          <div class="space-y-1.5">
            <Label class="text-[11.5px] text-muted-foreground">新建对话默认模式</Label>
            <div
              class="grid grid-cols-3 gap-1 rounded-full border border-border bg-background p-0.5"
            >
              <button
                type="button"
                class="cursor-pointer rounded-full px-2 py-1 text-[11.5px] transition-all duration-150"
                :class="
                  defaultMode === 'inherit'
                    ? 'bg-primary font-medium text-primary-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                "
                @click="setDefaultMode('inherit')"
              >
                沿用全局
              </button>
              <button
                type="button"
                class="cursor-pointer rounded-full px-2 py-1 text-[11.5px] transition-all duration-150"
                :class="
                  defaultMode === 'agent'
                    ? 'bg-primary font-medium text-primary-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                "
                @click="setDefaultMode('agent')"
              >
                Agent
              </button>
              <button
                type="button"
                class="cursor-pointer rounded-full px-2 py-1 text-[11.5px] transition-all duration-150"
                :class="
                  defaultMode === 'rag'
                    ? 'bg-primary font-medium text-primary-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                "
                @click="setDefaultMode('rag')"
              >
                RAG 检索
              </button>
            </div>
          </div>

          <div class="space-y-1.5">
            <Label class="flex items-center gap-1 text-[11.5px] text-muted-foreground">
              <Bot class="size-3" />
              默认智能体
            </Label>
            <Select :model-value="defaultAgentId" @update:model-value="handleDefaultAgentChange">
              <SelectTrigger class="h-8 bg-background text-xs">
                <SelectValue placeholder="沿用系统默认" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem :value="INHERIT_AGENT" class="text-xs">沿用系统默认</SelectItem>
                <SelectItem
                  v-for="ag in availableAgents"
                  :key="ag.id"
                  :value="ag.id"
                  class="text-xs"
                >
                  {{ ag.name }}{{ ag.is_default ? '（默认）' : '' }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div class="space-y-1.5">
            <div class="flex items-center justify-between">
              <Label class="flex items-center gap-1 text-[11.5px] text-muted-foreground">
                <Database class="size-3" />
                默认关联知识库
              </Label>
              <span class="text-[11px] tabular-nums text-muted-foreground">
                已选 {{ defaultKbIds.length }} 个
              </span>
            </div>
            <div
              v-if="knowledgeBases.length"
              class="max-h-28 space-y-1 overflow-y-auto rounded-lg border border-border/70 bg-background p-2"
            >
              <label
                v-for="kb in knowledgeBases"
                :key="kb.id"
                class="flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1 text-xs transition-colors hover:bg-accent/50"
              >
                <Checkbox
                  :model-value="defaultKbIds.includes(kb.id)"
                  @update:model-value="toggleKb(kb.id)"
                />
                <span class="min-w-0 flex-1 truncate text-foreground/90">{{ kb.name }}</span>
                <span class="text-[10.5px] tabular-nums text-muted-foreground">
                  {{ kb.doc_count }} 篇
                </span>
              </label>
            </div>
            <p v-else class="text-[11px] text-muted-foreground/80">
              当前暂无可关联的已创建知识库。
            </p>
          </div>

          <div class="space-y-1.5">
            <div class="flex items-center justify-between">
              <Label for="folder-system-prompt" class="text-[11.5px] text-muted-foreground">
                专属系统指令
              </Label>
              <span class="font-mono text-[10.5px] tabular-nums text-muted-foreground">
                {{ promptLength }} / 4000
              </span>
            </div>
            <Textarea
              id="folder-system-prompt"
              v-model="systemPrompt"
              maxlength="4000"
              rows="3"
              placeholder="例如：请以财务审计视角回答，所有数字结论标注来源与假设前提。"
              class="resize-none bg-background text-xs leading-relaxed"
            />
          </div>
        </div>
      </div>

      <div class="flex justify-end gap-2 pt-2">
        <Button variant="outline" size="sm" :disabled="saving" @click="handleCancel">取消</Button>
        <Button
          size="sm"
          class="rounded-full"
          :disabled="!name.trim() || saving"
          @click="handleSubmit"
        >
          <Loader2 v-if="saving" class="mr-1.5 size-3.5 animate-spin" />
          {{ isEditing ? '保存设置' : '创建文件夹' }}
        </Button>
      </div>
    </DialogContent>
  </Dialog>
</template>
