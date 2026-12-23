<script setup lang="ts">
import { computed, ref } from 'vue'
import { Loader2, RotateCcw, Undo2 } from '@lucide/vue'
import { FIELD_DESC, type SectionKey } from '@/composables/useAgentConfig'
import type { AgentConfigMap } from '@/types'
import ApiKeyInput from './ApiKeyInput.vue'
import ConfigRow from './ConfigRow.vue'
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
  updateField: [key: string, value: string | number | boolean]
  save: []
  discard: []
  reset: []
}>()

const confirmReset = ref(false)

const retrievalMode = computed(() => String(props.config.retrieval_mode || 'hybrid'))
const rerankProvider = computed(() => String(props.config.rerank_provider || 'none'))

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
          <CardTitle class="text-sm font-semibold">检索参数</CardTitle>
          <CardDescription class="mt-0.5 text-xs">
            知识库混合检索（RRF）、重排与分块策略控制，影响召回质量和 Token 消耗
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
            @click="confirmReset = true"
          >
            <Loader2 v-if="props.resettingSection === 'retrieval'" class="size-3 animate-spin" />
            <RotateCcw v-else class="size-3" />
            恢复默认
          </Button>
        </div>
      </div>
    </CardHeader>

    <CardContent class="divide-y divide-border/50 px-6 py-1">
      <ConfigRow
        label="检索模式"
        :description="FIELD_DESC.retrieval_mode"
        :modified="props.isModified('retrieval_mode')"
      >
        <Select
          :model-value="retrievalMode"
          @update:model-value="(v) => emit('updateField', 'retrieval_mode', String(v))"
        >
          <SelectTrigger class="h-8 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="hybrid" class="text-xs">混合检索 (RRF 向量 + 全文)</SelectItem>
            <SelectItem value="vector" class="text-xs">纯向量检索 (pgvector)</SelectItem>
            <SelectItem value="keyword" class="text-xs">纯关键词检索 (tsvector)</SelectItem>
          </SelectContent>
        </Select>
      </ConfigRow>

      <ConfigRow
        label="检索返回数 (Top-K)"
        :description="FIELD_DESC.top_k"
        :modified="props.isModified('top_k')"
      >
        <div class="flex items-center gap-3">
          <Slider
            :model-value="[Number(props.config.top_k ?? 5)]"
            :min="1"
            :max="20"
            :step="1"
            class="flex-1"
            @update:model-value="(v) => v?.[0] !== undefined && emit('updateField', 'top_k', v[0])"
          />
          <span class="w-10 text-right font-mono text-xs tabular-nums text-muted-foreground">
            {{ props.config.top_k }}
          </span>
        </div>
      </ConfigRow>

      <ConfigRow
        label="相似度阈值"
        :description="FIELD_DESC.score_threshold"
        :modified="props.isModified('score_threshold')"
      >
        <div class="flex items-center gap-3">
          <Slider
            :model-value="[Number(props.config.score_threshold ?? 0.3)]"
            :min="0"
            :max="1"
            :step="0.05"
            class="flex-1"
            @update:model-value="
              (v) => v?.[0] !== undefined && emit('updateField', 'score_threshold', v[0])
            "
          />
          <span class="w-10 text-right font-mono text-xs tabular-nums text-muted-foreground">
            {{ props.config.score_threshold }}
          </span>
        </div>
      </ConfigRow>

      <template v-if="retrievalMode === 'hybrid'">
        <ConfigRow
          label="向量权重 (RRF)"
          :description="FIELD_DESC.rrf_vector_weight"
          :modified="props.isModified('rrf_vector_weight')"
        >
          <div class="flex items-center gap-3">
            <Slider
              :model-value="[Number(props.config.rrf_vector_weight ?? 1.0)]"
              :min="0.1"
              :max="2"
              :step="0.1"
              class="flex-1"
              @update:model-value="
                (v) => v?.[0] !== undefined && emit('updateField', 'rrf_vector_weight', v[0])
              "
            />
            <span class="w-10 text-right font-mono text-xs tabular-nums text-muted-foreground">
              {{ Number(props.config.rrf_vector_weight ?? 1.0).toFixed(1) }}
            </span>
          </div>
        </ConfigRow>

        <ConfigRow
          label="关键词权重 (RRF)"
          :description="FIELD_DESC.rrf_keyword_weight"
          :modified="props.isModified('rrf_keyword_weight')"
        >
          <div class="flex items-center gap-3">
            <Slider
              :model-value="[Number(props.config.rrf_keyword_weight ?? 1.0)]"
              :min="0.1"
              :max="2"
              :step="0.1"
              class="flex-1"
              @update:model-value="
                (v) => v?.[0] !== undefined && emit('updateField', 'rrf_keyword_weight', v[0])
              "
            />
            <span class="w-10 text-right font-mono text-xs tabular-nums text-muted-foreground">
              {{ Number(props.config.rrf_keyword_weight ?? 1.0).toFixed(1) }}
            </span>
          </div>
        </ConfigRow>
      </template>

      <ConfigRow
        label="重排引擎"
        :description="FIELD_DESC.rerank_provider"
        :modified="props.isModified('rerank_provider')"
      >
        <Select
          :model-value="rerankProvider"
          @update:model-value="(v) => emit('updateField', 'rerank_provider', String(v))"
        >
          <SelectTrigger class="h-8 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="none" class="text-xs">关闭</SelectItem>
            <SelectItem value="local" class="text-xs">本地 CrossEncoder</SelectItem>
            <SelectItem value="remote" class="text-xs">远程 Rerank API</SelectItem>
          </SelectContent>
        </Select>
      </ConfigRow>

      <template v-if="rerankProvider !== 'none'">
        <ConfigRow
          label="重排模型"
          :description="FIELD_DESC.rerank_model"
          :modified="props.isModified('rerank_model')"
        >
          <Input
            :model-value="String(props.config.rerank_model || '')"
            placeholder="例如：Xenova/ms-marco-MiniLM-L-6-v2"
            class="h-8 text-xs"
            @update:model-value="(v) => emit('updateField', 'rerank_model', String(v))"
          />
        </ConfigRow>

        <ConfigRow
          label="重排返回数 (Top-N)"
          :description="FIELD_DESC.rerank_top_n"
          :modified="props.isModified('rerank_top_n')"
        >
          <div class="flex items-center gap-3">
            <Slider
              :model-value="[Number(props.config.rerank_top_n ?? 5)]"
              :min="1"
              :max="20"
              :step="1"
              class="flex-1"
              @update:model-value="
                (v) => v?.[0] !== undefined && emit('updateField', 'rerank_top_n', v[0])
              "
            />
            <span class="w-10 text-right font-mono text-xs tabular-nums text-muted-foreground">
              {{ props.config.rerank_top_n ?? 5 }}
            </span>
          </div>
        </ConfigRow>
      </template>

      <template v-if="rerankProvider === 'remote'">
        <ConfigRow
          label="Rerank API Key"
          :description="FIELD_DESC.rerank_api_key"
          :modified="props.isModified('rerank_api_key')"
        >
          <ApiKeyInput
            :model-value="String(props.config.rerank_api_key || '')"
            @update:model-value="(v) => emit('updateField', 'rerank_api_key', v)"
          />
        </ConfigRow>

        <ConfigRow
          label="Rerank API Base"
          :description="FIELD_DESC.rerank_api_base"
          :modified="props.isModified('rerank_api_base')"
        >
          <Input
            :model-value="String(props.config.rerank_api_base || '')"
            placeholder="https://api.siliconflow.cn/v1"
            class="h-8 text-xs"
            @update:model-value="(v) => emit('updateField', 'rerank_api_base', String(v))"
          />
        </ConfigRow>
      </template>

      <ConfigRow
        label="文档分块大小"
        :description="FIELD_DESC.chunk_size"
        :modified="props.isModified('chunk_size')"
      >
        <div class="flex items-center gap-2">
          <Input
            :model-value="Number(props.config.chunk_size ?? 800)"
            type="number"
            min="100"
            max="2000"
            step="50"
            class="h-8 flex-1 text-center text-xs tabular-nums"
            @update:model-value="(v) => emit('updateField', 'chunk_size', Number(v) || 0)"
          />
          <span class="text-[11px] text-muted-foreground whitespace-nowrap">字符</span>
        </div>
      </ConfigRow>

      <ConfigRow
        label="分块重叠"
        :description="FIELD_DESC.chunk_overlap"
        :modified="props.isModified('chunk_overlap')"
      >
        <div class="flex items-center gap-2">
          <Input
            :model-value="Number(props.config.chunk_overlap ?? 100)"
            type="number"
            min="0"
            max="500"
            step="10"
            class="h-8 flex-1 text-center text-xs tabular-nums"
            @update:model-value="(v) => emit('updateField', 'chunk_overlap', Number(v) || 0)"
          />
          <span class="text-[11px] text-muted-foreground whitespace-nowrap">字符</span>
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
      title="恢复检索参数默认配置"
      message="确定将检索参数分区恢复为环境变量默认值？（API Key 将保留）"
      @confirm="handleConfirmReset"
      @cancel="confirmReset = false"
    />
  </Card>
</template>
