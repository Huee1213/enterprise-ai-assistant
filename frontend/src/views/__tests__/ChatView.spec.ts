import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type { AgentProfile, CanvasArtifact, ChatMeta, KnowledgeBase, PromptTemplate } from '@/types'

const mockRouterPush = vi.fn()
const mockRouterReplace = vi.fn()
const mockRoute = { query: {} as Record<string, string>, params: {}, path: '/' }

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => mockRoute,
    useRouter: () => ({ push: mockRouterPush, replace: mockRouterReplace }),
  }
})

const mockListArtifacts = vi.fn<() => Promise<CanvasArtifact[]>>().mockResolvedValue([])
const mockAiEditArtifact = vi.fn().mockResolvedValue({
  artifact_id: 'art-1',
  action: 'polish',
  original_markdown: '旧内容段落',
  revised_markdown: '润色后的内容段落',
  revised_html: '<p>润色后的内容段落</p>',
  summary: '润色表达',
  model: 'gpt-4.1',
  usage: { prompt_tokens: 10, completion_tokens: 20, total_tokens: 30 },
  diff_lines: [
    { type: 'remove', text: '旧内容段落' },
    { type: 'add', text: '润色后的内容段落' },
  ],
  added_lines: 1,
  removed_lines: 1,
})
const mockUpdateArtifact = vi.fn().mockResolvedValue({})
const mockSaveArtifactVersion = vi.fn().mockResolvedValue({})
const mockFetchConversationContext = vi.fn().mockResolvedValue({
  conversation_id: 'conv-1',
  mode: 'agent',
  checkpoint_epoch: 0,
  runtime_config: {},
  workspace_policy: { name: '默认企业空间', hitl_enforced: false },
  global_defaults: {
    model: 'gpt-4.1',
    temperature: 0.7,
    max_tokens: 2048,
    enable_web_search: true,
    strict_citation: false,
  },
  agent: { id: 'ag-1', name: '企业通用助手', model: 'gpt-4.1', strict_citation: false },
  folder: null,
  prompt: null,
  knowledge_bases: [],
  active_attachments: [],
  canvas_artifact: null,
  summary: { summary: '当前对话摘要文本', updated_at: '2026-12-30T08:00:00Z' },
  memories: [],
  stats: {
    message_count: 2,
    total_tokens: 120,
    cost_usd_micros: 500,
    llm_calls: 1,
  },
})
const mockSwitchMessageVariantApi = vi.fn().mockResolvedValue({
  id: 2,
  role: 'assistant',
  content: '候选版本一',
  variants: [
    { content: '候选版本一', model: 'gpt-4.1' },
    { content: '候选版本二', model: 'gpt-4.1' },
  ],
  active_variant_index: 0,
  timestamp: '2026-12-30T08:00:05Z',
})
const mockUpdateMessageFeedbackApi = vi.fn().mockResolvedValue({
  id: 2,
  feedback: { rating: 'up', reasons: [], comment: '' },
})
const mockForkConversationApi = vi.fn().mockResolvedValue({
  conversation_id: 'conv-forked',
  title: '分支对话',
  forked_from_conversation_id: 'conv-1',
  message_count: 2,
  latest: '2026-12-30T08:05:00Z',
})

