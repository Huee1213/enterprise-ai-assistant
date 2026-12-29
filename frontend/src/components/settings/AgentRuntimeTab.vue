<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Bot,
  Clock,
  ExternalLink,
  FileText,
  Globe,
  Lock,
  Plug,
  RotateCcw,
  Save,
  Search,
  ShieldCheck,
} from '@lucide/vue'
import { resetAgentConfig, updateAgentConfig } from '@/api/agentConfig'
import { useAuthStore } from '@/stores/auth'
import type { AgentConfigResponse, WorkspaceItem } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Slider } from '@/components/ui/slider'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

const props = defineProps<{
  configResponse: AgentConfigResponse | null
  activeWorkspace: WorkspaceItem | null
}>()

const emit = defineEmits<{
  updated: []
  gotoTab: [tab: string]
}>()

const router = useRouter()
const auth = useAuthStore()

const systemPrompt = ref('')
const maxToolRounds = ref(5)
const enableCheckpointer = ref(true)
const enableHitl = ref(true)
const enableKnowledgeSearch = ref(true)
const enableWebSearch = ref(true)
const enableSummarize = ref(true)
const enableTimeTool = ref(true)
const enableMcpTools = ref(true)

const saving = ref(false)
const resetOpen = ref(false)
const resetting = ref(false)

const workspaceHitlEnforced = computed(() => Boolean(props.activeWorkspace?.hitl_enforced))

const overriddenCount = computed(() => {
  const keys = props.configResponse?.sections?.agent ?? []
  const ov = new Set(props.configResponse?.overridden_keys ?? [])
  return keys.filter((k) => ov.has(k)).length
})

function syncFromConfig(resp: AgentConfigResponse | null) {
  const cfg = resp?.config
  if (!cfg) return
  systemPrompt.value = String(cfg.system_prompt ?? '')
  maxToolRounds.value = Number(cfg.max_tool_rounds ?? 5)
  enableCheckpointer.value = Boolean(cfg.enable_checkpointer ?? true)
  enableHitl.value = Boolean(cfg.enable_hitl ?? true)
  enableKnowledgeSearch.value = Boolean(cfg.enable_knowledge_search ?? true)
  enableWebSearch.value = Boolean(cfg.enable_web_search ?? true)
  enableSummarize.value = Boolean(cfg.enable_summarize ?? true)
  enableTimeTool.value = Boolean(cfg.enable_time_tool ?? true)
  enableMcpTools.value = Boolean(cfg.enable_mcp_tools ?? true)
}

watch(
  () => props.configResponse,
  (resp) => syncFromConfig(resp),
  { immediate: true },
)

function updateRounds(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) maxToolRounds.value = vals[0]
}

function goAgents() {
  void router.push('/agents')
}

function goMcp() {
  void router.push('/mcp')
}

function goWorkspaceTab() {
  emit('gotoTab', 'workspace')
}

async function handleSave() {
  if (saving.value) return
  saving.value = true
  try {
    await updateAgentConfig({
      system_prompt: systemPrompt.value.trim(),
      max_tool_rounds: maxToolRounds.value,
      enable_checkpointer: enableCheckpointer.value,
      enable_hitl: enableHitl.value,
      enable_knowledge_search: enableKnowledgeSearch.value,
      enable_web_search: enableWebSearch.value,
      enable_summarize: enableSummarize.value,
      enable_time_tool: enableTimeTool.value,
      enable_mcp_tools: enableMcpTools.value,
    })
    emit('updated')
    toast.success('智能体运行时配置已保存并热同步')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存智能体配置失败')
  } finally {
    saving.value = false
  }
}

function askReset() {
  resetOpen.value = true
}

function cancelReset() {
  resetOpen.value = false
}

async function confirmReset() {
  if (resetting.value) return
  resetting.value = true
  try {
    await resetAgentConfig('agent')
    resetOpen.value = false
    emit('updated')
    toast.success('已恢复智能体运行时默认配置')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重置失败')
  } finally {
    resetting.value = false
  }
}
</script>

