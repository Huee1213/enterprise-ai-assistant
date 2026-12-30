import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { useAuthStore } from '@/stores/auth'
import type { BackgroundJobItem, HealthStatus, WorkspacesPayload } from '@/types'

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

const mockJobs = ref<BackgroundJobItem[]>([])
const mockJobsRefetch = vi.fn().mockResolvedValue(undefined)
const mockUseJobsQuerySpy = vi.fn()

vi.mock('@/queries/jobs', () => ({
  useJobsQuery: (_status: string, enabled: unknown) => {
    const val =
      typeof enabled === 'object' && enabled && 'value' in enabled
        ? Boolean((enabled as { value: unknown }).value)
        : Boolean(enabled)
    mockUseJobsQuerySpy(val)
    return {
      data: computed(() => (val ? mockJobs.value : [])),
      refetch: mockJobsRefetch,
    }
  },
}))

import SidebarStatusCard from '../SidebarStatusCard.vue'

function makeHealth(overrides: Partial<HealthStatus> = {}): HealthStatus {
  return {
    status: 'healthy',
    version: '2.5.0',
    uptime_seconds: 7320,
    services: [
      { name: 'PostgreSQL / pgvector', status: 'connected', info: 'PostgreSQL + pgvector 1.0.0' },
      { name: 'Valkey / Redis', status: 'connected', info: 'connected' },
      { name: 'Taskiq Worker', status: 'connected', info: 'heartbeat active' },
      { name: 'SearXNG', status: 'connected', info: 'HTTP 200' },
      { name: 'LLM', status: 'configured', info: 'gpt-4o-mini' },
      { name: 'Embedding', status: 'configured', info: 'local/BAAI/bge-small-en-v1.5' },
    ],
    db_connected: true,
    pgvector_enabled: true,
    redis_connected: true,
    worker_alive: true,
    llm_configured: true,
    embedding_ready: true,
    ...overrides,
  }
}

function makeWorkspaces(overrides: Partial<WorkspacesPayload> = {}): WorkspacesPayload {
  return {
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
    personal_quota: {
      used_tokens_30d: 25_000,
      monthly_token_quota: 100_000,
      quota_enforce: true,
      percent: 25,
    },
    ...overrides,
  }
}

function mountCard(props: {
  collapsed?: boolean
  workspacesPayload: WorkspacesPayload | null
  health: HealthStatus | null
  healthLoading?: boolean
  healthError?: boolean
  activeWorkspaceName?: string
}) {
  return mount(
    {
      components: { TooltipProvider, SidebarStatusCard },
      setup() {
        return { props }
      },
      template: `
        <TooltipProvider>
          <SidebarStatusCard v-bind="props" @refresh="$emit('refresh')" @navigate="$emit('navigate', $event)" />
        </TooltipProvider>
      `,
    },
    { attachTo: document.body },
  )
}