vi.mock('@/api/chat', () => ({
  createChatStream: vi.fn(() => new AbortController()),
  resumeChatStream: vi.fn(() => new AbortController()),
  createConversationApi: vi.fn(),
  generateTitle: vi.fn().mockResolvedValue('新标题'),
  fetchConversations: vi.fn().mockResolvedValue([]),
  fetchConversationListPayload: vi.fn().mockResolvedValue({ conversations: [], archived_count: 0 }),
  fetchConversationMessages: vi.fn().mockResolvedValue([]),
  deleteConversation: vi.fn().mockResolvedValue(undefined),
  saveConversationTitle: vi.fn().mockResolvedValue(undefined),
  updateConversationMeta: vi.fn().mockResolvedValue({}),
  bulkConversationAction: vi.fn().mockResolvedValue({ status: 'ok', affected: 0 }),
  regenerateConversationTitle: vi.fn().mockResolvedValue('新标题'),
  bulkDeleteMessages: vi.fn().mockResolvedValue(undefined),
  clearConversationMessages: vi.fn().mockResolvedValue(undefined),
  deleteMessagesFrom: vi.fn().mockResolvedValue(undefined),
  resolveMessageHitl: vi.fn().mockResolvedValue({ hitl: null }),
  forkConversationApi: (...args: unknown[]) => mockForkConversationApi(...args),
  switchMessageVariantApi: (...args: unknown[]) => mockSwitchMessageVariantApi(...args),
  updateMessageFeedbackApi: (...args: unknown[]) => mockUpdateMessageFeedbackApi(...args),
  parseChatAttachments: vi.fn(),
  deleteChatAttachment: vi.fn(),
  exportConversation: vi.fn(),
  fetchConversationContext: (...args: unknown[]) => mockFetchConversationContext(...args),
  refreshConversationSummary: vi.fn().mockResolvedValue({ summary: '更新后的摘要' }),
  createUserMemory: vi.fn(),
  updateUserMemory: vi.fn(),
  deleteUserMemory: vi.fn(),
  saveMessageToEvalApi: vi.fn(),
}))

vi.mock('@/api/artifacts', () => ({
  listArtifacts: () => mockListArtifacts(),
  createArtifact: vi.fn(),
  updateArtifact: (...args: unknown[]) => mockUpdateArtifact(...args),
  deleteArtifact: vi.fn(),
  saveArtifactVersion: (...args: unknown[]) => mockSaveArtifactVersion(...args),
  restoreArtifactVersion: vi.fn(),
  exportArtifact: vi.fn(),
  saveArtifactToKb: vi.fn(),
  diffArtifactVersions: vi.fn(),
  aiEditArtifact: (...args: unknown[]) => mockAiEditArtifact(...args),
}))

const mockAgents = ref<AgentProfile[]>([
  {
    id: 'ag-1',
    name: '企业通用助手',
    description: '测试智能体',
    role_label: '通用问答',
    icon: 'sparkles',
    color: 'slate',
    model: 'gpt-4.1',
    temperature: 0.7,
    max_tokens: 2048,
    max_rounds: 6,
    retrieval_mode: 'hybrid',
    top_k: 6,
    rrf_k: 60,
    use_rerank: false,
    system_prompt: '',
    welcome_message: '欢迎使用智能问答',
    starter_prompts: ['总结本季度重点项目'],
    kb_ids: [],
    mcp_ids: [],
    tools: [],
    hitl_tools: [],
    require_hitl: false,
    is_default: true,
    status: 'active',
    visibility: 'workspace',
    allowed_departments: [],
    created_at: '2026-12-30T00:00:00Z',
    updated_at: '2026-12-30T00:00:00Z',
  },
])

const mockMeta = ref<ChatMeta>({
  default_model: 'gpt-4.1',
  llm_provider: 'openai',
  llm_configured: true,
  enable_web_search: true,
  enable_hitl: true,
  hitl_enforced: false,
  recommended_models: [
    {
      id: 'gpt-4.1',
      display_name: 'GPT-4.1',
      provider: 'openai',
      input_price_per_m: 2,
      output_price_per_m: 8,
    },
  ],
  feedback_reasons: [{ key: 'inaccurate', label: '内容不准确' }],
  canvas_ai_actions: [{ key: 'polish', label: '润色表达', description: '提升可读性' }],
})

const mockSuggestions = ref([
  { id: 'sug-1', question: '年假如何申请？', source: '规章制度', title: '员工手册' },
])

const mockKbs = ref<KnowledgeBase[]>([])
const mockFolders = ref([])
const mockPrompts = ref<PromptTemplate[]>([])

vi.mock('@/queries/agents', () => ({
  useAgentProfilesQuery: () => ({ data: computed(() => mockAgents.value) }),
}))