<template>
  <div class="space-y-5">
    <!-- Scope Banner -->
    <div
      class="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface-subtle px-4 py-3.5"
    >
      <div class="min-w-0">
        <p class="text-xs font-medium text-foreground">全局默认运行时策略</p>
        <p class="mt-0.5 text-[11px] text-muted-foreground">
          以下参数作用于默认对话链路；若需针对业务场景编排独立角色智能体，请前往「智能体编排」。
        </p>
      </div>
      <div class="flex items-center gap-2">
        <Button variant="outline" size="xs" class="rounded-full px-3 text-xs" @click="goAgents">
          <ExternalLink class="size-3.5" />
          前往智能体编排
        </Button>
      </div>
    </div>

    <!-- System Prompt Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <Bot class="size-4" />
            默认系统提示词与执行控制
          </h2>
          <Badge
            v-if="overriddenCount > 0"
            variant="secondary"
            class="rounded-full text-[10.5px] tabular-nums"
          >
            已覆盖 {{ overriddenCount }} 项
          </Badge>
        </div>
        <div class="flex items-center gap-2">
          <Button
            variant="ghost"
            size="xs"
            class="rounded-full px-3 text-xs"
            :disabled="resetting || overriddenCount === 0"
            @click="askReset"
          >
            <RotateCcw class="size-3.5" />
            恢复默认
          </Button>
          <Button
            size="xs"
            class="rounded-full px-3.5 text-xs"
            :disabled="saving"
            @click="handleSave"
          >
            <Save class="size-3.5" />
            保存配置
          </Button>
        </div>
      </div>

      <div class="space-y-1.5 border-t border-border/60 pt-3.5">
        <div class="flex items-center justify-between text-xs">
          <label class="font-medium">全局系统提示词 (system_prompt)</label>
          <span class="font-mono text-[11px] text-muted-foreground tabular-nums">
            {{ systemPrompt.length }} 字符
          </span>
        </div>
        <Textarea
          v-model="systemPrompt"
          rows="5"
          class="text-xs leading-relaxed"
          placeholder="定义助手默认角色、引用要求与输出规范..."
        />
      </div>

      <div class="space-y-2 border-t border-border/60 pt-3.5">
        <div class="flex justify-between text-xs">
          <span class="font-medium">最大工具调用轮次 (max_tool_rounds)</span>
          <span class="font-mono text-muted-foreground tabular-nums">{{ maxToolRounds }}</span>
        </div>
        <Slider
          :model-value="[maxToolRounds]"
          :min="1"
          :max="20"
          :step="1"
          @update:model-value="updateRounds"
        />
        <p class="text-[11px] text-muted-foreground">
          防止智能体陷入无限工具调用循环；单轮超限后立即收束并输出最终答案。
        </p>
      </div>

      <div class="flex items-center justify-between gap-4 border-t border-border/60 pt-3.5">
        <div>
          <p class="text-xs font-medium">启用 LangGraph 状态持久化 (Checkpointer)</p>
          <p class="mt-0.5 text-[11px] text-muted-foreground">
            保留多轮工具调用上下文与中断恢复能力，HITL 审批恢复依赖此项开启。
          </p>
        </div>
        <Switch v-model="enableCheckpointer" />
      </div>

      <!-- HITL Linked with Workspace Policy -->
      <div
        class="rounded-xl border p-3.5"
        :class="
          workspaceHitlEnforced
            ? 'border-amber-500/35 bg-amber-500/5'
            : 'border-border/70 bg-surface-subtle'
        "
      >
        <div class="flex items-center justify-between gap-4">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <p class="flex items-center gap-1.5 text-xs font-medium">
                <ShieldCheck class="size-3.5" />
                启用人工审批中断门控 (enable_hitl)
              </p>
              <span
                v-if="workspaceHitlEnforced"
                class="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-medium text-amber-700 dark:text-amber-300"
              >
                <Lock class="size-2.5" />
                受工作空间策略锁定
              </span>
            </div>
            <p class="mt-1 text-[11px] text-muted-foreground">
              <template v-if="workspaceHitlEnforced">
                当前工作空间「{{
                  activeWorkspace?.name
                }}」已开启「强制高危工具人工审批」，运行时强制生效。
              </template>
              <template v-else>
                控制全局 Agent 执行需审批的 MCP 工具时是否触发人工审批中断卡片。
              </template>
            </p>
          </div>
          <Switch
            :model-value="workspaceHitlEnforced ? true : enableHitl"
            :disabled="workspaceHitlEnforced"
            @update:model-value="enableHitl = $event"
          />
        </div>
        <div v-if="workspaceHitlEnforced" class="mt-2">
          <button
            type="button"
            class="text-[11px] font-medium text-amber-700 underline-offset-2 hover:underline dark:text-amber-300"
            @click="goWorkspaceTab"
          >
            前往「工作空间与安全」调整强制策略 →
          </button>
        </div>
      </div>
    </div>

    <!-- Tool Toggles Grid -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-sm font-semibold">内置与扩展工具总开关</h2>
        <Button
          v-if="auth.hasPermission('mcp.manage')"
          variant="ghost"
          size="xs"
          class="rounded-full px-2.5 text-xs"
          @click="goMcp"
        >
          <Plug class="size-3.5" />
          管理 MCP 连接器
        </Button>
      </div>

      <div class="grid gap-3 border-t border-border/60 pt-3.5 sm:grid-cols-2">
        <div
          class="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-subtle p-3.5"
        >
          <div class="flex min-w-0 items-start gap-2.5">
            <Search class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div>
              <p class="text-xs font-medium">知识库检索 (knowledge_search)</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">按 ACL 范围检索企业文档切片。</p>
            </div>
          </div>
          <Switch v-model="enableKnowledgeSearch" />
        </div>

        <div
          class="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-subtle p-3.5"
        >
          <div class="flex min-w-0 items-start gap-2.5">
            <Globe class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div>
              <p class="text-xs font-medium">联网元搜索 (web_search)</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">
                通过自托管 SearXNG 检索实时信息。
              </p>
            </div>
          </div>
          <Switch v-model="enableWebSearch" />
        </div>

        <div
          class="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-subtle p-3.5"
        >
          <div class="flex min-w-0 items-start gap-2.5">
            <FileText class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div>
              <p class="text-xs font-medium">长文本摘要 (summarize_text)</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">调用当前 LLM 生成结构化摘要。</p>
            </div>
          </div>
          <Switch v-model="enableSummarize" />
        </div>

        <div
          class="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-subtle p-3.5"
        >
          <div class="flex min-w-0 items-start gap-2.5">
            <Clock class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div>
              <p class="text-xs font-medium">服务器时间 (get_current_time)</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">提供当前日期、时间与时区信息。</p>
            </div>
          </div>
          <Switch v-model="enableTimeTool" />
        </div>

        <div
          class="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface-subtle p-3.5 sm:col-span-2"
        >
          <div class="flex min-w-0 items-start gap-2.5">
            <Plug class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div>
              <p class="text-xs font-medium">MCP 外部连接器工具 (enable_mcp_tools)</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">
                全局挂载已启用的 MCP 服务工具；关闭后即使连接器在线也不会暴露给智能体。
              </p>
            </div>
          </div>
          <Switch v-model="enableMcpTools" />
        </div>
      </div>
    </div>

    <ConfirmDialog
      :open="resetOpen"
      title="恢复智能体运行时默认配置"
      message="将清除数据库中对系统提示词、工具开关与审批参数的覆盖项，恢复为服务端 .env 默认值。"
      confirm-text="确认恢复"
      destructive
      :loading="resetting"
      @confirm="confirmReset"
      @cancel="cancelReset"
    />
  </div>
</template>
