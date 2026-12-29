<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import {
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  KeyRound,
  ShieldCheck,
  Sparkles,
} from '@lucide/vue'
import { createApiKey, createMyApiKey, updateApiKey, updateMyApiKey } from '@/api/apiKeys'
import { useApiKeyScopesQuery } from '@/queries/apiKeys'
import { useKnowledgeBasesQuery } from '@/queries/documents'
import type { ApiKeyItem, ApiKeyPreset, ApiScopeMeta } from '@/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  open: boolean
  mode: 'create' | 'edit'
  personalMode?: boolean
  editingKey?: ApiKeyItem | null
}

const props = withDefaults(defineProps<Props>(), {
  personalMode: false,
  editingKey: null,
})

const emit = defineEmits<{
  'update:open': [val: boolean]
  saved: [item: ApiKeyItem]
}>()

const scopesQuery = useApiKeyScopesQuery(computed(() => props.open))
const kbQuery = useKnowledgeBasesQuery(computed(() => props.open))

const name = ref('')
const description = ref('')
const selectedScopes = ref<string[]>([])
const rateLimitRpm = ref(120)
const monthlyTokenQuota = ref('')
const expiryMode = ref<'never' | '7' | '30' | '90' | '365' | 'custom'>('90')
const customExpiryDate = ref('')
const allowedIpsText = ref('')
const allowedKbIds = ref<string[]>([])
const allowedModelsText = ref('')
const showAdvanced = ref(false)
const saving = ref(false)
const revealedKey = ref<string | null>(null)
const issuedName = ref('')
const copiedTarget = ref<string | null>(null)

const scopesMeta = computed(() => scopesQuery.data.value)
const maxRpm = computed(() =>
  props.personalMode ? (scopesMeta.value?.personal_max_rpm ?? 60) : 6000,
)

const availableScopes = computed<ApiScopeMeta[]>(() => {
  const list = scopesMeta.value?.scopes ?? []
  return props.personalMode ? list.filter((s) => s.personal_allowed) : list
})

const groupedScopes = computed(() => {
  const map = new Map<string, { group: string; label: string; items: ApiScopeMeta[] }>()
  for (const sc of availableScopes.value) {
    const existing = map.get(sc.group_label)
    if (existing) {
      existing.items.push(sc)
    } else {
      map.set(sc.group_label, { group: sc.group, label: sc.group_label, items: [sc] })
    }
  }
  return Array.from(map.values())
})

const availablePresets = computed<ApiKeyPreset[]>(() => {
  const list = scopesMeta.value?.presets ?? []
  return props.personalMode ? list.filter((p) => p.personal_allowed) : list
})

const knowledgeBases = computed(() => kbQuery.data.value ?? [])

const apiOrigin = computed(() =>
  typeof window !== 'undefined' && window.location?.origin
    ? `${window.location.origin}/api/v1`
    : '/api/v1',
)

const quickCurlSnippet = computed(() => {
  const token = revealedKey.value || 'sk-ent-YOUR_KEY'
  return `curl ${apiOrigin.value}/openai/chat/completions \\
  -H "Authorization: Bearer ${token}" \\
  -H "Content-Type: application/json" \\
  -d '{"model":"","messages":[{"role":"user","content":"你好"}]}'`
})

const quickPythonSnippet = computed(() => {
  const token = revealedKey.value || 'sk-ent-YOUR_KEY'
  return `from openai import OpenAI

client = OpenAI(base_url="${apiOrigin.value}/openai", api_key="${token}")
resp = client.chat.completions.create(
    model="",
    messages=[{"role": "user", "content": "总结企业差旅报销标准"}],
)
print(resp.choices[0].message.content)`
})

