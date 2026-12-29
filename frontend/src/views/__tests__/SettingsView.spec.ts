import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import type { AgentConfigResponse, ConfigAuditItem, HealthStatus, WorkspacesPayload } from '@/types'

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

const mockRouteQuery = ref<Record<string, string>>({})
const mockRouterReplace = vi.fn((arg: { query?: Record<string, string> }) => {
  if (arg.query) {
    mockRouteQuery.value = { ...arg.query }
  }
})
const mockRouterPush = vi.fn()

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ query: mockRouteQuery.value, path: '/settings' }),
    useRouter: () => ({ replace: mockRouterReplace, push: mockRouterPush }),
  }
})

const mockWorkspacesPayload = ref<WorkspacesPayload>({
  active_workspace_id: 'ws-default',
  items: [
    {
      id: 'ws-default',
      name: '默认企业空间',
      slug: 'default',
      monthly_token_quota: 68_000_000,
      sso_conflict_enabled: true,
      fernet_mask_enabled: true,
      hitl_enforced: true,
      is_default: true,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  ],
  quota: {
    used_tokens_30d: 12_000_000,
    monthly_token_quota: 68_000_000,
    percent: 18,
  },
})

const mockConfigPayload = ref<AgentConfigResponse>({
  config: {
    llm_provider: 'openai',
    llm_model: 'gpt-4o-mini',
    llm_api_base: 'https://api.openai.com/v1',
    llm_api_key: 'sk-••••1234',
    llm_temperature: 0.2,
    llm_max_tokens: 4096,
    embedding_provider: 'openai',
    embedding_model: 'text-embedding-3-small',
    embedding_api_base: '',
    embedding_api_key: '',
    embedding_download_provider: 'https://hf-mirror.com',
    retrieval_mode: 'hybrid',
    top_k: 5,
    score_threshold: 0,
    rrf_vector_weight: 1.0,
    rrf_keyword_weight: 1.0,
    rerank_provider: 'none',
    rerank_model: '',
    rerank_api_base: '',
    rerank_api_key: '',
    rerank_top_n: 20,
    chunk_size: 1000,
    chunk_overlap: 200,
    system_prompt: '你是企业 AI 助手。',
    max_tool_rounds: 5,
    enable_knowledge_search: true,
    enable_web_search: true,
    enable_summarize: true,
    enable_time_tool: true,
    enable_mcp_tools: true,
    enable_checkpointer: true,
    enable_hitl: false,
  },
  defaults: {
    llm_provider: 'openai',
    llm_model: 'gpt-4o-mini',
    llm_temperature: 0.1,
    llm_max_tokens: 4096,
  },
  sections: {
    llm: [
      'llm_provider',
      'llm_model',
      'llm_api_base',
      'llm_api_key',
      'llm_temperature',
      'llm_max_tokens',
    ],
    embed: [
      'embedding_provider',
      'embedding_model',
      'embedding_api_base',
      'embedding_api_key',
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
      'enable_knowledge_search',
      'enable_web_search',
      'enable_summarize',
      'enable_time_tool',
      'enable_mcp_tools',
      'enable_checkpointer',
      'enable_hitl',
      'max_tool_rounds',
    ],
  },
  overridden_keys: ['llm_temperature'],
  updated_at: '2026-12-28T10:00:00Z',
  runtime_info: {
    app_version: '2.5.0',
    environment: 'testing',
    database_engine: 'sqlite',
    redis_mode: 'in-memory',
    taskiq_mode: 'in-memory',
    storage_backend: 'local',
    max_upload_size_mb: 100,
    max_avatar_size_mb: 5,
    access_token_expire_minutes: 30,
    refresh_token_expire_days: 7,
    encryption_key_dedicated: false,
    fernet_encryption_active: true,
    searxng_url: 'http://searxng:8080',
    hf_endpoint: 'https://hf-mirror.com',
    otel_enabled: false,
    otel_service_name: 'enterprise-ai-assistant',
    langsmith_tracing: false,
  },
})

const mockHealth = ref<HealthStatus>({
  status: 'healthy',
  version: '2.5.0',
  server_time: '2026-12-28 17:00:00',
  uptime_seconds: 3661,
  services: [
    { name: 'PostgreSQL / pgvector', status: 'connected', info: 'PostgreSQL + pgvector 0.8.0' },
    { name: 'Valkey / Redis', status: 'connected', info: 'connected' },
  ],
  db_connected: true,
  redis_connected: true,
  worker_alive: true,
  llm_configured: true,
  embedding_ready: true,
})

const mockAuditItems = ref<ConfigAuditItem[]>([
  {
    id: 1,
    username: 'admin',
    action: 'agent_config.update',
    resource_type: 'system_config',
    resource_id: '',
    detail: { keys: ['llm_temperature'] },
    ip_address: '127.0.0.1',
    created_at: new Date().toISOString(),
  },
])

const mockAgentConfigQuerySpy = vi.fn()
const mockLocalModelsQuerySpy = vi.fn()
const mockAuditQuerySpy = vi.fn()
const mockRefreshSeconds = ref(30)

vi.mock('@/queries/workspaces', () => ({
  useWorkspacesQuery: () => ({
    data: computed(() => mockWorkspacesPayload.value),
  }),
  useInvalidateWorkspaces: () => vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/queries/agentConfig', () => ({
  useAgentConfigQuery: (enabled: unknown) => {
    const val =
      typeof enabled === 'object' && enabled && 'value' in enabled
        ? Boolean((enabled as { value: unknown }).value)
        : Boolean(enabled)
    if (val) mockAgentConfigQuerySpy()
    return {
      data: computed(() => (val ? mockConfigPayload.value : undefined)),
    }
  },
  useLocalEmbeddingModelsQuery: (enabled: unknown) => {
    const val =
      typeof enabled === 'object' && enabled && 'value' in enabled
        ? Boolean((enabled as { value: unknown }).value)
        : Boolean(enabled)
    if (val) mockLocalModelsQuerySpy()
    return {
      data: computed(() => []),
      isPending: computed(() => false),
    }
  },
  useConfigAuditQuery: (enabled: unknown) => {
    const val =
      typeof enabled === 'object' && enabled && 'value' in enabled
        ? Boolean((enabled as { value: unknown }).value)
        : Boolean(enabled)
    if (val) mockAuditQuerySpy()
    return {
      data: computed(() => (val ? mockAuditItems.value : [])),
      refetch: vi.fn().mockResolvedValue(undefined),
    }
  },
  useInvalidateAgentConfig: () => vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/queries/documents', () => ({
  useEmbeddingStatusQuery: () => ({
    data: computed(() => ({
      provider: 'openai',
      model: 'text-embedding-3-small',
      ready: true,
      reason: '',
    })),
  }),
  useKnowledgeBasesQuery: () => ({
    data: computed(() => []),
    isLoading: computed(() => false),
  }),
}))

vi.mock('@/queries/apiKeys', () => ({
  useMyApiKeysQuery: () => ({
    data: computed(() => ({
      items: [
        {
          id: 'pk-1',
          name: '个人调试密钥',
          owner_type: 'personal',
          key_prefix: 'sk-ent-p12345••••',
          scopes: ['chat:stream'],
          rate_limit_rpm: 30,
          status: 'active',
          effective_status: 'active',
          created_by: 'Alice',
          created_at: '2026-12-20T00:00:00Z',
          requests_7d: 5,
          tokens_7d: 1200,
        },
      ],
      total: 1,
      page: 1,
      page_size: 50,
      stats: {
        total: 1,
        active: 1,
        expiring_soon: 0,
        expired: 0,
        disabled: 0,
        revoked: 0,
        workspace_count: 0,
        personal_count: 1,
        requests_7d: 5,
        tokens_7d: 1200,
      },
    })),
    isLoading: computed(() => false),
  }),
  useApiKeyScopesQuery: () => ({
    data: computed(() => ({
      scopes: [],
      presets: [],
      personal_allowed_scopes: ['chat:stream'],
      personal_max_active_keys: 5,
      personal_max_rpm: 60,
      expiring_soon_days: 7,
    })),
    isLoading: computed(() => false),
  }),
  useApiKeyDetailQuery: () => ({
    data: computed(() => null),
    isLoading: computed(() => false),
  }),
  useInvalidateApiKeys: () => vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/queries/health', () => ({
  useHealthQuery: () => ({
    data: computed(() => mockHealth.value),
    isLoading: computed(() => false),
    refreshSeconds: mockRefreshSeconds,
    refetch: vi.fn().mockResolvedValue(undefined),
    startPolling: vi.fn(),
    stopPolling: vi.fn(),
    setRefreshSeconds: vi.fn((sec: number) => {
      mockRefreshSeconds.value = sec
    }),
  }),
}))

vi.mock('@/api/auth', () => ({
  fetchPreferences: vi.fn().mockResolvedValue({}),
  updatePreferencesApi: vi.fn().mockResolvedValue({}),
  fetchUserSessions: vi.fn().mockResolvedValue([
    {
      id: 'sess-current',
      ip_address: '10.0.0.1',
      user_agent: 'Mozilla/5.0 Chrome/130.0 Macintosh',
      created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 86400_000).toISOString(),
      is_revoked: false,
      is_current: true,
      status: 'active',
    },
    {
      id: 'sess-other',
      ip_address: '10.0.0.2',
      user_agent: 'Mozilla/5.0 Safari/18.0 iPhone',
      created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 86400_000).toISOString(),
      is_revoked: false,
      is_current: false,
      status: 'active',
    },
  ]),
  revokeUserSession: vi.fn().mockResolvedValue({ status: 'ok', session_id: 'sess-other' }),
  revokeOtherSessions: vi.fn().mockResolvedValue({ status: 'ok', revoked_count: 1 }),
}))

