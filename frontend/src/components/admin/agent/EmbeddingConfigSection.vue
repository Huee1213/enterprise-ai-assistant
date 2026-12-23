<script setup lang="ts">
import { ref } from 'vue'
import { AlertTriangle, Loader2, RotateCcw, Undo2 } from '@lucide/vue'
import { FIELD_DESC, type SectionKey } from '@/composables/useAgentConfig'
import type { AgentConfigMap, ModelItem } from '@/types'
import ConfigRow from './ConfigRow.vue'
import ApiKeyInput from './ApiKeyInput.vue'
import ModelCombobox from './ModelCombobox.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Alert, AlertDescription } from '@/components/ui/alert'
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
import { Progress } from '@/components/ui/progress'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

interface Props {
  config: AgentConfigMap
  embProvider: string
  embApiKey: string
  embApiBase: string
  embFetchedModels: ModelItem[]
  embFetchingModels: boolean
  embLocalModels: ModelItem[]
  embFetchingLocal: boolean
  deletingModel: string | null
  selectedLocalCached: boolean
  embeddingBusy: boolean
  embeddingProgress: number | null
  embeddingStageText: string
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
  'update:embProvider': [value: string]
  'update:embApiKey': [value: string]
  'update:embApiBase': [value: string]
  'update:embeddingModel': [value: string]
  'update:downloadProvider': [value: string]
  fetchEmbModels: []
  fetchLocalModels: []
  deleteLocalModel: [model: ModelItem]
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
          <CardTitle class="text-sm font-semibold">向量嵌入</CardTitle>
          <CardDescription class="mt-0.5 text-xs">
            文档向量化模型配置，用于知识库检索。本地模式无需 API Key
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
            :disabled="props.resettingSection !== null || props.embeddingBusy || !props.canReset"
            title="恢复本分区为环境变量默认值（API Key 保留）"
            @click="confirmReset = true"
          >
            <Loader2 v-if="props.resettingSection === 'embed'" class="size-3 animate-spin" />
            <RotateCcw v-else class="size-3" />
            恢复默认
          </Button>
        </div>
      </div>
    </CardHeader>

    <CardContent class="divide-y divide-border/50 px-6 py-1">
      <ConfigRow label="嵌入供应商" :description="FIELD_DESC.embedding_provider">
        <Select
          :model-value="props.embProvider"
          @update:model-value="(v) => emit('update:embProvider', String(v))"
        >
          <SelectTrigger class="h-8 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="same-as-llm" class="text-xs">与 LLM 供应商一致</SelectItem>
            <SelectItem value="local" class="text-xs">本地模型 (ONNX)</SelectItem>
            <SelectItem value="openai" class="text-xs">OpenAI 兼容</SelectItem>
            <SelectItem value="custom" class="text-xs">自定义</SelectItem>
          </SelectContent>
        </Select>
      </ConfigRow>

      <Transition name="slide-down">
        <div v-if="props.embProvider === 'local' && !props.selectedLocalCached" class="py-3.5">
          <Alert class="border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300">
            <AlertTriangle class="size-4 text-amber-600 dark:text-amber-400" />
            <AlertDescription class="text-xs">
              所选本地嵌入模型尚未下载，知识库检索与文档索引暂不可用。点击「保存修改」将自动下载该模型并重建索引。
            </AlertDescription>
          </Alert>
        </div>
      </Transition>

      <template v-if="props.embProvider !== 'local'">
        <ConfigRow
          label="Embedding API Key"
          :description="FIELD_DESC.embedding_api_key"
          :modified="props.isModified('embedding_api_key')"
        >
          <ApiKeyInput
            :model-value="props.embApiKey"
            @update:model-value="emit('update:embApiKey', $event)"
          />
        </ConfigRow>

