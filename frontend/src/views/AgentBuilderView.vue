<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Bot, Plus, Save, ShieldCheck, Trash2 } from '@lucide/vue'
import { createAgentProfile, deleteAgentProfile, updateAgentProfile } from '@/api/agents'
import { useAgentProfilesQuery, useInvalidateAgentProfiles } from '@/queries/agents'
import { useHealthQuery } from '@/queries/health'
import { useMcpServersQuery } from '@/queries/mcp'
import { useAuthStore } from '@/stores/auth'
import type { AgentProfile } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Slider } from '@/components/ui/slider'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

const auth = useAuthStore()
const healthQuery = useHealthQuery({ poll: false })
const agentsQuery = useAgentProfilesQuery(true)
const invalidateAgents = useInvalidateAgentProfiles()
const mcpQuery = useMcpServersQuery(computed(() => auth.hasPermission('mcp.manage')))

const selectedId = ref('')
const draft = ref<AgentProfile | null>(null)
const saving = ref(false)
const creating = ref(false)
const deleteTarget = ref<AgentProfile | null>(null)
const deleting = ref(false)

const agents = computed(() => agentsQuery.data.value ?? [])
const liveDefaultModel = computed(() => {
  const services = healthQuery.data.value?.services ?? []
  const llmSvc = services.find((s) => s.name === 'llm' || s.name.toLowerCase().includes('llm'))
  const info = llmSvc?.info?.trim()
  if (info && !info.includes('未配置')) return info
  return agents.value[0]?.model || 'google/gemini-2.5-flash-lite'
})

watch(
  agents,
  (list) => {
    if (!list.length) {
      selectedId.value = ''
      draft.value = null
      return
    }
    if (!selectedId.value || !list.some((a) => a.id === selectedId.value)) {
      selectAgent(list[0])
    } else if (!draft.value) {
      const found = list.find((a) => a.id === selectedId.value)
      if (found) selectAgent(found)
    }
  },
  { immediate: true },
)

const availableTools = computed(() => {
  const base = [
    { id: 'kb_hybrid_search', label: '知识库混合检索 (pgvector + BM25)' },
    { id: 'searxng_web_search', label: 'SearXNG 联网元搜索' },
  ]
  const seen = new Set(base.map((t) => t.id))
  for (const srv of mcpQuery.data.value ?? []) {
    for (const tool of srv.cached_tools ?? []) {
      if (!seen.has(tool.name)) {
        seen.add(tool.name)
        base.push({
          id: tool.name,
          label: tool.description || `${srv.name} · ${tool.name}`,
        })
      }
    }
  }
  for (const t of draft.value?.tools ?? []) {
    if (!seen.has(t)) {
      seen.add(t)
      base.push({ id: t, label: t })
    }
  }
  return base
})

function cloneAgent(ag: AgentProfile): AgentProfile {
  return {
    ...ag,
    vector_weight: ag.vector_weight ?? 0.65,
    rerank_model: ag.rerank_model || 'bge-reranker-v2-m3',
    tools: [...(ag.tools ?? ['kb_hybrid_search'])],
    hitl_tools: [...(ag.hitl_tools ?? [])],
    kb_ids: [...(ag.kb_ids ?? [])],
    mcp_ids: [...(ag.mcp_ids ?? [])],
    visibility: ag.visibility || '全员默认',
  }
}

function selectAgent(ag: AgentProfile) {
  selectedId.value = ag.id
  draft.value = cloneAgent(ag)
}

function updateTemperature(vals: number[] | undefined) {
  if (draft.value && vals?.[0] !== undefined) {
    draft.value.temperature = vals[0]
  }
}

function updateTopK(vals: number[] | undefined) {
  if (draft.value && vals?.[0] !== undefined) {
    draft.value.top_k = vals[0]
  }
}

function updateVectorWeight(vals: number[] | undefined) {
  if (draft.value && vals?.[0] !== undefined) {
    draft.value.vector_weight = vals[0]
  }
}

function toggleTool(toolId: string) {
  if (!draft.value) return
  const list = [...(draft.value.tools ?? [])]
  const idx = list.indexOf(toolId)
  if (idx >= 0) list.splice(idx, 1)
  else list.push(toolId)
  draft.value.tools = list
}

function toggleHitl(toolId: string) {
  if (!draft.value) return
  const list = [...(draft.value.hitl_tools ?? [])]
  const idx = list.indexOf(toolId)
  if (idx >= 0) list.splice(idx, 1)
  else list.push(toolId)
  draft.value.hitl_tools = list
}

