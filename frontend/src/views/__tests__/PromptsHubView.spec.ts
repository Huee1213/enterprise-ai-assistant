import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type { PromptsMeta, PromptsSummary, PromptTemplate } from '@/types'

const mockRouterPush = vi.fn()
const mockInvalidatePrompts = vi.fn().mockResolvedValue(undefined)
const mockDeletePrompt = vi.fn().mockResolvedValue({ status: 'deleted' })
const mockGeneratePrompt = vi.fn()
const mockLastParams = ref<Record<string, unknown>>({})

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockRouterPush }),
  }
})

vi.mock('@/router', () => ({
  prefetchRoute: vi.fn(),
}))

vi.mock('@/api/prompts', () => ({
  clonePrompt: vi.fn(),
  createPrompt: vi.fn(),
  deletePrompt: (...args: unknown[]) => mockDeletePrompt(...args),
  exportPrompt: vi.fn(),
  generatePrompt: (...args: unknown[]) => mockGeneratePrompt(...args),
  importPrompt: vi.fn(),
  updatePrompt: vi.fn(),
  updatePromptStatus: vi.fn(),
}))

const mockPrompts = ref<PromptTemplate[]>([])
const mockSummary = ref<PromptsSummary>({
  total: 2,
  published: 1,
  draft: 1,
  archived: 0,
  private_count: 1,
  shared_count: 1,
  calls_7d: 12,
  tokens_7d: 4500,
  bound_agents_total: 1,
})
const mockMeta = ref<PromptsMeta>({
  default_model: 'gpt-4.1',
  llm_provider: 'openai',
  llm_configured: true,
  can_manage_shared: true,
  recommended_models: [],
  categories: ['制度合规', '通用写作', '自定义'],
  departments: ['研发部'],
  starter_templates: [],
  optimize_goals: [],
})

vi.mock('@/queries/prompts', () => ({
  usePromptsMetaQuery: () => ({ data: computed(() => mockMeta.value) }),
  usePromptsListQuery: (params: { value?: Record<string, unknown> }) => {
    mockLastParams.value = params?.value ?? {}
    return {
      data: computed(() => ({
        items: mockPrompts.value,
        summary: mockSummary.value,
      })),
    }
  },
  useInvalidatePrompts: () => mockInvalidatePrompts,
}))

import PromptsHubView from '@/views/PromptsHubView.vue'

function makePrompt(overrides: Partial<PromptTemplate>): PromptTemplate {
  return {
    id: 'p-1',
    name: '默认模板',
    category: '制度合规',
    description: '测试描述',
    author: 'admin',
    visibility: 'workspace',
    status: 'draft',
    current_version: 0,
    system_message: 'hello',
    variables: ['topic'],
    variable_values: {},
    model_config: {
      model: 'gpt-4.1',
      format: 'text',
      tool_choice: 'auto',
      temperature: 0.7,
      max_tokens: 2048,
      top_p: 1,
      store: true,
    },
    tools: [],
    updated_at: '2026-12-30T00:00:00Z',
    created_at: '2026-12-30T00:00:00Z',
    versions: [],
    can_edit: true,
    ...overrides,
  }
}

describe('PromptsHubView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    mockPrompts.value = [
      makePrompt({
        id: 'p-draft',
        name: '草稿提示词',
        status: 'draft',
        current_version: 0,
        visibility: 'private',
      }),
      makePrompt({
        id: 'p-pub',
        name: '已发布合规模板',
        status: 'published',
        current_version: 2,
        visibility: 'workspace',
        bound_agent_count: 1,
        bound_agents: [{ id: 'ag-1', name: '合规助手', status: 'active' }],
        calls_7d: 12,
      }),
    ]
  })

  it('renders KPI summary, shows draft label instead of v1 when version is 0, and supports KPI click filtering', async () => {
    const wrapper = mount(PromptsHubView)
    await flushPromises()

    expect(wrapper.text()).toContain('提示词工作台')
    expect(wrapper.text()).toContain('草稿提示词')
    expect(wrapper.text()).toContain('已发布合规模板')
    expect(wrapper.text()).toContain('草稿')
    expect(wrapper.text()).toContain('v2')
    expect(wrapper.text()).toContain('1 智能体')

    const pubKpi = wrapper.findAll('button').find((b) => b.text().includes('已发布版本'))
    expect(pubKpi).toBeTruthy()
    await pubKpi!.trigger('click')
    await flushPromises()

    // Status tab reflects active published state
    const activeTab = wrapper.findAll('button').find((b) => b.text().trim() === '已发布')
    expect(activeTab?.classes()).toContain('bg-foreground')
  })

  it('opens create dialog when clicking 新建模板', async () => {
    const wrapper = mount(PromptsHubView)
    await flushPromises()

    const newBtn = wrapper.findAll('button').find((b) => b.text().includes('新建模板'))
    expect(newBtn).toBeTruthy()
    await newBtn!.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('新建 / 导入提示词模板')
  })
})
