import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import type { PermissionCatalog, UserInfo } from '@/types'

const mockUsers = ref<UserInfo[]>([])
const mockLoading = ref(false)
const mockCatalog = ref<PermissionCatalog>({
  groups: [
    {
      group: 'knowledge',
      label: '知识库',
      perms: [
        { key: 'knowledge.view', label: '查看知识库与文档' },
        { key: 'knowledge.manage', label: '管理知识库与权限' },
      ],
    },
    {
      group: 'users',
      label: '用户管理',
      perms: [
        { key: 'users.view', label: '查看用户列表' },
        { key: 'users.edit', label: '编辑用户' },
      ],
    },
  ],
  templates: [
    {
      key: 'kb_admin',
      label: '知识库管理员',
      description: '负责知识库维护与权限管理',
      permissions: ['knowledge.view', 'knowledge.manage'],
    },
  ],
})

vi.mock('@/queries/users', () => ({
  useUsersQuery: () => ({
    data: computed(() => mockUsers.value),
    isLoading: computed(() => mockLoading.value),
    isPending: computed(() => mockLoading.value),
  }),
  usePermissionsCatalogQuery: () => ({
    data: computed(() => mockCatalog.value),
    isLoading: computed(() => false),
  }),
  useInvalidateUsers: () => vi.fn().mockResolvedValue(undefined),
}))

vi.mock('@/queries/workspaces', () => ({
  useWorkspacesQuery: () => ({
    data: computed(() => ({
      active_workspace_id: 'ws-default',
      items: [
        {
          id: 'ws-default',
          name: '默认企业空间',
          slug: 'default',
          monthly_token_quota: 10_000_000,
          sso_conflict_enabled: true,
          fernet_mask_enabled: true,
          hitl_enforced: true,
          is_default: true,
        },
      ],
      quota: {
        used_tokens_30d: 1_500_000,
        monthly_token_quota: 10_000_000,
        percent: 15,
      },
    })),
  }),
}))

vi.mock('@/api/users', () => ({
  batchDeleteUsers: vi.fn().mockResolvedValue({ deleted: 1 }),
  batchUpdateUsers: vi.fn().mockResolvedValue({ updated: 1 }),
  deleteUser: vi.fn().mockResolvedValue(undefined),
  forceLogoutUser: vi.fn().mockResolvedValue(undefined),
  updateUser: vi.fn().mockResolvedValue({}),
  createAdmin: vi.fn().mockResolvedValue({}),
  createEmployee: vi.fn().mockResolvedValue({}),
  updateAdminPermissions: vi.fn().mockResolvedValue({}),
  fetchUserKnowledgeBases: vi.fn().mockResolvedValue([]),
  fetchUserStats: vi
    .fn()
    .mockResolvedValue({ conversations: 0, messages: 0, facts: 0, summaries: 0 }),
  fetchUserMessages: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  fetchUserFacts: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  fetchUserSummaries: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  checkEmployeeIds: vi.fn().mockResolvedValue([]),
  batchImportUsers: vi.fn().mockResolvedValue({ total: 0, created: 0, failed: 0, results: [] }),
  batchImportUsersFile: vi.fn().mockResolvedValue({ total: 0, created: 0, failed: 0, results: [] }),
}))

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: vi.fn() }),
  }
})

import { createEmployee, updateUser } from '@/api/users'
import PermissionSelector from '@/components/common/PermissionSelector.vue'
import MemberCreateDialog from '@/components/users/MemberCreateDialog.vue'
import MemberDataAuditPanel from '@/components/users/MemberDataAuditPanel.vue'
import MemberDetailSheet from '@/components/users/MemberDetailSheet.vue'
import AdminUsers from '../AdminUsers.vue'