async function addAgent() {
  if (creating.value) return
  creating.value = true
  try {
    const created = await createAgentProfile({
      name: '新业务智能体',
      description: '基于企业知识库的自定义编排 Agent。',
      model: liveDefaultModel.value,
      temperature: 0.3,
      system_prompt: '你是企业 AI 专员，请依据知识库作答并标注来源。',
      top_k: 8,
      vector_weight: 0.65,
      use_rerank: true,
      rerank_model: 'bge-reranker-v2-m3',
      tools: ['kb_hybrid_search'],
      hitl_tools: [],
      visibility: '部门内部',
      status: 'draft',
    })
    await invalidateAgents()
    selectAgent(created)
    toast.success('已新建智能体草稿')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '新建智能体失败')
  } finally {
    creating.value = false
  }
}

async function saveAgent() {
  if (!draft.value || saving.value) return
  saving.value = true
  try {
    const updated = await updateAgentProfile(draft.value.id, {
      name: draft.value.name,
      role_label: draft.value.role_label,
      description: draft.value.description,
      model: draft.value.model,
      temperature: draft.value.temperature,
      system_prompt: draft.value.system_prompt,
      top_k: draft.value.top_k,
      vector_weight: draft.value.vector_weight,
      use_rerank: draft.value.use_rerank,
      rerank_model: draft.value.rerank_model,
      tools: draft.value.tools,
      hitl_tools: draft.value.hitl_tools,
      require_hitl: (draft.value.hitl_tools?.length ?? 0) > 0,
      visibility: draft.value.visibility,
      status: 'active',
    })
    draft.value = cloneAgent(updated)
    await invalidateAgents()
    toast.success(`已保存并发布「${updated.name}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存智能体失败')
  } finally {
    saving.value = false
  }
}

function askDelete() {
  if (!draft.value) return
  deleteTarget.value = draft.value
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    await deleteAgentProfile(deleteTarget.value.id)
    deleteTarget.value = null
    selectedId.value = ''
    draft.value = null
    await invalidateAgents()
    toast.success('已删除智能体')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto grid max-w-6xl gap-6 lg:grid-cols-12">
      <!-- Agent List -->
      <div class="space-y-3 lg:col-span-4">
        <div class="flex items-center justify-between">
          <h1 class="text-xl font-semibold tracking-tight">智能体编排</h1>
          <Button
            size="xs"
            class="rounded-full px-3 text-xs"
            :disabled="creating"
            @click="addAgent"
          >
            <Plus class="size-3.5" />
            新建
          </Button>
        </div>
        <TransitionGroup name="list" tag="div" class="space-y-2">
          <button
            v-for="ag in agents"
            :key="ag.id"
            class="flex w-full cursor-pointer items-start gap-3 rounded-2xl border p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-xs active:scale-[0.99]"
            :class="
              selectedId === ag.id
                ? 'border-foreground/40 bg-surface-subtle'
                : 'border-border bg-card hover:bg-surface-subtle'
            "
            @click="selectAgent(ag)"
          >
            <div
              class="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-surface-pill"
            >
              <Bot class="size-4" />
            </div>
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <p class="truncate text-sm font-semibold">{{ ag.name }}</p>
                <span
                  v-if="ag.is_default"
                  class="rounded-full bg-foreground px-1.5 py-0.5 text-[9.5px] text-background"
                >
                  默认
                </span>
              </div>
              <p class="mt-0.5 line-clamp-2 text-xs text-muted-foreground">{{ ag.description }}</p>
              <p class="mt-1.5 font-mono text-[10.5px] text-muted-foreground">
                {{ ag.model }} · {{ ag.visibility || '全员默认' }}
              </p>
            </div>
          </button>
        </TransitionGroup>
      </div>

      <!-- Editor -->
      <div class="lg:col-span-8">
        <Transition name="panel-fade" mode="out-in">
          <div
            v-if="draft"
            :key="selectedId"
            class="rounded-2xl border border-border bg-card p-6 transition-colors duration-200"
          >
            <div
              class="mb-5 flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4"
            >
              <div class="min-w-0">
                <h2 class="text-base font-semibold">{{ draft.name }}</h2>
                <p class="mt-0.5 text-xs text-muted-foreground">{{ draft.description }}</p>
              </div>
              <div class="flex items-center gap-2">
                <Button
                  v-if="!draft.is_default"
                  variant="ghost"
                  size="icon-sm"
                  class="text-muted-foreground hover:text-destructive"
                  aria-label="删除智能体"
                  @click="askDelete"
                >
                  <Trash2 class="size-4" />
                </Button>
                <Button
                  size="sm"
                  class="rounded-full px-4 text-xs"
                  :disabled="saving"
                  @click="saveAgent"
                >
                  <Save class="size-3.5" />
                  保存并发布
                </Button>
              </div>
            </div>

            <Tabs default-value="prompt">
              <TabsList class="grid w-full grid-cols-3">
                <TabsTrigger value="prompt" class="text-xs">模型与提示词</TabsTrigger>
                <TabsTrigger value="retrieval" class="text-xs">检索与重排</TabsTrigger>
                <TabsTrigger value="tools" class="text-xs">工具与人工审批</TabsTrigger>
              </TabsList>

              <TabsContent value="prompt" class="mt-5 space-y-4">
                <div class="grid gap-4 sm:grid-cols-2">
                  <div class="space-y-1.5">
                    <label class="text-xs font-medium">智能体名称</label>
                    <Input v-model="draft.name" class="h-9 text-sm" />
                  </div>
                  <div class="space-y-1.5">
                    <label class="text-xs font-medium">主模型</label>
                    <Input v-model="draft.model" class="h-9 font-mono text-xs" />
                  </div>
                </div>
                <div class="space-y-1.5">
                  <label class="text-xs font-medium">简介说明</label>
                  <Input v-model="draft.description" class="h-9 text-xs" />
                </div>
                <div class="space-y-2">
                  <div class="flex justify-between text-xs">
                    <span class="font-medium">采样温度</span>
                    <span class="font-mono text-muted-foreground">
                      {{ draft.temperature.toFixed(2) }}
                    </span>
                  </div>
                  <Slider
                    :model-value="[draft.temperature]"
                    :min="0"
                    :max="1.5"
                    :step="0.05"
                    @update:model-value="updateTemperature"
                  />
                </div>
                <div class="space-y-1.5">
                  <label class="text-xs font-medium">系统提示词</label>
                  <Textarea
                    v-model="draft.system_prompt"
                    rows="5"
                    class="text-xs leading-relaxed"
                  />
                </div>
              </TabsContent>

              <TabsContent value="retrieval" class="mt-5 space-y-5">
                <div class="space-y-2">
                  <div class="flex justify-between text-xs">
                    <span class="font-medium">召回切片数 (Top-K)</span>
                    <span class="font-mono">{{ draft.top_k }}</span>
                  </div>
                  <Slider
                    :model-value="[draft.top_k]"
                    :min="2"
                    :max="20"
                    :step="1"
                    @update:model-value="updateTopK"
                  />
                </div>
                <div class="space-y-2">
                  <div class="flex justify-between text-xs">
                    <span class="font-medium">向量权重 α（剩余为 BM25 全文权重）</span>
                    <span class="font-mono">
                      {{ (draft.vector_weight ?? 0.65).toFixed(2) }} /
                      {{ (1 - (draft.vector_weight ?? 0.65)).toFixed(2) }}
                    </span>
                  </div>
                  <Slider
                    :model-value="[draft.vector_weight ?? 0.65]"
                    :min="0.1"
                    :max="0.9"
                    :step="0.05"
                    @update:model-value="updateVectorWeight"
                  />
                </div>
                <div
                  class="flex items-center justify-between rounded-xl border border-border bg-surface-subtle p-4 transition-colors duration-150 hover:border-foreground/20"
                >
                  <div>
                    <p class="text-xs font-medium">
                      启用重排模型 ({{ draft.rerank_model || 'bge-reranker-v2-m3' }})
                    </p>
                    <p class="mt-0.5 text-[11px] text-muted-foreground">
                      对 RRF 粗排结果执行语义精排，提升引用准确率。
                    </p>
                  </div>
                  <Switch v-model="draft.use_rerank" />
                </div>
              </TabsContent>

              <TabsContent value="tools" class="mt-5 space-y-2.5">
                <div
                  v-for="tool in availableTools"
                  :key="tool.id"
                  class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border px-4 py-3 transition-colors duration-150 hover:bg-surface-subtle"
                >
                  <div class="min-w-0">
                    <p class="truncate text-xs font-medium">{{ tool.label }}</p>
                    <p class="truncate font-mono text-[10.5px] text-muted-foreground">
                      {{ tool.id }}
                    </p>
                  </div>
                  <div class="flex shrink-0 items-center gap-4">
                    <label class="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                      <ShieldCheck class="size-3.5" />
                      人工审批
                      <Switch
                        :model-value="(draft.hitl_tools ?? []).includes(tool.id)"
                        @update:model-value="toggleHitl(tool.id)"
                      />
                    </label>
                    <label class="flex items-center gap-1.5 text-[11px]">
                      启用
                      <Switch
                        :model-value="(draft.tools ?? []).includes(tool.id)"
                        @update:model-value="toggleTool(tool.id)"
                      />
                    </label>
                  </div>
                </div>
              </TabsContent>
            </Tabs>
          </div>
        </Transition>
      </div>
    </div>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除智能体"
      :message="`确定删除「${deleteTarget?.name || ''}」？`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
