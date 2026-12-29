<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  CheckCircle2,
  Cpu,
  Database,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  Loader2,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Sparkles,
  Trash2,
  XCircle,
} from '@lucide/vue'
import {
  applyLocalEmbeddingStream,
  deleteLocalEmbeddingModel,
  fetchRemoteModels,
  prepareLocalEmbeddingStream,
  resetAgentConfig,
  testLlmConnection,
  updateAgentConfig,
} from '@/api/agentConfig'
import { useLocalEmbeddingModelsQuery } from '@/queries/agentConfig'
import { useEmbeddingStatusQuery } from '@/queries/documents'
import { useAuthStore } from '@/stores/auth'
import type { AgentConfigResponse, EmbeddingStreamEvent, LlmTestResult, ModelItem } from '@/types'
import ComboboxInput, { type ComboboxOption } from '@/components/common/ComboboxInput.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { Slider } from '@/components/ui/slider'

const props = defineProps<{
  configResponse: AgentConfigResponse | null
  enabled: boolean
}>()

const emit = defineEmits<{
  updated: []
}>()

const router = useRouter()
const auth = useAuthStore()
const embeddingStatusQuery = useEmbeddingStatusQuery(computed(() => props.enabled))
const localModelsQuery = useLocalEmbeddingModelsQuery(computed(() => props.enabled))

const PROVIDER_OPTIONS: ComboboxOption[] = [
  { value: 'openrouter', description: '多模型聚合路由' },
  { value: 'openai', description: 'OpenAI 官方 / 兼容接口' },
  { value: 'deepseek', description: 'DeepSeek 官方接口' },
  { value: 'anthropic', description: 'Claude 官方接口' },
  { value: 'ollama', description: '本地开源模型服务' },
]

const PROVIDER_DEFAULT_BASES: Record<string, string> = {
  openrouter: 'https://openrouter.ai/api/v1',
  openai: 'https://api.openai.com/v1',
  deepseek: 'https://api.deepseek.com/v1',
  anthropic: 'https://api.anthropic.com/v1',
  ollama: 'http://localhost:11434',
}

const KNOWN_DEFAULT_BASES = new Set(Object.values(PROVIDER_DEFAULT_BASES))

const RECOMMENDED_MODELS_BY_PROVIDER: Record<string, string[]> = {
  openrouter: [
    'google/gemini-2.5-flash-lite',
    'openai/gpt-4o-mini',
    'google/gemini-3.1-flash-lite',
    'deepseek/deepseek-v3.2',
    'openai/gpt-4.1-mini',
  ],
  openai: ['gpt-4o-mini', 'gpt-4.1-mini', 'gpt-4.1', 'gpt-4o'],
  deepseek: ['deepseek-chat', 'deepseek-reasoner'],
  anthropic: ['claude-sonnet-4-20250514', 'claude-3-5-haiku-20241022'],
  ollama: ['qwen2.5:7b', 'llama3.1:8b', 'deepseek-r1:7b'],
}

const REMOTE_EMBED_PRESETS: ComboboxOption[] = [
  { value: 'text-embedding-3-small', badge: '推荐', description: '1536 维，性价比高' },
  { value: 'text-embedding-3-large', badge: '推荐', description: '3072 维，高精度' },
  { value: 'BAAI/bge-m3', badge: '推荐', description: '多语言混合检索推荐' },
]

const MIRROR_OPTIONS: ComboboxOption[] = [
  { value: 'https://hf-mirror.com', description: '国内镜像加速（推荐）' },
  { value: 'https://huggingface.co', description: 'HuggingFace 官方 Hub' },
]

const MAX_TOKEN_PRESETS = [2048, 4096, 8192, 16384, 32768]

// LLM Draft
const llmProvider = ref('openai')
const llmModel = ref('')
const llmApiBase = ref('')
const llmApiKey = ref('')
const showLlmKey = ref(false)
const llmTemperature = ref(0.1)
const llmMaxTokens = ref('4096')
const remoteModels = ref<ModelItem[]>([])
const fetchingModels = ref(false)
const savingLlm = ref(false)
const testingLlm = ref(false)
const llmTestResult = ref<LlmTestResult | null>(null)
const resetLlmOpen = ref(false)
const resettingLlm = ref(false)

// Embedding Draft
const embedProvider = ref<'openai' | 'local'>('openai')
const embedModel = ref('')
const embedApiBase = ref('')
const embedApiKey = ref('')
const showEmbedKey = ref(false)
const embedDownloadProvider = ref('https://hf-mirror.com')
const remoteEmbedModels = ref<ModelItem[]>([])
const fetchingEmbedModels = ref(false)
const savingEmbed = ref(false)
const resetEmbedOpen = ref(false)
const resettingEmbed = ref(false)
const localModelSearch = ref('')

