import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type {
  AgentListSummary,
  AgentMetaResponse,
  AgentProfile,
  KnowledgeBase,
  McpServer,
  PromptTemplate,
} from '@/types'

const mockRouterPush = vi.fn()
const mockRouteQuery = ref<Record<string, string>>({})
const mockInvalidateAgents = vi.fn().mockResolvedValue(undefined)
const mockUpdateAgentProfile = vi.fn()
const mockPublishAgentProfile = vi.fn()
const mockCreateAgentProfile = vi.fn()
const mockCloneAgentProfile = vi.fn()
const mockDeleteAgentProfile = vi.fn().mockResolvedValue(undefined)
const mockSetDefaultAgent = vi.fn()
const mockSetAgentStatus = vi.fn()
const mockExportAgentProfile = vi.fn().mockResolvedValue({ name: '导出助手' })
const mockImportAgentProfile = vi.fn()

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockRouterPush }),
    useRoute: () => ({ path: '/agents', query: mockRouteQuery.value }),
  }
})

vi.mock('@/api/agents', () => ({
  updateAgentProfile: (...args: unknown[]) => mockUpdateAgentProfile(...args),
  publishAgentProfile: (...args: unknown[]) => mockPublishAgentProfile(...args),
  createAgentProfile: (...args: unknown[]) => mockCreateAgentProfile(...args),
  cloneAgentProfile: (...args: unknown[]) => mockCloneAgentProfile(...args),
  deleteAgentProfile: (...args: unknown[]) => mockDeleteAgentProfile(...args),
  setDefaultAgent: (...args: unknown[]) => mockSetDefaultAgent(...args),
  setAgentStatus: (...args: unknown[]) => mockSetAgentStatus(...args),
  exportAgentProfile: (...args: unknown[]) => mockExportAgentProfile(...args),
  importAgentProfile: (...args: unknown[]) => mockImportAgentProfile(...args),
  getAgentDetail: vi.fn().mockResolvedValue({
    agent: null,
    versions: [],
    metrics_7d: {
      calls: 0,
      total_tokens: 0,
      avg_latency_ms: 0,
      p95_latency_ms: 0,
      error_count: 0,
      error_rate: 0,
      daily: [],
    },
    bindings: { folder_count: 0, conversation_count: 0, eval_run_count: 0 },
  }),
  rollbackAgentVersion: vi.fn(),
  streamAgentPlayground: vi.fn(),
  resumeAgentPlayground: vi.fn(),
}))

const mockAgents = ref<AgentProfile[]>([])
const mockSummary = ref<AgentListSummary>({
  total: 2,
  active: 1,
  draft: 1,
  disabled: 0,
  hitl_enabled: 1,
  calls_7d: 18,
  tokens_7d: 4200,
})
const mockMeta = ref<AgentMetaResponse>({
  builtin_tools: [
    {
      id: 'knowledge_search',
      name: '企业知识库混合检索',
      description: '向量 + BM25 检索',
      config_key: 'enable_knowledge_search',
      globally_enabled: true,
    },
    {
      id: 'web_search',
      name: 'SearXNG 联网元搜索',
      description: '联网检索',
      config_key: 'enable_web_search',
      globally_enabled: false,
    },
  ],
  templates: [
    {
      id: 'tpl-hr',
      name: 'HR 制度助手',
      category: '人事制度',
      role_label: 'HR 顾问',
      icon: 'shield',
      color: 'emerald',
      description: '基于人事制度库回答考勤与年假问题',
      temperature: 0.2,
      max_rounds: 5,
      retrieval_mode: 'hybrid',
      top_k: 5,
      vector_weight: 0.65,
      rrf_k: 60,
      score_threshold: 0,
      use_rerank: true,
      strict_citation: true,
      tools: ['knowledge_search'],
      hitl_tools: [],
      system_prompt: '你是企业 HR 顾问',
      welcome_message: '请问有什么制度问题？',
      starter_prompts: ['年假如何计算？'],
    },
  ],
  categories: ['通用助手', '人事制度'],
  icons: ['bot', 'shield'],
  colors: ['neutral', 'emerald'],
  departments: ['研发部', '法务部'],
  default_model: 'openai/gpt-4o-mini',
  llm_provider: 'openai',
  rerank_provider: 'none',
  rerank_model: '',
  enable_mcp_tools: true,
  global_enable_hitl: true,
  workspace_hitl_enforced: false,
})
const mockKbs = ref<KnowledgeBase[]>([])
const mockMcps = ref<McpServer[]>([])
const mockPrompts = ref<PromptTemplate[]>([])

