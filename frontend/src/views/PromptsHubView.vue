<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import { ArrowRight, FileText, Plus, Sparkles, Trash2 } from '@lucide/vue'
import { deletePrompt, generatePrompt } from '@/api/prompts'
import { useInvalidatePrompts, usePromptsQuery } from '@/queries/prompts'
import { prefetchRoute } from '@/router'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

const router = useRouter()
const promptsQuery = usePromptsQuery(true)
const invalidatePrompts = useInvalidatePrompts()

const quickIdea = ref('')
const generating = ref(false)
const deleteTarget = ref<{ id: string; name: string } | null>(null)
const deleting = ref(false)

const prompts = computed(() => promptsQuery.data.value ?? [])

const chips = [
  { label: '制度合规问答', template: '企业员工报销与采购审批问答顾问，必须带引用切片且禁止猜测。' },
  {
    label: '法务合同审核',
    template: '对比标准模板审查 SaaS 合同中的违约金、数据跨境与知识产权条款。',
  },
  { label: '会议纪要提炼', template: '将会议记录整理为核心结论、行动项表格与风险清单。' },
  { label: 'SRE 故障诊断', template: '根据告警日志与历史 Runbook 定位根因并给出回滚步骤。' },
]

async function createFromIdea(desc?: string) {
  const idea = (desc ?? quickIdea.value).trim() || '新建企业提示词模板'
  if (generating.value) return
  generating.value = true
  try {
    const created = await generatePrompt(idea)
    quickIdea.value = ''
    await invalidatePrompts()
    toast.success('已创建提示词模板')
    void router.push(`/prompts/${created.id}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '生成提示词失败')
  } finally {
    generating.value = false
  }
}

function openStudio(id: string) {
  void router.push(`/prompts/${id}`)
}

function askDelete(ev: Event, id: string, name: string) {
  ev.stopPropagation()
  deleteTarget.value = { id, name }
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    await deletePrompt(deleteTarget.value.id)
    deleteTarget.value = null
    await invalidatePrompts()
    toast.success('已删除提示词模板')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-8 sm:px-10">
    <div class="mx-auto max-w-5xl space-y-8">
      <!-- Hero Quick Generator -->
      <div class="rounded-3xl border border-border bg-surface-subtle p-7 text-center">
        <div
          class="mx-auto mb-3 flex size-10 items-center justify-center rounded-xl bg-foreground text-background"
        >
          <Sparkles class="size-5" />
        </div>
        <h1 class="text-xl font-semibold tracking-tight">提示词工作台</h1>
        <p class="mt-1 text-[13px] text-muted-foreground">
          快速生成结构化系统提示词，进入工作室调试变量、优化边界并双模型对比
        </p>
        <div
          class="mx-auto mt-5 flex max-w-xl items-center gap-2 rounded-full border border-border bg-background p-1.5 pl-4 shadow-xs transition-all duration-200 focus-within:border-foreground/30 focus-within:ring-2 focus-within:ring-ring/15"
        >
          <Input
            v-model="quickIdea"
            placeholder="描述你想构建的提示词场景..."
            class="h-8 border-0 bg-transparent px-0 text-sm shadow-none focus-visible:ring-0"
            @keydown.enter="createFromIdea()"
          />
          <Button
            size="sm"
            class="rounded-full px-4 text-xs"
            :disabled="generating"
            @click="createFromIdea()"
          >
            <Plus class="size-3.5" />
            生成
          </Button>
        </div>
        <div class="mt-3 flex flex-wrap justify-center gap-1.5">
          <button
            v-for="chip in chips"
            :key="chip.label"
            class="cursor-pointer rounded-full border border-border bg-background px-3 py-1 text-xs text-muted-foreground transition-all duration-150 hover:-translate-y-0.5 hover:bg-accent hover:text-foreground active:scale-[0.97]"
            @click="createFromIdea(chip.template)"
          >
            {{ chip.label }}
          </button>
        </div>
      </div>

      <!-- Template Grid -->
      <TransitionGroup
        v-if="prompts.length"
        name="list"
        tag="div"
        class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
      >
        <div
          v-for="p in prompts"
          :key="p.id"
          role="button"
          tabindex="0"
          class="group flex cursor-pointer flex-col rounded-2xl border border-border bg-card p-5 text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-foreground/30 hover:bg-surface-subtle hover:shadow-xs"
          @mouseenter="prefetchRoute('/prompts/:id')"
          @focus="prefetchRoute('/prompts/:id')"
          @click="openStudio(p.id)"
          @keydown.enter="openStudio(p.id)"
        >
          <div class="flex items-start justify-between gap-2">
            <div
              class="flex size-8 items-center justify-center rounded-lg bg-surface-pill text-foreground transition-transform duration-200 group-hover:scale-105"
            >
              <FileText class="size-4" />
            </div>
            <div class="flex items-center gap-1">
              <span
                class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground"
              >
                v{{ p.current_version || 1 }}
              </span>
              <button
                class="rounded p-1 text-muted-foreground opacity-0 transition-all duration-150 hover:text-destructive active:scale-90 group-hover:opacity-100"
                title="删除模板"
                aria-label="删除模板"
                @click="askDelete($event, p.id, p.name)"
              >
                <Trash2 class="size-3.5" />
              </button>
            </div>
          </div>
          <h2 class="mt-3 text-sm font-semibold text-foreground">{{ p.name }}</h2>
          <p class="mt-1 line-clamp-2 flex-1 text-xs leading-relaxed text-muted-foreground">
            {{ p.description }}
          </p>
          <div
            class="mt-4 flex items-center justify-between border-t border-border/60 pt-3 text-[11px] text-muted-foreground"
          >
            <span class="font-mono">{{ p.model_config?.model || 'gpt-4.1' }}</span>
            <span
              class="flex items-center gap-1 transition-colors duration-150 group-hover:text-foreground"
            >
              进入工作室
              <ArrowRight
                class="size-3 transition-transform duration-200 group-hover:translate-x-0.5"
              />
            </span>
          </div>
        </div>
      </TransitionGroup>

      <p v-else class="py-12 text-center text-xs text-muted-foreground">
        暂无提示词模板，请在上方输入场景生成。
      </p>
    </div>

    <ConfirmDialog
      :open="!!deleteTarget"
      title="删除提示词模板"
      :message="`确定删除「${deleteTarget?.name || ''}」？此操作不可撤销。`"
      confirm-text="删除"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