describe('AdminUsers', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockLoading.value = false
    setActivePinia(createPinia())
    const auth = useAuthStore()
    auth.user = {
      id: 'u-super',
      username: 'admin',
      role: 'super_admin',
      display_name: '系统管理员',
      department: '平台部',
      created_at: '2026-12-01T00:00:00Z',
      is_super_admin: true,
      permissions: [],
    }
    mockUsers.value = [
      {
        id: 'u-super',
        username: 'admin',
        role: 'super_admin',
        display_name: '系统管理员',
        employee_id: 'ADM-000001',
        department: '平台部',
        tokens_30d: 100_000,
        is_active: true,
        is_online: true,
        is_super_admin: true,
        permissions: [],
        created_at: '2026-12-01T00:00:00Z',
      },
      {
        id: 'u-kb',
        username: 'lin_kb',
        role: 'admin',
        display_name: '林知夏',
        employee_id: 'ADM-000002',
        department: '知识工程部',
        tokens_30d: 850_000,
        monthly_token_quota: 1_000_000,
        quota_enforce: false,
        is_active: true,
        is_online: true,
        permissions: ['knowledge.view', 'knowledge.manage'],
        created_at: '2026-12-10T00:00:00Z',
      },
      {
        id: 'u-emp',
        username: 'zhangsan',
        role: 'employee',
        display_name: '张三',
        employee_id: 'EMP-001001',
        department: '研发中心',
        tokens_30d: 600_000,
        monthly_token_quota: 500_000,
        quota_enforce: true,
        is_active: false,
        is_online: false,
        permissions: [],
        created_at: '2026-12-15T00:00:00Z',
      },
    ]
  })

  it('renders KPI cards and quota warning/exceeded indicators', async () => {
    const wrapper = mount(AdminUsers)
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('成员总数')
    expect(text).toContain('正常 2 · 已停用 1')
    expect(text).toContain('当前在线')
    expect(text).toContain('超管 1 · 授权管理员 1')
    expect(text).toContain('超额 1')
    expect(text).toContain('林知夏')
    expect(text).toContain('2 项权限')
    expect(text).toContain('预警')
    expect(text).toContain('超额')
    expect(text).toContain('硬限流')
  })

  it('filters members by search keyword', async () => {
    const wrapper = mount(AdminUsers)
    await flushPromises()

    const input = wrapper.find('input[placeholder*="搜索姓名"]')
    await input.setValue('EMP-001001')
    await flushPromises()

    expect(wrapper.text()).toContain('张三')
    expect(wrapper.text()).not.toContain('林知夏')
  })

  it('switches to RBAC tab and shows templates and permission matrix', async () => {
    const wrapper = mount(AdminUsers)
    await flushPromises()

    const rbacTabBtn = wrapper.findAll('button').find((b) => b.text().includes('RBAC 角色与权限'))
    expect(rbacTabBtn).toBeDefined()
    await rbacTabBtn!.trigger('mousedown', { button: 0 })
    await rbacTabBtn!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('内置权限模板')
    expect(wrapper.text()).toContain('知识库管理员')
    expect(wrapper.text()).toContain('knowledge.manage')
    expect(wrapper.text()).toContain('林知夏')
  })

  it('shows contextual batch action bar when selecting an editable row', async () => {
    const wrapper = mount(AdminUsers)
    await flushPromises()

    const rowCheckbox = wrapper.find('button[aria-label="选择 张三"]')
    expect(rowCheckbox.exists()).toBe(true)
    await rowCheckbox.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('已选择 1 名成员')
    expect(wrapper.text()).toContain('调部门')
    expect(wrapper.text()).toContain('设配额')
  })

  it('shows reset filters button when filtering and restores all rows', async () => {
    const wrapper = mount(AdminUsers)
    await flushPromises()

    const input = wrapper.find('input[placeholder*="搜索姓名"]')
    await input.setValue('EMP-001001')
    await flushPromises()
    expect(wrapper.text()).toContain('重置筛选')
    expect(wrapper.text()).not.toContain('林知夏')

    const resetBtn = wrapper.findAll('button').find((b) => b.text().includes('重置筛选'))
    expect(resetBtn).toBeDefined()
    await resetBtn!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('林知夏')
    expect(wrapper.text()).not.toContain('重置筛选')
  })

  it('renders loading skeleton rows during initial fetch', async () => {
    mockLoading.value = true
    mockUsers.value = []
    const wrapper = mount(AdminUsers)
    await flushPromises()

    expect(wrapper.findAll('[data-slot="skeleton"]').length).toBeGreaterThan(0)
  })

  it('handles numeric customQuota in MemberCreateDialog without throwing', async () => {
    const wrapper = mount(MemberCreateDialog, {
      props: {
        open: false,
        departments: ['默认部门'],
        permissionGroups: mockCatalog.value.groups,
        permissionTemplates: mockCatalog.value.templates ?? [],
      },
      global: {
        stubs: {
          DialogContent: { template: '<div><slot /></div>' },
          DialogHeader: { template: '<div><slot /></div>' },
          DialogTitle: { template: '<div><slot /></div>' },
          DialogDescription: { template: '<div><slot /></div>' },
          DialogFooter: { template: '<div><slot /></div>' },
          Dialog: { template: '<div><slot /></div>' },
        },
      },
    })
    await wrapper.setProps({ open: true })
    await flushPromises()

    await wrapper.find('#member-create-display-name').setValue('配额测试')
    await wrapper.find('#member-create-username').setValue('quota_num_test')
    await wrapper.find('#member-create-password').setValue('QuotaNum@123')

    const customBtn = wrapper.findAll('button').find((b) => b.text().trim() === '自定义')
    expect(customBtn).toBeDefined()
    await customBtn!.trigger('click')
    await flushPromises()

    const quotaInput = wrapper.find('#member-create-custom-quota')
    expect(quotaInput.exists()).toBe(true)
    const vm = wrapper.vm as unknown as { customQuota: string | number }
    vm.customQuota = 1_000_000
    await flushPromises()

    const submitBtn = wrapper.findAll('button').find((b) => b.text().includes('确认添加'))
    expect(submitBtn).toBeDefined()
    expect(submitBtn!.attributes('disabled')).toBeUndefined()
    await submitBtn!.trigger('click')
    await flushPromises()

    expect(createEmployee).toHaveBeenCalledWith(
      expect.objectContaining({
        username: 'quota_num_test',
        monthly_token_quota: 1_000_000,
      }),
    )
  })

  it('disables checkboxes in PermissionSelector when disabled prop is true', async () => {
    const wrapper = mount(PermissionSelector, {
      props: {
        modelValue: ['knowledge.view'],
        groups: mockCatalog.value.groups,
        disabled: true,
      },
    })
    await flushPromises()

    const buttons = wrapper.findAll('button[role="checkbox"]')
    expect(buttons.length).toBeGreaterThan(0)
    for (const btn of buttons) {
      expect(btn.attributes('disabled')).toBeDefined()
    }
    expect(wrapper.findAll('button').find((b) => b.text().trim() === '全选')).toBeUndefined()
  })

  it('hides mutating controls in MemberDataAuditPanel when readOnly is true', async () => {
    const wrapper = mount(MemberDataAuditPanel, {
      props: {
        userId: 'u-super',
        displayName: '系统管理员',
        readOnly: true,
      },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('只读审计模式（受保护账号数据不可修改）')
    expect(wrapper.text()).not.toContain('清空全部数据')
  })

  it('calls auth.fetchMe() after self profile update in MemberDetailSheet', async () => {
    const auth = useAuthStore()
    const fetchMeSpy = vi.spyOn(auth, 'fetchMe').mockResolvedValue(undefined)
    const selfUser = mockUsers.value[0]!
    vi.mocked(updateUser).mockResolvedValueOnce({ ...selfUser, display_name: '超管已更新' })

    const wrapper = mount(MemberDetailSheet, {
      props: {
        open: true,
        user: selfUser,
        departments: ['平台部'],
        workspaceQuota: 10_000_000,
        permissionGroups: mockCatalog.value.groups,
        permissionTemplates: mockCatalog.value.templates ?? [],
      },
      global: {
        stubs: {
          Sheet: { template: '<div><slot /></div>' },
          SheetContent: { template: '<div><slot /></div>' },
          SheetHeader: { template: '<div><slot /></div>' },
          SheetTitle: { template: '<div><slot /></div>' },
          SheetDescription: { template: '<div><slot /></div>' },
        },
      },
    })
    await flushPromises()

    const saveBtn = wrapper.findAll('button').find((b) => b.text().includes('保存资料与配额'))
    expect(saveBtn).toBeDefined()
    await saveBtn!.trigger('click')
    await flushPromises()

    expect(updateUser).toHaveBeenCalled()
    expect(fetchMeSpy).toHaveBeenCalledTimes(1)
  })

  it('supports interactive KPI cards for online, admins, tokens sort, quota warning badge, and total reset', async () => {
    const wrapper = mount(AdminUsers)
    await flushPromises()

    // Online card filters out offline 张三 and toggles back
    const onlineCard = wrapper.find('[data-testid="kpi-card-online"]')
    await onlineCard.trigger('click')
    await flushPromises()
    expect(onlineCard.attributes('aria-pressed')).toBe('true')
    expect(wrapper.text()).toContain('系统管理员')
    expect(wrapper.text()).toContain('林知夏')
    expect(wrapper.text()).not.toContain('张三')

    await onlineCard.trigger('click')
    await flushPromises()
    expect(onlineCard.attributes('aria-pressed')).toBe('false')
    expect(wrapper.text()).toContain('张三')

    // Admins card keeps super_admin and admin, excludes employee, toggles back
    const adminsCard = wrapper.find('[data-testid="kpi-card-admins"]')
    await adminsCard.trigger('click')
    await flushPromises()
    expect(adminsCard.attributes('aria-pressed')).toBe('true')
    expect(wrapper.text()).toContain('系统管理员')
    expect(wrapper.text()).toContain('林知夏')
    expect(wrapper.text()).not.toContain('张三')

    await adminsCard.trigger('click')
    await flushPromises()
    expect(adminsCard.attributes('aria-pressed')).toBe('false')
    expect(wrapper.text()).toContain('张三')

    // Tokens card sorts rows descending by tokens_30d
    const tokensCard = wrapper.find('[data-testid="kpi-card-tokens"]')
    await tokensCard.trigger('click')
    await flushPromises()
    expect(tokensCard.attributes('aria-pressed')).toBe('true')
    const sortedRows = wrapper.findAll('tbody tr')
    expect(sortedRows[0]!.text()).toContain('林知夏')
    expect(sortedRows[1]!.text()).toContain('张三')
    expect(sortedRows[2]!.text()).toContain('系统管理员')

    // Quota warning/exceeded badge filters to warned/exceeded members
    const warnBadge = wrapper.find('[data-testid="kpi-quota-warn-badge"]')
    await warnBadge.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('林知夏')
    expect(wrapper.text()).toContain('张三')
    expect(wrapper.text()).not.toContain('系统管理员')

    // Switch to RBAC tab and click total card to return to members tab and reset filters
    const rbacTabBtn = wrapper.findAll('button').find((b) => b.text().includes('RBAC 角色与权限'))
    expect(rbacTabBtn).toBeDefined()
    await rbacTabBtn!.trigger('mousedown', { button: 0 })
    await rbacTabBtn!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('内置权限模板')

    const totalCard = wrapper.find('[data-testid="kpi-card-total"]')
    await totalCard.trigger('click')
    await flushPromises()
    expect(totalCard.attributes('aria-pressed')).toBe('true')
    expect(wrapper.text()).toContain('系统管理员')
    expect(wrapper.text()).toContain('林知夏')
    expect(wrapper.text()).toContain('张三')
  })

  it('aligns all 8 table headers with their corresponding data columns', async () => {
    const wrapper = mount(AdminUsers)
    await flushPromises()

    const headers = wrapper.findAll('thead th')
    expect(headers).toHaveLength(8)
    expect(headers[1]!.text().trim()).toBe('成员')
    expect(headers[2]!.text().trim()).toBe('部门')
    expect(headers[3]!.text().trim()).toBe('角色与权限')
    expect(headers[4]!.text().trim()).toBe('状态')
    expect(headers[5]!.text().trim()).toBe('30 日用量 / 配额')
    expect(headers[6]!.text().trim()).toBe('最近活跃')
    expect(headers[7]!.text().trim()).toBe('操作')

    expect(headers[1]!.classes()).toContain('text-left')
    expect(headers[5]!.classes()).toContain('text-left')
    for (const idx of [0, 2, 3, 4, 6, 7]) {
      expect(headers[idx]!.classes()).toContain('text-center')
    }

    const firstRowCells = wrapper.findAll('tbody tr')[0]!.findAll('td')
    expect(firstRowCells).toHaveLength(8)
    for (const idx of [0, 2, 3, 4, 6, 7]) {
      expect(firstRowCells[idx]!.classes()).toContain('text-center')
    }
    expect(firstRowCells[3]!.find('div').classes()).toContain('justify-center')
    expect(firstRowCells[4]!.find('div').classes()).toContain('justify-center')
    expect(firstRowCells[7]!.find('div').classes()).toContain('justify-center')

    const usageBlock = firstRowCells[5]!.find('[data-testid="usage-quota-block"]')
    expect(usageBlock.exists()).toBe(true)
    expect(usageBlock.classes()).toContain('w-full')
    expect(usageBlock.classes()).not.toContain('ml-auto')
  })
})