// Local Download & Delete
const downloadingModel = ref('')
const downloadPercent = ref(0)
const downloadMessage = ref('')
let downloadAbort: AbortController | null = null
const deleteModelTarget = ref<string | null>(null)
const deletingModel = ref(false)

// Full KB Reindex
const reindexConfirmOpen = ref(false)
const reindexing = ref(false)
const reindexPercent = ref(0)
const reindexStatusText = ref('')
const reindexError = ref('')
let reindexAbort: AbortController | null = null

const llmOverriddenCount = computed(() => {
  const keys = props.configResponse?.sections?.llm ?? []
  const ov = new Set(props.configResponse?.overridden_keys ?? [])
  return keys.filter((k) => ov.has(k)).length
})

const embedOverriddenCount = computed(() => {
  const keys = props.configResponse?.sections?.embed ?? []
  const ov = new Set(props.configResponse?.overridden_keys ?? [])
  return keys.filter((k) => ov.has(k)).length
})

const llmModelOptions = computed<ComboboxOption[]>(() => {
  const seen = new Set<string>()
  const out: ComboboxOption[] = []
  const presetList =
    RECOMMENDED_MODELS_BY_PROVIDER[llmProvider.value.trim().toLowerCase()] ??
    RECOMMENDED_MODELS_BY_PROVIDER.openrouter!
  for (const m of presetList) {
    if (!seen.has(m)) {
      seen.add(m)
      out.push({ value: m, badge: '推荐' })
    }
  }
  for (const item of remoteModels.value) {
    if (item.id && !seen.has(item.id)) {
      seen.add(item.id)
      const desc = item.name && item.name !== item.id ? item.name : item.description
      out.push({ value: item.id, description: desc, badge: '远端' })
    }
  }
  return out
})

const remoteEmbedOptions = computed<ComboboxOption[]>(() => {
  const seen = new Set<string>()
  const out: ComboboxOption[] = []
  for (const opt of REMOTE_EMBED_PRESETS) {
    seen.add(opt.value)
    out.push(opt)
  }
  for (const item of remoteEmbedModels.value) {
    if (item.id && !seen.has(item.id)) {
      seen.add(item.id)
      out.push({
        value: item.id,
        description: item.name && item.name !== item.id ? item.name : item.description,
        badge: '远端',
      })
    }
  }
  return out
})

const filteredLocalModels = computed(() => {
  const list = localModelsQuery.data.value ?? []
  const q = localModelSearch.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(
    (m) =>
      m.id.toLowerCase().includes(q) ||
      (m.name && m.name.toLowerCase().includes(q)) ||
      (m.description && m.description.toLowerCase().includes(q)),
  )
})

const embeddingStatus = computed(() => embeddingStatusQuery.data.value ?? null)

const embeddingStatusLabel = computed(() => {
  const st = embeddingStatus.value
  if (!st) return '状态检测中...'
  if (st.ready)
    return `已就绪（${st.provider === 'local' ? '本地 FastEmbed' : '远程 API'} · ${st.model}）`
  const reasonMap: Record<string, string> = {
    empty_model: '未配置向量模型',
    unsupported_model: '不支持的本地嵌入模型',
    not_downloaded: '本地模型尚未下载',
    no_api_key: '缺少 Embedding / LLM API 密钥',
  }
  return reasonMap[st.reason] || '未就绪'
})

function syncFromConfig(resp: AgentConfigResponse | null) {
  const cfg = resp?.config
  if (!cfg) return
  llmProvider.value = String(cfg.llm_provider ?? 'openai')
  llmModel.value = String(cfg.llm_model ?? '')
  llmApiBase.value = String(cfg.llm_api_base ?? '')
  llmApiKey.value = String(cfg.llm_api_key ?? '')
  llmTemperature.value = Number(cfg.llm_temperature ?? 0.1)
  llmMaxTokens.value = String(cfg.llm_max_tokens ?? 4096)

  const rawEmbedModel = String(cfg.embedding_model ?? '')
  const rawEmbedProvider = String(cfg.embedding_provider ?? 'openai').toLowerCase()
  embedProvider.value =
    rawEmbedModel.startsWith('local/') || rawEmbedProvider === 'local' ? 'local' : 'openai'
  embedModel.value = rawEmbedModel
  embedApiBase.value = String(cfg.embedding_api_base ?? '')
  embedApiKey.value = String(cfg.embedding_api_key ?? '')
  embedDownloadProvider.value = String(cfg.embedding_download_provider ?? 'https://hf-mirror.com')
}

