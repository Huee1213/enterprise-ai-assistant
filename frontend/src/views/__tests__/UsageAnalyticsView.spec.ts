import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, reactive, ref, type ComputedRef } from 'vue'
import { useAuthStore } from '@/stores/auth'
import type {
  ModelPricingResponse,
  QuotaGovernanceResponse,
  UsageAnalyticsParams,
  UsageStatsResponse,
} from '@/types'

const requestedDays: number[] = []
const mockRouterPush = vi.fn()
const mockRouterReplace = vi.fn()
const mockRouteQuery = reactive<Record<string, string>>({})
const mockExport = vi.fn().mockResolvedValue({
  blob: new Blob(['a,b\n1,2'], { type: 'text/csv' }),
  filename: 'usage_summary.csv',
})

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ query: mockRouteQuery }),
    useRouter: () => ({ push: mockRouterPush, replace: mockRouterReplace }),
  }
})

vi.mock('@/api/audit', () => ({
  consumeTelemetryEvents: vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/api/usage', () => ({
  exportUsageReportFile: (...args: unknown[]) => mockExport(...args),
  deleteDepartmentQuota: vi.fn().mockResolvedValue(undefined),
  deleteModelPricing: vi.fn().mockResolvedValue(undefined),
  upsertModelPricing: vi.fn().mockResolvedValue({}),
}))

vi.mock('@/components/charts/BaseEChart.vue', () => ({
  default: {
    name: 'BaseEChart',
    props: ['option', 'height'],
    template: '<div class="echarts-stub" />',
  },
}))

const mockInvalidate = vi.fn().mockResolvedValue(undefined)

