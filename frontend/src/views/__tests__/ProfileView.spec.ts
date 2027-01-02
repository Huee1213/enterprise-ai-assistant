import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type { PersonalSecurityLogItem, ProfileOverview, ProfileUsageAnalytics } from '@/types'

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
    useRoute: () => ({ query: mockRouteQuery.value, path: '/profile' }),
    useRouter: () => ({ replace: mockRouterReplace, push: mockRouterPush }),
  }
})

const mockOverview = ref<ProfileOverview>({
  user: {
    id: 'u-1',
    username: 'alice',
    role: 'employee',
    display_name: 'Alice',
    department: '研发部',
    employee_id: 'EMP-000012',
    email: 'alice@company.com',
    title: '高级工程师',
    bio: '专注于知识库检索架构。',
    phone: '138-0000-1234',
    avatar_url: '',
    created_at: '2026-01-01T00:00:00Z',
    last_login_at: '2027-01-01T08:00:00Z',
    password_updated_at: null,
  },
  security: {
    password_updated_at: null,
    using_default_password: false,
    active_sessions_count: 1,
    sso_conflict_enabled: true,
    last_login_ip: '10.0.0.1',
    security_score: 85,
    checklist: [
      { key: 'email', label: '已绑定企业邮箱', ok: true, hint: 'alice@company.com' },
      { key: 'password', label: '已更新默认/初始密码', ok: true, hint: '安全' },
    ],
  },
  quota: {
    personal: {
      used_tokens_30d: 120_000,
      used_cost_usd_30d: 0.42,
      monthly_token_quota: 500_000,
      percent: 24,
      quota_enforce: false,
      status: 'normal',
    },
    department: {
      department: '研发部',
      used_tokens_30d: 1_200_000,
      used_cost_usd_30d: 3.1,
      monthly_token_quota: 5_000_000,
      percent: 24,
      quota_enforce: false,
      alert_threshold: 80,
      status: 'normal',
    },
    workspace: {
      workspace_id: 'ws-default',
      workspace_name: '默认企业空间',
      used_tokens_30d: 12_000_000,
      used_cost_usd_30d: 25.0,
      monthly_token_quota: 68_000_000,
      percent: 18,
      quota_enforce: false,
      alert_threshold: 80,
      status: 'normal',
    },
  },
  assets: {
    conversation_count: 6,
    message_count: 42,
    fact_count: 2,
    summary_count: 3,
    folder_count: 2,
    artifact_count: 1,
    prompt_count: 4,
    personal_api_key_count: 1,
    personal_api_key_active_count: 1,
    kb_count: 2,
  },
  knowledge_bases: [
    {
      kb_id: 'kb-1',
      kb_name: '企业公共知识库',
      visibility: 'public',
      role: 'public',
      doc_count: 12,
    },
  ],
  permission_groups: [],
  is_all_permissions: false,
  runtime_limits: { max_avatar_size_mb: 5 },
})

const mockUsage = ref<ProfileUsageAnalytics>({
  days: 30,
  summary: {
    total_tokens: 120_000,
    prompt_tokens: 80_000,
    completion_tokens: 40_000,
    requests: 28,
    error_count: 0,
    error_rate: 0,
    cost_usd: 0.42,
    avg_latency_ms: 680,
    avg_ttft_ms: 210,
    prev_total_tokens: 100_000,
    delta_tokens_pct: 20,
  },
  daily: [
    {
      date: '2027-01-01',
      prompt_tokens: 80_000,
      completion_tokens: 40_000,
      total_tokens: 120_000,
      requests: 28,
      cost_usd: 0.42,
    },
  ],
  by_model: [
    { model: 'gpt-4o-mini', total_tokens: 120_000, requests: 28, cost_usd: 0.42, share_pct: 100 },
  ],
  by_mode: [{ mode: 'agent', label: 'Agent 智能体', total_tokens: 120_000, requests: 28 }],
})

const mockSecurityLogs = ref<PersonalSecurityLogItem[]>([
  {
    id: 1,
    username: 'alice',
    action: 'auth.login',
    action_label: '账号登录',
    category: 'auth',
    category_label: '认证与会话',
    risk: 'low',
    resource_type: 'user',
    resource_id: 'u-1',
    detail: {},
    ip_address: '10.0.0.1',
    request_id: 'req-1',
    created_at: '2027-01-01T08:00:00Z',
  },
])

const mockExportApi = vi.fn().mockResolvedValue(new Blob(['{}'], { type: 'application/json' }))
const mockClearMemoriesApi = vi.fn().mockResolvedValue({ status: 'deleted', deleted_count: 1 })
const mockInvalidateProfile = vi.fn().mockResolvedValue(undefined)

