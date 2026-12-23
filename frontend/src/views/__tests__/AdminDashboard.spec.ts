import { describe, it, expect, beforeEach, vi } from 'vitest'
import { computed, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from '@/stores/auth'
import AdminDashboard from '../AdminDashboard.vue'

const mockPush = vi.fn()

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockPush }),
  }
})

vi.mock('@/queries/health', () => ({
  useHealthQuery: () => ({
    data: ref({
      status: 'healthy',
      version: '2.0.0',
      server_time: '2026-12-23 16:43:16 CST (UTC+08:00)',
      uptime_seconds: 843,
      services: [
        { name: 'PostgreSQL / pgvector', status: 'connected', info: 'PostgreSQL + pgvector 1.0.0' },
        { name: 'LLM', status: 'not configured', info: 'gpt-4o-mini' },
      ],
    }),
    isPending: computed(() => false),
    isLoading: computed(() => false),
    refreshSeconds: ref(30),
    setRefreshSeconds: vi.fn(),
    refetch: vi.fn(),
  }),
}))

vi.mock('@/queries/documents', () => ({
  useDocumentsQuery: () => ({
    data: ref([{ id: 'd1', chunk_count: 23 }]),
    isPending: computed(() => false),
  }),
}))

vi.mock('@/queries/users', () => ({
  useUsersQuery: () => ({
    data: ref([
      { id: 'u1', role: 'employee', is_online: false },
      { id: 'u2', role: 'super_admin', is_online: true },
    ]),
    isPending: computed(() => false),
  }),
}))

vi.mock('@/queries/audit', () => ({
  useDashboardOverviewQuery: () => ({
    data: ref({
      total_docs: 1,
      total_kbs: 1,
      pending_docs: 0,
      failed_docs: 0,
      total_chunks: 23,
      total_users: 2,
      employees: 1,
      employees_online: 0,
      admins: 1,
      admins_online: 1,
      calls_7d: 1,
      tokens_7d: 0,
      avg_latency_ms_7d: 0,
      daily_usage: [],
    }),
    isPending: computed(() => false),
  }),
}))

function mountDashboard() {
  return mount(AdminDashboard, {
    global: {
      stubs: {
        Popover: { template: '<div><slot /></div>' },
        PopoverTrigger: { template: '<div><slot /></div>' },
        PopoverContent: { template: '<div><slot /></div>' },
        Tooltip: { template: '<div><slot /></div>' },
        TooltipTrigger: { template: '<div><slot /></div>' },
        TooltipContent: { template: '<div><slot /></div>' },
      },
    },
  })
}

describe('AdminDashboard KPI card navigation', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
    mockPush.mockReset()
  })

  it('navigates to corresponding sections for super_admin on click and Enter', async () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.user = {
      id: 'root',
      username: 'admin',
      role: 'super_admin',
      display_name: '系统管理员',
      created_at: '2026-01-01T00:00:00Z',
      permissions: [],
    }

    const wrapper = mountDashboard()
    const scrollIntoViewMock = vi.fn()
    const anchor = wrapper.find('.scroll-mt-6').element as HTMLElement
    anchor.scrollIntoView = scrollIntoViewMock

    const kbCard = wrapper.find('[aria-label="前往知识库与文档管理"]')
    const usersCard = wrapper.find('[aria-label="前往用户管理"]')
    const usageCard = wrapper.find('[aria-label="前往 LLM 用量监控"]')
    const statusCard = wrapper.find('[aria-label="定位到系统状态详情"]')

    expect(kbCard.exists()).toBe(true)
    expect(usersCard.exists()).toBe(true)
    expect(usageCard.exists()).toBe(true)
    expect(statusCard.exists()).toBe(true)

    await kbCard.trigger('click')
    expect(mockPush).toHaveBeenLastCalledWith('/admin/documents')

    await usersCard.trigger('click')
    expect(mockPush).toHaveBeenLastCalledWith('/admin/users')

    await usageCard.trigger('click')
    expect(mockPush).toHaveBeenLastCalledWith({ path: '/admin/audit', query: { tab: 'usage' } })

    await statusCard.trigger('click')
    expect(scrollIntoViewMock).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' })

    await kbCard.trigger('keydown.enter')
    expect(mockPush).toHaveBeenLastCalledWith('/admin/documents')
    expect(mockPush).toHaveBeenCalledTimes(4)
  })

  it('disables route navigation on KPI cards without matching permissions', async () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.user = {
      id: 'u-limited',
      username: 'viewer',
      role: 'admin',
      display_name: '只读管理员',
      created_at: '2026-01-01T00:00:00Z',
      permissions: ['dashboard.view'],
    }

    const wrapper = mountDashboard()
    const scrollIntoViewMock = vi.fn()
    const anchor = wrapper.find('.scroll-mt-6').element as HTMLElement
    anchor.scrollIntoView = scrollIntoViewMock

    expect(wrapper.find('[aria-label="前往知识库与文档管理"]').exists()).toBe(false)
    expect(wrapper.find('[aria-label="前往用户管理"]').exists()).toBe(false)
    expect(wrapper.find('[aria-label="前往 LLM 用量监控"]').exists()).toBe(false)

    const kpiCards = wrapper.findAll('.grid.grid-cols-1.gap-4.sm\\:grid-cols-2 > *')
    expect(kpiCards).toHaveLength(4)

    await kpiCards[0].trigger('click')
    await kpiCards[1].trigger('click')
    await kpiCards[2].trigger('click')
    expect(mockPush).not.toHaveBeenCalled()

    await kpiCards[3].trigger('click')
    expect(scrollIntoViewMock).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' })
  })
})
