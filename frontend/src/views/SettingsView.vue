<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { CheckCircle2, Cpu, Shield, XCircle } from '@lucide/vue'
import { fetchAgentConfig, updateAgentConfig } from '@/api/agentConfig'
import { updateWorkspaceSettings } from '@/api/workspaces'
import { useHealthQuery } from '@/queries/health'
import { useInvalidateWorkspaces, useWorkspacesQuery } from '@/queries/workspaces'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'

const workspacesQuery = useWorkspacesQuery(true)
const invalidateWorkspaces = useInvalidateWorkspaces()
const healthQuery = useHealthQuery({ poll: false })

const ssoConflict = ref(true)
const fernetMask = ref(true)
const hitlEnforce = ref(true)
const monthlyQuota = ref('68000000')
const savingPolicy = ref(false)

const llmProvider = ref('openai')
const llmModel = ref('')
const llmApiBase = ref('')
const llmApiKey = ref('')
const embeddingModel = ref('')
const savingEndpoint = ref(false)

const activeWorkspace = computed(() => {
  const payload = workspacesQuery.data.value
  if (!payload) return null
  return payload.items.find((w) => w.id === payload.active_workspace_id) ?? payload.items[0] ?? null
})

const services = computed(() => (healthQuery.data.value?.services ?? []).slice(0, 4))

watch(
  activeWorkspace,
  (ws) => {
    if (!ws) return
    ssoConflict.value = ws.sso_conflict_enabled
    fernetMask.value = ws.fernet_mask_enabled
    hitlEnforce.value = ws.hitl_enforced
    monthlyQuota.value = String(ws.monthly_token_quota)
  },
  { immediate: true },
)

onMounted(async () => {
  try {
    const res = await fetchAgentConfig()
    const cfg = res.config || {}
    llmProvider.value = String(cfg.llm_provider ?? 'openai')
    llmModel.value = String(cfg.llm_model ?? '')
    llmApiBase.value = String(cfg.llm_api_base ?? '')
    llmApiKey.value = String(cfg.llm_api_key ?? '')
    embeddingModel.value = String(cfg.embedding_model ?? '')
  } catch {
    // non-admin members may not have agent.config permission
  }
})

async function savePolicies() {
  if (!activeWorkspace.value || savingPolicy.value) return
  savingPolicy.value = true
  try {
    const parsedQuota = Math.max(100_000, Number(monthlyQuota.value) || 68_000_000)
    await updateWorkspaceSettings(activeWorkspace.value.id, {
      monthly_token_quota: parsedQuota,
      sso_conflict_enabled: ssoConflict.value,
      fernet_mask_enabled: fernetMask.value,
      hitl_enforced: hitlEnforce.value,
    })
    await invalidateWorkspaces()
    toast.success('安全策略已更新')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存策略失败')
  } finally {
    savingPolicy.value = false
  }
}

async function saveEndpoints() {
  if (savingEndpoint.value) return
  savingEndpoint.value = true
  try {
    await updateAgentConfig({
      llm_provider: llmProvider.value,
      llm_model: llmModel.value,
      llm_api_base: llmApiBase.value,
      llm_api_key: llmApiKey.value,
      embedding_model: embeddingModel.value,
    })
    toast.success('LLM 与 Embedding 端点配置已热同步')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存端点配置失败')
  } finally {
    savingEndpoint.value = false
  }
}