vi.mock('@/queries/usage', () => ({
  useUsageAnalyticsQuery: (paramsRef: ComputedRef<UsageAnalyticsParams>) => {
    const data = computed<UsageStatsResponse>(() => {
      const p = paramsRef.value
      const d = p.days ?? 14
      requestedDays.push(d)
      return {
        days: d,
        start_date: '2026-12-16',
        end_date: '2026-12-29',
        total_tokens: d === 7 ? 21_500_000 : 42_200_000,
        total_input_tokens: d === 7 ? 15_000_000 : 30_000_000,
        total_output_tokens: d === 7 ? 6_500_000 : 12_200_000,
        total_requests: d === 7 ? 6420 : 12840,
        ok_requests: d === 7 ? 6400 : 12800,
        error_requests: d === 7 ? 20 : 40,
        success_rate: 99.7,
        avg_ttft_ms: d === 7 ? 395 : 410,
        p95_latency_ms: 1850,
        total_cost_usd: d === 7 ? 192.1 : 384.2,
        avg_cost_per_request_usd: 0.0299,
        comparison: {
          prev_total_tokens: 35_000_000,
          prev_total_requests: 11_000,
          prev_total_cost_usd: 320.0,
          prev_avg_ttft_ms: 420,
          tokens_delta_pct: 20.6,
          requests_delta_pct: 16.7,
          cost_delta_pct: 20.1,
          ttft_delta_pct: -2.4,
        },
        daily: [
          {
            date: '12-28',
            full_date: '2026-12-28',
            input_tokens: 2_000_000,
            output_tokens: 800_000,
            total_tokens: 2_800_000,
            cost_usd: 25.4,
            ttft_ms: 400,
            p95_ms: 1600,
            requests: 900,
            ok_requests: 895,
            error_requests: 5,
            error_rate: 0.6,
          },
        ],
        by_model: [
          {
            name: 'gpt-4.1',
            tokens: 20_000_000,
            input_tokens: 14_000_000,
            output_tokens: 6_000_000,
            requests: 6000,
            error_count: 10,
            error_rate: 0.2,
            avg_ttft_ms: 380,
            p95_ms: 1400,
            cost_usd: 180,
            share_pct: 47.4,
            pricing_source: 'custom',
            input_price_per_m: 1.5,
            output_price_per_m: 6.0,
          },
        ],
        by_mode: [
          {
            mode: 'agent',
            label: 'Agent 智能体',
            tokens: 30_000_000,
            requests: 9000,
            cost_usd: 280,
            share_pct: 71.1,
            error_rate: 0.3,
          },
        ],
        by_source: [
          {
            source: 'web',
            label: 'Web 工作台',
            tokens: 25_000_000,
            requests: 8000,
            cost_usd: 220,
            share_pct: 59.2,
          },
        ],
        by_department: [
          {
            department: '平台架构部',
            member_count: 6,
            active_members: 5,
            tokens: 18_000_000,
            requests: 5200,
            cost_usd: 160,
            share_pct: 42.7,
            avg_tokens_per_member: 3_000_000,
            monthly_token_quota: 30_000_000,
            monthly_budget_usd: 500,
            quota_enforce: true,
            alert_threshold: 80,
            quota_percent: 60,
            budget_percent: 32,
            quota_status: 'normal',
          },
        ],
        by_user: [
          {
            user_id: 'u-1',
            username: 'admin',
            display_name: '陈墨',
            department: '平台架构部',
            role: 'super_admin',
            last_active_at: new Date().toISOString(),
            requests: 3200,
            total_tokens: 11_420_000,
            avg_latency_ms: 920,
            cost_usd: 102.4,
            tokens_30d: 11_420_000,
            monthly_token_quota: 20_000_000,
            quota_enforce: false,
            quota_percent: 57,
            quota_status: 'normal',
          },
        ],
        by_api_key: [],
        filters_meta: {
          models: ['gpt-4.1', 'gpt-4o-mini'],
          modes: [{ key: 'agent', label: 'Agent 智能体' }],
          departments: ['平台架构部', '市场部'],
        },
      }
    })
    return { data }
  },
  useQuotaGovernanceQuery: () => {
    const data = ref<QuotaGovernanceResponse>({
      workspace: {
        id: 'ws-default',
        name: '默认企业空间',
        slug: 'default',
        used_tokens_30d: 42_200_000,
        monthly_token_quota: 68_000_000,
        token_percent: 62,
        used_cost_usd_30d: 384.2,
        monthly_budget_usd: 1000,
        budget_percent: 38,
        quota_enforce: true,
        alert_threshold: 80,
        status: 'normal',
      },
      forecast: {
        basis_days: 7,
        avg_daily_tokens: 3_000_000,
        avg_daily_cost_usd: 27.4,
        projected_30d_tokens: 90_000_000,
        projected_30d_cost_usd: 822.0,
        days_to_token_exhaustion: 9,
        days_to_budget_exhaustion: 23,
      },
      summary: {
        warning_count: 1,
        exceeded_count: 0,
        enforced_count: 2,
        configured_departments: 1,
        configured_members: 1,
        configured_api_keys: 1,
      },
      departments: [
        {
          id: 'dq-1',
          department: '平台架构部',
          member_count: 6,
          requests_30d: 5200,
          used_tokens_30d: 18_000_000,
          used_cost_usd_30d: 160,
          monthly_token_quota: 30_000_000,
          monthly_budget_usd: 500,
          quota_enforce: true,
          alert_threshold: 80,
          note: '核心架构成本中心',
          updated_by: 'admin',
          updated_at: '',
          token_percent: 60,
          budget_percent: 32,
          token_ratio: 60,
          budget_ratio: 32,
          status: 'normal',
          has_policy: true,
        },
      ],
      members: [
        {
          id: 'u-2',
          username: 'zhangsan',
          display_name: '张三',
          department: '平台架构部',
          role: 'employee',
          is_active: true,
          requests_30d: 1200,
          used_tokens_30d: 8_500_000,
          used_cost_usd_30d: 45,
          monthly_token_quota: 10_000_000,
          quota_enforce: true,
          percent: 85,
          status: 'warning',
        },
      ],
      api_keys: [
        {
          id: 'ak-1',
          name: '生产网关 Key',
          key_prefix: 'sk-ent-prod',
          owner_type: 'workspace',
          status: 'active',
          rate_limit_rpm: 120,
          requests_30d: 2400,
          used_tokens_30d: 5_000_000,
          used_cost_usd_30d: 32,
          monthly_token_quota: 20_000_000,
          percent: 25,
          quota_status: 'normal',
        },
      ],
    })
    return { data }
  },
  useModelPricingQuery: () => {
    const data = ref<ModelPricingResponse>({
      fallback: { input_price_per_m: 0.5, output_price_per_m: 2.0 },
      custom_count: 1,
      builtin_count: 36,
      items: [
        {
          key: 'custom:mp-1',
          rule_id: 'mp-1',
          model_pattern: 'gpt-4.1',
          display_name: 'GPT-4.1 协议价',
          provider: 'openai',
          input_price_per_m: 1.5,
          output_price_per_m: 6.0,
          enabled: true,
          source: 'custom',
          is_override: true,
          updated_by: 'admin',
          updated_at: '',
          tokens_30d: 20_000_000,
          requests_30d: 6000,
          cost_usd_30d: 180,
        },
      ],
    })
    return { data }
  },
  useInvalidateUsage: () => mockInvalidate,
}))

