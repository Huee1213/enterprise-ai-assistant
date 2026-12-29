import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type {
  AuditLogDetailResponse,
  AuditLogsPageResponse,
  EvalDataset,
  TelemetryMetaResponse,
  TraceDetailResponse,
  TracesPageResponse,
} from '@/types'

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

const mockRouterPush = vi.fn()
const mockRouterReplace = vi.fn()
const mockRouteQuery = ref<Record<string, string>>({})

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockRouterPush, replace: mockRouterReplace }),
    useRoute: () => ({ path: '/logs', query: mockRouteQuery.value }),
  }
})

const mockMetaRef = ref<TelemetryMetaResponse>({
  models: ['gpt-4o-mini', 'deepseek-chat'],
  modes: [
    { key: 'agent', label: 'Agent 智能体' },
    { key: 'openai', label: 'OpenAI 兼容接口' },
  ],
  audit_categories: [
    { key: 'api_keys', label: 'API 密钥治理' },
    { key: 'config', label: '系统与空间配置' },
  ],
  resource_types: ['api_key', 'system_config'],
  slow_threshold_ms: 3000,
})

const mockTracesPageRef = ref<TracesPageResponse>({
  total: 2,
  page: 1,
  page_size: 20,
  items: [
    {
      id: 'tr-101',
      raw_id: 101,
      timestamp: '2026-12-29T08:00:00Z',
      username: 'admin',
      conversation_id: 'conv-1',
      request_id: 'req-abc-101',
      mode: 'agent',
      provider: 'openai',
      model: 'gpt-4o-mini',
      status: 'ok',
      prompt_tokens: 200,
      completion_tokens: 100,
      total_tokens: 300,
      cost_usd: 0.0001,
      ttft_ms: 150,
      latency_ms: 4200,
      tool_calls_count: 1,
      span_count: 2,
      query_preview: '差旅住宿标准是多少？',
      response_preview: '一线城市最高 600 元/晚。',
      error_message: '',
      trace_detail: {},
    },
    {
      id: 'tr-102',
      raw_id: 102,
      timestamp: '2026-12-29T07:00:00Z',
      username: 'alice',
      api_key_id: 'k-1',
      api_key_name: 'OA 机器人',
      api_key_prefix: 'sk-ent-1234',
      request_id: 'req-xyz-102',
      mode: 'openai',
      provider: 'deepseek',
      model: 'deepseek-chat',
      status: 'error',
      prompt_tokens: 500,
      completion_tokens: 0,
      total_tokens: 500,
      cost_usd: 0.0002,
      ttft_ms: 0,
      latency_ms: 900,
      tool_calls_count: 0,
      span_count: 1,
      query_preview: '接口超时排查',
      response_preview: '',
      error_message: 'Timeout',
      trace_detail: {},
    },
  ],
  stats: {
    total: 2,
    ok_count: 1,
    error_count: 1,
    interrupted_count: 0,
    slow_count: 1,
    api_key_count: 1,
    success_rate: 50,
    avg_latency_ms: 2550,
    p95_latency_ms: 4200,
    total_tokens: 800,
    total_cost_usd: 0.0003,
  },
})

const mockTraceDetailRef = ref<TraceDetailResponse>({
  trace: {
    ...mockTracesPageRef.value.items[0]!,
    spans: [
      {
        step: 1,
        action: 'tool_execution',
        name: 'kb_search',
        source: 'builtin',
        input: '{"query":"差旅标准"}',
        output: '命中《2026差旅规范.pdf》',
        start_ms: 10,
        duration_ms: 350,
        meta: '命中 2 条切片',
      },
      {
        step: 2,
        action: 'llm_response',
        name: 'gpt-4o-mini 生成响应',
        source: 'llm',
        input: '总结住宿标准',
        output: '一线城市 600 元/晚',
        start_ms: 360,
        duration_ms: 3840,
        meta: '300 tok',
      },
    ],
    sources: [
      {
        source: '2026差旅规范.pdf',
        kb_name: '财务库',
        chunk_index: 1,
        score: 0.91,
        content: '一线城市住宿上限 600 元',
      },
    ],
  },
  prompt_name: '默认问答提示词',
  conversation_title: '差旅咨询',
  related_traces: [],
  correlated_audits: [
    {
      id: 1,
      username: 'admin',
      action: 'apikey.revoke',
      action_label: '吊销 API 密钥',
      category: 'api_keys',
      category_label: 'API 密钥治理',
      risk: 'high',
      resource_type: 'api_key',
      resource_id: 'k-1',
      detail: { reason: '测试' },
      ip_address: '10.0.0.12',
      request_id: 'req-abc-101',
      created_at: '2026-12-29T08:00:00Z',
    },
  ],
})