watch(
  () => props.configResponse,
  (resp) => {
    syncFromConfig(resp)
  },
  { immediate: true },
)

watch(llmProvider, (nextProvider) => {
  const key = nextProvider.trim().toLowerCase()
  const targetDefault = PROVIDER_DEFAULT_BASES[key]
  if (!targetDefault) return
  const current = llmApiBase.value.trim()
  if (!current || KNOWN_DEFAULT_BASES.has(current)) {
    llmApiBase.value = targetDefault
  }
})

function updateTemperature(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) {
    llmTemperature.value = vals[0]
  }
}

function applyMaxTokenPreset(val: number) {
  llmMaxTokens.value = String(val)
}

function clearLlmKey() {
  llmApiKey.value = ''
  showLlmKey.value = true
}

function clearEmbedKey() {
  embedApiKey.value = ''
  showEmbedKey.value = true
}

function toggleShowLlmKey() {
  showLlmKey.value = !showLlmKey.value
}

function toggleShowEmbedKey() {
  showEmbedKey.value = !showEmbedKey.value
}

async function handleFetchLlmModels() {
  if (fetchingModels.value) return
  fetchingModels.value = true
  try {
    const list = await fetchRemoteModels({
      provider: llmProvider.value,
      api_key: llmApiKey.value,
      api_base: llmApiBase.value,
      type: 'text',
    })
    remoteModels.value = list
    toast.success(`已拉取 ${list.length} 个可用模型`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '拉取模型列表失败')
  } finally {
    fetchingModels.value = false
  }
}

async function handleTestLlm() {
  if (testingLlm.value) return
  testingLlm.value = true
  llmTestResult.value = null
  try {
    const res = await testLlmConnection({
      provider: llmProvider.value,
      model: llmModel.value,
      api_key: llmApiKey.value,
      api_base: llmApiBase.value,
      temperature: llmTemperature.value,
      max_tokens: Number(llmMaxTokens.value) || 64,
    })
    llmTestResult.value = res
    if (res.ok) {
      toast.success(`连通性测试通过（${res.latency_ms}ms）`)
    } else {
      toast.error(res.error || '模型连通性测试失败')
    }
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '测试请求失败')
  } finally {
    testingLlm.value = false
  }
}

async function handleSaveLlm() {
  if (savingLlm.value) return
  const maxTok = Math.floor(Number(llmMaxTokens.value) || 4096)
  if (maxTok < 64 || maxTok > 128_000) {
    toast.error('最大输出 Token 须在 64 至 128,000 之间')
    return
  }
  savingLlm.value = true
  try {
    await updateAgentConfig({
      llm_provider: llmProvider.value.trim() || 'openai',
      llm_model: llmModel.value.trim(),
      llm_api_base: llmApiBase.value.trim(),
      llm_api_key: llmApiKey.value,
      llm_temperature: llmTemperature.value,
      llm_max_tokens: maxTok,
    })
    showLlmKey.value = false
    emit('updated')
    toast.success('大模型配置已保存并热同步')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存大模型配置失败')
  } finally {
    savingLlm.value = false
  }
}

function askResetLlm() {
  resetLlmOpen.value = true
}

function cancelResetLlm() {
  resetLlmOpen.value = false
}

async function confirmResetLlm() {
  if (resettingLlm.value) return
  resettingLlm.value = true
  try {
    await resetAgentConfig('llm')
    resetLlmOpen.value = false
    llmTestResult.value = null
    emit('updated')
    toast.success('已恢复大模型配置默认值')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重置失败')
  } finally {
    resettingLlm.value = false
  }
}

function selectEmbedProvider(mode: 'openai' | 'local') {
  embedProvider.value = mode
}

async function handleFetchEmbedModels() {
  if (fetchingEmbedModels.value) return
  fetchingEmbedModels.value = true
  try {
    const list = await fetchRemoteModels({
      provider: llmProvider.value || 'openai',
      api_key: embedApiKey.value || llmApiKey.value,
      api_base: embedApiBase.value || llmApiBase.value,
      type: 'embedding',
    })
    remoteEmbedModels.value = list
    toast.success(`已拉取 ${list.length} 个远端模型（嵌入模型已置顶）`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '拉取嵌入模型失败')
  } finally {
    fetchingEmbedModels.value = false
  }
}

async function handleSaveEmbed() {
  if (savingEmbed.value) return
  const model = embedModel.value.trim()
  if (!model) {
    toast.error('请填写或选择向量化模型')
    return
  }
  savingEmbed.value = true
  try {
    await updateAgentConfig({
      embedding_provider: model.startsWith('local/') ? 'local' : embedProvider.value,
      embedding_model: model,
      embedding_api_base: embedApiBase.value.trim(),
      embedding_api_key: embedApiKey.value,
      embedding_download_provider: embedDownloadProvider.value.trim() || 'https://hf-mirror.com',
    })
    showEmbedKey.value = false
    emit('updated')
    toast.success('向量嵌入配置已保存并热同步')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存向量配置失败')
  } finally {
    savingEmbed.value = false
  }
}

