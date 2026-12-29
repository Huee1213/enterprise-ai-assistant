<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Eye, EyeOff, Layers, RotateCcw, Save, Scissors, SlidersHorizontal } from '@lucide/vue'
import { resetAgentConfig, updateAgentConfig } from '@/api/agentConfig'
import type { AgentConfigResponse } from '@/types'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Slider } from '@/components/ui/slider'

const props = defineProps<{
  configResponse: AgentConfigResponse | null
}>()

const emit = defineEmits<{
  updated: []
}>()

const CHUNK_SIZE_PRESETS = [500, 1000, 1500, 2000]

const retrievalMode = ref<'hybrid' | 'vector' | 'keyword'>('hybrid')
const topK = ref(5)
const scoreThreshold = ref(0)
const rrfVectorWeight = ref(1.0)
const rrfKeywordWeight = ref(1.0)

const rerankProvider = ref<'none' | 'api' | 'local'>('none')
const rerankModel = ref('')
const rerankApiBase = ref('')
const rerankApiKey = ref('')
const showRerankKey = ref(false)
const rerankTopN = ref(20)

const chunkSize = ref('1000')
const chunkOverlap = ref('200')

const saving = ref(false)
const resetOpen = ref(false)
const resetting = ref(false)

const overriddenCount = computed(() => {
  const keys = props.configResponse?.sections?.retrieval ?? []
  const ov = new Set(props.configResponse?.overridden_keys ?? [])
  return keys.filter((k) => ov.has(k)).length
})

const vecPct = computed(() => {
  const sum = rrfVectorWeight.value + rrfKeywordWeight.value
  if (sum <= 0) return 50
  return Math.round((rrfVectorWeight.value / sum) * 100)
})

const lexPct = computed(() => 100 - vecPct.value)

const parsedChunkSize = computed(() => Math.floor(Number(chunkSize.value) || 1000))
const parsedChunkOverlap = computed(() => Math.floor(Number(chunkOverlap.value) || 0))
const maxAllowedOverlap = computed(() => Math.floor(parsedChunkSize.value / 2))
const overlapInvalid = computed(
  () =>
    parsedChunkSize.value < 100 ||
    parsedChunkSize.value > 8000 ||
    parsedChunkOverlap.value < 0 ||
    parsedChunkOverlap.value > maxAllowedOverlap.value,
)

function syncFromConfig(resp: AgentConfigResponse | null) {
  const cfg = resp?.config
  if (!cfg) return
  const mode = String(cfg.retrieval_mode ?? 'hybrid').toLowerCase()
  retrievalMode.value = mode === 'vector' || mode === 'keyword' ? mode : 'hybrid'
  topK.value = Number(cfg.top_k ?? 5)
  scoreThreshold.value = Number(cfg.score_threshold ?? 0)
  rrfVectorWeight.value = Number(cfg.rrf_vector_weight ?? 1.0)
  rrfKeywordWeight.value = Number(cfg.rrf_keyword_weight ?? 1.0)

  const rp = String(cfg.rerank_provider ?? 'none').toLowerCase()
  rerankProvider.value = rp === 'api' || rp === 'local' ? rp : 'none'
  rerankModel.value = String(cfg.rerank_model ?? '')
  rerankApiBase.value = String(cfg.rerank_api_base ?? '')
  rerankApiKey.value = String(cfg.rerank_api_key ?? '')
  rerankTopN.value = Number(cfg.rerank_top_n ?? 20)

  chunkSize.value = String(cfg.chunk_size ?? 1000)
  chunkOverlap.value = String(cfg.chunk_overlap ?? 200)
}

watch(
  () => props.configResponse,
  (resp) => syncFromConfig(resp),
  { immediate: true },
)

function selectMode(mode: 'hybrid' | 'vector' | 'keyword') {
  retrievalMode.value = mode
}

function selectRerankProvider(provider: 'none' | 'api' | 'local') {
  rerankProvider.value = provider
}