const mockAuditPageRef = ref<AuditLogsPageResponse>({
  total: 1,
  page: 1,
  page_size: 20,
  items: [
    {
      id: 1,
      username: 'admin',
      action: 'apikey.revoke',
      action_label: '吊销 API 密钥',
      category: 'api_keys',
      category_label: 'API 密钥治理',
      risk: 'high',
      resource_type: 'api_key',
      resource_id: 'k-1',
      detail: { reason: '安全轮换' },
      ip_address: '10.0.0.12',
      request_id: 'req-abc-101',
      created_at: '2026-12-29T08:00:00Z',
    },
  ],
  stats: {
    total: 1,
    high_risk: 1,
    medium_risk: 0,
    low_risk: 0,
    unique_users: 1,
    unique_ips: 1,
    by_category: { api_keys: 1 },
  },
})

const mockAuditDetailRef = ref<AuditLogDetailResponse>({
  log: mockAuditPageRef.value.items[0]!,
  correlated_audits: [],
  correlated_traces: [mockTracesPageRef.value.items[0]!],
})

const mockDatasetsRef = ref<EvalDataset[]>([
  {
    id: 'ds-1',
    name: '线上回归集',
    description: '默认回归集',
    case_count: 3,
    cases: [],
    created_by: 'admin',
    created_at: '2026-12-20T00:00:00Z',
    updated_at: '2026-12-20T00:00:00Z',
  },
])

const mockInvalidate = vi.fn().mockResolvedValue(undefined)
const mockInvalidateEvals = vi.fn().mockResolvedValue(undefined)
const mockLastTraceParams = ref<Record<string, unknown>>({})

vi.mock('@/queries/audit', () => ({
  useTelemetryMetaQuery: () => ({ data: mockMetaRef, isLoading: computed(() => false) }),
  useTracesQuery: (params: { value: Record<string, unknown> }) => {
    mockLastTraceParams.value = params.value
    return { data: mockTracesPageRef, isLoading: computed(() => false) }
  },
  useTraceDetailQuery: () => ({ data: mockTraceDetailRef, isLoading: computed(() => false) }),
  useAuditLogsQuery: () => ({ data: mockAuditPageRef, isLoading: computed(() => false) }),
  useAuditLogDetailQuery: () => ({ data: mockAuditDetailRef, isLoading: computed(() => false) }),
  useInvalidateTelemetry: () => mockInvalidate,
}))

vi.mock('@/queries/evals', () => ({
  useEvalDatasetsQuery: () => ({ data: mockDatasetsRef, isLoading: computed(() => false) }),
  useInvalidateEvals: () => mockInvalidateEvals,
}))

const mockConvertTraceToEvalCase = vi.fn().mockResolvedValue({
  dataset_id: 'ds-1',
  dataset_name: '线上回归集',
  case: { id: 'c-1', category: '线上回归', input: 'q', expected: 'a' },
  case_count: 4,
  created_dataset: false,
})
const mockConsumeTelemetryEvents = vi.fn().mockImplementation(async (onEvent) => {
  onEvent({ event: 'connected', data: { channel: 'telemetry:events' } })
})

vi.mock('@/api/audit', () => ({
  consumeTelemetryEvents: (...args: unknown[]) => mockConsumeTelemetryEvents(...args),
  exportTracesFile: vi
    .fn()
    .mockResolvedValue({ blob: new Blob(['id\n1']), filename: 'traces.csv' }),
  exportAuditLogsFile: vi
    .fn()
    .mockResolvedValue({ blob: new Blob(['id\n1']), filename: 'audits.csv' }),
  convertTraceToEvalCase: (...args: unknown[]) => mockConvertTraceToEvalCase(...args),
  cleanupTelemetryLogs: vi.fn().mockResolvedValue({
    target: 'traces',
    older_than_days: 90,
    cutoff: '2026-09-30T00:00:00Z',
    deleted_traces: 0,
    deleted_audits: 0,
  }),
}))