vi.mock('@/queries/agents', () => ({
  useAgentManageQuery: () => ({
    data: computed(() => ({ items: mockAgents.value, summary: mockSummary.value })),
    isLoading: ref(false),
  }),
  useAgentsMetaQuery: () => ({
    data: computed(() => mockMeta.value),
    isLoading: ref(false),
  }),
  useInvalidateAgentProfiles: () => mockInvalidateAgents,
}))

vi.mock('@/queries/documents', () => ({
  useKnowledgeBasesQuery: () => ({ data: computed(() => mockKbs.value) }),
}))

vi.mock('@/queries/mcp', () => ({
  useMcpServersQuery: () => ({ data: computed(() => mockMcps.value) }),
}))

vi.mock('@/queries/prompts', () => ({
  usePromptsQuery: () => ({ data: computed(() => mockPrompts.value), isLoading: ref(false) }),
}))

vi.mock('@/components/charts/BaseEChart.vue', () => ({
  default: { name: 'BaseEChart', props: ['option', 'height'], template: '<div />' },
}))

import AgentBuilderView from '../AgentBuilderView.vue'

function seedAgents() {
  mockAgents.value = [
    {
      id: 'ag-default',
      name: '默认企业助手',
      role_label: '全能助手',
      description: '系统默认智能体',
      icon: 'bot',
      color: 'neutral',
      category: '通用助手',
      tags: ['默认'],
      model: 'openai/gpt-4o-mini',
      temperature: 0.3,
      max_rounds: 6,
      retrieval_mode: 'hybrid',
      top_k: 5,
      rrf_k: 60,
      vector_weight: 0.65,
      score_threshold: 0,
      use_rerank: true,
      system_prompt: '你是默认助手',
      strict_citation: false,
      welcome_message: '你好！',
      starter_prompts: ['帮我总结文档'],
      kb_ids: ['kb-1'],
      mcp_ids: [],
      tools: ['knowledge_search'],
      hitl_tools: [],
      visibility: 'public',
      allowed_departments: [],
      require_hitl: false,
      status: 'active',
      current_version: 2,
      is_default: true,
      calls_7d: 18,
      tokens_7d: 4200,
      created_at: '2026-12-20T00:00:00Z',
      updated_at: '2026-12-29T00:00:00Z',
    },
    {
      id: 'ag-draft',
      name: '法务审查草稿',
      role_label: '合同合规',
      description: '草稿智能体',
      icon: 'shield',
      color: 'amber',
      category: '人事制度',
      tags: ['合规'],
      model: 'openai/gpt-4o-mini',
      temperature: 0.1,
      max_rounds: 4,
      retrieval_mode: 'hybrid',
      top_k: 8,
      rrf_k: 60,
      vector_weight: 0.7,
      score_threshold: 0.2,
      use_rerank: true,
      system_prompt: '严格审核合同风险',
      strict_citation: true,
      welcome_message: '',
      starter_prompts: [],
      kb_ids: [],
      mcp_ids: [],
      tools: ['knowledge_search'],
      hitl_tools: ['knowledge_search'],
      visibility: 'department',
      allowed_departments: ['法务部'],
      require_hitl: true,
      status: 'draft',
      current_version: 1,
      is_default: false,
      calls_7d: 0,
      tokens_7d: 0,
      created_at: '2026-12-28T00:00:00Z',
      updated_at: '2026-12-29T00:00:00Z',
    },
  ]
  mockKbs.value = [
    {
      id: 'kb-1',
      name: '规章制度',
      description: 'HR 制度',
      visibility: 'public',
      allowed_departments: [],
      chunk_size: 1000,
      chunk_overlap: 200,
      chunk_strategy: 'smart_markdown',
      custom_separator: '',
      storage_quota_mb: null,
      tags: [],
      is_archived: false,
      embedding_model: 'local/bge',
      doc_count: 10,
      ready_doc_count: 10,
      processing_doc_count: 0,
      failed_doc_count: 0,
      disabled_doc_count: 0,
      chunk_count: 50,
      vectorized_chunk_count: 50,
      vector_coverage_pct: 100,
      storage_bytes: 0,
      member_count: 0,
      bound_agent_count: 1,
      bound_api_key_count: 0,
      bound_eval_dataset_count: 0,
      index_health: 'healthy',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-20T00:00:00Z',
    },
  ]
}