vi.mock('@/api/agentConfig', () => ({
  updateAgentConfig: vi.fn().mockResolvedValue({}),
  resetAgentConfig: vi.fn().mockResolvedValue({}),
  fetchRemoteModels: vi.fn().mockResolvedValue([]),
  testLlmConnection: vi.fn().mockResolvedValue({
    ok: true,
    provider: 'openai',
    model: 'gpt-4o-mini',
    latency_ms: 142,
    reply_preview: 'OK',
    error: '',
  }),
  deleteLocalEmbeddingModel: vi.fn().mockResolvedValue({ removed: true }),
  prepareLocalEmbeddingStream: vi.fn().mockResolvedValue(undefined),
  applyLocalEmbeddingStream: vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/api/workspaces', () => ({
  createWorkspace: vi.fn().mockResolvedValue({}),
  updateWorkspaceSettings: vi.fn().mockResolvedValue({}),
  setActiveWorkspace: vi.fn().mockResolvedValue({}),
  deleteWorkspace: vi.fn().mockResolvedValue(undefined),
}))

import { testLlmConnection } from '@/api/agentConfig'
import { revokeOtherSessions } from '@/api/auth'
import SettingsView from '../SettingsView.vue'

describe('SettingsView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockRouteQuery.value = {}
    setActivePinia(createPinia())
  })

  function seedUser(role: 'employee' | 'admin' | 'super_admin', permissions: string[] = []) {
    const auth = useAuthStore()
    auth.token = 'tok-test'
    auth.user = {
      id: 'u-1',
      username: role === 'employee' ? 'alice' : 'admin',
      display_name: role === 'employee' ? 'Alice' : '系统管理员',
      role,
      is_super_admin: role === 'super_admin',
      permissions,
      created_at: '2026-01-01T00:00:00Z',
    }
    return auth
  }

  it('shows only personal preferences and read-only status for regular members without calling admin config queries', async () => {
    seedUser('employee', [])
    const wrapper = mount(SettingsView)
    await flushPromises()

    expect(wrapper.text()).toContain('个人偏好与会话')
    expect(wrapper.text()).toContain('运行状态')
    expect(wrapper.text()).not.toContain('工作空间与安全')
    expect(wrapper.text()).not.toContain('大模型与向量引擎')
    expect(wrapper.text()).not.toContain('检索、重排与分块')
    expect(wrapper.text()).not.toContain('智能体运行时与工具')
    expect(mockAgentConfigQuerySpy).not.toHaveBeenCalled()
    expect(mockLocalModelsQuerySpy).not.toHaveBeenCalled()
    expect(mockAuditQuerySpy).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('当前会话')
  })

  it('hides admin tabs when admin switches to member perspective', async () => {
    const auth = seedUser('super_admin', ['agent.config'])
    auth.togglePerspective()
    const wrapper = mount(SettingsView)
    await flushPromises()

    expect(wrapper.text()).toContain('当前处于「成员视角」')
    expect(wrapper.text()).not.toContain('工作空间与安全')
    expect(mockAgentConfigQuerySpy).not.toHaveBeenCalled()
  })

  it('renders all 6 tabs for admin with agent.config and shows read-only Fernet security baseline', async () => {
    seedUser('super_admin', ['agent.config'])
    const wrapper = mount(SettingsView)
    await flushPromises()

    expect(wrapper.text()).toContain('个人偏好与会话')
    expect(wrapper.text()).toContain('工作空间与安全')
    expect(wrapper.text()).toContain('大模型与向量引擎')
    expect(wrapper.text()).toContain('检索、重排与分块')
    expect(wrapper.text()).toContain('智能体运行时与工具')
    expect(wrapper.text()).toContain('运行状态与审计')
    expect(wrapper.text()).toContain('强制启用（只读）')
    expect(wrapper.text()).toContain('ENCRYPTION_KEY')
  })

  it('runs LLM connectivity test inside models tab', async () => {
    seedUser('super_admin', ['agent.config'])
    mockRouteQuery.value = { tab: 'models' }
    const wrapper = mount(SettingsView)
    await flushPromises()

    const testBtn = wrapper.findAll('button').find((b) => b.text().includes('测试连通性'))
    expect(testBtn).toBeDefined()
    await testBtn!.trigger('click')
    await flushPromises()

    expect(testLlmConnection).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('连通成功')
    expect(wrapper.text()).toContain('142ms')
  })

  it('shows workspace HITL lock notice inside agent runtime tab when hitl_enforced is true', async () => {
    seedUser('super_admin', ['agent.config'])
    mockRouteQuery.value = { tab: 'agent' }
    const wrapper = mount(SettingsView)
    await flushPromises()

    expect(wrapper.text()).toContain('受工作空间策略锁定')
    expect(wrapper.text()).toContain('前往「工作空间与安全」调整强制策略')
  })

  it('shows config audit summary inside system tab for admin', async () => {
    seedUser('super_admin', ['agent.config'])
    mockRouteQuery.value = { tab: 'system' }
    const wrapper = mount(SettingsView)
    await flushPromises()

    expect(wrapper.text()).toContain('运行环境摘要与覆盖配置')
    expect(wrapper.text()).toContain('最近配置变更审计')
    expect(wrapper.text()).toContain('更新运行配置')
  })

  it('supports confirming revocation of other sessions in personal tab', async () => {
    seedUser('employee', [])
    const wrapper = mount(SettingsView)
    await flushPromises()

    const revokeBtn = wrapper.findAll('button').find((b) => b.text().includes('撤销其他会话'))
    expect(revokeBtn).toBeDefined()
    await revokeBtn!.trigger('click')
    await flushPromises()

    const confirmBtn = document.body.querySelectorAll('button')
    const target = Array.from(confirmBtn).find((b) => b.textContent?.includes('确认撤销'))
    expect(target).toBeDefined()
    target!.click()
    await flushPromises()

    expect(revokeOtherSessions).toHaveBeenCalledTimes(1)
  })

  it('renders personal API keys tab for employees', async () => {
    seedUser('employee', [])
    mockRouteQuery.value = { tab: 'api-keys' }
    const wrapper = mount(SettingsView)
    await flushPromises()

    expect(wrapper.text()).toContain('我的 API 密钥')
    expect(wrapper.text()).toContain('个人调试密钥')
    expect(wrapper.text()).toContain('1 / 5')
  })
})