function resetForm() {
  revealedKey.value = null
  copiedTarget.value = null
  showAdvanced.value = false
  if (props.mode === 'edit' && props.editingKey) {
    const k = props.editingKey
    name.value = k.name
    description.value = k.description || ''
    selectedScopes.value = [...(k.scopes || [])]
    rateLimitRpm.value = k.rate_limit_rpm || (props.personalMode ? 60 : 120)
    monthlyTokenQuota.value = k.monthly_token_quota != null ? String(k.monthly_token_quota) : ''
    if (k.expires_at) {
      expiryMode.value = 'custom'
      customExpiryDate.value = k.expires_at.slice(0, 10)
    } else {
      expiryMode.value = 'never'
      customExpiryDate.value = ''
    }
    allowedIpsText.value = (k.allowed_ips || []).join('\n')
    allowedKbIds.value = [...(k.allowed_kb_ids || [])]
    allowedModelsText.value = (k.allowed_models || []).join(', ')
    if (
      (k.allowed_ips && k.allowed_ips.length > 0) ||
      (k.allowed_kb_ids && k.allowed_kb_ids.length > 0) ||
      (k.allowed_models && k.allowed_models.length > 0)
    ) {
      showAdvanced.value = true
    }
  } else {
    name.value = ''
    description.value = ''
    selectedScopes.value = props.personalMode
      ? ['chat:stream', 'knowledge:read']
      : ['chat:stream', 'knowledge:read', 'agents:read']
    rateLimitRpm.value = props.personalMode ? 60 : 120
    monthlyTokenQuota.value = ''
    expiryMode.value = '90'
    customExpiryDate.value = ''
    allowedIpsText.value = ''
    allowedKbIds.value = []
    allowedModelsText.value = ''
  }
}

watch(
  () => [props.open, props.mode, props.editingKey?.id],
  ([isOpen]) => {
    if (isOpen) {
      resetForm()
    } else {
      revealedKey.value = null
    }
  },
  { immediate: true },
)

function applyPreset(preset: ApiKeyPreset) {
  selectedScopes.value = [...preset.scopes]
  rateLimitRpm.value = Math.min(preset.recommended_rpm, maxRpm.value)
}

function toggleScope(key: string) {
  const idx = selectedScopes.value.indexOf(key)
  if (idx >= 0) {
    selectedScopes.value.splice(idx, 1)
  } else {
    selectedScopes.value.push(key)
  }
}

function toggleKb(kbId: string) {
  const idx = allowedKbIds.value.indexOf(kbId)
  if (idx >= 0) {
    allowedKbIds.value.splice(idx, 1)
  } else {
    allowedKbIds.value.push(kbId)
  }
}

function selectExpiryPreset(val: 'never' | '7' | '30' | '90' | '365' | 'custom') {
  expiryMode.value = val
}

function toggleAdvanced() {
  showAdvanced.value = !showAdvanced.value
}

