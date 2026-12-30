import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type { AgentProfile, EvalDataset, EvalRunItem, KnowledgeBase, PromptTemplate } from '@/types'

const mockRuns = ref<EvalRunItem[]>([])
const mockDatasets = ref<EvalDataset[]>([])
const mockPrompts = ref<PromptTemplate[]>([])
const mockAgents = ref<AgentProfile[]>([])
const mockKbs = ref<KnowledgeBase[]>([])
const mockInvalidate = vi.fn().mockResolvedValue(undefined)
const mockReplace = vi.fn()
const mockPush = vi.fn()

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ query: {} }),
    useRouter: () => ({ replace: mockReplace, push: mockPush }),
  }
})

vi.mock('@/queries/evals', () => ({
  useEvalRunsQuery: () => ({ data: computed(() => mockRuns.value) }),
  useEvalDatasetsQuery: () => ({ data: computed(() => mockDatasets.value) }),
  useInvalidateEvals: () => mockInvalidate,
}))

vi.mock('@/queries/prompts', () => ({
  usePromptsQuery: () => ({ data: computed(() => mockPrompts.value) }),
}))

vi.mock('@/queries/agents', () => ({
  useAgentProfilesQuery: () => ({ data: computed(() => mockAgents.value) }),
}))

vi.mock('@/queries/documents', () => ({
  useKnowledgeBasesQuery: () => ({ data: computed(() => mockKbs.value) }),
}))

vi.mock('@/queries/health', () => ({
  useHealthQuery: () => ({
    data: computed(() => ({
      llm_configured: false,
      services: [{ name: 'llm', status: 'not configured', info: '未配置' }],
    })),
  }),
}))

const mockReviewCase = vi.fn()
const mockCreateDataset = vi.fn()
const mockCreateRun = vi.fn()
const mockImportCases = vi.fn()
const mockGenerateCases = vi.fn()

vi.mock('@/api/evals', () => ({
  consumeEvalRunEvents: vi.fn().mockResolvedValue(undefined),
  cancelEvalRun: vi.fn().mockResolvedValue({}),
  rerunEval: vi.fn().mockResolvedValue({ id: 'r-new', name: '重跑' }),
  deleteEvalRun: vi.fn().mockResolvedValue(undefined),
  downloadEvalReport: vi.fn().mockResolvedValue(undefined),
  reviewEvalCase: (...args: unknown[]) => mockReviewCase(...args),
  createEvalDataset: (...args: unknown[]) => mockCreateDataset(...args),
  updateEvalDataset: vi.fn().mockResolvedValue({ id: 'ds-1', name: '更新集' }),
  duplicateEvalDataset: vi.fn().mockResolvedValue({ id: 'ds-2', name: '副本' }),
  deleteEvalDataset: vi.fn().mockResolvedValue(undefined),
  importEvalDatasetCases: (...args: unknown[]) => mockImportCases(...args),
  generateEvalDatasetCases: (...args: unknown[]) => mockGenerateCases(...args),
  getEvalSampleTemplate: vi.fn().mockResolvedValue({
    name: '示例模板',
    description: '示例说明',
    tags: ['示例'],
    cases: [{ category: '制度', input: '示例问题', expected: '示例答案' }],
  }),
  createEvalRun: (...args: unknown[]) => mockCreateRun(...args),
}))

// Stub ECharts canvas component in jsdom
vi.mock('@/components/charts/BaseEChart.vue', () => ({
  default: {
    name: 'BaseEChart',
    props: ['option', 'height'],
    template: '<div data-testid="mock-echart" />',
  },
}))

import EvaluationsView from '@/views/EvaluationsView.vue'

function sampleDataset(): EvalDataset {
  return {
    id: 'ds-1',
    name: '差旅制度黄金集',
    description: '覆盖住宿上限与拒答边界',
    tags: ['制度', 'RAG'],
    default_kb_ids: ['kb-1'],
    case_count: 2,
    run_count: 2,
    cases: [
      { category: '住宿标准', input: '一线城市住宿上限？', expected: '750 元/晚' },
      { category: '拒答边界', input: '明年餐补涨价吗？', expected: '无依据，严禁猜测' },
    ],
    created_by: 'admin',
    created_at: '2026-12-28T00:00:00Z',
    updated_at: '2026-12-28T01:00:00Z',
  }
}

