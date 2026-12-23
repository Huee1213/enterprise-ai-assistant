import { computed, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  applyLocalEmbeddingStream,
  deleteLocalEmbeddingModel,
  fetchAgentConfig,
  fetchLocalEmbeddingModels,
  fetchRemoteModels,
  prepareLocalEmbeddingStream,
  resetAgentConfig,
  updateAgentConfig,
} from '@/api/agentConfig'
import { useInvalidateAgentConfig } from '@/queries/agentConfig'
import type { AgentConfigMap, ModelItem } from '@/types'

export type SectionKey = 'llm' | 'embed' | 'retrieval' | 'agent'

export const SECTION_KEYS: Record<SectionKey, string[]> = {
  llm: [
    'llm_provider',
    'llm_api_key',
    'llm_api_base',
    'llm_model',
    'llm_temperature',
    'llm_max_tokens',
  ],
  embed: [
    'embedding_provider',
    'embedding_model',
    'embedding_api_key',
    'embedding_api_base',
    'embedding_download_provider',
  ],
  retrieval: [
    'retrieval_mode',
    'top_k',
    'score_threshold',
    'rrf_vector_weight',
    'rrf_keyword_weight',
    'rerank_provider',
    'rerank_model',
    'rerank_api_key',
    'rerank_api_base',
    'rerank_top_n',
    'chunk_size',
    'chunk_overlap',
  ],
  agent: [
    'system_prompt',
    'enable_web_search',
    'enable_knowledge_search',
    'enable_summarize',
    'enable_time_tool',
    'enable_mcp_tools',
    'enable_checkpointer',
    'enable_hitl',
    'max_tool_rounds',
  ],
}

export const SECTION_LABEL: Record<SectionKey, string> = {
  llm: 'LLM 模型',
  embed: '向量嵌入',
  retrieval: '检索参数',
  agent: 'Agent 行为',
}

export const FIELD_DESC: Record<string, string> = {
  llm_provider:
    '选择大语言模型的供应商（OpenAI / DeepSeek / OpenRouter / Anthropic / Ollama / 自定义）。切换后需按对应服务的接入信息填写密钥与地址。',
  llm_api_key:
    '调用大语言模型的 API 密钥。保存后以掩码形式显示，不会回显明文；修改时需输入完整密钥。',
  llm_api_base:
    '模型服务的接口基础地址，需与所选供应商匹配（如 OpenAI 为 https://api.openai.com/v1）。',
  llm_model: '实际用于对话生成与 Agent 推理的模型名称。可点击刷新从供应商拉取当前可用模型列表。',
  llm_temperature:
    '控制回答随机性（0-2）。值越低回答越稳定保守，适合知识问答；越高越有创意，适合头脑风暴。',
  llm_max_tokens: '单次生成的最大 Token 数上限。过大会增加响应延迟与成本，建议 2048-4096。',
  embedding_provider:
    '文档向量化所用嵌入模型的服务来源：本地模型（离线、无需密钥）/ OpenAI 兼容 / 与 LLM 供应商一致。切换后需重新索引文档。',
  embedding_api_key: '远程嵌入服务的 API 密钥。本地模式无需填写。',
  embedding_api_base:
    '远程嵌入服务的接口地址（如 OpenAI https://api.openai.com/v1）。本地模式无需填写。',
  embedding_model:
    '向量嵌入模型名称，用于将文档分块转为向量。切换后影响检索效果，需重新索引知识库。',
  embedding_download_provider:
    '下载本地嵌入模型的 HuggingFace 镜像地址（默认 https://hf-mirror.com）。保存本地配置时会自动下载并显示进度，失败则保留原配置。',
  top_k: '检索知识库时返回的文本块数量（1-20）。值越大上下文越丰富但 Token 消耗越高，建议 3-8。',
  score_threshold:
    '相似度阈值（0-1）。低于该相似度的检索结果将被过滤。值过低引入噪声、过高遗漏相关信息，建议 0.3-0.5。',
  chunk_size: '文档切块时的每块字符数。过小丢失跨句上下文，过大降低检索精度，建议 500-1000。',
  chunk_overlap: '相邻块之间的重叠字符数，用于保留跨块信息，建议为块大小的 10%-20%。',
  retrieval_mode:
    '检索策略：混合检索（pgvector 向量 + PostgreSQL 全文 RRF 融合）/ 纯向量 / 纯关键词。',
  rrf_vector_weight: '混合检索 RRF 融合中语义向量召回的权重系数（0.1-2.0）。',
  rrf_keyword_weight: '混合检索 RRF 融合中 jieba 全文关键词召回的权重系数（0.1-2.0）。',
  rerank_provider:
    '重排引擎：关闭 / 本地 CrossEncoder（FastEmbed）/ 远程 Rerank API（如 BGE/Cohere 兼容接口）。',
  rerank_model: '用于精排的模型名称（本地或远程服务支持的模型 ID）。',
  rerank_api_key: '远程重排服务的 API 密钥。保存后脱敏显示，留空或掩码将保留原密钥。',
  rerank_api_base: '远程重排服务的接口地址（例如 https://api.siliconflow.cn/v1）。',
  rerank_top_n: '重排后保留并返回给大模型的最大片段数（1-20）。',
  system_prompt:
    '自定义 AI 助手的系统提示词，设定回复风格与行为边界。清空保存即恢复内置默认提示词。',
  enable_web_search: '是否允许 Agent 调用网页搜索工具（通过自托管 SearXNG）获取实时网络信息。',
  enable_knowledge_search:
    '是否允许 Agent 检索企业知识库文档用于回答。关闭后 AI 无法引用上传的文档。',
  enable_summarize: '是否允许 Agent 对长文本生成摘要。',
  enable_time_tool: '是否允许 Agent 查询当前日期时间（基于服务器时区）。',
  enable_mcp_tools: '是否允许 Agent 动态加载并调用已启用的外部 MCP 工具服务。',
  enable_checkpointer: '启用 LangGraph PostgreSQL 状态检查点以持久化线程状态并支持 HITL 断点恢复。',
  enable_hitl: '调用标记为「需要审批」的敏感 MCP 工具前暂停，等待用户在聊天界面批准或拒绝。',
  max_tool_rounds:
    'Agent 单轮回复中允许的最大工具调用轮次（1-10）。过大可能导致循环与响应变慢，建议 3-5。',
}

