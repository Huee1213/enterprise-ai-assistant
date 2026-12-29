import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type {
  ApiKeyDetailResponse,
  ApiKeyItem,
  ApiKeyScopesResponse,
  ApiKeysPageResponse,
} from '@/types'

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

const mockRouterPush = vi.fn()
vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockRouterPush }),
    useRoute: () => ({ path: '/api-keys', query: {} }),
  }
})

vi.mock('@/components/charts/BaseEChart.vue', () => ({
  default: {
    name: 'BaseEChart',
    props: ['option', 'height'],
    template: '<div class="mock-echart"></div>',
  },
}))

const sampleKeys: ApiKeyItem[] = [
  {
    id: 'k-1',
    name: 'OA 机器人',
    description: '差旅审批查询',
    owner_type: 'workspace',
    key_prefix: 'sk-ent-abc123••••',
    scopes: ['chat:stream', 'knowledge:read', 'agents:read'],
    rate_limit_rpm: 120,
    monthly_token_quota: 500_000,
    allowed_ips: ['10.0.0.0/8'],
    allowed_kb_ids: [],
    allowed_models: [],
    status: 'active',
    effective_status: 'active',
    created_by: '管理员',
    expires_at: null,
    last_used_at: '2026-12-28T10:00:00Z',
    last_used_ip: '10.0.1.5',
    request_count: 42,
    created_at: '2026-12-01T00:00:00Z',
    requests_7d: 18,
    tokens_7d: 24500,
    errors_7d: 0,
    tokens_30d: 100_000,
    quota_percent: 20,
  },
  {
    id: 'k-2',
    name: '过期旧密钥',
    owner_type: 'personal',
    key_prefix: 'sk-ent-exp999••••',
    scopes: ['chat:stream'],
    rate_limit_rpm: 60,
    status: 'active',
    effective_status: 'expired',
    created_by: '测试员',
    expires_at: '2026-12-01T00:00:00Z',
    created_at: '2026-11-01T00:00:00Z',
    requests_7d: 0,
    tokens_7d: 0,
  },
]

const mockPageRef = ref<ApiKeysPageResponse>({
  items: sampleKeys,
  total: 2,
  page: 1,
  page_size: 20,
  stats: {
    total: 2,
    active: 1,
    expiring_soon: 0,
    expired: 1,
    disabled: 0,
    revoked: 0,
    workspace_count: 1,
    personal_count: 1,
    requests_7d: 18,
    tokens_7d: 24500,
  },
})

const mockScopesRef = ref<ApiKeyScopesResponse>({
  scopes: [
    {
      key: 'chat:stream',
      group: 'chat',
      group_label: '对话与推理',
      label: '流式问答与推理',
      description: '调用对话流',
      risk: 'medium',
      personal_allowed: true,
    },
    {
      key: 'knowledge:read',
      group: 'knowledge',
      group_label: '知识库检索',
      label: '只读知识库',
      description: '检索知识库',
      risk: 'low',
      personal_allowed: true,
    },
  ],
  presets: [
    {
      key: 'openai_sdk',
      label: 'OpenAI SDK 直连',
      description: '直连 OpenAI 协议',
      scopes: ['chat:stream'],
      recommended_rpm: 60,
      personal_allowed: true,
    },
  ],
  personal_allowed_scopes: ['chat:stream', 'knowledge:read'],
  personal_max_active_keys: 5,
  personal_max_rpm: 60,
  expiring_soon_days: 7,
})

const mockDetailRef = ref<ApiKeyDetailResponse>({
  key: sampleKeys[0]!,
  usage_summary: {
    days: 14,
    requests: 18,
    tokens: 24500,
    input_tokens: 14500,
    output_tokens: 10000,
    errors: 0,
    error_rate: 0,
    avg_latency_ms: 420,
    cost_usd: 0.02,
  },
  daily: [
    {
      date: '12-28',
      full_date: '2026-12-28',
      requests: 18,
      tokens: 24500,
      input_tokens: 14500,
      output_tokens: 10000,
      errors: 0,
    },
  ],
  recent_traces: [],
  audit_logs: [],
})

const mockInvalidate = vi.fn().mockResolvedValue(undefined)
const lastParams = ref<Record<string, unknown>>({})

vi.mock('@/queries/apiKeys', () => ({
  useApiKeysPageQuery: (
    params: { value?: Record<string, unknown> } | (() => Record<string, unknown>),
  ) => {
    const p = computed(() => (typeof params === 'function' ? params() : (params.value ?? {})))
    lastParams.value = p.value
    return {
      data: mockPageRef,
      isLoading: ref(false),
    }
  },
  useApiKeyScopesQuery: () => ({
    data: mockScopesRef,
    isLoading: ref(false),
  }),
  useApiKeyDetailQuery: () => ({
    data: mockDetailRef,
    isLoading: ref(false),
  }),
  useInvalidateApiKeys: () => mockInvalidate,
}))