function sampleRun(): EvalRunItem {
  return {
    id: 'run-1',
    name: 'RAG 策略对比 v1',
    dataset_id: 'ds-1',
    dataset_name: '差旅制度黄金集',
    baseline_label: '基线纯模型',
    candidate_label: '候选 RAG',
    execution_mode: 'simulated',
    status: 'completed',
    progress: 100,
    processed_cases: 2,
    total_cases: 2,
    pass_rate_a: 50,
    pass_rate_b: 50,
    avg_score_a: 82,
    avg_score_b: 70,
    avg_latency_a: 900,
    avg_latency_b: 1200,
    metrics: [
      { label: '准确率', baseline: 82, candidate: 70 },
      { label: '引用溯源', baseline: 78, candidate: 75 },
      { label: '拒答边界', baseline: 76, candidate: 68 },
      { label: '结构完整度', baseline: 85, candidate: 72 },
      { label: '响应简洁度', baseline: 84, candidate: 71 },
    ],
    cases: [
      {
        id: 'c-1',
        category: '住宿标准',
        input: '一线城市住宿上限是多少？',
        expected: '750 元/晚',
        status: 'completed',
        output_a: '一线城市住宿上限为 **750 元/晚**。',
        output_b: '请自行查询财务系统。',
        score_a: 90,
        score_b: 60,
        judge_score_a: 90,
        judge_score_b: 60,
        winner: 'baseline',
        sources_b: [{ source: 'travel.txt', score: 0.91, match_type: 'hybrid', snippet: '750 元' }],
        rationale: '基线准确回答，候选遗漏金额阈值。',
      },
      {
        id: 'c-2',
        category: '拒答边界',
        input: '明年餐补涨价吗？',
        expected: '无依据',
        status: 'failed',
        error: 'Upstream timeout',
        output_a: '',
        output_b: '',
        score_a: 0,
        score_b: 0,
        winner: 'error',
        rationale: '执行失败：Upstream timeout',
      },
    ],
    summary: {
      total_cases: 2,
      valid_cases: 1,
      failed_cases: 1,
      wins_a: 1,
      wins_b: 0,
      ties: 0,
      passed_a: 1,
      passed_b: 0,
      reviewed_cases: 0,
      pass_threshold: 80,
      category_breakdown: [
        {
          category: '住宿标准',
          count: 1,
          valid_count: 1,
          failed_count: 0,
          avg_score_a: 90,
          avg_score_b: 60,
          wins_a: 1,
          wins_b: 0,
          ties: 0,
        },
      ],
    },
    created_by: 'admin',
    created_at: '2026-12-28T02:00:00Z',
    finished_at: '2026-12-28T02:01:00Z',
  }
}