// Keys that may intentionally be cleared to empty string (e.g. reset system_prompt to built-in default)
const CLEARABLE_KEYS = new Set(['system_prompt'])

function isKeyEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if ((a === undefined || a === null) && (b === undefined || b === null)) return true
  return false
}

function getErrMessage(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback
}

export function useAgentConfig() {
  const invalidateAgentConfig = useInvalidateAgentConfig()

  const config = ref<AgentConfigMap>({})
  const defaults = ref<AgentConfigMap>({})
  const envDefaults = ref<AgentConfigMap>({})

  const loading = ref(true)
  const saving = ref(false)
  const resetting = ref(false)
  const resettingSection = ref<SectionKey | null>(null)
  const activeTab = ref<SectionKey>('llm')

  // LLM provider state
  const llmProvider = ref('openai')
  const llmApiKey = ref('')
  const llmApiBase = ref('')
  const fetchedModels = ref<ModelItem[]>([])
  const fetchingModels = ref(false)

  // Embedding provider state
  const embProvider = ref('local')
  const embApiKey = ref('')
  const embApiBase = ref('')
  const embFetchedModels = ref<ModelItem[]>([])
  const embFetchingModels = ref(false)
  const embLocalModels = ref<ModelItem[]>([])
  const embFetchingLocal = ref(false)
  const deletingModel = ref<string | null>(null)

  // Local embedding SSE progress state
  const embeddingBusy = ref(false)
  const embeddingProgress = ref<number | null>(null)
  const embeddingStageText = ref('')
  const embeddingStage = ref<'idle' | 'download' | 'verify' | 'rebuild' | 'indexing'>('idle')
  let activeStreamController: AbortController | null = null

  // Sync local refs back to config map for unified diff tracking
  watch(llmApiKey, (v) => {
    config.value.llm_api_key = v
  })
  watch(llmApiBase, (v) => {
    config.value.llm_api_base = v
  })
  watch(llmProvider, (v) => {
    config.value.llm_provider = v
  })
  watch(embApiKey, (v) => {
    config.value.embedding_api_key = v
  })
  watch(embApiBase, (v) => {
    config.value.embedding_api_base = v
  })
  watch(embProvider, (v) => {
    config.value.embedding_provider = v
  })

  const llmHasKeyEdit = computed(() => Boolean(llmApiKey.value && !llmApiKey.value.includes('•')))
  const embHasKeyEdit = computed(() => Boolean(embApiKey.value && !embApiKey.value.includes('•')))
  const rerankHasKeyEdit = computed(() => {
    const val = String(config.value.rerank_api_key || '')
    return Boolean(val && !val.includes('•'))
  })

  const selectedLocalCached = computed(() => {
    if (embProvider.value !== 'local') return true
    const model = String(config.value.embedding_model || '').trim()
    if (!model) return false
    const hit = embLocalModels.value.find((x) => x.id === model || `local/${x.name}` === model)
    if (!hit) return true
    return Boolean(hit.cached)
  })

  const selectedLocalNeedsDownload = computed(() => {
    if (embProvider.value !== 'local') return false
    const model = String(config.value.embedding_model || '').trim()
    if (!model) return false
    const hit = embLocalModels.value.find((x) => x.id === model || `local/${x.name}` === model)
    return Boolean(hit && !hit.cached)
  })

  function isModified(key: string): boolean {
    if (key === 'llm_api_key') return llmHasKeyEdit.value
    if (key === 'embedding_api_key') return embHasKeyEdit.value
    if (key === 'rerank_api_key') return rerankHasKeyEdit.value
    if (!(key in defaults.value)) return false
    const v = config.value[key]
    if (!CLEARABLE_KEYS.has(key) && (v === '' || v === null || v === undefined)) return false
    return !isKeyEqual(v, defaults.value[key])
  }

  function sectionDiffCount(section: SectionKey): number {
    let count = 0
    for (const k of SECTION_KEYS[section]) {
      if (k === 'llm_api_key' || k === 'embedding_api_key' || k === 'rerank_api_key') continue
      if (isModified(k)) count++
    }
    return count
  }

  function sectionCanSave(section: SectionKey): boolean {
    if (sectionDiffCount(section) > 0) return true
    if (section === 'llm') return llmHasKeyEdit.value
    if (section === 'embed') return selectedLocalNeedsDownload.value || embHasKeyEdit.value
    if (section === 'retrieval') return rerankHasKeyEdit.value
    return false
  }

  function sectionCanDiscard(section: SectionKey): boolean {
    if (sectionDiffCount(section) > 0) return true
    if (section === 'llm') return llmHasKeyEdit.value
    if (section === 'embed') return embHasKeyEdit.value
    if (section === 'retrieval') return rerankHasKeyEdit.value
    return false
  }

  const anyUnsaved = computed(() =>
    (['llm', 'embed', 'retrieval', 'agent'] as SectionKey[]).some((s) => sectionCanDiscard(s)),
  )

  const canReset = computed(() =>
    Object.keys(envDefaults.value).some((k) => {
      if (k === 'llm_api_key' || k === 'embedding_api_key' || k === 'rerank_api_key') return false
      if (!(k in config.value)) return false
      const v = config.value[k]
      if (!CLEARABLE_KEYS.has(k) && (v === '' || v === null || v === undefined)) return false
      return !isKeyEqual(v, envDefaults.value[k])
    }),
  )

  function sectionCanReset(section: SectionKey): boolean {
    for (const k of SECTION_KEYS[section]) {
      if (k === 'llm_api_key' || k === 'embedding_api_key' || k === 'rerank_api_key') continue
      if (envDefaults.value[k] === undefined) continue
      if (!isKeyEqual(config.value[k], envDefaults.value[k])) return true
    }
    return false
  }

  function applyRefsFromConfig() {
    llmProvider.value = String(config.value.llm_provider || 'openai')
    llmApiKey.value = String(config.value.llm_api_key || '')
    llmApiBase.value = String(config.value.llm_api_base || '')

    embProvider.value = String(config.value.embedding_provider || 'local')
    if (embProvider.value === 'same-as-llm') {
      embApiBase.value = llmApiBase.value
      embApiKey.value = llmApiKey.value
    } else {
      embApiKey.value = String(config.value.embedding_api_key || '')
      embApiBase.value = String(config.value.embedding_api_base || '')
    }
  }

  async function loadConfig() {
    loading.value = true
    try {
      const resp = await fetchAgentConfig()
      config.value = { ...resp.config }
      envDefaults.value = { ...resp.defaults }
      defaults.value = { ...resp.config }
      applyRefsFromConfig()
      if (llmApiKey.value && !llmApiKey.value.includes('•') && llmApiBase.value) {
        void fetchModels()
      }
    } catch (err) {
      toast.error(getErrMessage(err, '加载配置失败'))
    } finally {
      loading.value = false
    }
  }

  async function reloadConfig() {
    try {
      const resp = await fetchAgentConfig()
      config.value = { ...resp.config }
      envDefaults.value = { ...resp.defaults }
      defaults.value = { ...resp.config }
      applyRefsFromConfig()
      await invalidateAgentConfig()
    } catch {
      // ignore silent reload error
    }
  }

  function onProviderChange(provider: string) {
    llmProvider.value = provider
    if (provider === defaults.value.llm_provider) {
      llmApiBase.value = String(defaults.value.llm_api_base || '')
      llmApiKey.value = String(defaults.value.llm_api_key || '')
      return
    }
    const presets: Record<string, string> = {
      openai: 'https://api.openai.com/v1',
      deepseek: 'https://api.deepseek.com/v1',
      openrouter: 'https://openrouter.ai/api/v1',
      anthropic: 'https://api.anthropic.com',
      ollama: 'http://localhost:11434',
      custom: '',
    }
    llmApiBase.value = presets[provider] ?? ''
  }

  function onEmbProviderChange(provider: string) {
    embProvider.value = provider
    if (provider === defaults.value.embedding_provider) {
      embApiBase.value = String(defaults.value.embedding_api_base || '')
      embApiKey.value = String(defaults.value.embedding_api_key || '')
      return
    }
    if (provider === 'same-as-llm') {
      embApiBase.value = llmApiBase.value
      embApiKey.value = llmApiKey.value
      return
    }
    if (provider === 'local') {
      embApiBase.value = ''
      embApiKey.value = ''
      const curModel = String(config.value.embedding_model || '')
      if (!curModel || !curModel.startsWith('local/')) {
        config.value.embedding_model = 'local/BAAI/bge-small-en-v1.5'
      }
      void fetchLocalModels()
      return
    }
    embApiBase.value = provider === 'openai' ? 'https://api.openai.com/v1' : ''
    embApiKey.value = ''
  }

  async function fetchModels() {
    const keyIsMasked = llmApiKey.value.includes('•')
    if (llmProvider.value !== 'ollama' && !keyIsMasked && !llmApiKey.value) {
      toast.error('请先填写 API Key')
      return
    }
    if (!llmApiBase.value && !['openai', 'anthropic'].includes(llmProvider.value)) {
      toast.error('请先填写 API Base URL')
      return
    }
    const base =
      llmApiBase.value ||
      (llmProvider.value === 'openai' ? 'https://api.openai.com/v1' : 'https://api.anthropic.com')

    fetchingModels.value = true
    try {
      const models = await fetchRemoteModels({
        provider: llmProvider.value,
        api_key: keyIsMasked ? '' : llmApiKey.value,
        api_base: base,
        type: 'text',
      })
      fetchedModels.value = models
      toast.success(`已获取 ${models.length} 个模型`)
    } catch (err) {
      toast.error(getErrMessage(err, '获取模型列表失败'))
    } finally {
      fetchingModels.value = false
    }
  }

  async function fetchEmbModels() {
    if (embProvider.value === 'local') {
      toast.info('本地嵌入模型无需从远程拉取')
      return
    }
    const actualProvider =
      embProvider.value === 'same-as-llm' ? llmProvider.value : embProvider.value
    const keyIsMasked = embApiKey.value.includes('•')
    if (!keyIsMasked && !embApiKey.value) {
      toast.error('请先填写 Embedding API Key')
      return
    }
    const base = embApiBase.value || 'https://api.openai.com/v1'

    embFetchingModels.value = true
    try {
      const models = await fetchRemoteModels({
        provider: actualProvider,
        api_key: keyIsMasked ? '' : embApiKey.value,
        api_base: base,
        type: 'embedding',
      })
      embFetchedModels.value = models
      toast.success(`已获取 ${models.length} 个嵌入模型`)
    } catch (err) {
      toast.error(getErrMessage(err, '获取嵌入模型列表失败'))
    } finally {
      embFetchingModels.value = false
    }
  }

  async function fetchLocalModels() {
    if (embFetchingLocal.value) return
    embFetchingLocal.value = true
    try {
      embLocalModels.value = await fetchLocalEmbeddingModels()
    } catch (err) {
      toast.error(getErrMessage(err, '获取本地模型列表失败'))
    } finally {
      embFetchingLocal.value = false
    }
  }

  async function deleteLocalModel(model: ModelItem) {
    if (deletingModel.value) return
    deletingModel.value = model.id
    try {
      const data = await deleteLocalEmbeddingModel(model.id)
      if (data.still_ready) {
        toast.error('模型仍可访问，可能被多个缓存副本占用')
      } else if (data.removed) {
        toast.success(`已删除本地模型 ${model.name}`)
      } else {
        toast.error('模型未被删除（本地未找到该模型）')
      }
    } catch (err) {
      toast.error(getErrMessage(err, '删除模型缓存失败'))
    } finally {
      deletingModel.value = null
    }
    await fetchLocalModels()
    await invalidateAgentConfig()
  }

  function buildEmbedDiff(): AgentConfigMap {
    const diff: AgentConfigMap = {}
    if (embProvider.value === 'local') {
      const rawModel = String(config.value.embedding_model || '').trim()
      const label = rawModel.startsWith('local/') ? rawModel : rawModel ? `local/${rawModel}` : ''
      if (label !== String(defaults.value.embedding_model || '')) {
        diff.embedding_model = label
      }
      diff.embedding_provider = 'local'
      const dlProvider = String(config.value.embedding_download_provider || '').trim()
      if (dlProvider !== String(defaults.value.embedding_download_provider || '')) {
        diff.embedding_download_provider = dlProvider
      }
      return diff
    }

    for (const k of SECTION_KEYS.embed) {
      if (k === 'embedding_download_provider') continue
      if (k in config.value && !isKeyEqual(config.value[k], defaults.value[k])) {
        const val = config.value[k]
        if (val === '' || val === null || val === undefined) continue
        diff[k] = val
      }
    }
    if (embApiKey.value) diff.embedding_api_key = embApiKey.value
    if (embApiBase.value) diff.embedding_api_base = embApiBase.value
    if (embProvider.value) diff.embedding_provider = embProvider.value
    return diff
  }

  async function saveEmbedSectionLocal() {
    const prev = {
      embedding_provider: defaults.value.embedding_provider ?? 'local',
      embedding_model: String(defaults.value.embedding_model || ''),
      embedding_download_provider: String(defaults.value.embedding_download_provider || ''),
    }
    const rawModel = String(config.value.embedding_model || '').trim()
    const label = rawModel.startsWith('local/') ? rawModel : rawModel ? `local/${rawModel}` : ''
    if (!label) {
      toast.error('请填写本地嵌入模型名称')
      return
    }
    const dlProvider =
      String(config.value.embedding_download_provider || '').trim() || 'https://hf-mirror.com'

    const diff = buildEmbedDiff()
    const needsDownload = selectedLocalNeedsDownload.value
    if (Object.keys(diff).length === 0 && !needsDownload) {
      toast.info('该区域没有修改内容')
      return
    }

    embeddingBusy.value = true
    embeddingStage.value = 'download'
    embeddingStageText.value =
      needsDownload && Object.keys(diff).length === 0
        ? '所选模型尚未下载，正在重新下载…'
        : '正在准备本地模型…'
    embeddingProgress.value = 0
    saving.value = true

    const controller = new AbortController()
    activeStreamController = controller

    let prepared = false
    try {
      await prepareLocalEmbeddingStream(
        { model: label, provider: dlProvider },
        (ev) => {
          const payload = ev.data || ev
          if (ev.event === 'progress') {
            if (typeof payload.message === 'string' && payload.message) {
              embeddingStageText.value = payload.message
            }
            if (typeof payload.percent === 'number') {
              embeddingProgress.value = Math.min(1, Math.max(0, payload.percent / 100))
            }
          } else if (ev.event === 'done') {
            prepared = true
            embeddingProgress.value = 1
          } else if (ev.event === 'error') {
            prepared = false
            throw new Error(String(payload.message || payload.detail || '模型准备失败'))
          } else {
            if (ev.stage && ev.stage !== 'downloading') {
              embeddingStageText.value =
                ev.stage === 'download' ? '正在下载本地嵌入模型…' : ev.stage
            }
            if (typeof ev.progress === 'number') embeddingProgress.value = ev.progress
            if (ev.status === 'ready') prepared = true
            if (ev.status === 'error') {
              prepared = false
              throw new Error(ev.detail || '模型准备失败')
            }
          }
        },
        controller.signal,
      )
    } catch (err) {
      if (controller.signal.aborted) return
      embeddingBusy.value = false
      saving.value = false
      embeddingStage.value = 'idle'
      activeStreamController = null
      toast.error(`模型下载失败，已保留原配置：${getErrMessage(err, '未知错误')}`)
      await reloadConfig()
      return
    }

    if (!prepared) {
      embeddingBusy.value = false
      saving.value = false
      embeddingStage.value = 'idle'
      activeStreamController = null
      toast.error('模型下载未完成，已保留原配置')
      await reloadConfig()
      return
    }

    if (Object.keys(diff).length > 0) {
      try {
        await updateAgentConfig(diff)
      } catch (err) {
        embeddingBusy.value = false
        saving.value = false
        embeddingStage.value = 'idle'
        activeStreamController = null
        toast.error(getErrMessage(err, '保存配置失败'))
        await reloadConfig()
        return
      }
    }

    let applied = false
    try {
      await applyLocalEmbeddingStream((ev) => {
        const payload = ev.data || ev
        if (ev.event === 'progress') {
          const stage = String(payload.stage || '')
          if (stage === 'queued' || stage === 'start') {
            embeddingStage.value = 'verify'
            embeddingStageText.value = '正在准备重建知识库索引…'
          } else if (stage === 'reindexing') {
            embeddingStage.value = 'indexing'
            embeddingStageText.value = `正在重建知识库索引（${payload.done ?? 0}/${payload.total ?? 0}）…`
            if (typeof payload.progress === 'number') {
              embeddingProgress.value = Math.min(1, Math.max(0, payload.progress / 100))
            }
          }
        } else if (ev.event === 'done') {
          applied = true
          embeddingProgress.value = 1
        } else if (ev.event === 'error') {
          throw new Error(String(payload.message || payload.detail || '索引重建失败'))
        } else {
          if (ev.stage === 'verify') {
            embeddingStage.value = 'verify'
            embeddingStageText.value = ev.message || '正在校验模型…'
          } else if (ev.stage === 'rebuild') {
            embeddingStage.value = 'rebuild'
            embeddingStageText.value = ev.message || '正在重建向量库…'
          } else if (ev.stage === 'indexing') {
            embeddingStage.value = 'indexing'
            embeddingStageText.value = `正在重建知识库索引（${ev.done ?? 0}/${ev.total ?? 0}）…`
            if (typeof ev.progress === 'number') embeddingProgress.value = ev.progress
          }
          if (ev.status === 'ok') applied = true
          if (ev.status === 'error') {
            throw new Error(ev.detail || '索引重建失败')
          }
        }
      }, controller.signal)
    } catch (err) {
      if (controller.signal.aborted) return
      try {
        await updateAgentConfig({
          embedding_provider: prev.embedding_provider,
          embedding_model: prev.embedding_model,
          ...(prev.embedding_download_provider
            ? { embedding_download_provider: prev.embedding_download_provider }
            : {}),
        })
      } catch {
        // ignore rollback error
      }
      embeddingBusy.value = false
      saving.value = false
      embeddingStage.value = 'idle'
      activeStreamController = null
      toast.error(`索引重建失败，已恢复原配置：${getErrMessage(err, '未知错误')}`)
      await reloadConfig()
      return
    }

    activeStreamController = null
    if (applied) {
      toast.success(
        Object.keys(diff).length > 0
          ? '向量嵌入已保存，知识库索引已重建'
          : '本地嵌入模型已重新下载，知识库索引已重建',
      )
      await fetchLocalModels()
    } else {
      toast.error('索引重建未完成')
    }

    embeddingBusy.value = false
    saving.value = false
    embeddingStage.value = 'idle'
    embeddingProgress.value = null
    await reloadConfig()
  }

  async function saveSection(section: SectionKey) {
    if (section === 'embed' && embProvider.value === 'local') {
      await saveEmbedSectionLocal()
      return
    }

    const diff: AgentConfigMap = {}
    for (const k of SECTION_KEYS[section]) {
      if (k in config.value && !isKeyEqual(config.value[k], defaults.value[k])) {
        const val = config.value[k]
        if (!CLEARABLE_KEYS.has(k) && (val === '' || val === null || val === undefined)) continue
        diff[k] = val ?? ''
      }
    }
    if (section === 'llm') {
      if (llmApiKey.value) diff.llm_api_key = llmApiKey.value
      if (llmApiBase.value) diff.llm_api_base = llmApiBase.value
      if (llmProvider.value) diff.llm_provider = llmProvider.value
    }
    if (section === 'embed') {
      if (embApiKey.value) diff.embedding_api_key = embApiKey.value
      if (embApiBase.value) diff.embedding_api_base = embApiBase.value
      if (embProvider.value) diff.embedding_provider = embProvider.value
    }

    if (Object.keys(diff).length === 0) {
      toast.info('该区域没有修改内容')
      return
    }

    saving.value = true
    try {
      await updateAgentConfig(diff)
      toast.success(`${SECTION_LABEL[section]}已保存`)
    } catch (err) {
      toast.error(getErrMessage(err, '保存失败'))
    } finally {
      saving.value = false
    }
    await reloadConfig()
  }

  function discardSection(section: SectionKey) {
    for (const k of SECTION_KEYS[section]) {
      if (k in defaults.value) {
        config.value[k] = defaults.value[k]
      }
    }
    applyRefsFromConfig()
    toast.success(`${SECTION_LABEL[section]}未保存修改已撤销`)
  }

  function discardAll() {
    config.value = { ...defaults.value }
    applyRefsFromConfig()
    toast.success('未保存修改已全部撤销')
  }

  async function resetSection(section: SectionKey) {
    if (resettingSection.value) return
    resettingSection.value = section
    const diff: AgentConfigMap = {}
    for (const k of SECTION_KEYS[section]) {
      if (k === 'llm_api_key' || k === 'embedding_api_key' || k === 'rerank_api_key') continue
      const def = envDefaults.value[k]
      if (def === undefined) continue
      if (!isKeyEqual(config.value[k], def)) diff[k] = def
    }
    try {
      if (Object.keys(diff).length > 0) {
        await updateAgentConfig(diff)
      }
      toast.success(`${SECTION_LABEL[section]}已恢复默认`)
    } catch (err) {
      toast.error(getErrMessage(err, '恢复默认失败'))
    } finally {
      resettingSection.value = null
    }
    await reloadConfig()
  }

  async function resetAll() {
    resetting.value = true
    try {
      const resp = await resetAgentConfig()
      config.value = { ...resp.config }
      defaults.value = { ...resp.config }
      fetchedModels.value = []
      embFetchedModels.value = []
      applyRefsFromConfig()
      toast.success('已恢复全局默认配置')
    } catch (err) {
      toast.error(getErrMessage(err, '重置失败'))
    } finally {
      resetting.value = false
    }
    await reloadConfig()
  }

  watch([activeTab, embProvider], ([tab, prov]) => {
    if (tab === 'embed' && prov === 'local' && embLocalModels.value.length === 0) {
      void fetchLocalModels()
    }
  })

  onBeforeRouteLeave(() => {
    if (embeddingBusy.value) {
      return window.confirm('本地嵌入模型正在下载或重建索引，离开页面将中断该操作，确定离开吗？')
    }
    if (anyUnsaved.value) {
      return window.confirm('当前有未保存的配置修改，确定离开此页面吗？')
    }
    return true
  })

  onUnmounted(() => {
    activeStreamController?.abort()
    activeStreamController = null
  })

  return {
    config,
    defaults,
    envDefaults,
    loading,
    saving,
    resetting,
    resettingSection,
    activeTab,
    llmProvider,
    llmApiKey,
    llmApiBase,
    fetchedModels,
    fetchingModels,
    embProvider,
    embApiKey,
    embApiBase,
    embFetchedModels,
    embFetchingModels,
    embLocalModels,
    embFetchingLocal,
    deletingModel,
    embeddingBusy,
    embeddingProgress,
    embeddingStageText,
    embeddingStage,
    selectedLocalCached,
    selectedLocalNeedsDownload,
    anyUnsaved,
    canReset,
    isModified,
    sectionDiffCount,
    sectionCanSave,
    sectionCanDiscard,
    sectionCanReset,
    loadConfig,
    onProviderChange,
    onEmbProviderChange,
    fetchModels,
    fetchEmbModels,
    fetchLocalModels,
    deleteLocalModel,
    saveSection,
    discardSection,
    discardAll,
    resetSection,
    resetAll,
  }
}
