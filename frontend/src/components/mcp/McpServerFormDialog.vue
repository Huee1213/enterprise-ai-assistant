<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  CheckCircle2,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  XCircle,
} from '@lucide/vue'
import { createMcpServer, testMcpDraft, updateMcpServer } from '@/api/mcp'
import type { McpAuthType, McpCategory, McpServer, McpTestResult } from '@/types'
import {
  MCP_AUTH_TYPES,
  MCP_CATEGORIES,
  MCP_STARTER_PRESETS,
  type McpStarterPreset,
} from './mcpMeta'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

interface HeaderRow {
  id: number
  key: string
  value: string
}

interface Props {
  open: boolean
  server?: McpServer | null
}

const props = withDefaults(defineProps<Props>(), {
  server: null,
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  saved: [srv: McpServer]
}>()

const isEdit = computed(() => Boolean(props.server?.id))

const name = ref('')
const description = ref('')
const category = ref<McpCategory>('general')
const transport = ref<'streamable_http' | 'sse'>('streamable_http')
const url = ref('')
const timeoutSeconds = ref(30)
const toolPrefix = ref('')
const tagsInput = ref('')
const authType = ref<McpAuthType>('none')
const bearerToken = ref('')
const apiKeyHeader = ref('X-API-Key')
const apiKeyValue = ref('')
const headerRows = ref<HeaderRow[]>([])
const enabled = ref(true)
const requireApproval = ref(false)
const urlPlaceholder = ref('https://mcp.example.com/mcp')

const saving = ref(false)
const probing = ref(false)
const probeResult = ref<McpTestResult | null>(null)
let rowSeq = 1

const toolPrefixPreview = computed(() => {
  const p = toolPrefix.value.trim()
  return p ? `${p}__search_docs` : 'search_docs'
})

const activeAuthHint = computed(
  () => MCP_AUTH_TYPES.find((item) => item.value === authType.value)?.hint ?? '',
)

function resetForm(srv: McpServer | null) {
  probeResult.value = null
  bearerToken.value = ''
  apiKeyHeader.value = 'X-API-Key'
  apiKeyValue.value = ''
  headerRows.value = []
  urlPlaceholder.value = 'https://mcp.example.com/mcp'

  if (!srv) {
    name.value = ''
    description.value = ''
    category.value = 'general'
    transport.value = 'streamable_http'
    url.value = ''
    timeoutSeconds.value = 30
    toolPrefix.value = ''
    tagsInput.value = ''
    authType.value = 'none'
    enabled.value = true
    requireApproval.value = false
    return
  }

  name.value = srv.name
  description.value = srv.description || ''
  category.value = (srv.category as McpCategory) || 'general'
  transport.value = srv.transport || 'streamable_http'
  url.value = srv.url
  timeoutSeconds.value = srv.timeout_seconds || 30
  toolPrefix.value = srv.tool_prefix || ''
  tagsInput.value = (srv.tags ?? []).join(', ')
  authType.value = (srv.auth_type as McpAuthType) || 'none'
  enabled.value = Boolean(srv.enabled)
  requireApproval.value = Boolean(srv.require_approval)

  const masked = srv.headers_masked ?? {}
  const keys = Object.keys(masked)
  if (authType.value === 'bearer') {
    bearerToken.value = masked.Authorization || masked.authorization || ''
  } else if (authType.value === 'api_key' && keys.length > 0) {
    const firstKey = keys[0]
    apiKeyHeader.value = firstKey
    apiKeyValue.value = masked[firstKey]
  } else if (keys.length > 0) {
    headerRows.value = keys.map((k) => ({ id: rowSeq++, key: k, value: masked[k] }))
  }
}

watch(
  () => [props.open, props.server?.id],
  ([open]) => {
    if (open) {
      resetForm(props.server ?? null)
    }
  },
  { immediate: true },
)

function applyPreset(preset: McpStarterPreset) {
  name.value = preset.name
  description.value = preset.description
  category.value = preset.category
  transport.value = preset.transport
  authType.value = preset.auth_type
  toolPrefix.value = preset.tool_prefix
  tagsInput.value = preset.tags.join(', ')
  urlPlaceholder.value = preset.urlPlaceholder
  if (preset.apiKeyHeader) apiKeyHeader.value = preset.apiKeyHeader
  toast.info(`已填充「${preset.label}」模板，请补充端点地址与凭证`)
}

function addHeaderRow() {
  headerRows.value.push({ id: rowSeq++, key: '', value: '' })
}

function removeHeaderRow(id: number) {
  headerRows.value = headerRows.value.filter((r) => r.id !== id)
}

function setTransport(val: 'streamable_http' | 'sse') {
  transport.value = val
}

function buildHeadersPayload(): Record<string, string> {
  if (authType.value === 'none') return {}
  if (authType.value === 'bearer') {
    const raw = bearerToken.value.trim()
    if (!raw) return {}
    if (raw.includes('•')) {
      return { Authorization: raw }
    }
    return { Authorization: raw.toLowerCase().startsWith('bearer ') ? raw : `Bearer ${raw}` }
  }
  if (authType.value === 'api_key') {
    const k = apiKeyHeader.value.trim()
    const v = apiKeyValue.value.trim()
    if (!k || !v) return {}
    return { [k]: v }
  }
  const out: Record<string, string> = {}
  for (const row of headerRows.value) {
    const k = row.key.trim()
    const v = row.value.trim()
    if (k && v) out[k] = v
  }
  return out
}

function parseTags(): string[] {
  return tagsInput.value
    .split(/[,，]/)
    .map((s) => s.trim())
    .filter(Boolean)
    .slice(0, 12)
}

async function runDraftProbe() {
  if (!url.value.trim() || probing.value) return
  probing.value = true
  probeResult.value = null
  try {
    const res = await testMcpDraft({
      server_id: props.server?.id ?? null,
      name: name.value.trim() || 'draft-probe',
      transport: transport.value,
      url: url.value.trim(),
      auth_type: authType.value,
      headers: buildHeadersPayload(),
      tool_prefix: toolPrefix.value.trim(),
      timeout_seconds: Math.max(5, Math.min(180, Number(timeoutSeconds.value) || 30)),
    })
    probeResult.value = res
    if (res.ok) {
      toast.success(`探测成功：发现 ${res.tools.length} 个工具（${res.latency_ms ?? 0}ms）`)
    } else {
      toast.error(`探测失败：${res.error || '连接超时'}`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '探测请求失败')
  } finally {
    probing.value = false
  }
}

async function submit() {
  if (!name.value.trim() || !url.value.trim() || saving.value) return
  saving.value = true
  try {
    const payload = {
      name: name.value.trim(),
      description: description.value.trim(),
      category: category.value,
      transport: transport.value,
      url: url.value.trim(),
      auth_type: authType.value,
      headers: buildHeadersPayload(),
      tool_prefix: toolPrefix.value.trim(),
      tags: parseTags(),
      timeout_seconds: Math.max(5, Math.min(180, Number(timeoutSeconds.value) || 30)),
      enabled: enabled.value,
      require_approval: requireApproval.value,
    }
    const saved =
      isEdit.value && props.server
        ? await updateMcpServer(props.server.id, payload)
        : await createMcpServer({
            ...payload,
            hitl_tools: [],
            disabled_tools: [],
            cached_tools: probeResult.value?.ok ? probeResult.value.tools : [],
            cached_resources: probeResult.value?.ok ? (probeResult.value.resources ?? []) : [],
            cached_prompts: probeResult.value?.ok ? (probeResult.value.prompts ?? []) : [],
            server_info: probeResult.value?.ok ? (probeResult.value.server_info ?? {}) : {},
          })
    toast.success(isEdit.value ? `已更新连接器「${saved.name}」` : `已创建连接器「${saved.name}」`)
    emit('saved', saved)
    emit('update:open', false)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存连接器失败')
  } finally {
    saving.value = false
  }
}

function closeDialog() {
  emit('update:open', false)
}
</script>

<template>
  <Dialog :open="open" @update:open="(val) => emit('update:open', val)">
    <DialogContent class="flex max-h-[90vh] flex-col sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle class="text-sm">{{
          isEdit ? '编辑 MCP 连接器' : '新增 MCP 连接器'
        }}</DialogTitle>
        <DialogDescription class="text-xs">
          配置外部 MCP 服务传输协议、鉴权凭证（Fernet 加密存储）、工具命名前缀与安全策略。
        </DialogDescription>
      </DialogHeader>

      <div class="flex-1 space-y-4 overflow-y-auto py-2 pr-1">
        <!-- Starter presets only in create mode -->
        <div v-if="!isEdit" class="space-y-1.5">
          <p class="text-[11px] font-medium text-muted-foreground">
            快速模板（仅填充配置框架，不含密钥）
          </p>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="preset in MCP_STARTER_PRESETS"
              :key="preset.key"
              type="button"
              class="cursor-pointer rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-[11px] text-foreground transition-colors hover:border-foreground/40 hover:bg-accent"
              @click="applyPreset(preset)"
            >
              {{ preset.label }}
            </button>
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <label class="text-xs font-medium">连接器名称 *</label>
            <Input v-model="name" placeholder="如：feishu-collab" class="h-9 text-sm" />
          </div>
          <div class="space-y-1.5">
            <label class="text-xs font-medium">业务分类</label>
            <Select v-model="category">
              <SelectTrigger class="h-9 text-xs">
                <SelectValue placeholder="选择分类" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem
                  v-for="c in MCP_CATEGORIES"
                  :key="c.value"
                  :value="c.value"
                  class="text-xs"
                >
                  {{ c.label }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <div class="space-y-1.5">
          <label class="text-xs font-medium">说明简介</label>
          <Textarea
            v-model="description"
            rows="2"
            placeholder="简述该 MCP 连接器提供的外部工具能力与适用场景"
            class="text-xs"
          />
        </div>

        <div class="grid gap-3 sm:grid-cols-3">
          <div class="space-y-1.5 sm:col-span-2">
            <label class="text-xs font-medium">端点地址 *</label>
            <Input v-model="url" :placeholder="urlPlaceholder" class="h-9 font-mono text-xs" />
          </div>
          <div class="space-y-1.5">
            <label class="text-xs font-medium">超时（秒）</label>
            <Input
              v-model.number="timeoutSeconds"
              type="number"
              min="5"
              max="180"
              class="h-9 font-mono text-xs tabular-nums"
            />
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <label class="text-xs font-medium">传输协议</label>
            <div class="flex gap-1.5">
              <button
                type="button"
                class="cursor-pointer rounded-full border px-3 py-1.5 font-mono text-[11px] transition-colors"
                :class="
                  transport === 'streamable_http'
                    ? 'border-foreground bg-foreground text-background'
                    : 'border-border text-muted-foreground hover:bg-accent'
                "
                @click="setTransport('streamable_http')"
              >
                streamable_http
              </button>
              <button
                type="button"
                class="cursor-pointer rounded-full border px-3 py-1.5 font-mono text-[11px] transition-colors"
                :class="
                  transport === 'sse'
                    ? 'border-foreground bg-foreground text-background'
                    : 'border-border text-muted-foreground hover:bg-accent'
                "
                @click="setTransport('sse')"
              >
                sse
              </button>
            </div>
          </div>
          <div class="space-y-1.5">
            <label class="text-xs font-medium">工具命名前缀（防同名冲突）</label>
            <Input
              v-model="toolPrefix"
              placeholder="如：gh 或 crm（可选）"
              class="h-9 font-mono text-xs"
            />
            <p class="text-[10.5px] text-muted-foreground">
              生效示例：<code class="font-mono text-foreground">{{ toolPrefixPreview }}</code>
            </p>
          </div>
        </div>

        <div class="space-y-1.5">
          <label class="text-xs font-medium">标签（逗号分隔，最多 12 个）</label>
          <Input v-model="tagsInput" placeholder="internal, docs, read-only" class="h-9 text-xs" />
        </div>

        <!-- Visual Auth & Encrypted Headers -->
        <div class="space-y-3 rounded-2xl border border-border bg-surface-subtle p-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p class="text-xs font-medium">鉴权与加密请求头</p>
              <p class="text-[11px] text-muted-foreground">{{ activeAuthHint }}</p>
            </div>
            <Select v-model="authType">
              <SelectTrigger class="h-8 w-40 bg-background text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem
                  v-for="a in MCP_AUTH_TYPES"
                  :key="a.value"
                  :value="a.value"
                  class="text-xs"
                >
                  {{ a.label }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div v-if="authType === 'bearer'" class="space-y-1.5">
            <label class="text-[11px] text-muted-foreground">
              Bearer Token（编辑态保留脱敏占位符 <code class="font-mono">•</code> 即维持原密钥不变）
            </label>
            <Input
              v-model="bearerToken"
              placeholder="输入访问令牌（不含或包含 Bearer 前缀均可）"
              class="h-8 bg-background font-mono text-xs"
            />
          </div>

          <div v-else-if="authType === 'api_key'" class="grid gap-2 sm:grid-cols-5">
            <Input
              v-model="apiKeyHeader"
              placeholder="Header 名（如 X-API-Key）"
              class="h-8 bg-background font-mono text-xs sm:col-span-2"
            />
            <Input
              v-model="apiKeyValue"
              placeholder="密钥值（保留 • 不变）"
              class="h-8 bg-background font-mono text-xs sm:col-span-3"
            />
          </div>

          <div v-else-if="authType === 'custom_headers'" class="space-y-2">
            <div v-for="row in headerRows" :key="row.id" class="flex items-center gap-2">
              <Input
                v-model="row.key"
                placeholder="Header Name"
                class="h-8 flex-1 bg-background font-mono text-xs"
              />
              <Input
                v-model="row.value"
                placeholder="Header Value（保留 • 不变）"
                class="h-8 flex-[1.5] bg-background font-mono text-xs"
              />
              <Button
                variant="ghost"
                size="icon-xs"
                class="text-muted-foreground hover:text-destructive"
                aria-label="移除请求头"
                @click="removeHeaderRow(row.id)"
              >
                <Trash2 class="size-3.5" />
              </Button>
            </div>
            <Button variant="outline" size="xs" class="rounded-full" @click="addHeaderRow">
              <Plus class="size-3" />
              添加请求头
            </Button>
          </div>
        </div>

        <!-- Switches -->
        <div class="grid gap-3 sm:grid-cols-2">
          <div
            class="flex items-center justify-between rounded-xl border border-border px-3.5 py-2.5"
          >
            <div>
              <p class="text-xs font-medium">启用连接器</p>
              <p class="text-[11px] text-muted-foreground">停用后不向智能体暴露该服务工具</p>
            </div>
            <Switch v-model="enabled" />
          </div>
          <div
            class="flex items-center justify-between rounded-xl border border-border px-3.5 py-2.5"
          >
            <div class="pr-2">
              <p class="flex items-center gap-1 text-xs font-medium">
                <ShieldCheck class="size-3.5" />
                整服强制人工审批
              </p>
              <p class="text-[11px] text-muted-foreground">
                开启后将覆盖单工具 HITL 开关，全部调用需审批
              </p>
            </div>
            <Switch v-model="requireApproval" />
          </div>
        </div>

        <div
          v-if="requireApproval"
          class="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-200"
        >
          <AlertTriangle class="mt-0.5 size-3.5 shrink-0" />
          <span
            >已启用整服强制审批：此连接器下所有启用工具均会触发 HITL
            人工确认；如需精细按工具控制，请关闭此开关并在详情页逐项设置。</span
          >
        </div>

        <!-- Pre-save Draft Probe -->
        <div
          class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/80 px-3.5 py-2.5"
        >
          <div class="text-xs">
            <span class="font-medium">保存前连通性探测</span>
            <span class="ml-1.5 text-[11px] text-muted-foreground"
              >不写入数据库，自动校验协议、Tools、Resources 与 Prompts</span
            >
          </div>
          <Button
            variant="outline"
            size="xs"
            class="rounded-full"
            :disabled="!url.trim() || probing"
            @click="runDraftProbe"
          >
            <RefreshCw class="size-3" :class="probing ? 'animate-spin' : ''" />
            测试草稿连通性
          </Button>
        </div>

        <div
          v-if="probeResult"
          class="rounded-xl border px-3.5 py-2.5 text-xs"
          :class="
            probeResult.ok
              ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200'
              : 'border-destructive/30 bg-destructive/10 text-destructive'
          "
        >
          <div class="flex items-center gap-2 font-medium">
            <CheckCircle2 v-if="probeResult.ok" class="size-4" />
            <XCircle v-else class="size-4" />
            <span v-if="probeResult.ok">
              连通正常（{{ probeResult.latency_ms ?? 0 }}ms）· 发现
              {{ probeResult.tools.length }} 工具 / {{ probeResult.resources?.length ?? 0 }} 资源 /
              {{ probeResult.prompts?.length ?? 0 }} 提示词
            </span>
            <span v-else>探测失败：{{ probeResult.error || '无法连接' }}</span>
          </div>
        </div>
      </div>

      <DialogFooter class="gap-2 border-t border-border/60 pt-3">
        <Button variant="outline" size="sm" class="rounded-full" @click="closeDialog">取消</Button>
        <Button
          size="sm"
          class="rounded-full px-5"
          :disabled="!name.trim() || !url.trim() || saving"
          @click="submit"
        >
          {{ saving ? '保存中…' : isEdit ? '保存更改' : '创建连接器' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