function parseLinesOrComma(raw: string): string[] {
  return raw
    .split(/[\n,;]+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function riskBadgeClass(risk: string) {
  if (risk === 'high') return 'bg-destructive/10 text-destructive'
  if (risk === 'medium') return 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
  return 'bg-surface-pill text-muted-foreground'
}

function riskLabel(risk: string) {
  if (risk === 'high') return '高敏'
  if (risk === 'medium') return '写入/推理'
  return '只读'
}

async function copyText(target: string, text: string, label: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedTarget.value = target
    toast.success(`已复制${label}`)
    window.setTimeout(() => {
      if (copiedTarget.value === target) copiedTarget.value = null
    }, 1600)
  } catch {
    toast.info('请手动选中复制')
  }
}

function closeDialog() {
  revealedKey.value = null
  emit('update:open', false)
}

function handleOpenChange(val: boolean) {
  if (!val) revealedKey.value = null
  emit('update:open', val)
}

async function handleSubmit() {
  const trimmedName = name.value.trim()
  if (!trimmedName || saving.value) return
  if (selectedScopes.value.length === 0) {
    toast.error('请至少选择一个权限范围（Scope）')
    return
  }
  const rpm = Number(rateLimitRpm.value)
  if (!Number.isFinite(rpm) || rpm < 1 || rpm > maxRpm.value) {
    toast.error(`速率限制须在 1-${maxRpm.value} RPM 之间`)
    return
  }
  let parsedQuota: number | null = null
  if (monthlyTokenQuota.value.trim()) {
    const qVal = Number(monthlyTokenQuota.value.trim())
    if (!Number.isFinite(qVal) || qVal < 1000) {
      toast.error('月度 Token 配额至少为 1,000')
      return
    }
    parsedQuota = Math.round(qVal)
  }

  let expiresInDays: number | null = null
  let expiresAt: string | null = null
  if (expiryMode.value === 'custom') {
    if (!customExpiryDate.value) {
      toast.error('请选择自定义过期日期')
      return
    }
    expiresAt = `${customExpiryDate.value}T23:59:59Z`
  } else if (expiryMode.value !== 'never') {
    expiresInDays = Number(expiryMode.value)
  }

  const ips = parseLinesOrComma(allowedIpsText.value)
  const models = parseLinesOrComma(allowedModelsText.value)

  saving.value = true
  try {
    if (props.mode === 'create') {
      const payload = {
        name: trimmedName,
        description: description.value.trim(),
        owner_type: props.personalMode ? ('personal' as const) : ('workspace' as const),
        scopes: [...selectedScopes.value],
        rate_limit_rpm: Math.round(rpm),
        monthly_token_quota: parsedQuota,
        expires_in_days: expiresInDays,
        expires_at: expiresAt,
        allowed_ips: ips,
        allowed_kb_ids: [...allowedKbIds.value],
        allowed_models: models,
      }
      const created = props.personalMode
        ? await createMyApiKey(payload)
        : await createApiKey(payload)
      issuedName.value = created.name
      revealedKey.value = created.raw_key || `${created.key_prefix}••••`
      emit('saved', created)
      toast.success('API 密钥已签发')
    } else if (props.editingKey) {
      const payload = {
        name: trimmedName,
        description: description.value.trim(),
        scopes: [...selectedScopes.value],
        rate_limit_rpm: Math.round(rpm),
        monthly_token_quota: parsedQuota,
        clear_monthly_token_quota: parsedQuota === null,
        expires_in_days: expiresInDays,
        expires_at: expiresAt,
        clear_expires_at: expiryMode.value === 'never',
        allowed_ips: ips,
        allowed_kb_ids: [...allowedKbIds.value],
        allowed_models: models,
      }
      const updated = props.personalMode
        ? await updateMyApiKey(props.editingKey.id, payload)
        : await updateApiKey(props.editingKey.id, payload)
      emit('saved', updated)
      emit('update:open', false)
      toast.success(`已更新「${updated.name}」`)
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '操作失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="handleOpenChange">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-2xl">
      <DialogHeader>
        <div class="flex items-center gap-2">
          <KeyRound class="size-4 text-muted-foreground" />
          <DialogTitle class="text-base">
            <template v-if="revealedKey">密钥已签发：{{ issuedName }}</template>
            <template v-else-if="mode === 'edit'">编辑 API 密钥</template>
            <template v-else>{{ personalMode ? '创建个人 API 密钥' : '创建 API 密钥' }}</template>
          </DialogTitle>
        </div>
        <DialogDescription class="text-xs">
          <template v-if="revealedKey">
            明文仅在签发时展示一次，服务端仅保存 SHA-256 摘要，请立即复制并妥善保管。
          </template>
          <template v-else-if="personalMode">
            个人密钥与本人账号权限取交集，最多同时持有 5 个生效密钥，速率上限 60 RPM。
          </template>
          <template v-else>
            遵循最小权限原则：所有业务端点执行默认拒绝的 Scope 校验，且硬隔离系统安全与管理面接口。
          </template>
        </DialogDescription>
      </DialogHeader>

      <Transition name="panel-fade" mode="out-in">
        <!-- One-time secret reveal view -->
        <div v-if="revealedKey" key="revealed" class="space-y-4 py-1">
          <div
            class="flex items-center gap-2 rounded-xl border border-emerald-500/35 bg-emerald-500/5 px-3.5 py-3"
          >
            <code class="min-w-0 flex-1 break-all font-mono text-xs text-foreground">
              {{ revealedKey }}
            </code>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="复制密钥"
              @click="copyText('secret', revealedKey, '密钥')"
            >
              <Check v-if="copiedTarget === 'secret'" class="size-3.5 text-emerald-600" />
              <Copy v-else class="size-3.5" />
            </Button>
          </div>

          <div class="space-y-2">
            <div class="flex items-center justify-between">
              <p class="text-xs font-medium text-foreground">OpenAI Python SDK 快速测试</p>
              <Button
                variant="ghost"
                size="xs"
                @click="copyText('python', quickPythonSnippet, ' Python 代码')"
              >
                <Check v-if="copiedTarget === 'python'" class="size-3 text-emerald-600" />
                <Copy v-else class="size-3" />
                复制
              </Button>
            </div>
            <pre
              class="overflow-x-auto rounded-xl border border-border bg-surface-subtle p-3 font-mono text-[11.5px] leading-relaxed"
            ><code>{{ quickPythonSnippet }}</code></pre>
          </div>

          <div class="space-y-2">
            <div class="flex items-center justify-between">
              <p class="text-xs font-medium text-foreground">cURL 验证命令</p>
              <Button
                variant="ghost"
                size="xs"
                @click="copyText('curl', quickCurlSnippet, ' cURL 命令')"
              >
                <Check v-if="copiedTarget === 'curl'" class="size-3 text-emerald-600" />
                <Copy v-else class="size-3" />
                复制
              </Button>
            </div>
            <pre
              class="overflow-x-auto rounded-xl border border-border bg-surface-subtle p-3 font-mono text-[11.5px] leading-relaxed"
            ><code>{{ quickCurlSnippet }}</code></pre>
          </div>
        </div>

        <!-- Create / Edit Form -->
        <div v-else key="form" class="space-y-5 py-1">
          <!-- Name & description -->
          <div class="grid gap-3 sm:grid-cols-2">
            <div class="space-y-1.5">
              <Label for="apikey-name" class="text-xs">密钥名称 *</Label>
              <Input
                id="apikey-name"
                v-model="name"
                placeholder="例如：OA 流程机器人集成"
                class="h-9 text-xs"
              />
            </div>
            <div class="space-y-1.5">
              <Label for="apikey-desc" class="text-xs">用途备注</Label>
              <Input
                id="apikey-desc"
                v-model="description"
                placeholder="选填：接入系统、负责人或使用场景"
                class="h-9 text-xs"
              />
            </div>
          </div>

          <!-- Presets -->
          <div v-if="availablePresets.length" class="space-y-2">
            <div class="flex items-center gap-1.5 text-xs font-medium text-foreground">
              <Sparkles class="size-3.5 text-muted-foreground" />
              快捷场景模板
            </div>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="preset in availablePresets"
                :key="preset.key"
                type="button"
                class="rounded-full border border-border bg-surface-subtle px-3 py-1 text-[11.5px] text-foreground transition-colors hover:border-foreground/40 hover:bg-accent"
                :title="preset.description"
                @click="applyPreset(preset)"
              >
                {{ preset.label }}
              </button>
            </div>
          </div>

          <!-- Scopes matrix -->
          <div class="space-y-2.5">
            <div class="flex items-center justify-between">
              <Label class="text-xs font-medium">权限范围（Scopes）*</Label>
              <span class="font-mono text-[11px] text-muted-foreground tabular-nums">
                已选 {{ selectedScopes.length }} 项
              </span>
            </div>
            <div class="max-h-56 space-y-3 overflow-y-auto rounded-xl border border-border p-3">
              <div v-for="grp in groupedScopes" :key="grp.label" class="space-y-1.5">
                <p class="text-[11px] font-medium text-muted-foreground">{{ grp.label }}</p>
                <div class="grid gap-1.5 sm:grid-cols-2">
                  <div
                    v-for="sc in grp.items"
                    :key="sc.key"
                    class="flex cursor-pointer items-start gap-2 rounded-lg border border-border/70 px-2.5 py-2 transition-colors hover:bg-surface-subtle"
                    :class="
                      selectedScopes.includes(sc.key) ? 'border-foreground/40 bg-accent/40' : ''
                    "
                    @click="toggleScope(sc.key)"
                  >
                    <Checkbox
                      :model-value="selectedScopes.includes(sc.key)"
                      class="mt-0.5 pointer-events-none"
                    />
                    <div class="min-w-0 flex-1">
                      <div class="flex flex-wrap items-center gap-1.5">
                        <span class="text-xs font-medium text-foreground">{{ sc.label }}</span>
                        <span
                          class="rounded-full px-1.5 py-0 text-[10px] font-medium"
                          :class="riskBadgeClass(sc.risk)"
                        >
                          {{ riskLabel(sc.risk) }}
                        </span>
                      </div>
                      <p class="font-mono text-[10.5px] text-muted-foreground">{{ sc.key }}</p>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- Rate limit, quota, expiry -->
          <div class="grid gap-3 sm:grid-cols-2">
            <div class="space-y-1.5">
              <Label for="apikey-rpm" class="text-xs">速率限制（RPM，1-{{ maxRpm }}）</Label>
              <Input
                id="apikey-rpm"
                v-model.number="rateLimitRpm"
                type="number"
                :min="1"
                :max="maxRpm"
                class="h-9 font-mono text-xs tabular-nums"
              />
            </div>
            <div class="space-y-1.5">
              <Label for="apikey-quota" class="text-xs">30 日 Token 配额（留空不限）</Label>
              <Input
                id="apikey-quota"
                v-model="monthlyTokenQuota"
                type="number"
                min="1000"
                placeholder="例如：5000000"
                class="h-9 font-mono text-xs tabular-nums"
              />
            </div>
          </div>

          <div class="space-y-2">
            <Label class="text-xs">有效期</Label>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="opt in [
                  { id: '7', label: '7 天' },
                  { id: '30', label: '30 天' },
                  { id: '90', label: '90 天' },
                  { id: '365', label: '1 年' },
                  { id: 'never', label: '长期有效' },
                  { id: 'custom', label: '自定义' },
                ] as const"
                :key="opt.id"
                type="button"
                class="rounded-full border px-3 py-1 text-[11.5px] transition-colors"
                :class="
                  expiryMode === opt.id
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border bg-card text-muted-foreground hover:bg-surface-subtle hover:text-foreground'
                "
                @click="selectExpiryPreset(opt.id)"
              >
                {{ opt.label }}
              </button>
            </div>
            <Input
              v-if="expiryMode === 'custom'"
              v-model="customExpiryDate"
              type="date"
              class="h-9 max-w-[200px] font-mono text-xs"
            />
          </div>

          <!-- Collapsible Advanced Security Policies -->
          <div class="rounded-xl border border-border">
            <button
              type="button"
              class="flex w-full items-center justify-between px-3.5 py-2.5 text-left text-xs font-medium text-foreground transition-colors hover:bg-surface-subtle"
              @click="toggleAdvanced"
            >
              <span class="flex items-center gap-1.5">
                <ShieldCheck class="size-3.5 text-muted-foreground" />
                高级安全策略（IP 白名单 / 知识库边界 / 模型限制）
              </span>
              <ChevronDown v-if="showAdvanced" class="size-3.5 text-muted-foreground" />
              <ChevronRight v-else class="size-3.5 text-muted-foreground" />
            </button>
            <div v-if="showAdvanced" class="space-y-4 border-t border-border p-3.5">
              <div class="space-y-1.5">
                <Label for="apikey-ips" class="text-xs"
                  >IP / CIDR 白名单（每行或逗号分隔，留空不限）</Label
                >
                <Textarea
                  id="apikey-ips"
                  v-model="allowedIpsText"
                  rows="2"
                  placeholder="例如：10.0.0.0/8&#10;192.168.1.25"
                  class="font-mono text-xs"
                />
              </div>

              <div class="space-y-1.5">
                <Label class="text-xs">限定可访问知识库（留空沿用签发者 ACL）</Label>
                <div
                  v-if="knowledgeBases.length"
                  class="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto rounded-lg border border-border/70 p-2"
                >
                  <button
                    v-for="kb in knowledgeBases"
                    :key="kb.id"
                    type="button"
                    class="rounded-full border px-2.5 py-1 text-[11px] transition-colors"
                    :class="
                      allowedKbIds.includes(kb.id)
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
                    "
                    @click="toggleKb(kb.id)"
                  >
                    {{ kb.name }}
                  </button>
                </div>
                <p v-else class="text-[11px] text-muted-foreground">当前暂无可选知识库</p>
              </div>

              <div class="space-y-1.5">
                <Label for="apikey-models" class="text-xs">
                  限定可调用模型（逗号或换行分隔，支持 agent:&lt;id&gt;，留空不限）
                </Label>
                <Input
                  id="apikey-models"
                  v-model="allowedModelsText"
                  placeholder="例如：gpt-4o-mini, agent:default"
                  class="h-9 font-mono text-xs"
                />
              </div>
            </div>
          </div>
        </div>
      </Transition>

      <DialogFooter class="gap-2">
        <template v-if="revealedKey">
          <Button size="sm" class="rounded-full px-5" @click="closeDialog">我已保存</Button>
        </template>
        <template v-else>
          <Button variant="outline" size="sm" class="rounded-full" @click="closeDialog"
            >取消</Button
          >
          <Button
            size="sm"
            class="rounded-full px-5"
            :disabled="!name.trim() || selectedScopes.length === 0 || saving"
            @click="handleSubmit"
          >
            {{ saving ? '提交中...' : mode === 'edit' ? '保存修改' : '确认签发' }}
          </Button>
        </template>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
