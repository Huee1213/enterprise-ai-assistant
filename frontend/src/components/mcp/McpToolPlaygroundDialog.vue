<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Code2,
  Copy,
  ListFilter,
  Play,
  XCircle,
} from '@lucide/vue'
import { invokeMcpTool } from '@/api/mcp'
import type { McpServer, McpToolInfo, McpToolInvokeResponse } from '@/types'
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
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

interface SchemaProp {
  name: string
  type: string
  description: string
  required: boolean
  enumValues?: unknown[]
}

interface Props {
  open: boolean
  server: McpServer | null
  tool: McpToolInfo | null
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  invoked: []
}>()

const mode = ref<'form' | 'json'>('form')
const formValues = ref<Record<string, unknown>>({})
const rawJson = ref('{}')
const running = ref(false)
const result = ref<McpToolInvokeResponse | null>(null)
const parseError = ref('')
const copied = ref(false)

const schemaProps = computed<SchemaProp[]>(() => {
  const schema = props.tool?.input_schema
  if (!schema || typeof schema !== 'object') return []
  const rawProps = (schema as { properties?: Record<string, Record<string, unknown>> }).properties
  if (!rawProps || typeof rawProps !== 'object') return []
  const reqList = Array.isArray((schema as { required?: unknown[] }).required)
    ? ((schema as { required: string[] }).required ?? [])
    : []
  const reqSet = new Set(reqList)

  return Object.entries(rawProps).map(([name, meta]) => {
    const typeVal = Array.isArray(meta?.type)
      ? String(meta.type[0] ?? 'string')
      : String(meta?.type ?? 'string')
    return {
      name,
      type: typeVal,
      description: String(meta?.description ?? ''),
      required: reqSet.has(name),
      enumValues: Array.isArray(meta?.enum) ? meta.enum : undefined,
    }
  })
})

function buildDefaultArgs(): Record<string, unknown> {
  const defaults: Record<string, unknown> = {}
  for (const prop of schemaProps.value) {
    if (prop.type === 'boolean') defaults[prop.name] = false
    else if (prop.type === 'number' || prop.type === 'integer') defaults[prop.name] = ''
    else if (prop.type === 'object') defaults[prop.name] = '{}'
    else if (prop.type === 'array') defaults[prop.name] = '[]'
    else if (prop.enumValues?.length) defaults[prop.name] = String(prop.enumValues[0])
    else defaults[prop.name] = ''
  }
  return defaults
}

function buildTypedArgs(): { args?: Record<string, unknown>; error?: string } {
  if (mode.value === 'json') {
    const text = rawJson.value.trim() || '{}'
    try {
      const parsed = JSON.parse(text)
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return { error: 'JSON 参数必须是对象格式（例如 {"query": "hello"}）' }
      }
      return { args: parsed as Record<string, unknown> }
    } catch (err) {
      return { error: err instanceof Error ? `JSON 解析失败：${err.message}` : 'JSON 格式无效' }
    }
  }

  const out: Record<string, unknown> = {}
  for (const prop of schemaProps.value) {
    const raw = formValues.value[prop.name]
    if (prop.type === 'boolean') {
      out[prop.name] = Boolean(raw)
      continue
    }
    const str = String(raw ?? '').trim()
    if (!str) {
      if (prop.required) {
        return { error: `请填写必填参数「${prop.name}」` }
      }
      continue
    }
    if (prop.type === 'integer' || prop.type === 'number') {
      const num = Number(str)
      if (Number.isNaN(num)) {
        return { error: `参数「${prop.name}」必须是合法数字` }
      }
      out[prop.name] = prop.type === 'integer' ? Math.trunc(num) : num
    } else if (prop.type === 'object' || prop.type === 'array') {
      try {
        out[prop.name] = JSON.parse(str)
      } catch {
        return { error: `参数「${prop.name}」不是合法的 JSON` }
      }
    } else {
      out[prop.name] = String(raw ?? '')
    }
  }
  return { args: out }
}

