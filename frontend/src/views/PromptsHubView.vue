<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  Archive,
  ArchiveRestore,
  ArrowRight,
  Bot,
  Copy,
  Download,
  FileText,
  Lock,
  MessageSquare,
  MoreHorizontal,
  Pin,
  Plus,
  Search,
  Sparkles,
  Trash2,
  Users,
  Globe,
} from '@lucide/vue'
import {
  clonePrompt,
  deletePrompt,
  exportPrompt,
  generatePrompt,
  updatePrompt,
  updatePromptStatus,
} from '@/api/prompts'
import { useInvalidatePrompts, usePromptsListQuery, usePromptsMetaQuery } from '@/queries/prompts'
import { prefetchRoute } from '@/router'
import type { PromptTemplate } from '@/types'
import {
  downloadPromptJson,
  formatPromptVersion,
  resolvePromptStatusMeta,
  resolvePromptVisibilityMeta,
} from '@/components/prompts/promptMeta'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import PromptCreateDialog from '@/components/prompts/PromptCreateDialog.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

type StatusFilter = 'all' | 'published' | 'draft' | 'archived'
type ScopeFilter = 'all' | 'mine' | 'private' | 'shared'
type SortKey = 'updated_at' | 'calls_7d' | 'name'

const ALL_CATEGORY = '__all__'

const router = useRouter()
const invalidatePrompts = useInvalidatePrompts()
const metaQuery = usePromptsMetaQuery(true)

const quickIdea = ref('')
const generating = ref(false)
const createDialogOpen = ref(false)
const createInitialTab = ref<'template' | 'blank' | 'import'>('template')

const searchQuery = ref('')
const statusFilter = ref<StatusFilter>('all')
const categoryFilter = ref<string>(ALL_CATEGORY)
const scopeFilter = ref<ScopeFilter>('all')
const sortBy = ref<SortKey>('updated_at')

const deleteTarget = ref<PromptTemplate | null>(null)
const deleting = ref(false)

const listParams = computed(() => ({
  status: statusFilter.value,
  scope: scopeFilter.value,
  category: categoryFilter.value === ALL_CATEGORY ? '' : categoryFilter.value,
  q: searchQuery.value.trim(),
  sort_by: sortBy.value,
}))

const listQuery = usePromptsListQuery(listParams, true)
const meta = computed(() => metaQuery.data.value ?? null)
const prompts = computed<PromptTemplate[]>(() => listQuery.data.value?.items ?? [])
const summary = computed(
  () =>
    listQuery.data.value?.summary ?? {
      total: 0,
      published: 0,
      draft: 0,
      archived: 0,
      private_count: 0,
      shared_count: 0,
      calls_7d: 0,
      tokens_7d: 0,
      bound_agents_total: 0,
    },
)
const categories = computed(() => meta.value?.categories ?? [])

const chips = [
  { label: '制度合规问答', template: '企业员工报销与采购审批问答顾问，必须带引用切片且禁止猜测。' },
  {
    label: '法务合同审核',
    template: '对比标准模板审查 SaaS 合同中的违约金、数据跨境与知识产权条款。',
  },
  { label: '会议纪要提炼', template: '将会议记录整理为核心结论、行动项表格与风险清单。' },
  { label: 'SRE 故障诊断', template: '根据告警日志与历史 Runbook 定位根因并给出回滚步骤。' },
]

const statusTabs: { key: StatusFilter; label: string }[] = [
  { key: 'all', label: '全部活跃' },
  { key: 'published', label: '已发布' },
  { key: 'draft', label: '草稿中' },
  { key: 'archived', label: '已归档' },
]

function setStatusFilter(next: StatusFilter) {
  statusFilter.value = next
}

function handleKpiClick(kind: 'total' | 'published' | 'draft' | 'calls') {
  if (kind === 'total') {
    statusFilter.value = 'all'
    sortBy.value = 'updated_at'
  } else if (kind === 'published') {
    statusFilter.value = 'published'
  } else if (kind === 'draft') {
    statusFilter.value = 'draft'
  } else {
    statusFilter.value = 'all'
    sortBy.value = 'calls_7d'
  }
}