function isServiceHealthy(status: string) {
  return status === 'connected' || status === 'configured' || status === 'ok'
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-4xl space-y-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">系统设置</h1>
          <p class="mt-0.5 text-[13px] text-muted-foreground">
            运行环境摘要、安全策略、模型端点与基础设施健康状态
          </p>
        </div>
        <Button
          size="sm"
          class="rounded-full px-4 text-xs"
          :disabled="savingPolicy || !activeWorkspace"
          @click="savePolicies"
        >
          保存策略
        </Button>
      </div>

      <div class="space-y-4 rounded-2xl border border-border bg-card p-5">
        <h2 class="flex items-center gap-2 text-sm font-semibold">
          <Shield class="size-4" />
          安全与治理策略
        </h2>
        <div class="flex items-center justify-between border-t border-border/60 pt-3">
          <div>
            <p class="text-xs font-medium">单点登录互斥（409 Session Conflict）</p>
            <p class="text-[11px] text-muted-foreground">
              新设备登录时提示冲突并轮换 Refresh Token。
            </p>
          </div>
          <Switch v-model="ssoConflict" />
        </div>
        <div class="flex items-center justify-between border-t border-border/60 pt-3">
          <div>
            <p class="text-xs font-medium">Fernet 密钥加密与返回值脱敏</p>
            <p class="text-[11px] text-muted-foreground">
              数据库内 API Key 与 MCP Headers 加密存储，接口仅返回掩码。
            </p>
          </div>
          <Switch v-model="fernetMask" />
        </div>
        <div class="flex items-center justify-between border-t border-border/60 pt-3">
          <div>
            <p class="text-xs font-medium">强制高危工具 HITL 审批拦截</p>
            <p class="text-[11px] text-muted-foreground">
              外发邮件、采购审批等动作必须经人工确认后方可执行。
            </p>
          </div>
          <Switch v-model="hitlEnforce" />
        </div>
        <div class="flex items-center justify-between gap-4 border-t border-border/60 pt-3">
          <div>
            <p class="text-xs font-medium">月度 Token 配额上限</p>
            <p class="text-[11px] text-muted-foreground">用于左侧边栏配额进度条与超额预警。</p>
          </div>
          <Input v-model="monthlyQuota" class="h-8 w-40 text-right font-mono text-xs" />
        </div>
      </div>

      <div class="space-y-4 rounded-2xl border border-border bg-card p-5">
        <div class="flex items-center justify-between">
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <Cpu class="size-4" />
            LLM 与 Embedding 端点配置
          </h2>
          <Button
            variant="outline"
            size="xs"
            class="rounded-full px-3.5 text-xs"
            :disabled="savingEndpoint"
            @click="saveEndpoints"
          >
            保存端点
          </Button>
        </div>
        <div class="grid gap-3 border-t border-border/60 pt-3 sm:grid-cols-2">
          <div class="space-y-1">
            <label class="text-[11px] text-muted-foreground">LLM Provider</label>
            <Input v-model="llmProvider" class="h-8 font-mono text-xs" />
          </div>
          <div class="space-y-1">
            <label class="text-[11px] text-muted-foreground">主对话模型</label>
            <Input v-model="llmModel" class="h-8 font-mono text-xs" />
          </div>
          <div class="space-y-1">
            <label class="text-[11px] text-muted-foreground">API Base URL</label>
            <Input
              v-model="llmApiBase"
              placeholder="https://api.openai.com/v1"
              class="h-8 font-mono text-xs"
            />
          </div>
          <div class="space-y-1">
            <label class="text-[11px] text-muted-foreground">API Key（留掩码保持不变）</label>
            <Input v-model="llmApiKey" placeholder="sk-••••" class="h-8 font-mono text-xs" />
          </div>
          <div class="space-y-1 sm:col-span-2">
            <label class="text-[11px] text-muted-foreground">Embedding 向量模型</label>
            <Input v-model="embeddingModel" class="h-8 font-mono text-xs" />
          </div>
        </div>
      </div>

      <div class="rounded-2xl border border-border bg-card p-5">
        <h2 class="mb-4 text-sm font-semibold">基础设施健康状态</h2>
        <div class="grid gap-3 sm:grid-cols-2">
          <div
            v-for="svc in services"
            :key="svc.name"
            class="flex items-start gap-2.5 rounded-xl border border-border/70 bg-surface-subtle p-3.5"
          >
            <CheckCircle2
              v-if="isServiceHealthy(svc.status)"
              class="mt-0.5 size-4 shrink-0 text-emerald-500"
            />
            <XCircle v-else class="mt-0.5 size-4 shrink-0 text-amber-500" />
            <div>
              <p class="text-xs font-medium">{{ svc.name }}</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">
                {{ svc.info || svc.status }}
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