vi.mock('@/queries/chat', () => ({
  useChatMetaQuery: () => ({ data: computed(() => mockMeta.value) }),
  useChatSuggestionsQuery: () => ({ data: computed(() => mockSuggestions.value) }),
  useUserMemoriesQuery: () => ({ data: computed(() => []) }),
  useInvalidateUserMemories: () => vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/queries/documents', () => ({
  useKnowledgeBasesQuery: () => ({ data: computed(() => mockKbs.value) }),
}))

vi.mock('@/queries/folders', () => ({
  useFoldersQuery: () => ({ data: computed(() => mockFolders.value) }),
  useInvalidateFolders: () => vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/queries/prompts', () => ({
  usePromptsQuery: () => ({ data: computed(() => mockPrompts.value) }),
}))

vi.mock('@/queries/evals', () => ({
  useEvalDatasetsQuery: () => ({ data: computed(() => []) }),
  useInvalidateEvals: () => vi.fn().mockResolvedValue(undefined),
}))

import ChatView from '@/views/ChatView.vue'
import { useChatStore } from '@/stores/chat'

const globalStubs = {
  CanvasTiptapEditor: {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<div class="tiptap-stub" />',
  },
  SplitterGroup: { template: '<div class="splitter-group"><slot /></div>' },
  SplitterPanel: { template: '<div class="splitter-panel"><slot /></div>' },
  SplitterResizeHandle: { template: '<div class="splitter-handle" />' },
  Tooltip: { template: '<div><slot /></div>' },
  TooltipTrigger: { template: '<div><slot /></div>' },
  TooltipContent: { template: '<div><slot /></div>' },
}

function seedConversation() {
  const chat = useChatStore()
  chat.conversations = [
    {
      id: 'conv-1',
      title: '制度问答会话',
      mode: 'agent',
      kb_ids: [],
      agent_id: 'ag-1',
      runtime_config: {},
      checkpoint_epoch: 0,
      createdAt: new Date('2026-12-30T08:00:00Z'),
      updatedAt: new Date('2026-12-30T08:01:00Z'),
      messages: [
        {
          id: 'u-1',
          backendId: 1,
          role: 'user',
          content: '年假怎么申请？',
          timestamp: new Date('2026-12-30T08:00:00Z'),
        },
        {
          id: 'a-1',
          backendId: 2,
          role: 'assistant',
          content: '请提前三天提交申请 [1]。',
          model: 'gpt-4.1',
          status: 'done',
          variants: [
            { content: '候选版本一', model: 'gpt-4.1' },
            { content: '请提前三天提交申请 [1]。', model: 'gpt-4.1' },
          ],
          active_variant_index: 1,
          sources: [
            {
              title: '员工手册',
              content: '年假需提前 3 个工作日在 OA 系统提交申请。',
              source: '规章制度',
              source_type: 'kb',
              score: 0.92,
            },
          ],
          timestamp: new Date('2026-12-30T08:00:05Z'),
        },
      ],
    },
  ]
  chat.activeConversationId = 'conv-1'
  return chat
}