function handleCategoryChange(val: unknown) {
  categoryFilter.value = typeof val === 'string' && val ? val : ALL_CATEGORY
}

function handleScopeChange(val: unknown) {
  if (val === 'all' || val === 'mine' || val === 'private' || val === 'shared') {
    scopeFilter.value = val
  }
}

function handleSortChange(val: unknown) {
  if (val === 'updated_at' || val === 'calls_7d' || val === 'name') {
    sortBy.value = val
  }
}

function openCreate(tab: 'template' | 'blank' | 'import' = 'template') {
  createInitialTab.value = tab
  createDialogOpen.value = true
}

async function handleCreated(created: PromptTemplate) {
  await invalidatePrompts()
  void router.push(`/prompts/${created.id}`)
}

async function createFromIdea(desc?: string) {
  const idea = (desc ?? quickIdea.value).trim()
  if (!idea) {
    openCreate('blank')
    return
  }
  if (generating.value) return
  generating.value = true
  try {
    const created = await generatePrompt(idea)
    quickIdea.value = ''
    await invalidatePrompts()
    toast.success('已生成提示词草稿')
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

function goChatWithPrompt(id: string) {
  void router.push(`/?prompt_id=${encodeURIComponent(id)}`)
}

function goAgentFromPrompt(id: string) {
  void router.push(`/agents?from_prompt_id=${encodeURIComponent(id)}`)
}

async function togglePin(p: PromptTemplate) {
  try {
    await updatePrompt(p.id, { is_pinned: !p.is_pinned })
    await invalidatePrompts()
    toast.success(p.is_pinned ? '已取消置顶' : '已置顶模板')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '操作失败')
  }
}

async function handleClone(p: PromptTemplate) {
  try {
    const cloned = await clonePrompt(p.id)
    await invalidatePrompts()
    toast.success(`已克隆为「${cloned.name}」`)
    void router.push(`/prompts/${cloned.id}`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '克隆失败')
  }
}

async function handleExport(p: PromptTemplate) {
  try {
    const data = await exportPrompt(p.id)
    downloadPromptJson(`prompt-${p.name.replace(/[^\w\u4e00-\u9fa5-]+/g, '_')}.json`, data)
    toast.success('已导出 JSON 配置')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出失败')
  }
}

async function handleToggleArchive(p: PromptTemplate) {
  try {
    const nextStatus =
      p.status === 'archived' ? ((p.current_version || 0) > 0 ? 'published' : 'draft') : 'archived'
    await updatePromptStatus(p.id, nextStatus)
    await invalidatePrompts()
    toast.success(nextStatus === 'archived' ? '已归档模板' : '已恢复模板')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '状态切换失败')
  }
}

function askDelete(p: PromptTemplate) {
  deleteTarget.value = p
}

function cancelDelete() {
  deleteTarget.value = null
}

async function confirmDelete() {
  const target = deleteTarget.value
  if (!target || deleting.value) return
  deleting.value = true
  try {
    const force = Boolean((target.bound_agent_count ?? 0) > 0)
    await deletePrompt(target.id, force)
    deleteTarget.value = null
    await invalidatePrompts()
    toast.success(force ? '已解绑关联智能体并删除模板' : '已删除提示词模板')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除失败')
  } finally {
    deleting.value = false
  }
}