        <ConfigRow
          label="Embedding API Base"
          :description="FIELD_DESC.embedding_api_base"
          :modified="props.isModified('embedding_api_base')"
        >
          <Input
            :model-value="props.embApiBase"
            placeholder="https://api.openai.com/v1"
            class="h-8 text-xs"
            @update:model-value="(v) => emit('update:embApiBase', String(v))"
          />
        </ConfigRow>
      </template>

      <ConfigRow
        label="嵌入模型"
        :description="FIELD_DESC.embedding_model"
        :modified="props.isModified('embedding_model')"
      >
        <ModelCombobox
          :model-value="String(props.config.embedding_model || '')"
          :models="props.embProvider === 'local' ? props.embLocalModels : props.embFetchedModels"
          :loading="
            props.embProvider === 'local' ? props.embFetchingLocal : props.embFetchingModels
          "
          :is-local="props.embProvider === 'local'"
          :deleting-model-id="props.deletingModel"
          :placeholder="
            props.embProvider === 'local'
              ? 'local/BAAI/bge-small-en-v1.5'
              : 'text-embedding-3-small'
          "
          @update:model-value="emit('update:embeddingModel', $event)"
          @refresh="
            props.embProvider === 'local' ? emit('fetchLocalModels') : emit('fetchEmbModels')
          "
          @delete-local="emit('deleteLocalModel', $event)"
        />
      </ConfigRow>

      <ConfigRow
        v-if="props.embProvider === 'local'"
        label="下载提供商"
        :description="FIELD_DESC.embedding_download_provider"
      >
        <Input
          :model-value="String(props.config.embedding_download_provider || '')"
          placeholder="https://hf-mirror.com"
          class="h-8 font-mono text-xs"
          @update:model-value="(v) => emit('update:downloadProvider', String(v))"
        />
      </ConfigRow>

      <Transition name="slide-down">
        <div v-if="props.embeddingBusy" class="py-3.5">
          <div class="space-y-2 rounded-lg border border-primary/25 bg-primary/5 p-3">
            <div class="flex items-center justify-between text-xs">
              <span class="inline-flex items-center gap-2 text-muted-foreground">
                <Loader2 class="size-3.5 animate-spin text-primary" />
                {{ props.embeddingStageText || '处理中…' }}
              </span>
              <span
                v-if="props.embeddingProgress !== null && props.embeddingProgress > 0"
                class="tabular-nums text-muted-foreground"
              >
                {{ Math.round(props.embeddingProgress * 100) }}%
              </span>
            </div>

            <Progress
              v-if="props.embeddingProgress !== null && props.embeddingProgress > 0"
              :model-value="Math.min(100, props.embeddingProgress * 100)"
              class="h-1.5"
            />
            <div v-else class="relative h-1.5 overflow-hidden rounded-full bg-muted-foreground/20">
              <div
                class="absolute inset-y-0 w-1/3 rounded-full bg-primary/60 animate-progress-indeterminate"
              />
            </div>
            <p class="text-[11px] text-muted-foreground/70">
              本地模型首次使用需下载，完成后将自动重建知识库索引。请勿关闭或刷新本页。
            </p>
          </div>
        </div>
      </Transition>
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
          :disabled="props.saving || props.embeddingBusy"
          @click="emit('discard')"
        >
          <Undo2 class="size-3.5" />
          撤销
        </Button>
        <Button
          size="sm"
          :disabled="props.saving || props.embeddingBusy || !props.canSave"
          @click="emit('save')"
        >
          <Loader2 v-if="props.saving || props.embeddingBusy" class="size-3.5 animate-spin" />
          {{ props.saving || props.embeddingBusy ? '处理中...' : '保存修改' }}
        </Button>
      </div>
    </CardFooter>

    <ConfirmDialog
      v-if="confirmReset"
      title="恢复向量嵌入默认配置"
      message="确定将向量嵌入分区恢复为环境变量默认值？（API Key 将保留）"
      @confirm="handleConfirmReset"
      @cancel="confirmReset = false"
    />
  </Card>
</template>