function updateTopK(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) topK.value = vals[0]
}

function updateThreshold(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) scoreThreshold.value = vals[0]
}

function updateVecWeight(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) rrfVectorWeight.value = vals[0]
}

function updateLexWeight(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) rrfKeywordWeight.value = vals[0]
}

function updateRerankTopN(vals: number[] | undefined) {
  if (vals?.[0] !== undefined) rerankTopN.value = vals[0]
}

function applyChunkPreset(size: number) {
  chunkSize.value = String(size)
  if (parsedChunkOverlap.value > Math.floor(size / 2)) {
    chunkOverlap.value = String(Math.floor(size / 5))
  }
}

function toggleShowRerankKey() {
  showRerankKey.value = !showRerankKey.value
}

function clearRerankKey() {
  rerankApiKey.value = ''
  showRerankKey.value = true
}

async function handleSave() {
  if (saving.value) return
  if (overlapInvalid.value) {
    toast.error(`分块大小须在 100-8000，且重叠长度不能超过 ${maxAllowedOverlap.value}`)
    return
  }
  saving.value = true
  try {
    await updateAgentConfig({
      retrieval_mode: retrievalMode.value,
      top_k: topK.value,
      score_threshold: scoreThreshold.value,
      rrf_vector_weight: rrfVectorWeight.value,
      rrf_keyword_weight: rrfKeywordWeight.value,
      rerank_provider: rerankProvider.value,
      rerank_model: rerankModel.value.trim(),
      rerank_api_base: rerankApiBase.value.trim(),
      rerank_api_key: rerankApiKey.value,
      rerank_top_n: rerankTopN.value,
      chunk_size: parsedChunkSize.value,
      chunk_overlap: parsedChunkOverlap.value,
    })
    showRerankKey.value = false
    emit('updated')
    toast.success('检索、重排与分块配置已保存并热同步')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存检索配置失败')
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
    await resetAgentConfig('retrieval')
    resetOpen.value = false
    emit('updated')
    toast.success('已恢复检索与分块配置默认值')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '重置失败')
  } finally {
    resetting.value = false
  }
}
</script>