describe('AgentBuilderView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    mockRouteQuery.value = {}
    seedAgents()
  })

  it('renders KPI cards and filters agents when clicking status KPI cards', async () => {
    const wrapper = mount(AgentBuilderView)
    await flushPromises()

    expect(wrapper.text()).toContain('智能体编排')
    expect(wrapper.text()).toContain('默认企业助手')
    expect(wrapper.text()).toContain('法务审查草稿')

    const draftKpi = wrapper.findAll('button').find((b) => b.text().includes('草稿与停用'))
    expect(draftKpi).toBeDefined()
    await draftKpi!.trigger('click')
    await flushPromises()

    const listText = wrapper.find('.lg\\:col-span-4').text()
    expect(listText).toContain('法务审查草稿')
    expect(listText).not.toContain('默认企业助手')
  })

  it('saves draft edits via updateAgentProfile and shows locked badge for globally disabled tools', async () => {
    mockUpdateAgentProfile.mockResolvedValue({
      ...mockAgents.value[0],
      system_prompt: '更新后的系统指令',
    })

    const wrapper = mount(AgentBuilderView)
    await flushPromises()

    const promptInput = wrapper.find('#agent-system-prompt')
    await promptInput.setValue('更新后的系统指令')
    await flushPromises()

    expect(wrapper.text()).toContain('未保存变更')

    const saveBtn = wrapper.findAll('button').find((b) => b.text().includes('保存草稿'))
    expect(saveBtn).toBeDefined()
    await saveBtn!.trigger('click')
    await flushPromises()

    expect(mockUpdateAgentProfile).toHaveBeenCalledWith(
      'ag-default',
      expect.objectContaining({ system_prompt: '更新后的系统指令' }),
    )
    expect(mockInvalidateAgents).toHaveBeenCalled()

    // Switch to Tools tab and check globally disabled lock badge
    const toolsTab = wrapper.findAll('button').find((b) => b.text().includes('工具与审批'))
    expect(toolsTab).toBeDefined()
    await toolsTab!.trigger('mousedown', { button: 0 })
    await toolsTab!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('全局已关闭')
  })

  it('switches across all 4 tabs and opens publish dialog for publishAgentProfile', async () => {
    mockPublishAgentProfile.mockResolvedValue({
      agent: { ...mockAgents.value[0], current_version: 3 },
      version: {
        id: 3,
        agent_id: 'ag-default',
        version: 3,
        status: 'published',
        author_name: 'admin',
        note: '发布测试',
        snapshot: {},
        summary: {
          model: 'openai/gpt-4o-mini',
          kb_count: 1,
          mcp_count: 0,
          tool_count: 1,
          hitl_count: 0,
        },
        created_at: '2026-12-30T00:00:00Z',
      },
    })

    const wrapper = mount(AgentBuilderView)
    await flushPromises()

    const publishTab = wrapper.findAll('button').find((b) => b.text().includes('发布与权限'))
    await publishTab!.trigger('mousedown', { button: 0 })
    await publishTab!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('agent:ag-default')
    expect(wrapper.text()).toContain('当前默认')

    const kbTab = wrapper.findAll('button').find((b) => b.text().includes('知识与检索'))
    await kbTab!.trigger('mousedown', { button: 0 })
    await kbTab!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('规章制度')

    const pubBtn = wrapper.findAll('button').find((b) => b.text().includes('保存并发布'))
    await pubBtn!.trigger('click')
    await flushPromises()

    const noteInput = document.body.querySelector(
      '#publish-note-input',
    ) as HTMLTextAreaElement | null
    expect(noteInput).toBeTruthy()
    noteInput!.value = '发布测试'
    noteInput!.dispatchEvent(new Event('input'))
    await flushPromises()

    const confirmBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('确认发布'),
    )
    expect(confirmBtn).toBeTruthy()
    confirmBtn!.click()
    await flushPromises()

    expect(mockPublishAgentProfile).toHaveBeenCalledWith(
      'ag-default',
      expect.objectContaining({ note: '发布测试' }),
    )
  })
})