vi.mock('@/queries/documents', () => ({
  useKnowledgeBasesQuery: () => ({
    data: ref([]),
    isLoading: ref(false),
  }),
}))

const mockCreateApiKey = vi.fn()
const mockRevokeApiKey = vi.fn()
const mockToggleApiKey = vi.fn()
const mockRotateApiKey = vi.fn()
const mockDeleteApiKey = vi.fn()
const mockVerifyApiKey = vi.fn()

vi.mock('@/api/apiKeys', () => ({
  createApiKey: (...args: unknown[]) => mockCreateApiKey(...args),
  updateApiKey: vi.fn(),
  toggleApiKey: (...args: unknown[]) => mockToggleApiKey(...args),
  rotateApiKey: (...args: unknown[]) => mockRotateApiKey(...args),
  revokeApiKey: (...args: unknown[]) => mockRevokeApiKey(...args),
  deleteApiKey: (...args: unknown[]) => mockDeleteApiKey(...args),
  batchRevokeApiKeys: vi.fn(),
  batchDeleteApiKeys: vi.fn(),
  verifyApiKey: (...args: unknown[]) => mockVerifyApiKey(...args),
}))

import ApiKeysView from '@/views/ApiKeysView.vue'

describe('ApiKeysView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    document.body.innerHTML = ''
  })

  it('renders KPI cards, accurate status badges, and key rows', async () => {
    const wrapper = mount(ApiKeysView)
    await flushPromises()

    expect(wrapper.text()).toContain('API 密钥')
    expect(wrapper.text()).toContain('全部密钥')
    expect(wrapper.text()).toContain('临期 / 已过期')
    expect(wrapper.text()).toContain('OA 机器人')
    expect(wrapper.text()).toContain('过期旧密钥')
    expect(wrapper.text()).toContain('生效中')
    expect(wrapper.text()).toContain('已过期')
    expect(wrapper.text()).toContain('10.0.1.5')
  })

  it('opens create dialog with presets and reveals raw secret once issued', async () => {
    mockCreateApiKey.mockResolvedValue({
      ...sampleKeys[0],
      id: 'k-new',
      name: 'SDK 测试密钥',
      raw_key: 'sk-ent-secret-revealed-once',
    })
    const wrapper = mount(ApiKeysView)
    await flushPromises()

    const createBtn = wrapper.findAll('button').find((b) => b.text().includes('创建密钥'))
    expect(createBtn).toBeDefined()
    await createBtn!.trigger('click')
    await flushPromises()

    const nameInput = document.body.querySelector('#apikey-name') as HTMLInputElement | null
    expect(nameInput).not.toBeNull()
    nameInput!.value = 'SDK 测试密钥'
    nameInput!.dispatchEvent(new Event('input'))
    await flushPromises()

    const submitBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('确认签发'),
    )
    expect(submitBtn).toBeDefined()
    submitBtn!.click()
    await flushPromises()

    expect(mockCreateApiKey).toHaveBeenCalledTimes(1)
    expect(document.body.textContent).toContain('sk-ent-secret-revealed-once')
    expect(mockInvalidate).toHaveBeenCalled()
  })

  it('requires confirmation before revoking a key and supports pausing', async () => {
    mockToggleApiKey.mockResolvedValue({ ...sampleKeys[0], status: 'disabled' })
    mockRevokeApiKey.mockResolvedValue({ ...sampleKeys[0], status: 'revoked' })
    const wrapper = mount(ApiKeysView)
    await flushPromises()

    const pauseBtn = wrapper.find('button[aria-label="暂停密钥"]')
    expect(pauseBtn.exists()).toBe(true)
    await pauseBtn.trigger('click')
    await flushPromises()
    expect(mockToggleApiKey).toHaveBeenCalledWith('k-1', false)

    const revokeBtn = wrapper.find('button[aria-label="吊销密钥"]')
    await revokeBtn.trigger('click')
    await flushPromises()

    const confirmBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('确认吊销'),
    )
    expect(confirmBtn).toBeDefined()
    confirmBtn!.click()
    await flushPromises()
    expect(mockRevokeApiKey).toHaveBeenCalledWith('k-1')
  })

  it('opens detail sheet on row click and displays usage chart and metadata', async () => {
    const wrapper = mount(ApiKeysView)
    await flushPromises()

    const firstRow = wrapper.find('tbody tr')
    await firstRow.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('调用量与 Token 消耗趋势')
    expect(document.body.textContent).toContain('策略与自检')
    expect(document.body.textContent).toContain('快速接入')
  })
})
