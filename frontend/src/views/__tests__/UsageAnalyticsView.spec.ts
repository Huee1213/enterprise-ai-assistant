import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, type Ref } from 'vue'
import type { UsageStatsResponse } from '@/types'

const requestedDays: number[] = []

vi.mock('@/components/charts/BaseEChart.vue', () => ({
  default: {
    name: 'BaseEChart',
    props: ['option', 'height'],
    template: '<div class="echarts-stub" />',
  },
}))

vi.mock('@/queries/audit', () => ({
  useUsageStatsQuery: (daysRef: Ref<number>) => {
    const data = computed<UsageStatsResponse>(() => {
      const d = daysRef.value
      requestedDays.push(d)
      return {
        days: d,
        total_tokens: d === 14 ? 42_200_000 : 21_500_000,
        total_input_tokens: d === 14 ? 30_000_000 : 15_000_000,
        total_output_tokens: d === 14 ? 12_200_000 : 6_500_000,
        total_requests: d === 14 ? 12840 : 6420,
        avg_ttft_ms: d === 14 ? 410 : 395,
        total_cost_usd: d === 14 ? 384.2 : 192.1,
        daily: [],
        by_model: [{ name: 'gpt-4.1', tokens: 20_000_000, requests: 6000, cost_usd: 180 }],
        by_user: [
          {
            username: 'admin',
            display_name: '陈墨',
            department: '平台架构部',
            last_active_at: new Date().toISOString(),
            requests: 3200,
            total_tokens: 11_420_000,
            avg_latency_ms: 920,
            cost_usd: 102.4,
          },
        ],
      }
    })
    return { data }
  },
}))

import UsageAnalyticsView from '../UsageAnalyticsView.vue'

describe('UsageAnalyticsView', () => {
  beforeEach(() => {
    requestedDays.length = 0
    setActivePinia(createPinia())
  })

  it('renders 14-day KPIs and member usage rows, and toggles to 7 days', async () => {
    const wrapper = mount(UsageAnalyticsView)
    await flushPromises()

    expect(wrapper.text()).toContain('42.20M')
    expect(wrapper.text()).toContain('12,840')
    expect(wrapper.text()).toContain('410')
    expect(wrapper.text()).toContain('$384.20')
    expect(wrapper.text()).toContain('陈墨')
    expect(wrapper.text()).toContain('平台架构部')
    expect(wrapper.findAll('.echarts-stub')).toHaveLength(3)

    const buttons = wrapper.findAll('button')
    const btn7d = buttons.find((b) => b.text().includes('近 7 天'))
    expect(btn7d).toBeDefined()
    await btn7d!.trigger('click')
    await flushPromises()

    expect(requestedDays).toContain(7)
    expect(wrapper.text()).toContain('21.50M')
    expect(wrapper.text()).toContain('6,420')
  })
})