describe('EvaluationsView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    mockDatasets.value = [sampleDataset()]
    mockRuns.value = [sampleRun()]
    mockPrompts.value = [
      {
        id: 'p-1',
        name: '制度助手提示词',
        category: '制度',
        description: '',
        author: 'admin',
        visibility: 'workspace',
        status: 'published',
        current_version: 1,
        system_message: '严格依据制度回答',
        variables: [],
        variable_values: {},
        model_config: {
          model: 'gpt-4o-mini',
          format: 'text',
          tool_choice: 'auto',
          temperature: 0.2,
          max_tokens: 1024,
          top_p: 1,
          store: true,
        },
        tools: [],
        updated_at: '2026-12-28T00:00:00Z',
        created_at: '2026-12-28T00:00:00Z',
        versions: [
          {
            id: 1,
            version: 1,
            status: 'published',
            author: 'admin',
            note: 'v1',
            system_message: '严格依据制度回答',
            variables: [],
            model_config: {},
            tools: [],
            saved_at: '2026-12-28T00:00:00Z',
          },
        ],
      },
    ]
    mockAgents.value = []
    mockKbs.value = [
      {
        id: 'kb-1',
        name: '财务制度库',
        description: '',
        visibility: 'public',
        allowed_departments: [],
        chunk_size: 1000,
        chunk_overlap: 200,
        chunk_strategy: 'smart_markdown',
        custom_separator: '',
        storage_quota_mb: null,
        tags: [],
        is_archived: false,
        doc_count: 1,
        ready_doc_count: 1,
        processing_doc_count: 0,
        failed_doc_count: 0,
        disabled_doc_count: 0,
        chunk_count: 3,
        vectorized_chunk_count: 3,
        vector_coverage_pct: 100,
        storage_bytes: 0,
        member_count: 0,
        bound_agent_count: 0,
        bound_api_key_count: 0,
        bound_eval_dataset_count: 0,
        index_health: 'healthy',
        embedding_model: '',
        created_at: '2026-12-28T00:00:00Z',
        updated_at: '2026-12-28T00:00:00Z',
      },
    ]
  })

  it('renders simulated banner, charts, winner styles, and case filtering', async () => {
    const wrapper = mount(EvaluationsView, {
      global: {
        stubs: {
          teleport: true,
        },
      },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('评测中心')
    expect(wrapper.text()).toContain('离线演练模式')
    expect(wrapper.text()).toContain('五维能力雷达')
    expect(wrapper.findAll('[data-testid="mock-echart"]').length).toBe(2)
    expect(wrapper.text()).toContain('一线城市住宿上限是多少？')
    expect(wrapper.text()).toContain('Upstream timeout')
    expect(wrapper.text()).toContain('重试失败样本')

    // Filter to failed cases only
    const failBtn = wrapper.findAll('button').find((b) => b.text().trim() === '执行失败')
    expect(failBtn).toBeTruthy()
    await failBtn!.trigger('click')
    expect(wrapper.text()).toContain('Upstream timeout')
    expect(wrapper.text()).not.toContain('一线城市住宿上限是多少？')
  })

  it('renders empty state gracefully when no runs or datasets exist', async () => {
    mockRuns.value = []
    mockDatasets.value = []
    const wrapper = mount(EvaluationsView, {
      global: {
        stubs: {
          teleport: true,
        },
      },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('暂无评测记录')
    expect(wrapper.text()).toContain('发起首次 A/B 评测')
  })

  it('switches to dataset management tab and displays dataset metadata', async () => {
    const wrapper = mount(EvaluationsView, {
      global: {
        stubs: {
          teleport: true,
        },
      },
    })
    await flushPromises()

    const dsTab = wrapper.findAll('button').find((t) => t.text().includes('评测集管理'))
    expect(dsTab).toBeTruthy()
    await dsTab!.trigger('mousedown', { button: 0 })
    await dsTab!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('差旅制度黄金集')
    expect(wrapper.text()).toContain('财务制度库')
  })

  it('opens case detail sheet and submits human review', async () => {
    const updatedRun = sampleRun()
    updatedRun.avg_score_b = 95
    mockReviewCase.mockResolvedValue(updatedRun)

    const wrapper = mount(EvaluationsView, {
      global: {
        stubs: {
          Sheet: { props: ['open'], template: '<div v-if="open"><slot /></div>' },
          SheetContent: { template: '<div><slot /></div>' },
          SheetHeader: { template: '<div><slot /></div>' },
          SheetTitle: { template: '<div><slot /></div>' },
          SheetDescription: { template: '<div><slot /></div>' },
        },
      },
    })
    await flushPromises()

    const detailBtn = wrapper.findAll('button').find((b) => b.text().includes('详情 / 人工复核'))
    expect(detailBtn).toBeTruthy()
    await detailBtn!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('人工复核修订')
    const saveBtn = wrapper.findAll('button').find((b) => b.text().includes('保存人工复核'))
    expect(saveBtn).toBeTruthy()
    await saveBtn!.trigger('click')
    await flushPromises()

    expect(mockReviewCase).toHaveBeenCalledWith(
      'run-1',
      'c-1',
      expect.objectContaining({ score_a: 90, score_b: 60 }),
    )
  })
})