vi.mock('@/api/profile', () => ({
  fetchProfileOverview: vi.fn(() => Promise.resolve(mockOverview.value)),
  fetchProfileUsage: vi.fn(() => Promise.resolve(mockUsage.value)),
  fetchProfileSecurityLogs: vi.fn(() => Promise.resolve(mockSecurityLogs.value)),
  changePasswordApi: vi.fn().mockResolvedValue({
    status: 'ok',
    password_updated_at: '2027-01-02T00:00:00Z',
    revoked_other_sessions: 1,
  }),
  deleteAvatarApi: vi.fn(() => Promise.resolve({ ...mockOverview.value.user, avatar_url: '' })),
  exportPersonalDataApi: (...args: unknown[]) => mockExportApi(...args),
  clearAllUserMemoriesApi: (...args: unknown[]) => mockClearMemoriesApi(...args),
}))

vi.mock('@/queries/profile', () => ({
  useProfileOverviewQuery: () => ({
    data: computed(() => mockOverview.value),
    isLoading: computed(() => false),
    refetch: vi.fn().mockResolvedValue(undefined),
  }),
  useProfileUsageQuery: () => ({
    data: computed(() => mockUsage.value),
    isLoading: computed(() => false),
  }),
  useProfileSecurityLogsQuery: () => ({
    data: computed(() => mockSecurityLogs.value),
    isLoading: computed(() => false),
    refetch: vi.fn().mockResolvedValue(undefined),
  }),
  useInvalidateProfile: () => mockInvalidateProfile,
}))

vi.mock('@/api/auth', () => ({
  fetchPreferences: vi.fn().mockResolvedValue({}),
  updatePreferencesApi: vi
    .fn()
    .mockImplementation((patch: Record<string, unknown>) => Promise.resolve(patch)),
  fetchUserSessions: vi.fn().mockResolvedValue([
    {
      id: 'sess-1',
      ip_address: '10.0.0.1',
      user_agent: 'Mozilla/5.0 Chrome/130.0 Macintosh',
      created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 86400_000).toISOString(),
      is_revoked: false,
      is_current: true,
      status: 'active',
    },
  ]),
  revokeUserSession: vi.fn().mockResolvedValue({ status: 'ok', session_id: 'sess-1' }),
  revokeOtherSessions: vi.fn().mockResolvedValue({ status: 'ok', revoked_count: 0 }),
}))

const mockMemories = ref({
  items: [{ id: 10, content: '我喜欢结构化输出', updated_at: '2027-01-01T00:00:00Z' }],
  total: 1,
})
vi.mock('@/queries/chat', () => ({
  useChatMetaQuery: () => ({
    data: computed(() => ({
      recommended_models: [{ id: 'gpt-4o-mini', display_name: 'GPT-4o Mini' }],
    })),
  }),
  useUserMemoriesQuery: () => ({
    data: computed(() => mockMemories.value),
    isLoading: computed(() => false),
  }),
  useInvalidateUserMemories: () => vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/api/chat', () => ({
  createUserMemory: vi.fn().mockResolvedValue({ id: 11, content: '新记忆', updated_at: '' }),
  updateUserMemory: vi.fn().mockResolvedValue({ id: 10, content: '已更新', updated_at: '' }),
  deleteUserMemory: vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/queries/agents', () => ({
  useAgentProfilesQuery: () => ({
    data: computed(() => [{ id: 'ag-1', name: '默认助手' }]),
  }),
}))

