import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type { PromptsMeta, PromptTemplate } from '@/types'

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

const mockRouterPush = vi.fn()
const mockRouteParams = ref<{ id: string }>({ id: 'p-1' })
const mockGetPrompt = vi.fn()
const mockUpdatePrompt = vi.fn()
const mockPublishPrompt = vi.fn()
const mockOptimizePrompt = vi.fn()
const mockInvalidatePrompts = vi.fn().mockResolvedValue(undefined)

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockRouterPush }),
    useRoute: () => ({ params: mockRouteParams.value, query: {} }),
  }
})

vi.mock('@/api/prompts', () => ({
  clonePrompt: vi.fn(),
  exportPrompt: vi.fn(),
  getPrompt: (...args: unknown[]) => mockGetPrompt(...args),
  getPromptDetail: vi.fn().mockResolvedValue({
    prompt: null,
    versions: [],
    bound_agents: [],
    recent_eval_runs: [],
    metrics_7d: {
      calls_7d: 0,
      tokens_7d: 0,
      errors_7d: 0,
      avg_latency_ms: 0,
      p95_latency_ms: 0,
      cost_usd_7d: 0,
      daily: [],
    },
  }),
  getPromptDiff: vi.fn(),
  optimizePrompt: (...args: unknown[]) => mockOptimizePrompt(...args),
  publishPrompt: (...args: unknown[]) => mockPublishPrompt(...args),
  renderPromptPreview: vi.fn(),
  rollbackPromptVersion: vi.fn(),
  savePromptToEval: vi.fn(),
  streamPromptCompare: vi.fn(),
  streamPromptPlayground: vi.fn(),
  updatePrompt: (...args: unknown[]) => mockUpdatePrompt(...args),
  updatePromptStatus: vi.fn(),
}))

const mockMeta = ref<PromptsMeta>({
  default_model: 'gpt-4.1',
  llm_provider: 'openai',
  llm_configured: true,
  can_manage_shared: true,
  recommended_models: [
    {
      id: 'gpt-4.1',
      display_name: 'GPT-4.1',
      provider: 'openai',
      input_price_per_m: 2,
      output_price_per_m: 8,
      is_default: true,
    },
  ],
  categories: ['通用写作'],
  departments: [],
  starter_templates: [],
  optimize_goals: [
    { key: 'guardrails', label: '事实性护栏', description: '禁止臆测' },
    { key: 'rag_citation', label: '引用溯源', description: '标注出处' },
  ],
})

vi.mock('@/queries/prompts', () => ({
  usePromptsMetaQuery: () => ({ data: computed(() => mockMeta.value) }),
  useInvalidatePrompts: () => mockInvalidatePrompts,
}))

vi.mock('@/queries/documents', () => ({
  useKnowledgeBasesQuery: () => ({ data: computed(() => []) }),
}))

vi.mock('@/queries/evals', () => ({
  useEvalDatasetsQuery: () => ({ data: computed(() => []) }),
  useInvalidateEvals: () => vi.fn(),
}))

