<script setup lang="ts">
import { ref } from 'vue'
import { Loader2, RotateCcw, Undo2 } from '@lucide/vue'
import { FIELD_DESC, type SectionKey } from '@/composables/useAgentConfig'
import type { AgentConfigMap } from '@/types'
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
import { Slider } from '@/components/ui/slider'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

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

const toolSwitches = [
  { key: 'enable_web_search', label: '网页搜索' },
  { key: 'enable_knowledge_search', label: '知识库检索' },
  { key: 'enable_summarize', label: '摘要生成' },
  { key: 'enable_time_tool', label: '时间查询' },
  { key: 'enable_mcp_tools', label: 'MCP 外部工具' },
  { key: 'enable_checkpointer', label: 'LangGraph 状态检查点' },
  { key: 'enable_hitl', label: '敏感工具人工审批 (HITL)' },
]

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
          <CardTitle class="text-sm font-semibold">Agent 行为</CardTitle>
          <CardDescription class="mt-0.5 text-xs">
            AI Agent 的系统提示词、工具权限与循环轮次控制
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
            <Loader2 v-if="props.resettingSection === 'agent'" class="size-3 animate-spin" />
            <RotateCcw v-else class="size-3" />
            恢复默认
          </Button>
        </div>
      </div>
    </CardHeader>

    <CardContent class="divide-y divide-border/50 px-6 py-1">
      <!-- Clearable multiline system prompt -->
      <ConfigRow
        label="系统提示词 (System Prompt)"
        :description="FIELD_DESC.system_prompt"
        :modified="props.isModified('system_prompt')"
        stacked
      >
        <div class="space-y-1.5">
          <Textarea
            :model-value="String(props.config.system_prompt ?? '')"
            rows="4"
            placeholder="留空保存即可使用内置默认系统提示词"
            class="min-h-[96px] text-xs leading-relaxed"
            @update:model-value="(v) => emit('updateField', 'system_prompt', String(v))"
          />
          <div class="flex items-center justify-between text-[11px] text-muted-foreground">
            <span>支持多行编辑；清空后保存可恢复内置默认提示词</span>
            <button
              v-if="String(props.config.system_prompt ?? '').length > 0"
              type="button"
              class="cursor-pointer text-primary hover:underline"
              @click="emit('updateField', 'system_prompt', '')"
            >
              清空
            </button>
          </div>
        </div>
      </ConfigRow>

      <ConfigRow
        v-for="tool in toolSwitches"
        :key="tool.key"
        :label="tool.label"
        :description="FIELD_DESC[tool.key]"
        :modified="props.isModified(tool.key)"
      >
        <div class="flex sm:justify-end">
          <Switch
            :model-value="Boolean(props.config[tool.key])"
            @update:model-value="(val) => emit('updateField', tool.key, Boolean(val))"
          />
        </div>
      </ConfigRow>

      <ConfigRow
        label="最大工具调用轮次"
        :description="FIELD_DESC.max_tool_rounds"
        :modified="props.isModified('max_tool_rounds')"
      >
        <div class="flex items-center gap-3">
          <Slider
            :model-value="[Number(props.config.max_tool_rounds ?? 5)]"
            :min="1"
            :max="10"
            :step="1"
            class="flex-1"
            @update:model-value="
              (v) => v?.[0] !== undefined && emit('updateField', 'max_tool_rounds', v[0])
            "
          />
          <span class="w-10 text-right font-mono text-xs tabular-nums text-muted-foreground">
            {{ props.config.max_tool_rounds }}
          </span>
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
        {{ props.diffCount > 0 ? `已修改 ${props.diffCount} 项` : '无修改' }}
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
      title="恢复 Agent 行为默认配置"
      message="确定将 Agent 行为分区恢复为环境变量默认值？"
      @confirm="handleConfirmReset"
      @cancel="confirmReset = false"
    />
  </Card>
</template>