<template>
  <div class="space-y-5">
    <!-- Retrieval Header Actions -->
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-wrap items-center gap-2">
        <p class="text-xs text-muted-foreground">
          全局默认 RAG 检索融合、重排精排与新建知识库分块基准。
        </p>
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
          :disabled="saving || overlapInvalid"
          @click="handleSave"
        >
          <Save class="size-3.5" />
          保存配置
        </Button>
      </div>
    </div>

    <!-- Retrieval Strategy Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <h2 class="flex items-center gap-2 text-sm font-semibold">
        <SlidersHorizontal class="size-4" />
        召回与融合策略
      </h2>

      <div class="grid gap-2 border-t border-border/60 pt-3.5 sm:grid-cols-3">
        <button
          v-for="m in [
            { id: 'hybrid', label: '混合检索 (推荐)', desc: 'pgvector 向量 + jieba 全文 RRF 融合' },
            { id: 'vector', label: '纯语义向量', desc: '仅按余弦相似度进行语义召回' },
            { id: 'keyword', label: '纯关键词全文', desc: '仅按 tsvector 词法匹配召回' },
          ]"
          :key="m.id"
          type="button"
          class="rounded-xl border p-3 text-left transition-all duration-150 active:scale-[0.98]"
          :class="
            retrievalMode === m.id
              ? 'border-foreground/45 bg-surface-subtle shadow-xs'
              : 'border-border bg-card hover:bg-surface-subtle'
          "
          @click="selectMode(m.id as 'hybrid' | 'vector' | 'keyword')"
        >
          <p class="text-xs font-medium">{{ m.label }}</p>
          <p class="mt-0.5 text-[11px] text-muted-foreground">{{ m.desc }}</p>
        </button>
      </div>

      <div class="grid gap-4 border-t border-border/60 pt-3.5 sm:grid-cols-2">
        <div class="space-y-2">
          <div class="flex justify-between text-xs">
            <span class="font-medium">最终召回切片数 (Top-K)</span>
            <span class="font-mono text-muted-foreground tabular-nums">{{ topK }}</span>
          </div>
          <Slider
            :model-value="[topK]"
            :min="1"
            :max="30"
            :step="1"
            @update:model-value="updateTopK"
          />
        </div>
        <div class="space-y-2">
          <div class="flex justify-between text-xs">
            <span class="font-medium">相关性得分阈值</span>
            <span class="font-mono text-muted-foreground tabular-nums">
              {{ scoreThreshold.toFixed(2) }}
            </span>
          </div>
          <Slider
            :model-value="[scoreThreshold]"
            :min="0"
            :max="1"
            :step="0.05"
            @update:model-value="updateThreshold"
          />
        </div>
      </div>

      <div v-if="retrievalMode === 'hybrid'" class="space-y-3 border-t border-border/60 pt-3.5">
        <div class="grid gap-4 sm:grid-cols-2">
          <div class="space-y-2">
            <div class="flex justify-between text-xs">
              <span class="font-medium">RRF 向量权重</span>
              <span class="font-mono text-muted-foreground tabular-nums">
                {{ rrfVectorWeight.toFixed(1) }}
              </span>
            </div>
            <Slider
              :model-value="[rrfVectorWeight]"
              :min="0"
              :max="3"
              :step="0.1"
              @update:model-value="updateVecWeight"
            />
          </div>
          <div class="space-y-2">
            <div class="flex justify-between text-xs">
              <span class="font-medium">RRF 关键词权重</span>
              <span class="font-mono text-muted-foreground tabular-nums">
                {{ rrfKeywordWeight.toFixed(1) }}
              </span>
            </div>
            <Slider
              :model-value="[rrfKeywordWeight]"
              :min="0"
              :max="3"
              :step="0.1"
              @update:model-value="updateLexWeight"
            />
          </div>
        </div>

        <div class="space-y-1">
          <div class="flex justify-between text-[11px] text-muted-foreground tabular-nums">
            <span>归一化权重占比：向量 {{ vecPct }}%</span>
            <span>关键词 {{ lexPct }}%</span>
          </div>
          <div class="flex h-1.5 overflow-hidden rounded-full bg-muted">
            <div
              class="bg-foreground transition-all duration-200"
              :style="{ width: `${vecPct}%` }"
            />
          </div>
        </div>
      </div>
    </div>

    <!-- Reranker Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <h2 class="flex items-center gap-2 text-sm font-semibold">
        <Layers class="size-4" />
        精排模型（Reranker）
      </h2>

      <div class="flex flex-wrap gap-2 border-t border-border/60 pt-3.5">
        <button
          v-for="opt in [
            { id: 'none', label: '关闭精排' },
            { id: 'api', label: '远程 Rerank API' },
            { id: 'local', label: '本地 CrossEncoder' },
          ]"
          :key="opt.id"
          type="button"
          class="rounded-full border px-3.5 py-1.5 text-xs font-medium transition-all"
          :class="
            rerankProvider === opt.id
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-surface-subtle text-muted-foreground hover:text-foreground'
          "
          @click="selectRerankProvider(opt.id as 'none' | 'api' | 'local')"
        >
          {{ opt.label }}
        </button>
      </div>

      <div v-if="rerankProvider !== 'none'" class="space-y-3.5 pt-1">
        <div class="grid gap-3.5 sm:grid-cols-2">
          <div class="space-y-1">
            <label class="text-[11.5px] text-muted-foreground">重排模型名称</label>
            <Input
              v-model="rerankModel"
              placeholder="BAAI/bge-reranker-v2-m3"
              class="h-8 font-mono text-xs"
            />
          </div>
          <div class="space-y-2">
            <div class="flex justify-between text-xs">
              <span class="font-medium">粗排候选数 (rerank_top_n)</span>
              <span class="font-mono text-muted-foreground tabular-nums">{{ rerankTopN }}</span>
            </div>
            <Slider
              :model-value="[rerankTopN]"
              :min="5"
              :max="50"
              :step="1"
              @update:model-value="updateRerankTopN"
            />
          </div>
        </div>

        <div v-if="rerankProvider === 'api'" class="grid gap-3.5 sm:grid-cols-2">
          <div class="space-y-1">
            <label class="text-[11.5px] text-muted-foreground">Rerank API 地址</label>
            <Input
              v-model="rerankApiBase"
              placeholder="https://api.siliconflow.cn/v1/rerank"
              class="h-8 font-mono text-xs"
            />
          </div>
          <div class="space-y-1">
            <div class="flex items-center justify-between">
              <label class="text-[11.5px] text-muted-foreground">Rerank API 密钥（掩码保持）</label>
              <button
                v-if="rerankApiKey"
                type="button"
                class="text-[10.5px] text-muted-foreground hover:text-destructive"
                @click="clearRerankKey"
              >
                清空
              </button>
            </div>
            <div class="relative">
              <Input
                v-model="rerankApiKey"
                :type="showRerankKey ? 'text' : 'password'"
                placeholder="sk-••••"
                class="h-8 pr-8 font-mono text-xs"
              />
              <button
                type="button"
                class="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                :aria-label="showRerankKey ? '隐藏密钥' : '显示密钥'"
                @click="toggleShowRerankKey"
              >
                <EyeOff v-if="showRerankKey" class="size-3.5" />
                <Eye v-else class="size-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Default Chunking Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="flex items-center gap-2 text-sm font-semibold">
          <Scissors class="size-4" />
          默认文档分块参数
        </h2>
        <div class="flex items-center gap-1">
          <button
            v-for="size in CHUNK_SIZE_PRESETS"
            :key="size"
            type="button"
            class="rounded-full border px-2 py-0.5 font-mono text-[10.5px] tabular-nums transition-colors"
            :class="
              parsedChunkSize === size
                ? 'border-foreground bg-foreground text-background'
                : 'border-border text-muted-foreground hover:text-foreground'
            "
            @click="applyChunkPreset(size)"
          >
            {{ size }}
          </button>
        </div>
      </div>

      <div class="grid gap-4 border-t border-border/60 pt-3.5 sm:grid-cols-2">
        <div class="space-y-1.5">
          <label class="text-xs font-medium">分块长度 (chunk_size)</label>
          <Input
            v-model="chunkSize"
            type="number"
            min="100"
            max="8000"
            class="h-8 font-mono text-xs tabular-nums"
          />
          <p class="text-[11px] text-muted-foreground">范围 100 – 8,000 字符。</p>
        </div>
        <div class="space-y-1.5">
          <label class="text-xs font-medium">相邻分块重叠 (chunk_overlap)</label>
          <Input
            v-model="chunkOverlap"
            type="number"
            min="0"
            :max="maxAllowedOverlap"
            class="h-8 font-mono text-xs tabular-nums"
          />
          <p
            class="text-[11px]"
            :class="overlapInvalid ? 'text-destructive' : 'text-muted-foreground'"
          >
            {{
              overlapInvalid
                ? `须满足 0 ≤ chunk_overlap ≤ ${maxAllowedOverlap}（分块长度的一半）`
                : `最大允许 ${maxAllowedOverlap} 字符（避免过度冗余切片）。`
            }}
          </p>
        </div>
      </div>
    </div>

    <ConfirmDialog
      :open="resetOpen"
      title="恢复检索与分块默认配置"
      message="将清除数据库中对检索、重排及分块参数的覆盖项，恢复为服务端 .env 默认值并热同步。"
      confirm-text="确认恢复"
      destructive
      :loading="resetting"
      @confirm="confirmReset"
      @cancel="cancelReset"
    />
  </div>
</template>