import { useAuthStore } from '@/stores/auth'
import LogsTraceView from '../LogsTraceView.vue'

describe('LogsTraceView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    document.body.innerHTML = ''
    mockRouteQuery.value = {}
    mockRouterReplace.mockClear()
    mockInvalidate.mockClear()
    mockInvalidateEvals.mockClear()
    mockConvertTraceToEvalCase.mockClear()
    mockConsumeTelemetryEvents.mockClear()
  })

  function mountWithRole(role: 'super_admin' | 'admin', permissions: string[] = ['audit.view']) {
    const auth = useAuthStore()
    auth.user = {
      id: 'u-1',
      username: 'tester',
      display_name: '测试员',
      role,
      permissions,
      department: '研发',
      is_active: true,
      created_at: '2026-12-01T00:00:00Z',
    }
    return mount(LogsTraceView)
  }

  it('renders traces KPI cards, API key badge, slow latency, SSE toggle, and super-admin cleanup button', async () => {
    const wrapper = mountWithRole('super_admin')
    await flushPromises()

    expect(wrapper.text()).toContain('日志与追踪')
    expect(wrapper.text()).toContain('差旅住宿标准是多少？')
    expect(wrapper.text()).toContain('OA 机器人')
    expect(wrapper.text()).toContain('4200 ms')
    expect(wrapper.text()).toContain('清理历史日志')
    expect(mockConsumeTelemetryEvents).toHaveBeenCalledTimes(1)

    // Toggle live SSE pause/resume
    const liveBtn = wrapper.find('button[aria-label="暂停实时监听"]')
    expect(liveBtn.exists()).toBe(true)
    await liveBtn.trigger('click')
    expect(wrapper.text()).toContain('已暂停')

    // Click error KPI card to toggle filter
    const errCard = wrapper.findAll('button').find((b) => b.text().includes('异常失败'))
    expect(errCard).toBeDefined()
    await errCard!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('重置筛选')
  })

  it('hides cleanup button for non-super-admin users', async () => {
    const wrapper = mountWithRole('admin', ['audit.view'])
    await flushPromises()

    expect(wrapper.text()).not.toContain('清理历史日志')
  })

  it('opens TraceDetailSheet, expands span tool input/output, and submits TraceToEvalDialog', async () => {
    const wrapper = mountWithRole('super_admin')
    await flushPromises()

    const firstRow = wrapper.find('tbody tr')
    await firstRow.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('kb_search')
    expect(document.body.textContent).toContain('一线城市最高 600 元/晚。')

    // Click span button to expand input/output
    const spanBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('kb_search'),
    )
    expect(spanBtn).toBeDefined()
    spanBtn!.click()
    await flushPromises()
    expect(document.body.textContent).toContain('命中《2026差旅规范.pdf》')

    // Open TraceToEvalDialog and submit
    const evalBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('转入评测集'),
    )
    expect(evalBtn).toBeDefined()
    evalBtn!.click()
    await flushPromises()

    expect(document.body.textContent).toContain('转入评测集作为回归用例')
    const saveBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('保存用例'),
    )
    expect(saveBtn).toBeDefined()
    saveBtn!.click()
    await flushPromises()

    expect(mockConvertTraceToEvalCase).toHaveBeenCalledTimes(1)
    expect(mockInvalidateEvals).toHaveBeenCalled()
  })

  it('renders Audit Logs tab with risk badges and opens AuditDetailSheet with correlated traces', async () => {
    mockRouteQuery.value = { tab: 'audit' }
    const wrapper = mountWithRole('admin', ['audit.view'])
    await flushPromises()

    expect(wrapper.text()).toContain('高危')
    expect(wrapper.text()).toContain('吊销 API 密钥')
    expect(wrapper.text()).toContain('API 密钥治理')

    const auditRow = wrapper.find('tbody tr')
    await auditRow.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('安全轮换')
    expect(document.body.textContent).toContain('同请求关联 LLM 追踪')
    expect(document.body.textContent).toContain('差旅住宿标准是多少？')
  })
})