watch(
  () => [props.open, props.tool?.name, props.server?.id],
  ([open]) => {
    if (!open) return
    result.value = null
    parseError.value = ''
    copied.value = false
    const defaults = buildDefaultArgs()
    formValues.value = defaults
    if (schemaProps.value.length > 0) {
      mode.value = 'form'
      const jsonSeed: Record<string, unknown> = {}
      for (const prop of schemaProps.value) {
        if (prop.type === 'boolean') jsonSeed[prop.name] = false
        else if (prop.type === 'integer' || prop.type === 'number') jsonSeed[prop.name] = 0
        else if (prop.type === 'object') jsonSeed[prop.name] = {}
        else if (prop.type === 'array') jsonSeed[prop.name] = []
        else jsonSeed[prop.name] = ''
      }
      rawJson.value = JSON.stringify(jsonSeed, null, 2)
    } else {
      mode.value = 'json'
      rawJson.value = '{}'
    }
  },
  { immediate: true },
)

function setMode(next: 'form' | 'json') {
  parseError.value = ''
  if (next === 'json' && mode.value === 'form') {
    const built = buildTypedArgs()
    if (built.args) {
      rawJson.value = JSON.stringify(built.args, null, 2)
    }
  }
  mode.value = next
}

function setFieldValue(name: string, val: unknown) {
  formValues.value = { ...formValues.value, [name]: val }
}

const formattedOutput = computed(() => {
  if (!result.value) return ''
  if (result.value.output_text) {
    try {
      const parsed = JSON.parse(result.value.output_text)
      return JSON.stringify(parsed, null, 2)
    } catch {
      return result.value.output_text
    }
  }
  if (result.value.structured_content !== null && result.value.structured_content !== undefined) {
    return JSON.stringify(result.value.structured_content, null, 2)
  }
  return result.value.error || '（无输出内容）'
})