function useLocalModel(id: string) {
  embedProvider.value = 'local'
  embedModel.value = id
}

function cancelDownload() {
  downloadAbort?.abort()
  downloadAbort = null
  downloadingModel.value = ''
  downloadMessage.value = '已中止下载'
}

async function handleDownloadLocalModel(modelId: string) {
  if (downloadingModel.value) return
  downloadingModel.value = modelId
  downloadPercent.value = 0
  downloadMessage.value = '正在建立下载连接...'
  downloadAbort = new AbortController()
  try {
    await prepareLocalEmbeddingStream(
      {
        model: modelId,
        download_provider: embedDownloadProvider.value.trim() || 'https://hf-mirror.com',
      },
      (ev: EmbeddingStreamEvent) => {
        const payload = (ev.data ?? ev) as Record<string, unknown>
        if (ev.event === 'progress') {
          const pct = Number(payload.percent ?? payload.progress ?? 0)
          if (Number.isFinite(pct)) downloadPercent.value = Math.min(100, Math.max(0, pct))
          if (typeof payload.message === 'string') downloadMessage.value = payload.message
        } else if (ev.event === 'done') {
          downloadPercent.value = 100
          downloadMessage.value = '下载完成并验证通过'
          toast.success(`本地模型 ${modelId} 已就绪`)
        } else if (ev.event === 'error') {
          const msg = typeof payload.message === 'string' ? payload.message : '下载失败'
          toast.error(msg)
          downloadMessage.value = msg
        }
      },
      downloadAbort.signal,
    )
    emit('updated')
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      toast.info('已中止模型下载')
    } else {
      toast.error(err instanceof Error ? err.message : '模型下载失败')
    }
  } finally {
    downloadingModel.value = ''
    downloadAbort = null
  }
}

function askDeleteLocalModel(modelId: string) {
  deleteModelTarget.value = modelId
}

function cancelDeleteLocalModel() {
  deleteModelTarget.value = null
}

async function confirmDeleteLocalModel() {
  if (!deleteModelTarget.value || deletingModel.value) return
  deletingModel.value = true
  try {
    await deleteLocalEmbeddingModel(deleteModelTarget.value)
    toast.success(`已清理缓存：${deleteModelTarget.value}`)
    deleteModelTarget.value = null
    emit('updated')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '删除缓存失败')
  } finally {
    deletingModel.value = false
  }
}

function askResetEmbed() {
  resetEmbedOpen.value = true
}

function cancelResetEmbed() {
  resetEmbedOpen.value = false
}

async function confirmResetEmbed() {
  if (resettingEmbed.value) return
  resettingEmbed.value = true
  try {
    await resetAgentConfig('embed')
    resetEmbedOpen.value = false
    emit('updated')
    toast.success('已恢复向量嵌入配置默认值')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重置失败')
  } finally {
    resettingEmbed.value = false
  }
}

function askReindex() {
  reindexConfirmOpen.value = true
}

function cancelReindex() {
  reindexConfirmOpen.value = false
}

function abortReindexStream() {
  reindexAbort?.abort()
  reindexAbort = null
  reindexing.value = false
  reindexStatusText.value = '已断开前台监听（后台任务可能仍在运行）'
}

async function confirmReindex() {
  reindexConfirmOpen.value = false
  if (reindexing.value) return
  reindexing.value = true
  reindexPercent.value = 0
  reindexStatusText.value = '已提交重索引任务...'
  reindexError.value = ''
  reindexAbort = new AbortController()
  try {
    await applyLocalEmbeddingStream((ev: EmbeddingStreamEvent) => {
      const payload = (ev.data ?? ev) as Record<string, unknown>
      if (ev.event === 'progress') {
        const pct = Number(payload.progress ?? payload.percent ?? 0)
        if (Number.isFinite(pct)) reindexPercent.value = Math.min(100, Math.max(0, pct))
        const done = payload.done
        const total = payload.total
        if (typeof done === 'number' && typeof total === 'number') {
          reindexStatusText.value = `重索引进度：${done} / ${total}`
        } else {
          reindexStatusText.value = String(payload.stage || '正在重索引...')
        }
      } else if (ev.event === 'done') {
        reindexPercent.value = 100
        const done = payload.done ?? 0
        const total = payload.total ?? 0
        const dim = payload.dim ?? 0
        reindexStatusText.value = `已完成重索引（${done}/${total} 分片 · 维度 ${dim}）`
        toast.success('全库向量重索引已完成')
      } else if (ev.event === 'error') {
        const msg = String(payload.message || payload.error || '重索引失败')
        reindexError.value = msg
        reindexStatusText.value = ''
        toast.error(msg)
      }
    }, reindexAbort.signal)
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      toast.info('已停止监听重索引进度')
    } else {
      const msg = err instanceof Error ? err.message : '重索引失败'
      reindexError.value = msg
      toast.error(msg)
    }
  } finally {
    reindexing.value = false
    reindexAbort = null
  }
}