describe('SidebarStatusCard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
    mockJobs.value = []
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

  it('does not show fake green dots while loading or when health endpoint is unreachable', async () => {
    seedUser('super_admin', ['agent.config', 'audit.view', 'batches.view'])
    const loadingWrapper = mountCard({
      workspacesPayload: makeWorkspaces(),
      health: null,
      healthLoading: true,
      healthError: false,
    })
    await flushPromises()
    expect(loadingWrapper.findAll('.bg-emerald-500')).toHaveLength(0)
    loadingWrapper.unmount()

    const errorWrapper = mountCard({
      workspacesPayload: makeWorkspaces(),
      health: null,
      healthLoading: false,
      healthError: true,
    })
    await flushPromises()
    expect(errorWrapper.findAll('.bg-emerald-500')).toHaveLength(0)
    expect(errorWrapper.text()).toContain('连接异常')
    errorWrapper.unmount()
  })

  it('applies amber warning at 80-99% and destructive color at >=100%', async () => {
    seedUser('super_admin', ['agent.config'])
    const warnWrapper = mountCard({
      workspacesPayload: makeWorkspaces({
        quota: { used_tokens_30d: 85_000, monthly_token_quota: 100_000, percent: 85 },
      }),
      health: makeHealth(),
    })
    await flushPromises()
    expect(warnWrapper.find('[data-slot="progress-indicator"]').classes()).toContain('bg-amber-500')
    warnWrapper.unmount()

    const exceedWrapper = mountCard({
      workspacesPayload: makeWorkspaces({
        quota: { used_tokens_30d: 120_000, monthly_token_quota: 100_000, percent: 100 },
      }),
      health: makeHealth(),
    })
    await flushPromises()
    expect(exceedWrapper.find('[data-slot="progress-indicator"]').classes()).toContain(
      'bg-destructive',
    )
    exceedWrapper.unmount()
  })

  it('shows workspace quota, active jobs badge, 6 services popover, and config shortcut for admin', async () => {
    seedUser('super_admin', ['agent.config', 'audit.view', 'batches.view'])
    mockJobs.value = [
      {
        id: 'j-1',
        job_type: 'doc_ingest',
        name: '解析任务1',
        status: 'running',
        progress: 40,
        processed: 2,
        total: 5,
        target_id: 'd-1',
        triggered_by: 'admin',
        logs: [],
        error_message: '',
        duration_label: '3s',
        created_at: new Date().toISOString(),
      },
      {
        id: 'j-2',
        job_type: 'embedding_reindex',
        name: '重索引',
        status: 'queued',
        progress: 0,
        processed: 0,
        total: 10,
        target_id: 'd-2',
        triggered_by: 'admin',
        logs: [],
        error_message: '',
        duration_label: '',
        created_at: new Date().toISOString(),
      },
    ]

    const degradedHealth = makeHealth({
      llm_configured: false,
      services: [
        { name: 'PostgreSQL / pgvector', status: 'connected', info: 'pgvector 1.0.0' },
        { name: 'Valkey / Redis', status: 'connected', info: 'connected' },
        { name: 'Taskiq Worker', status: 'connected', info: 'heartbeat active' },
        { name: 'SearXNG', status: 'connected', info: 'HTTP 200' },
        { name: 'LLM', status: 'not configured', info: '' },
        { name: 'Embedding', status: 'configured', info: 'local/BAAI/bge-small-en-v1.5' },
      ],
    })

    const wrapper = mountCard({
      workspacesPayload: makeWorkspaces(),
      health: degradedHealth,
    })
    await flushPromises()

    expect(mockUseJobsQuerySpy).toHaveBeenCalledWith(true)
    expect(wrapper.text()).toContain('空间月度配额')
    expect(wrapper.text()).toContain('18%')
    expect(wrapper.text()).toContain('2 任务中')

    await wrapper.find('[data-testid="sidebar-status-trigger"]').trigger('click')
    await flushPromises()

    const bodyText = document.body.textContent || ''
    expect(bodyText).toContain('PostgreSQL / pgvector')
    expect(bodyText).toContain('Valkey / Redis')
    expect(bodyText).toContain('Taskiq Worker')
    expect(bodyText).toContain('SearXNG')
    expect(bodyText).toContain('LLM')
    expect(bodyText).toContain('Embedding')
    expect(bodyText).toContain('空间配额')
    expect(bodyText).toContain('我的 30 日用量')
    expect(bodyText).toContain('用量分析')
    expect(bodyText).toContain('异步任务')
    expect(bodyText).toContain('运行状态')

    const configBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('去配置'),
    )
    expect(configBtn).toBeDefined()
    configBtn!.click()
    await flushPromises()

    const cardComp = wrapper.findComponent(SidebarStatusCard)
    expect(cardComp.emitted('navigate')).toEqual([['/settings?tab=models']])
    wrapper.unmount()
  })

  it('shows personal quota for regular members and hides admin actions without querying jobs', async () => {
    seedUser('employee', [])
    const wrapper = mountCard({
      workspacesPayload: makeWorkspaces({
        personal_quota: {
          used_tokens_30d: 85_000,
          monthly_token_quota: 100_000,
          quota_enforce: true,
          percent: 85,
        },
      }),
      health: makeHealth(),
    })
    await flushPromises()

    expect(mockUseJobsQuerySpy).toHaveBeenCalledWith(false)
    expect(wrapper.text()).toContain('个人 30 日配额')
    expect(wrapper.text()).toContain('硬限流')
    expect(wrapper.text()).toContain('85%')

    await wrapper.find('[data-testid="sidebar-status-trigger"]').trigger('click')
    await flushPromises()
    const bodyText = document.body.textContent || ''
    expect(bodyText).not.toContain('用量分析')
    expect(bodyText).not.toContain('异步任务')
    expect(bodyText).toContain('运行状态')
    wrapper.unmount()
  })

  it('shows unlimited personal usage fallback when member has no personal quota cap', async () => {
    const auth = seedUser('super_admin', ['agent.config', 'audit.view', 'batches.view'])
    auth.togglePerspective()
    const wrapper = mountCard({
      workspacesPayload: makeWorkspaces({
        personal_quota: {
          used_tokens_30d: 12_400,
          monthly_token_quota: null,
          quota_enforce: false,
          percent: null,
        },
      }),
      health: makeHealth(),
    })
    await flushPromises()

    expect(mockUseJobsQuerySpy).toHaveBeenCalledWith(false)
    expect(wrapper.text()).toContain('个人 30 日用量')
    expect(wrapper.text()).toContain('12.4K')
    expect(wrapper.text()).toContain('个人不限额')
    wrapper.unmount()
  })

  it('opens diagnostic popover from collapsed trigger and emits refresh on manual refresh click', async () => {
    seedUser('super_admin', ['agent.config'])
    const wrapper = mountCard({
      collapsed: true,
      workspacesPayload: makeWorkspaces(),
      health: makeHealth(),
    })
    await flushPromises()

    await wrapper.find('[data-testid="sidebar-status-trigger-collapsed"]').trigger('click')
    await flushPromises()

    const cardComp = wrapper.findComponent(SidebarStatusCard)
    const beforeRefreshCount = (cardComp.emitted('refresh') ?? []).length
    const refreshBtn = document.body.querySelector(
      'button[aria-label="立即刷新状态"]',
    ) as HTMLButtonElement | null
    expect(refreshBtn).not.toBeNull()
    refreshBtn!.click()
    await flushPromises()

    expect((cardComp.emitted('refresh') ?? []).length).toBe(beforeRefreshCount + 1)
    wrapper.unmount()
  })

  it('prevents service label and info text overlap inside diagnostic popover rows', async () => {
    seedUser('super_admin', ['agent.config'])
    const wrapper = mountCard({
      workspacesPayload: makeWorkspaces(),
      health: makeHealth(),
    })
    await flushPromises()

    await wrapper.find('[data-testid="sidebar-status-trigger"]').trigger('click')
    await flushPromises()

    const rows = document.body.querySelectorAll('[data-testid="popover-service-row"]')
    expect(rows.length).toBe(6)
    rows.forEach((row) => {
      const label = row.querySelector('[data-testid="popover-service-label"]')
      const infoWrap = row.querySelector('[data-testid="popover-service-info"]')
      const infoText = infoWrap?.querySelector('span')
      expect(label?.classList.contains('shrink-0')).toBe(true)
      expect(infoWrap?.classList.contains('min-w-0')).toBe(true)
      expect(infoWrap?.classList.contains('flex-1')).toBe(true)
      expect(infoWrap?.classList.contains('justify-end')).toBe(true)
      expect(infoText?.classList.contains('truncate')).toBe(true)
    })

    const pgRow = rows[0]
    const pgInfoText = pgRow?.querySelector('[data-testid="popover-service-info"] span')
    expect(pgInfoText?.getAttribute('title')).toBe('PostgreSQL + pgvector 1.0.0')
    wrapper.unmount()
  })

  it('respects dynamic alert_threshold and renders optional monthly USD budget bar', async () => {
    seedUser('super_admin', ['agent.config', 'audit.view'])
    const wrapper = mountCard({
      workspacesPayload: makeWorkspaces({
        quota: {
          used_tokens_30d: 45_000_000,
          monthly_token_quota: 68_000_000,
          percent: 66,
          used_cost_usd_30d: 120.5,
          monthly_budget_usd: 200,
          budget_percent: 60,
          quota_enforce: true,
          alert_threshold: 65,
        },
      }),
      health: makeHealth(),
    })
    await flushPromises()

    // Trigger badge displays 硬限流 when enforce=true and percent >= custom threshold (66 >= 65)
    expect(wrapper.text()).toContain('硬限流')

    await wrapper.find('[data-testid="sidebar-status-trigger"]').trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('月度费用预算')
    expect(document.body.textContent).toContain('$120.50 / $200.00 (60%)')
    wrapper.unmount()
  })
})