// Stub CodeMirror for jsdom reliability
vi.mock('@/components/editors/PromptCodeMirror.vue', () => ({
  default: {
    name: 'PromptCodeMirror',
    props: ['modelValue', 'variables', 'placeholder', 'readonly', 'minHeight'],
    emits: ['update:modelValue'],
    methods: { insertText() {} },
    template:
      '<textarea data-testid="cm-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
}))

vi.mock('@/components/charts/BaseEChart.vue', () => ({
  default: { name: 'BaseEChart', template: '<div data-testid="echart-stub" />' },
}))

import PromptStudioView from '@/views/PromptStudioView.vue'

function makePrompt(overrides: Partial<PromptTemplate> = {}): PromptTemplate {
  return {
    id: 'p-1',
    name: '合同审查工作室',
    category: '法务审核',
    description: 'desc',
    author: 'admin',
    visibility: 'workspace',
    status: 'published',
    current_version: 1,
    system_message: '请审查 {{contract_type}}',
    user_template: '输入：{{input}}',
    variables: ['contract_type', 'input'],
    variable_schema: [
      {
        name: 'contract_type',
        label: '合同类型',
        type: 'string',
        required: true,
        default: 'SaaS',
        description: '',
        options: [],
      },
    ],
    variable_values: { contract_type: 'SaaS' },
    model_config: {
      model: 'gpt-4.1',
      format: 'text',
      tool_choice: 'auto',
      temperature: 0.3,
      max_tokens: 2048,
      top_p: 1,
      store: true,
    },
    tools: [],
    updated_at: '2026-12-30T00:00:00Z',
    created_at: '2026-12-30T00:00:00Z',
    versions: [
      {
        id: 1,
        version: 1,
        status: 'published',
        author: 'admin',
        note: 'v1',
        system_message: '请审查 {{contract_type}}',
        variables: ['contract_type'],
        model_config: { model: 'gpt-4.1' },
        tools: [],
        saved_at: '2026-12-30T00:00:00Z',
      },
    ],
    can_edit: true,
    ...overrides,
  }
}

describe('PromptStudioView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    mockRouteParams.value = { id: 'p-1' }
    mockGetPrompt.mockResolvedValue(makePrompt())
  })

  it('loads prompt into 3-tab editor and switches between sandbox modes', async () => {
    const wrapper = mount(PromptStudioView)
    await flushPromises()

    expect(wrapper.text()).toContain('合同审查工作室')
    expect(wrapper.text()).toContain('提示词编辑')
    expect(wrapper.text()).toContain('变量与预览')
    expect(wrapper.text()).toContain('模型与上下文')

    // Switch sandbox mode to versions A/B
    const verBtn = wrapper.findAll('button').find((b) => b.text().includes('版本 A/B'))
    expect(verBtn).toBeTruthy()
    await verBtn!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('基线版本 A')
    expect(wrapper.text()).toContain('候选版本 B')

    // Switch to single model mode
    const singleBtn = wrapper.findAll('button').find((b) => b.text().includes('单模型调试'))
    await singleBtn!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('多轮上下文')
  })

  it('shows read-only banner and clone CTA when user cannot edit shared prompt', async () => {
    mockGetPrompt.mockResolvedValue(makePrompt({ can_edit: false, can_delete: false }))
    const wrapper = mount(PromptStudioView)
    await flushPromises()

    expect(wrapper.text()).toContain('当前为只读共享模板')
    expect(wrapper.text()).toContain('克隆为我的私有模板')
  })

  it('opens optimize sheet and applies optimized prompt to editor', async () => {
    mockOptimizePrompt.mockResolvedValue({
      prompt_id: 'p-1',
      goal: 'guardrails',
      suggestions: ['补充事实性护栏'],
      diff_preview: '+ 严禁编造',
      diff_lines: [{ type: 'add', text: '严禁编造未出现的条款' }],
      added_lines: 1,
      removed_lines: 0,
      estimated_token_delta: 12,
      optimized_system_message: '请审查 {{contract_type}}\n严禁编造未出现的条款',
    })

    const wrapper = mount(PromptStudioView)
    await flushPromises()

    const optBtn = wrapper.findAll('button').find((b) => b.text().includes('智能优化'))
    expect(optBtn).toBeTruthy()
    await optBtn!.trigger('click')
    await flushPromises()

    expect(mockOptimizePrompt).toHaveBeenCalled()
    expect(document.body.textContent).toContain('补充事实性护栏')

    const applyBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('一键应用到编辑器'),
    )
    expect(applyBtn).toBeTruthy()
    applyBtn!.click()
    await flushPromises()

    const editors = wrapper.findAll('[data-testid="cm-stub"]')
    expect((editors[0]!.element as HTMLTextAreaElement).value).toContain('严禁编造未出现的条款')
  })
})