async function runTool() {
  if (!props.server || !props.tool || running.value) return
  parseError.value = ''
  const built = buildTypedArgs()
  if (built.error || !built.args) {
    parseError.value = built.error || '参数无效'
    return
  }
  running.value = true
  try {
    const res = await invokeMcpTool(props.server.id, props.tool.name, built.args)
    result.value = res
    emit('invoked')
    if (res.ok) {
      toast.success(`试跑成功（${res.duration_ms}ms）`)
    } else {
      toast.error(`工具返回错误：${res.error || '执行失败'}`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '调用 MCP 工具失败')
  } finally {
    running.value = false
  }
}

async function copyOutput() {
  if (!formattedOutput.value) return
  try {
    await navigator.clipboard.writeText(formattedOutput.value)
    copied.value = true
    window.setTimeout(() => {
      copied.value = false
    }, 1500)
    toast.success('已复制输出内容')
  } catch {
    toast.error('复制失败，请手动选取')
  }
}

function closeDialog() {
  emit('update:open', false)
}
</script>

<template>
  <Dialog :open="open" @update:open="(val) => emit('update:open', val)">
    <DialogContent class="flex max-h-[88vh] flex-col sm:max-w-2xl">
      <DialogHeader>
        <DialogTitle class="flex items-center gap-2 text-sm">
          <span>工具在线试跑</span>
          <code class="rounded bg-surface-pill px-2 py-0.5 font-mono text-xs font-medium">
            {{ tool?.name }}
          </code>
        </DialogTitle>
        <DialogDescription class="text-xs">
          {{ server?.name }} ·
          {{ tool?.description || '直接调用外部 MCP 工具并查看返回结果（将写入审计日志）。' }}
        </DialogDescription>
      </DialogHeader>

      <div class="flex-1 space-y-4 overflow-y-auto py-2 pr-1">
        <div class="flex items-center justify-between">
          <span class="text-xs font-medium">入参配置</span>
          <div class="inline-flex rounded-full border border-border bg-surface-subtle p-0.5">
            <button
              type="button"
              class="inline-flex cursor-pointer items-center gap-1 rounded-full px-2.5 py-1 text-[11px] transition-colors"
              :class="
                mode === 'form'
                  ? 'bg-foreground text-background'
                  : 'text-muted-foreground hover:text-foreground'
              "
              @click="setMode('form')"
            >
              <ListFilter class="size-3" />
              表单
            </button>
            <button
              type="button"
              class="inline-flex cursor-pointer items-center gap-1 rounded-full px-2.5 py-1 text-[11px] transition-colors"
              :class="
                mode === 'json'
                  ? 'bg-foreground text-background'
                  : 'text-muted-foreground hover:text-foreground'
              "
              @click="setMode('json')"
            >
              <Code2 class="size-3" />
              JSON
            </button>
          </div>
        </div>

        <div v-if="mode === 'form'" class="space-y-3">
          <div
            v-if="schemaProps.length === 0"
            class="rounded-xl border border-dashed border-border p-4 text-center text-xs text-muted-foreground"
          >
            该工具未声明入参 Schema，可直接点击「执行试跑」或切换至 JSON 模式输入参数。
          </div>
          <div
            v-for="prop in schemaProps"
            :key="prop.name"
            class="space-y-1.5 rounded-xl border border-border/70 bg-surface-subtle p-3"
          >
            <div class="flex items-center justify-between gap-2">
              <label class="flex items-center gap-1.5 text-xs font-medium">
                <span class="font-mono">{{ prop.name }}</span>
                <span v-if="prop.required" class="text-[10px] text-destructive">*必填</span>
              </label>
              <span
                class="rounded bg-background px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
              >
                {{ prop.type }}
              </span>
            </div>
            <p v-if="prop.description" class="text-[11px] text-muted-foreground">
              {{ prop.description }}
            </p>
            <div v-if="prop.type === 'boolean'" class="pt-0.5">
              <Switch
                :model-value="Boolean(formValues[prop.name])"
                @update:model-value="(val) => setFieldValue(prop.name, val)"
              />
            </div>
            <Textarea
              v-else-if="prop.type === 'object' || prop.type === 'array'"
              :model-value="String(formValues[prop.name] ?? '')"
              rows="3"
              class="font-mono text-xs"
              @update:model-value="(val) => setFieldValue(prop.name, val)"
            />
            <Input
              v-else
              :model-value="String(formValues[prop.name] ?? '')"
              :placeholder="
                prop.enumValues?.length
                  ? `可选值: ${prop.enumValues.join(', ')}`
                  : `输入 ${prop.name}`
              "
              class="h-8 font-mono text-xs"
              @update:model-value="(val) => setFieldValue(prop.name, val)"
            />
          </div>
        </div>

        <div v-else class="space-y-1.5">
          <Textarea
            v-model="rawJson"
            rows="6"
            placeholder='{"query": "示例参数"}'
            class="font-mono text-xs leading-relaxed"
          />
          <p class="text-[11px] text-muted-foreground">传入标准 JSON 对象作为工具调用参数。</p>
        </div>

        <div
          v-if="parseError"
          class="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive"
        >
          <AlertTriangle class="mt-0.5 size-3.5 shrink-0" />
          <span>{{ parseError }}</span>
        </div>

        <div v-if="result" class="space-y-2 rounded-2xl border border-border bg-card p-3.5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2 text-xs">
              <span
                class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium"
                :class="
                  result.ok
                    ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                    : 'bg-destructive/15 text-destructive'
                "
              >
                <CheckCircle2 v-if="result.ok" class="size-3" />
                <XCircle v-else class="size-3" />
                {{ result.ok ? '执行成功' : '执行异常' }}
              </span>
              <span class="font-mono text-[11px] text-muted-foreground tabular-nums">
                {{ result.duration_ms }}ms
              </span>
              <span
                v-if="result.truncated"
                class="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] text-amber-700 dark:text-amber-300"
              >
                输出已截断（超过 64KB）
              </span>
            </div>
            <Button variant="ghost" size="xs" class="h-6 gap-1 text-[11px]" @click="copyOutput">
              <Check v-if="copied" class="size-3" />
              <Copy v-else class="size-3" />
              复制输出
            </Button>
          </div>
          <pre
            class="max-h-60 overflow-auto rounded-xl bg-surface-subtle p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-all"
            >{{ formattedOutput }}</pre>
        </div>
      </div>

      <DialogFooter class="gap-2 border-t border-border/60 pt-3">
        <Button variant="outline" size="sm" class="rounded-full" @click="closeDialog">关闭</Button>
        <Button size="sm" class="rounded-full px-4" :disabled="running" @click="runTool">
          <Play class="size-3.5" />
          {{ running ? '执行中…' : '执行试跑' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