import UsageAnalyticsView from '../UsageAnalyticsView.vue'

describe('UsageAnalyticsView', () => {
  beforeEach(() => {
    requestedDays.length = 0
    mockRouterPush.mockClear()
    mockRouterReplace.mockClear()
    mockExport.mockClear()
    delete mockRouteQuery.tab
    setActivePinia(createPinia())
    const auth = useAuthStore()
    auth.user = {
      id: 'u-1',
      username: 'admin',
      role: 'super_admin',
      display_name: '陈墨',
      created_at: '',
      is_super_admin: true,
      permissions: ['audit.view', 'agent.config', 'users.edit', 'apikeys.manage'],
    }
  })

  it('renders 14-day overview KPIs, 4 charts, forecast banner, and toggles to 7 days', async () => {
    const wrapper = mount(UsageAnalyticsView)
    await flushPromises()

    expect(wrapper.text()).toContain('42.20M')
    expect(wrapper.text()).toContain('12,840')
    expect(wrapper.text()).toContain('410')
    expect(wrapper.text()).toContain('$384.20')
    expect(wrapper.text()).toContain('陈墨')
    expect(wrapper.text()).toContain('平台架构部')
    expect(wrapper.text()).toContain('约 9 天')
    expect(wrapper.findAll('.echarts-stub')).toHaveLength(4)

    const btn7d = wrapper.findAll('button').find((b) => b.text().includes('近 7 天'))
    expect(btn7d).toBeDefined()
    await btn7d!.trigger('click')
    await flushPromises()

    expect(requestedDays).toContain(7)
    expect(wrapper.text()).toContain('21.50M')
    expect(wrapper.text()).toContain('6,420')
  })

  it('switches to quotas and pricing tabs and drills down to /logs', async () => {
    const wrapper = mount(UsageAnalyticsView)
    await flushPromises()

    const traceBtn = wrapper.findAll('button').find((b) => b.text().trim() === '追踪')
    expect(traceBtn).toBeDefined()
    await traceBtn!.trigger('click')
    expect(mockRouterPush).toHaveBeenCalledWith({
      path: '/logs',
      query: { tab: 'traces', username: 'admin' },
    })

    // Switch to quotas tab via route query
    mockRouteQuery.tab = 'quotas'
    await flushPromises()
    expect(wrapper.text()).toContain('工作空间配额策略')
    expect(wrapper.text()).toContain('核心架构成本中心')
    expect(wrapper.text()).toContain('调整空间策略')

    // Switch to pricing tab via route query
    mockRouteQuery.tab = 'pricing'
    await flushPromises()
    expect(wrapper.text()).toContain('模型单价目录')
    expect(wrapper.text()).toContain('GPT-4.1 协议价')
    expect(wrapper.text()).toContain('重算历史费用')
  })
})
