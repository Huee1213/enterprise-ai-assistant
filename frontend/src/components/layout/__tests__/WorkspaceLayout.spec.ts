import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'

const mockRouterPush = vi.fn().mockResolvedValue(undefined)
const mockRoute = { path: '/storage', query: {}, params: {} }

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => mockRoute,
    useRouter: () => ({
      push: mockRouterPush,
      beforeEach: () => () => {},
      afterEach: () => () => {},
      onError: () => () => {},
    }),
  }
})

vi.mock('@/router', () => ({
  prefetchRoute: vi.fn(),
  prefetchWorkspaceRoutes: () => () => {},
}))

vi.mock('@/api/workspaces', () => ({
  setActiveWorkspace: vi.fn().mockResolvedValue({}),
}))

vi.mock('@/queries/workspaces', () => ({
  useWorkspacesQuery: () => ({
    data: computed(() => ({
      active_workspace_id: 'ws-default',
      items: [{ id: 'ws-default', name: '默认企业空间' }],
      quota: null,
      personal_quota: {
        used_tokens_30d: 120_000,
        monthly_token_quota: 500_000,
        quota_enforce: false,
        percent: 24,
      },
    })),
  }),
  useInvalidateWorkspaces: () => vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/queries/health', () => ({
  useHealthQuery: () => ({
    data: ref({
      status: 'healthy',
      version: '2.5.0',
      services: [],
    }),
    isLoading: ref(false),
    error: ref(null),
    refetch: vi.fn().mockResolvedValue(undefined),
  }),
}))

import WorkspaceLayout from '../WorkspaceLayout.vue'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'

describe('WorkspaceLayout collapsed sidebar alignment', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()

    const auth = useAuthStore()
    auth.token = 'tok-1'
    auth.user = {
      id: 'u-1',
      username: 'admin',
      display_name: '系统管理员',
      role: 'admin',
      is_super_admin: true,
      permissions: [
        'agent.config',
        'knowledge.view',
        'mcp.manage',
        'audit.view',
        'apikeys.manage',
        'batches.view',
        'users.view',
        'evals.manage',
      ],
    } as typeof auth.user

    const chat = useChatStore()
    vi.spyOn(chat, 'loadConversations').mockResolvedValue(undefined)
  })

  it('applies scrollbar-none, overflow-x-hidden, and uniform size-8 buttons when collapsed', async () => {
    const wrapper = mount(
      {
        components: { TooltipProvider, WorkspaceLayout },
        template: '<TooltipProvider><WorkspaceLayout /></TooltipProvider>',
      },
      {
        global: {
          stubs: {
            RouterView: { template: '<div />' },
            SidebarFoldersSection: {
              props: ['collapsed'],
              template:
                '<div data-testid="folders-stub" :data-collapsed="collapsed"><button class="mx-auto size-8" aria-label="对话文件夹" /></div>',
            },
            SidebarStatusCard: {
              props: ['collapsed'],
              template: '<div data-testid="status-stub" :data-collapsed="collapsed" />',
            },
            CommandPalette: { template: '<div />' },
            ApiDocsDrawer: { template: '<div />' },
          },
        },
      },
    )
    await flushPromises()

    const aside = wrapper.find('aside')
    expect(aside.classes()).toContain('w-[252px]')
    expect(aside.classes()).toContain('overflow-hidden')

    await wrapper.find('button[aria-label="收起侧栏"]').trigger('click')
    await flushPromises()

    expect(aside.classes()).toContain('w-[60px]')

    const nav = wrapper.find('nav')
    expect(nav.classes()).toContain('overflow-x-hidden')
    expect(nav.classes()).toContain('scrollbar-none')

    const buttonLabels = [
      '展开侧栏',
      '新建对话',
      '智能问答',
      '提示词工作台',
      '智能体编排',
      '对话文件夹',
      '知识库存储',
      'MCP 与连接器',
      '用量与配额',
      '日志与追踪',
      'API 密钥',
      '异步任务',
      '成员与权限',
      '评测中心',
      '系统设置',
    ]
    for (const label of buttonLabels) {
      const btn = wrapper.find(`button[aria-label="${label}"]`)
      expect(btn.exists(), `missing button ${label}`).toBe(true)
      expect(btn.classes(), `${label} should use size-8`).toContain('size-8')
    }

    wrapper.unmount()
  })

  it('shows personal quota and profile center links in topbar user menu', async () => {
    const wrapper = mount(
      {
        components: { TooltipProvider, WorkspaceLayout },
        template: '<TooltipProvider><WorkspaceLayout /></TooltipProvider>',
      },
      {
        global: {
          stubs: {
            RouterView: { template: '<div />' },
            SidebarFoldersSection: { template: '<div />' },
            SidebarStatusCard: { template: '<div />' },
            CommandPalette: { template: '<div />' },
            ApiDocsDrawer: { template: '<div />' },
          },
        },
      },
    )
    await flushPromises()

    const userBtn = wrapper.find('button[aria-label="用户菜单"]')
    expect(userBtn.exists()).toBe(true)
    await userBtn.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('近 30 天用量')
    expect(document.body.textContent).toContain('个人中心')
    expect(document.body.textContent).toContain('账号与安全')
    expect(document.body.textContent).toContain('AI 偏好与记忆')

    wrapper.unmount()
  })
})