function goBatches() {
  void router.push('/batches')
}
</script>

<template>
  <div class="space-y-5">
    <!-- LLM Config Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <Cpu class="size-4" />
            主对话大模型（LLM）
          </h2>
          <Badge
            v-if="llmOverriddenCount > 0"
            variant="secondary"
            class="rounded-full text-[10.5px] tabular-nums"
          >
            已覆盖 {{ llmOverriddenCount }} 项
          </Badge>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <Button
            variant="ghost"
            size="xs"
            class="rounded-full px-2.5 text-xs"
            :disabled="resettingLlm || llmOverriddenCount === 0"
            @click="askResetLlm"
          >
            <RotateCcw class="size-3.5" />
            恢复默认
          </Button>
          <Button
            variant="ghost"
            size="xs"
            class="rounded-full px-2.5 text-xs"
            :disabled="fetchingModels"
            @click="handleFetchLlmModels"
          >
            <RefreshCw class="size-3.5" :class="fetchingModels ? 'animate-spin' : ''" />
            拉取模型
          </Button>
          <Button
            variant="outline"
            size="xs"
            class="rounded-full px-3 text-xs"
            :disabled="testingLlm"
            @click="handleTestLlm"
          >
            <Loader2 v-if="testingLlm" class="size-3.5 animate-spin" />
            <Sparkles v-else class="size-3.5" />
            测试连通性
          </Button>
          <Button
            size="xs"
            class="rounded-full px-3.5 text-xs"
            :disabled="savingLlm"
            @click="handleSaveLlm"
          >
            <Save class="size-3.5" />
            保存
          </Button>
        </div>
      </div>

      <div class="grid gap-3.5 border-t border-border/60 pt-3.5 sm:grid-cols-2">
        <div class="space-y-1">
          <label class="text-[11.5px] text-muted-foreground">模型服务商</label>
          <ComboboxInput
            v-model="llmProvider"
            :options="PROVIDER_OPTIONS"
            placeholder="openrouter / openai / deepseek / anthropic / ollama"
            input-class="h-8 text-xs"
          />
        </div>
        <div class="space-y-1">
          <label class="text-[11.5px] text-muted-foreground">主对话模型</label>
          <ComboboxInput
            v-model="llmModel"
            :options="llmModelOptions"
            placeholder="google/gemini-2.5-flash-lite"
            input-class="h-8 text-xs"
          />
        </div>
        <div class="space-y-1">
          <label class="text-[11.5px] text-muted-foreground">API 接口地址</label>
          <Input
            v-model="llmApiBase"
            placeholder="https://openrouter.ai/api/v1"
            class="h-8 font-mono text-xs"
          />
        </div>
        <div class="space-y-1">
          <div class="flex items-center justify-between">
            <label class="text-[11.5px] text-muted-foreground">API 密钥（留掩码保持不变）</label>
            <button
              v-if="llmApiKey"
              type="button"
              class="text-[10.5px] text-muted-foreground hover:text-destructive"
              @click="clearLlmKey"
            >
              清空覆盖
            </button>
          </div>
          <div class="relative">
            <Input
              v-model="llmApiKey"
              :type="showLlmKey ? 'text' : 'password'"
              placeholder="sk-••••"
              class="h-8 pr-8 font-mono text-xs"
            />
            <button
              type="button"
              class="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              :aria-label="showLlmKey ? '隐藏密钥' : '显示密钥'"
              @click="toggleShowLlmKey"
            >
              <EyeOff v-if="showLlmKey" class="size-3.5" />
              <Eye v-else class="size-3.5" />
            </button>
          </div>
        </div>
      </div>

      <div class="grid gap-4 border-t border-border/60 pt-3.5 sm:grid-cols-2">
        <div class="space-y-2">
          <div class="flex items-center justify-between text-xs">
            <span class="font-medium">采样温度 (Temperature)</span>
            <span class="font-mono text-muted-foreground tabular-nums">
              {{ llmTemperature.toFixed(2) }}
            </span>
          </div>
          <Slider
            :model-value="[llmTemperature]"
            :min="0"
            :max="2"
            :step="0.05"
            @update:model-value="updateTemperature"
          />
        </div>
        <div class="space-y-1.5">
          <div class="flex items-center justify-between text-xs">
            <label class="font-medium">最大输出 Token</label>
            <div class="flex gap-1">
              <button
                v-for="tok in MAX_TOKEN_PRESETS"
                :key="tok"
                type="button"
                class="rounded-full border px-1.5 py-0 font-mono text-[10px] tabular-nums transition-colors"
                :class="
                  Number(llmMaxTokens) === tok
                    ? 'border-foreground bg-foreground text-background'
                    : 'border-border text-muted-foreground hover:text-foreground'
                "
                @click="applyMaxTokenPreset(tok)"
              >
                {{ tok >= 1024 ? `${tok / 1024}k` : tok }}
              </button>
            </div>
          </div>
          <Input
            v-model="llmMaxTokens"
            type="number"
            min="64"
            max="128000"
            class="h-8 font-mono text-xs tabular-nums"
          />
        </div>
      </div>

      <!-- Connectivity Test Banner -->
      <Transition name="slide-down">
        <div
          v-if="llmTestResult"
          class="flex items-start gap-2.5 rounded-xl border p-3 text-xs"
          :class="
            llmTestResult.ok
              ? 'border-emerald-500/30 bg-emerald-500/5 text-emerald-700 dark:text-emerald-300'
              : 'border-destructive/35 bg-destructive/5 text-destructive'
          "
        >
          <CheckCircle2 v-if="llmTestResult.ok" class="mt-0.5 size-4 shrink-0" />
          <XCircle v-else class="mt-0.5 size-4 shrink-0" />
          <div class="min-w-0 flex-1">
            <p class="font-medium tabular-nums">
              {{
                llmTestResult.ok
                  ? `连通成功 · ${llmTestResult.model} · 延迟 ${llmTestResult.latency_ms}ms`
                  : `连通失败 · ${llmTestResult.provider} / ${llmTestResult.model || '未填模型'}`
              }}
            </p>
            <p class="mt-0.5 break-all text-[11px] opacity-90">
              {{
                llmTestResult.ok ? `响应预览：${llmTestResult.reply_preview}` : llmTestResult.error
              }}
            </p>
          </div>
        </div>
      </Transition>
    </div>

    <!-- Embedding Lifecycle Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <Database class="size-4" />
            向量嵌入引擎（Embedding）
          </h2>
          <Badge
            v-if="embedOverriddenCount > 0"
            variant="secondary"
            class="rounded-full text-[10.5px] tabular-nums"
          >
            已覆盖 {{ embedOverriddenCount }} 项
          </Badge>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <Button
            variant="ghost"
            size="xs"
            class="rounded-full px-2.5 text-xs"
            :disabled="resettingEmbed || embedOverriddenCount === 0"
            @click="askResetEmbed"
          >
            <RotateCcw class="size-3.5" />
            恢复默认
          </Button>
          <Button
            size="xs"
            class="rounded-full px-3.5 text-xs"
            :disabled="savingEmbed"
            @click="handleSaveEmbed"
          >
            <Save class="size-3.5" />
            保存向量配置
          </Button>
        </div>
      </div>

      <!-- Status Banner -->
      <div
        class="flex items-center gap-2 rounded-xl border px-3 py-2 text-xs"
        :class="
          embeddingStatus?.ready
            ? 'border-emerald-500/25 bg-emerald-500/5 text-emerald-700 dark:text-emerald-300'
            : 'border-amber-500/35 bg-amber-500/5 text-amber-700 dark:text-amber-300'
        "
      >
        <CheckCircle2 v-if="embeddingStatus?.ready" class="size-4 shrink-0" />
        <XCircle v-else class="size-4 shrink-0" />
        <span class="truncate">{{ embeddingStatusLabel }}</span>
      </div>

      <!-- Provider Toggle -->
      <div class="flex items-center gap-2 border-t border-border/60 pt-3.5">
        <button
          type="button"
          class="rounded-full border px-3.5 py-1.5 text-xs font-medium transition-all"
          :class="
            embedProvider === 'openai'
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
          "
          @click="selectEmbedProvider('openai')"
        >
          远程 OpenAI 兼容 API
        </button>
        <button
          type="button"
          class="rounded-full border px-3.5 py-1.5 text-xs font-medium transition-all"
          :class="
            embedProvider === 'local'
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
          "
          @click="selectEmbedProvider('local')"
        >
          本地离线 FastEmbed
        </button>
      </div>

      <!-- Remote Embedding -->
      <div v-if="embedProvider === 'openai'" class="grid gap-3.5 sm:grid-cols-2">
        <div class="space-y-1 sm:col-span-2">
          <div class="flex items-center justify-between">
            <label class="text-[11.5px] text-muted-foreground">远程嵌入模型</label>
            <Button
              variant="ghost"
              size="xs"
              class="h-6 rounded-full px-2 text-[11px]"
              :disabled="fetchingEmbedModels"
              @click="handleFetchEmbedModels"
            >
              <RefreshCw class="size-3" :class="fetchingEmbedModels ? 'animate-spin' : ''" />
              拉取嵌入模型
            </Button>
          </div>
          <ComboboxInput
            v-model="embedModel"
            :options="remoteEmbedOptions"
            placeholder="text-embedding-3-small"
            input-class="h-8 text-xs"
          />
        </div>
        <div class="space-y-1">
          <label class="text-[11.5px] text-muted-foreground">独立 API 地址（留空复用 LLM）</label>
          <Input
            v-model="embedApiBase"
            placeholder="https://api.openai.com/v1"
            class="h-8 font-mono text-xs"
          />
        </div>
        <div class="space-y-1">
          <div class="flex items-center justify-between">
            <label class="text-[11.5px] text-muted-foreground">独立 API 密钥（留空复用 LLM）</label>
            <button
              v-if="embedApiKey"
              type="button"
              class="text-[10.5px] text-muted-foreground hover:text-destructive"
              @click="clearEmbedKey"
            >
              清空
            </button>
          </div>
          <div class="relative">
            <Input
              v-model="embedApiKey"
              :type="showEmbedKey ? 'text' : 'password'"
              placeholder="留空继承主对话密钥"
              class="h-8 pr-8 font-mono text-xs"
            />
            <button
              type="button"
              class="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              :aria-label="showEmbedKey ? '隐藏密钥' : '显示密钥'"
              @click="toggleShowEmbedKey"
            >
              <EyeOff v-if="showEmbedKey" class="size-3.5" />
              <Eye v-else class="size-3.5" />
            </button>
          </div>
        </div>
      </div>

      <!-- Local FastEmbed -->
      <div v-else class="space-y-3">
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1">
            <label class="text-[11.5px] text-muted-foreground">当前选中的本地模型</label>
            <Input
              v-model="embedModel"
              placeholder="local/BAAI/bge-small-zh-v1.5"
              class="h-8 font-mono text-xs"
            />
          </div>
          <div class="space-y-1">
            <label class="text-[11.5px] text-muted-foreground">HuggingFace 下载镜像源</label>
            <ComboboxInput
              v-model="embedDownloadProvider"
              :options="MIRROR_OPTIONS"
              placeholder="https://hf-mirror.com"
              input-class="h-8 text-xs"
            />
          </div>
        </div>

        <div
          v-if="downloadingModel"
          class="space-y-2 rounded-xl border border-sky-500/30 bg-sky-500/5 p-3"
        >
          <div class="flex items-center justify-between gap-2 text-xs">
            <span class="truncate font-medium text-sky-700 dark:text-sky-300">
              正在下载 {{ downloadingModel }} · {{ downloadPercent.toFixed(1) }}%
            </span>
            <Button
              variant="ghost"
              size="xs"
              class="h-6 rounded-full px-2 text-[11px]"
              @click="cancelDownload"
            >
              中止
            </Button>
          </div>
          <Progress :model-value="downloadPercent" class="h-1.5" />
          <p class="text-[11px] text-muted-foreground">{{ downloadMessage }}</p>
        </div>

        <div class="relative">
          <Search
            class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            v-model="localModelSearch"
            placeholder="搜索 FastEmbed 支持的本地模型..."
            class="h-8 pl-8 text-xs"
          />
        </div>

        <div
          class="max-h-64 overflow-y-auto rounded-xl border border-border divide-y divide-border/70"
        >
          <div
            v-if="!filteredLocalModels.length"
            class="py-6 text-center text-xs text-muted-foreground"
          >
            {{ localModelsQuery.isPending.value ? '正在加载本地模型目录...' : '未匹配到本地模型' }}
          </div>
          <div
            v-for="m in filteredLocalModels"
            :key="m.id"
            class="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 hover:bg-surface-subtle"
          >
            <div class="min-w-0 flex-1">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="truncate font-mono text-xs font-medium">{{ m.id }}</span>
                <span
                  v-if="m.cached"
                  class="rounded-full bg-emerald-500/10 px-1.5 py-0 text-[10px] font-medium text-emerald-700 dark:text-emerald-400"
                >
                  已缓存
                </span>
                <span
                  v-else
                  class="rounded-full bg-muted px-1.5 py-0 text-[10px] text-muted-foreground"
                >
                  未下载
                </span>
              </div>
              <p class="mt-0.5 truncate text-[11px] text-muted-foreground tabular-nums">
                {{ m.dim }} 维 · {{ m.size_gb ?? 0 }} GB
                <span v-if="m.description"> · {{ m.description }}</span>
              </p>
            </div>
            <div class="flex shrink-0 items-center gap-1.5">
              <Button
                variant="outline"
                size="xs"
                class="h-6 rounded-full px-2.5 text-[11px]"
                @click="useLocalModel(m.id)"
              >
                设为当前
              </Button>
              <Button
                v-if="!m.cached"
                size="xs"
                class="h-6 rounded-full px-2.5 text-[11px]"
                :disabled="Boolean(downloadingModel)"
                @click="handleDownloadLocalModel(m.id)"
              >
                <Download class="size-3" />
                下载
              </Button>
              <Button
                v-else
                variant="ghost"
                size="icon-xs"
                class="size-6 text-muted-foreground hover:text-destructive"
                aria-label="删除本地模型缓存"
                @click="askDeleteLocalModel(m.id)"
              >
                <Trash2 class="size-3" />
              </Button>
            </div>
          </div>
        </div>
      </div>

      <!-- Full KB Reindex Toolbar -->
      <div class="space-y-2.5 border-t border-border/60 pt-3.5">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p class="text-xs font-medium">全库向量重索引</p>
            <p class="text-[11px] text-muted-foreground">
              切换向量模型或维度变化后执行，将重新生成全部知识库分片向量并自动维护 HNSW 索引。
            </p>
          </div>
          <div class="flex items-center gap-2">
            <Button
              v-if="auth.hasPermission('batches.view')"
              variant="ghost"
              size="xs"
              class="rounded-full px-2.5 text-xs"
              @click="goBatches"
            >
              <ExternalLink class="size-3.5" />
              异步任务
            </Button>
            <Button
              v-if="reindexing"
              variant="outline"
              size="xs"
              class="rounded-full px-3 text-xs"
              @click="abortReindexStream"
            >
              停止监听
            </Button>
            <Button
              v-else
              variant="outline"
              size="xs"
              class="rounded-full px-3 text-xs"
              @click="askReindex"
            >
              <RefreshCw class="size-3.5" />
              执行全库重索引
            </Button>
          </div>
        </div>

        <div
          v-if="reindexing || reindexStatusText"
          class="space-y-1.5 rounded-xl border border-border bg-surface-subtle p-3"
        >
          <div class="flex items-center justify-between text-[11.5px]">
            <span class="text-foreground">{{ reindexStatusText }}</span>
            <span class="font-mono text-muted-foreground tabular-nums">{{ reindexPercent }}%</span>
          </div>
          <Progress :model-value="reindexPercent" class="h-1.5" />
        </div>
        <p
          v-if="reindexError"
          class="rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive"
        >
          {{ reindexError }}
        </p>
      </div>
    </div>

    <ConfirmDialog
      :open="resetLlmOpen"
      title="恢复大模型默认配置"
      message="将清除数据库中对大模型参数的覆盖项，恢复为服务端 .env 默认值并立即热同步。"
      confirm-text="确认恢复"
      destructive
      :loading="resettingLlm"
      @confirm="confirmResetLlm"
      @cancel="cancelResetLlm"
    />

    <ConfirmDialog
      :open="resetEmbedOpen"
      title="恢复向量嵌入默认配置"
      message="将清除数据库中对向量嵌入参数的覆盖项，恢复为服务端 .env 默认值并立即热同步。"
      confirm-text="确认恢复"
      destructive
      :loading="resettingEmbed"
      @confirm="confirmResetEmbed"
      @cancel="cancelResetEmbed"
    />

    <ConfirmDialog
      :open="!!deleteModelTarget"
      title="删除本地嵌入模型缓存"
      :message="`确定删除本地缓存「${deleteModelTarget || ''}」以释放磁盘空间？删除后若再次使用需重新下载。`"
      confirm-text="删除缓存"
      destructive
      :loading="deletingModel"
      @confirm="confirmDeleteLocalModel"
      @cancel="cancelDeleteLocalModel"
    />

    <ConfirmDialog
      :open="reindexConfirmOpen"
      title="执行全库向量重索引"
      message="该操作会使用当前已保存的向量配置重新计算所有知识库分片向量，期间可能产生 API 费用或 CPU 负载。确认立即执行？"
      confirm-text="开始重索引"
      @confirm="confirmReindex"
      @cancel="cancelReindex"
    />
  </div>
</template>