function deleteMessage(): string {
  const target = deleteTarget.value
  if (!target) return ''
  const bound = target.bound_agents ?? []
  if (bound.length > 0) {
    const names = bound.map((a) => a.name).join('、')
    return `「${target.name}」正被智能体（${names}）引用，确认删除将自动解除引用并永久移除该模板。`
  }
  return `确定删除「${target.name}」？此操作不可撤销。`
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-6xl space-y-6">
      <!-- Page Header -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 class="text-xl font-semibold tracking-tight">提示词工作台</h1>
          <p class="mt-0.5 text-xs text-muted-foreground">
            管理企业共享与个人私有提示词，支持变量 Schema、版本 Diff/回滚、多模型对比与评测闭环
          </p>
        </div>
        <div class="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            class="rounded-full text-xs"
            @click="openCreate('import')"
          >
            导入 JSON
          </Button>
          <Button size="sm" class="rounded-full text-xs" @click="openCreate('template')">
            <Plus class="size-3.5" />
            新建模板
          </Button>
        </div>
      </div>

      <!-- Compact AI Quick Generator -->
      <div class="rounded-3xl border border-border bg-surface-subtle p-5">
        <div class="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div class="flex items-center gap-3">
            <div
              class="flex size-9 shrink-0 items-center justify-center rounded-xl bg-foreground text-background"
            >
              <Sparkles class="size-4" />
            </div>
            <div>
              <h2 class="text-sm font-semibold text-foreground">AI 一键生成提示词草稿</h2>
              <p class="text-[11.5px] text-muted-foreground">
                描述场景自动构建 System / User 双模板、动态变量 Schema 与初始测试用例
              </p>
            </div>
          </div>

          <div
            class="flex w-full max-w-lg items-center gap-2 rounded-full border border-border bg-background p-1 pl-4 shadow-xs transition-all duration-200 focus-within:border-foreground/30 focus-within:ring-2 focus-within:ring-ring/15"
          >
            <Input
              v-model="quickIdea"
              placeholder="描述你想构建的提示词场景..."
              class="h-8 border-0 bg-transparent px-0 text-xs shadow-none focus-visible:ring-0"
              @keydown.enter="createFromIdea()"
            />
            <Button
              size="xs"
              class="rounded-full px-3.5 text-xs"
              :disabled="generating"
              @click="createFromIdea()"
            >
              <Sparkles class="size-3" />
              {{ generating ? '生成中...' : '生成' }}
            </Button>
          </div>
        </div>
        <div class="mt-3 flex flex-wrap gap-1.5">
          <button
            v-for="chip in chips"
            :key="chip.label"
            type="button"
            class="cursor-pointer rounded-full border border-border bg-background px-3 py-1 text-[11px] text-muted-foreground transition-all duration-150 hover:-translate-y-0.5 hover:bg-accent hover:text-foreground active:scale-[0.97]"
            @click="createFromIdea(chip.template)"
          >
            {{ chip.label }}
          </button>
        </div>
      </div>

      <!-- 4 Clickable KPI Cards -->
      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:border-foreground/30 hover:bg-surface-subtle"
          :class="statusFilter === 'all' ? 'ring-1 ring-foreground/20' : ''"
          @click="handleKpiClick('total')"
        >
          <p class="text-[11.5px] text-muted-foreground">活跃模板总数</p>
          <p class="mt-1 text-2xl font-bold tracking-tight tabular-nums">{{ summary.total }}</p>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            共享 {{ summary.shared_count }} · 私有 {{ summary.private_count }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:border-foreground/30 hover:bg-surface-subtle"
          :class="statusFilter === 'published' ? 'ring-1 ring-foreground/20' : ''"
          @click="handleKpiClick('published')"
        >
          <p class="text-[11.5px] text-muted-foreground">已发布版本</p>
          <p class="mt-1 text-2xl font-bold tracking-tight tabular-nums">{{ summary.published }}</p>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            关联智能体 {{ summary.bound_agents_total }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:border-foreground/30 hover:bg-surface-subtle"
          :class="statusFilter === 'draft' ? 'ring-1 ring-foreground/20' : ''"
          @click="handleKpiClick('draft')"
        >
          <p class="text-[11.5px] text-muted-foreground">草稿中</p>
          <p class="mt-1 text-2xl font-bold tracking-tight tabular-nums">{{ summary.draft }}</p>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            已归档 {{ summary.archived }}
          </p>
        </button>

        <button
          type="button"
          class="cursor-pointer rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:border-foreground/30 hover:bg-surface-subtle"
          :class="sortBy === 'calls_7d' ? 'ring-1 ring-foreground/20' : ''"
          @click="handleKpiClick('calls')"
        >
          <p class="text-[11.5px] text-muted-foreground">近 7 天调试与调用</p>
          <p class="mt-1 text-2xl font-bold tracking-tight tabular-nums">{{ summary.calls_7d }}</p>
          <p class="mt-1 text-[11px] text-muted-foreground tabular-nums">
            累计 {{ summary.tokens_7d }} tok
          </p>
        </button>
      </div>

      <!-- Filter Toolbar -->
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex flex-wrap items-center gap-1.5">
          <button
            v-for="tab in statusTabs"
            :key="tab.key"
            type="button"
            class="cursor-pointer rounded-full px-3 py-1 text-xs transition-colors"
            :class="
              statusFilter === tab.key
                ? 'bg-foreground font-medium text-background'
                : 'bg-surface-pill text-muted-foreground hover:text-foreground'
            "
            @click="setStatusFilter(tab.key)"
          >
            {{ tab.label }}
            <span v-if="tab.key === 'archived' && summary.archived > 0" class="ml-1 tabular-nums">
              {{ summary.archived }}
            </span>
          </button>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <div class="relative">
            <Search
              class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              v-model="searchQuery"
              placeholder="搜索名称、标签、模型..."
              class="h-8 w-48 pl-8 text-xs"
            />
          </div>

          <Select :model-value="categoryFilter" @update:model-value="handleCategoryChange">
            <SelectTrigger class="h-8 w-32 text-xs">
              <SelectValue placeholder="全部分类" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem :value="ALL_CATEGORY" class="text-xs">全部分类</SelectItem>
              <SelectItem v-for="c in categories" :key="c" :value="c" class="text-xs">
                {{ c }}
              </SelectItem>
            </SelectContent>
          </Select>

          <Select :model-value="scopeFilter" @update:model-value="handleScopeChange">
            <SelectTrigger class="h-8 w-28 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all" class="text-xs">全部可见</SelectItem>
              <SelectItem value="mine" class="text-xs">我创建的</SelectItem>
              <SelectItem value="shared" class="text-xs">空间/部门共享</SelectItem>
              <SelectItem value="private" class="text-xs">仅私有</SelectItem>
            </SelectContent>
          </Select>

          <Select :model-value="sortBy" @update:model-value="handleSortChange">
            <SelectTrigger class="h-8 w-28 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="updated_at" class="text-xs">最近更新</SelectItem>
              <SelectItem value="calls_7d" class="text-xs">7 天热度</SelectItem>
              <SelectItem value="name" class="text-xs">按名称</SelectItem>
            </SelectContent>
          </Select>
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
            <div class="flex items-center gap-2">
              <div
                class="flex size-8 items-center justify-center rounded-lg bg-surface-pill text-foreground transition-transform duration-200 group-hover:scale-105"
              >
                <FileText class="size-4" />
              </div>
              <span
                class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                :class="resolvePromptStatusMeta(p.status).badgeClass"
              >
                {{ resolvePromptStatusMeta(p.status).label }}
              </span>
              <span
                class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] text-muted-foreground tabular-nums"
              >
                {{ formatPromptVersion(p.current_version) }}
              </span>
            </div>

            <div class="flex items-center gap-0.5" @click.stop>
              <Pin
                v-if="p.is_pinned"
                class="mr-1 size-3.5 text-foreground/70"
                aria-label="已置顶"
              />
              <DropdownMenu>
                <DropdownMenuTrigger as-child>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label="模板操作"
                    class="opacity-70 hover:opacity-100"
                  >
                    <MoreHorizontal class="size-4" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" class="w-40 text-xs">
                  <DropdownMenuItem v-if="p.can_edit !== false" @click="togglePin(p)">
                    <Pin class="mr-2 size-3.5" />
                    {{ p.is_pinned ? '取消置顶' : '置顶模板' }}
                  </DropdownMenuItem>
                  <DropdownMenuItem @click="handleClone(p)">
                    <Copy class="mr-2 size-3.5" />
                    克隆副本
                  </DropdownMenuItem>
                  <DropdownMenuItem @click="goChatWithPrompt(p.id)">
                    <MessageSquare class="mr-2 size-3.5" />
                    在对话中使用
                  </DropdownMenuItem>
                  <DropdownMenuItem @click="goAgentFromPrompt(p.id)">
                    <Bot class="mr-2 size-3.5" />
                    转为智能体
                  </DropdownMenuItem>
                  <DropdownMenuItem @click="handleExport(p)">
                    <Download class="mr-2 size-3.5" />
                    导出 JSON
                  </DropdownMenuItem>
                  <template v-if="p.can_edit !== false">
                    <DropdownMenuSeparator />
                    <DropdownMenuItem @click="handleToggleArchive(p)">
                      <ArchiveRestore v-if="p.status === 'archived'" class="mr-2 size-3.5" />
                      <Archive v-else class="mr-2 size-3.5" />
                      {{ p.status === 'archived' ? '恢复模板' : '归档模板' }}
                    </DropdownMenuItem>
                    <DropdownMenuItem
                      class="text-destructive focus:text-destructive"
                      @click="askDelete(p)"
                    >
                      <Trash2 class="mr-2 size-3.5" />
                      删除模板
                    </DropdownMenuItem>
                  </template>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </div>

          <h2 class="mt-3 line-clamp-1 text-sm font-semibold text-foreground">{{ p.name }}</h2>
          <p class="mt-1 line-clamp-2 flex-1 text-xs leading-relaxed text-muted-foreground">
            {{ p.description || '暂无描述说明' }}
          </p>

          <!-- Meta Badges -->
          <div class="mt-3 flex flex-wrap items-center gap-1.5 text-[10.5px]">
            <span
              class="inline-flex items-center gap-1 rounded-full bg-surface-subtle px-2 py-0.5 text-muted-foreground"
            >
              <Lock v-if="p.visibility === 'private'" class="size-2.5" />
              <Users v-else-if="p.visibility === 'department'" class="size-2.5" />
              <Globe v-else class="size-2.5" />
              {{ resolvePromptVisibilityMeta(p.visibility).shortLabel }}
            </span>
            <span class="rounded-full bg-surface-subtle px-2 py-0.5 text-muted-foreground">
              {{ p.category || '自定义' }}
            </span>
            <span
              v-if="p.variables?.length"
              class="rounded-full border border-border px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground tabular-nums"
            >
              {{ p.variables.length }} 变量
            </span>
            <span
              v-if="p.bound_agent_count && p.bound_agent_count > 0"
              class="rounded-full border border-border px-1.5 py-0.5 text-[10px] text-muted-foreground tabular-nums"
            >
              {{ p.bound_agent_count }} 智能体
            </span>
            <span
              v-for="tg in (p.tags ?? []).slice(0, 2)"
              :key="tg"
              class="rounded-full border border-border px-1.5 py-0.5 text-[10px] text-muted-foreground"
            >
              #{{ tg }}
            </span>
          </div>

          <div
            class="mt-3.5 flex items-center justify-between border-t border-border/60 pt-3 text-[11px] text-muted-foreground"
          >
            <span class="truncate font-mono">
              {{ p.model_config?.model || 'gpt-4.1' }}
              <template v-if="p.calls_7d"> · {{ p.calls_7d }}次</template>
            </span>
            <span
              class="flex shrink-0 items-center gap-1 transition-colors duration-150 group-hover:text-foreground"
            >
              进入工作室
              <ArrowRight
                class="size-3 transition-transform duration-200 group-hover:translate-x-0.5"
              />
            </span>
          </div>
        </div>
      </TransitionGroup>

      <div
        v-else
        class="rounded-2xl border border-dashed border-border py-14 text-center text-xs text-muted-foreground"
      >
        <p>暂无匹配的提示词模板</p>
        <Button
          variant="outline"
          size="xs"
          class="mt-3 rounded-full text-xs"
          @click="openCreate('template')"
        >
          从场景模板创建
        </Button>
      </div>
    </div>

    <PromptCreateDialog
      v-model:open="createDialogOpen"
      :meta="meta"
      :initial-tab="createInitialTab"
      @created="handleCreated"
    />

    <ConfirmDialog
      :open="!!deleteTarget"
      :title="
        (deleteTarget?.bound_agent_count ?? 0) > 0 ? '解绑并删除提示词模板' : '删除提示词模板'
      "
      :message="deleteMessage()"
      :confirm-text="(deleteTarget?.bound_agent_count ?? 0) > 0 ? '解绑并删除' : '删除'"
      destructive
      :loading="deleting"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>
