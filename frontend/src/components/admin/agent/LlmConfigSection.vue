<script setup lang="ts">
import { ref } from 'vue'
import { Loader2, RotateCcw, Undo2 } from '@lucide/vue'
import { FIELD_DESC, type SectionKey } from '@/composables/useAgentConfig'
import type { AgentConfigMap, ModelItem } from '@/types'
import ConfigRow from './ConfigRow.vue'
import ApiKeyInput from './ApiKeyInput.vue'
import ModelCombobox from './ModelCombobox.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Slider } from '@/components/ui/slider'

interface Props {
  config: AgentConfigMap
  llmProvider: string
  llmApiKey: string
  llmApiBase: string
  fetchedModels: ModelItem[]
  fetchingModels: boolean
  saving: boolean
  resettingSection: SectionKey | null
  diffCount: number
  canSave: boolean
  canDiscard: boolean
  canReset: boolean
  isModified: (key: string) => boolean
}

const props = defineProps<Props>()
const emit = defineEmits<{
  'update:llmProvider': [value: string]
  'update:llmApiKey': [value: string]
  'update:llmApiBase': [value: string]
  'update:model': [value: string]
  'update:temperature': [value: number]
  'update:maxTokens': [value: number]
  fetchModels: []
  save: []
  discard: []
  reset: []
}>()

const confirmReset = ref(false)

function handleConfirmReset() {
  confirmReset.value = false
  emit('reset')
}
</script>

<template>
  <Card class="gap-0 overflow-hidden py-0 shadow-xs">
    <CardHeader class="border-b border-border/60 bg-muted/30 px-6 py-4 [.border-b]:pb-4">
      <div class="flex flex-wrap items-start justify-between gap-2">
        <div>
          <CardTitle class="text-sm font-semibold">LLM 模型</CardTitle>
          <CardDescription class="mt-0.5 text-xs">
            大语言模型连接配置，用于对话生成和 Agent 推理
          </CardDescription>
        </div>
        <div class="flex items-center gap-2">
          <Badge
            v-if="props.canDiscard"
            variant="outline"
            class="border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-600 dark:text-amber-400"
          >
            已修改
          </Badge>
          <Button
            variant="outline"
            size="xs"
            :disabled="props.resettingSection !== null || !props.canReset"
            title="恢复本分区为环境变量默认值（API Key 保留）"
            @click="confirmReset = true"
          >
            <Loader2 v-if="props.resettingSection === 'llm'" class="size-3 animate-spin" />
            <RotateCcw v-else class="size-3" />
            恢复默认
          </Button>
        </div>
      </div>
    </CardHeader>

    <CardContent class="divide-y divide-border/50 px-6 py-1">
      <ConfigRow label="服务提供商" :description="FIELD_DESC.llm_provider">
        <Select
          :model-value="props.llmProvider"
          @update:model-value="(v) => emit('update:llmProvider', String(v))"
        >
          <SelectTrigger class="h-8 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="openai" class="text-xs">OpenAI</SelectItem>
            <SelectItem value="deepseek" class="text-xs">DeepSeek</SelectItem>
            <SelectItem value="openrouter" class="text-xs">OpenRouter</SelectItem>
            <SelectItem value="anthropic" class="text-xs">Anthropic</SelectItem>
            <SelectItem value="ollama" class="text-xs">Ollama (本地)</SelectItem>
            <SelectItem value="custom" class="text-xs">自定义</SelectItem>
          </SelectContent>
        </Select>
      </ConfigRow>

      <ConfigRow
        label="API Key"
        :description="FIELD_DESC.llm_api_key"
        :modified="props.isModified('llm_api_key')"
      >
        <ApiKeyInput
          :model-value="props.llmApiKey"
          @update:model-value="emit('update:llmApiKey', $event)"
        />
      </ConfigRow>

      <ConfigRow
        label="API Base URL"
        :description="FIELD_DESC.llm_api_base"
        :modified="props.isModified('llm_api_base')"
      >
        <Input
          :model-value="props.llmApiBase"
          placeholder="https://api.openai.com/v1"
          class="h-8 text-xs"
          @update:model-value="(v) => emit('update:llmApiBase', String(v))"
        />
      </ConfigRow>

      <ConfigRow
        label="模型名称"
        :description="FIELD_DESC.llm_model"
        :modified="props.isModified('llm_model')"
      >
        <ModelCombobox
          :model-value="String(props.config.llm_model || '')"
          :models="props.fetchedModels"
          :loading="props.fetchingModels"
          placeholder="gpt-4o-mini"
          @update:model-value="emit('update:model', $event)"
          @refresh="emit('fetchModels')"
        />
      </ConfigRow>

      <ConfigRow
        label="Temperature"
        :description="FIELD_DESC.llm_temperature"
        :modified="props.isModified('llm_temperature')"
      >
        <div class="flex items-center gap-3">
          <Slider
            :model-value="[Number(props.config.llm_temperature ?? 0.7)]"
            :min="0"
            :max="2"
            :step="0.05"
            class="flex-1"
            @update:model-value="(v) => v?.[0] !== undefined && emit('update:temperature', v[0])"
          />
          <span class="w-10 text-right font-mono text-xs tabular-nums text-muted-foreground">
            {{ props.config.llm_temperature }}
          </span>
        </div>
      </ConfigRow>

      <ConfigRow
        label="最大 Token 数"
        :description="FIELD_DESC.llm_max_tokens"
        :modified="props.isModified('llm_max_tokens')"
      >
        <div class="flex items-center gap-2">
          <Input
            :model-value="Number(props.config.llm_max_tokens ?? 2048)"
            type="number"
            min="256"
            max="16384"
            step="256"
            class="h-8 flex-1 text-center text-xs tabular-nums"
            @update:model-value="(v) => emit('update:maxTokens', Number(v) || 2048)"
          />
          <span class="text-[11px] text-muted-foreground">tokens</span>
        </div>
      </ConfigRow>
    </CardContent>

    <CardFooter
      class="flex items-center justify-between gap-2 border-t border-border/60 bg-muted/15 px-6 py-3.5 [.border-t]:pt-3.5"
    >
      <span
        class="text-xs"
        :class="
          props.canDiscard ? 'text-amber-600 dark:text-amber-400' : 'text-muted-foreground/70'
        "
      >
        {{
          props.diffCount > 0
            ? `已修改 ${props.diffCount} 项`
            : props.canDiscard
              ? '密钥待保存'
              : '无修改'
        }}
      </span>
      <div class="flex items-center gap-2">
        <Button
          v-if="props.canDiscard"
          variant="outline"
          size="sm"
          :disabled="props.saving"
          @click="emit('discard')"
        >
          <Undo2 class="size-3.5" />
          撤销
        </Button>
        <Button size="sm" :disabled="props.saving || !props.canSave" @click="emit('save')">
          <Loader2 v-if="props.saving" class="size-3.5 animate-spin" />
          {{ props.saving ? '保存中...' : '保存修改' }}
        </Button>
      </div>
    </CardFooter>

    <ConfirmDialog
      v-if="confirmReset"
      title="恢复 LLM 默认配置"
      message="确定将 LLM 模型分区恢复为环境变量默认值？（API Key 将保留）"
      @confirm="handleConfirmReset"
      @cancel="confirmReset = false"
    />
  </Card>
</template>