vi.mock('@/queries/apiKeys', () => ({
  useMyApiKeysQuery: () => ({
    data: computed(() => ({ items: [], total: 0, page: 1, page_size: 50, stats: undefined })),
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

import { useAuthStore } from '@/stores/auth'
import { usePreferencesStore } from '@/stores/preferences'
import ProfileView from '../ProfileView.vue'

describe('ProfileView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockRouteQuery.value = {}
    setActivePinia(createPinia())
    const auth = useAuthStore()
    auth.token = 'tok-1'
    auth.user = { ...mockOverview.value.user }
  })

  it('renders identity hero and saves edited basic profile fields', async () => {
    const auth = useAuthStore()
    const updateSpy = vi
      .spyOn(auth, 'updateSelfProfile')
      .mockResolvedValue({ ...mockOverview.value.user, title: '架构师' })

    const wrapper = mount(ProfileView, {
      global: {
        stubs: {
          BaseEChart: { template: '<div data-testid="echart-stub" />' },
        },
      },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('Alice')
    expect(wrapper.text()).toContain('EMP-000012')
    expect(wrapper.text()).toContain('安全评分 85')

    const titleInput = wrapper.find('input[placeholder="例如：高级产品经理"]')
    await titleInput.setValue('架构师')
    await flushPromises()

    const saveBtn = wrapper.findAll('button').find((b) => b.text().includes('保存资料'))
    expect(saveBtn).toBeDefined()
    await saveBtn!.trigger('click')
    await flushPromises()

    expect(updateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        title: '架构师',
        email: 'alice@company.com',
      }),
    )
  })

  it('renders security tab with password change, sessions, and audit logs', async () => {
    const auth = useAuthStore()
    const pwdSpy = vi.spyOn(auth, 'changePassword').mockResolvedValue({
      status: 'ok',
      password_updated_at: '2027-01-02T00:00:00Z',
      revoked_other_sessions: 1,
    })

    mockRouteQuery.value = { tab: 'security' }
    const wrapper = mount(ProfileView, {
      global: { stubs: { BaseEChart: { template: '<div />' } } },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('账号安全态势')
    expect(wrapper.text()).toContain('修改密码')
    expect(wrapper.text()).toContain('近期个人安全活动')
    expect(wrapper.text()).toContain('账号登录')

    const cur = wrapper.find('input[autocomplete="current-password"]')
    const news = wrapper.findAll('input[autocomplete="new-password"]')
    await cur.setValue('OldPass@1234')
    await news[0]!.setValue('NewPass@5678')
    await news[1]!.setValue('NewPass@5678')

    const submitBtn = wrapper.findAll('button').find((b) => b.text().includes('更新密码'))
    await submitBtn!.trigger('click')
    await flushPromises()

    expect(pwdSpy).toHaveBeenCalledWith({
      current_password: 'OldPass@1234',
      new_password: 'NewPass@5678',
      revoke_other_sessions: true,
    })
  })

  it('renders AI personalization tab and supports saving preferences and clearing memories', async () => {
    const prefs = usePreferencesStore()
    const saveSpy = vi.spyOn(prefs, 'savePreferences').mockResolvedValue({})

    mockRouteQuery.value = { tab: 'ai' }
    const wrapper = mount(ProfileView, {
      global: { stubs: { BaseEChart: { template: '<div />' } } },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('AI 个性化回复指令')
    expect(wrapper.text()).toContain('个人长期记忆中心')
    expect(wrapper.text()).toContain('我喜欢结构化输出')

    const conciseBtn = wrapper.findAll('button').find((b) => b.text().includes('简洁直达'))
    await conciseBtn!.trigger('click')
    const saveBtn = wrapper.findAll('button').find((b) => b.text().includes('保存偏好'))
    await saveBtn!.trigger('click')
    await flushPromises()

    expect(saveSpy).toHaveBeenCalledWith(expect.objectContaining({ ai_reply_style: 'concise' }))

    const clearBtn = wrapper.findAll('button').find((b) => b.text().includes('清空全部'))
    await clearBtn!.trigger('click')
    await flushPromises()

    const confirmBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('确认清空'),
    )
    expect(confirmBtn).toBeDefined()
    confirmBtn!.click()
    await flushPromises()

    expect(mockClearMemoriesApi).toHaveBeenCalledTimes(1)
  })

  it('renders usage KPIs, 3-tier quotas, charts, and accessible knowledge bases', async () => {
    mockRouteQuery.value = { tab: 'usage' }
    const wrapper = mount(ProfileView, {
      global: {
        stubs: {
          BaseEChart: { template: '<div data-testid="echart-stub" />' },
        },
      },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('个人用量统计')
    expect(wrapper.text()).toContain('三层配额使用情况')
    expect(wrapper.text()).toContain('企业公共知识库')
    expect(wrapper.findAll('[data-testid="echart-stub"]').length).toBe(2)
  })

  it('triggers personal data JSON export from hero card', async () => {
    const createUrlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock')
    const revokeUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    const wrapper = mount(ProfileView, {
      global: { stubs: { BaseEChart: { template: '<div />' } } },
    })
    await flushPromises()

    const expBtn = wrapper.findAll('button').find((b) => b.text().includes('导出数据'))
    expect(expBtn).toBeDefined()
    await expBtn!.trigger('click')
    await flushPromises()

    expect(mockExportApi).toHaveBeenCalledTimes(1)
    expect(createUrlSpy).toHaveBeenCalledTimes(1)
    expect(revokeUrlSpy).toHaveBeenCalledTimes(1)
    expect(clickSpy).toHaveBeenCalledTimes(1)
  })
})