describe('ChatView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    mockListArtifacts.mockResolvedValue([])
    document.body.innerHTML = ''
  })

  it('renders empty state with agent starter prompts and dynamic KB suggestions', async () => {
    const wrapper = mount(ChatView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('企业通用助手')
    expect(wrapper.text()).toContain('总结本季度重点项目')
    expect(wrapper.text()).toContain('基于已就绪知识库的推荐提问')
    expect(wrapper.text()).toContain('年假如何申请？')
  })

  it('renders inline citations, opens citation sheet on click, and exposes turn action bar', async () => {
    seedConversation()
    const wrapper = mount(ChatView, { global: { stubs: globalStubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('2 / 2')
    expect(wrapper.find('button[aria-label="赞同回答"]').exists()).toBe(true)
    expect(wrapper.find('button[aria-label="反馈问题"]').exists()).toBe(true)
    expect(wrapper.find('button[aria-label="从此分支新对话"]').exists()).toBe(true)
    expect(wrapper.find('button[aria-label="沉淀为评测用例"]').exists()).toBe(true)

    const citationBadge = wrapper.find('[data-citation-index="1"]')
    expect(citationBadge.exists()).toBe(true)
    await citationBadge.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('员工手册')
    expect(document.body.textContent).toContain('年假需提前 3 个工作日在 OA 系统提交申请。')

    await wrapper.find('button[aria-label="上一个候选版本"]').trigger('click')
    await flushPromises()
    expect(mockSwitchMessageVariantApi).toHaveBeenCalledWith('conv-1', 2, 0)

    await wrapper.find('button[aria-label="赞同回答"]').trigger('click')
    await flushPromises()
    expect(mockUpdateMessageFeedbackApi).toHaveBeenCalledWith(2, { rating: 'up' })
  })

  it('opens in-conversation search bar, counts hits, and highlights matches', async () => {
    seedConversation()
    const wrapper = mount(ChatView, { global: { stubs: globalStubs } })
    await flushPromises()

    await wrapper.find('button[aria-label="搜索对话内消息"]').trigger('click')
    await flushPromises()

    const searchInput = wrapper.find('input[placeholder*="在当前对话中查找关键词"]')
    expect(searchInput.exists()).toBe(true)
    await searchInput.setValue('提前三天')
    await flushPromises()

    expect(wrapper.text()).toContain('1/1')
    expect(wrapper.find('mark[data-search-hit]').exists()).toBe(true)
  })

  it('opens context drawer when clicking 上下文 button', async () => {
    seedConversation()
    const wrapper = mount(ChatView, { global: { stubs: globalStubs } })
    await flushPromises()

    const ctxBtn = wrapper.findAll('button').find((b) => b.text().includes('上下文'))
    expect(ctxBtn).toBeDefined()
    await ctxBtn!.trigger('click')
    await flushPromises()

    expect(mockFetchConversationContext).toHaveBeenCalledWith('conv-1')
    expect(document.body.textContent).toContain('会话参数、上下文与记忆')
    expect(document.body.textContent).toContain('默认企业空间')
  })

  it('toggles canvas panel, loads artifact, and runs AI edit diff preview', async () => {
    mockListArtifacts.mockResolvedValue([
      {
        id: 'art-1',
        conversation_id: 'conv-1',
        title: '季度方案文档',
        content_html: '<p>旧内容段落</p>',
        content_markdown: '旧内容段落',
        active_version: 1,
        versions: [
          {
            id: 1,
            version: 1,
            label: '初始版本',
            author: 'admin',
            content_html: '<p>旧内容段落</p>',
            content_markdown: '旧内容段落',
            created_at: '2026-12-30T08:00:00Z',
          },
        ],
        created_at: '2026-12-30T08:00:00Z',
        updated_at: '2026-12-30T08:00:00Z',
      },
    ])
    seedConversation()
    const wrapper = mount(ChatView, { global: { stubs: globalStubs } })
    await flushPromises()

    const canvasBtn = wrapper.findAll('button').find((b) => b.text().includes('文档画布'))
    expect(canvasBtn).toBeDefined()
    await canvasBtn!.trigger('click')
    await flushPromises()

    expect(mockListArtifacts).toHaveBeenCalled()
    expect(wrapper.text()).toContain('AI 改写')

    const aiBtn = wrapper.findAll('button').find((b) => b.text().includes('AI 改写'))
    expect(aiBtn).toBeDefined()
    await aiBtn!.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('AI 辅助改写与 Diff 预览')

    const polishBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      (b.textContent || '').includes('润色表达'),
    )
    expect(polishBtn).toBeTruthy()
    polishBtn!.click()
    await flushPromises()

    expect(mockAiEditArtifact).toHaveBeenCalledWith('art-1', {
      action: 'polish',
      instruction: '',
      content_html: '<p>旧内容段落</p>',
    })
    expect(document.body.textContent).toContain('行级差异（Unified Diff）')
    expect(document.body.textContent).toContain('润色后的内容段落')
  })
})
