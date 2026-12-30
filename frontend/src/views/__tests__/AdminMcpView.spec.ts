import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import type { McpServer, McpServerDetailResponse, McpSummaryResponse } from '@/types'

const mockRouterPush = vi.fn()
const mockUpdateMcpServer = vi.fn().mockResolvedValue({})
const mockCreateMcpServer = vi.fn().mockResolvedValue({ id: 'srv-new', name: 'new-mcp' })
const mockDeleteMcpServer = vi.fn().mockResolvedValue(undefined)
const mockTestMcpServer = vi.fn().mockResolvedValue({ ok: true, latency_ms: 42, tools: [] })
const mockTestMcpDraft = vi.fn().mockResolvedValue({
  ok: true,
  latency_ms: 35,
  tools: [{ name: 'ping', description: 'Ping check' }],
  resources: [],
  prompts: [],
  server_info: { name: 'DraftMCP', version: '1.0' },
})
const mockTestAllMcpServers = vi.fn().mockResolvedValue({
  total: 2,
  succeeded: 1,
  failed: 1,
  results: [],
})
const mockInvokeMcpTool = vi.fn().mockResolvedValue({
  ok: true,
  is_error: false,
  tool_name: 'search_docs',
  server_id: 'srv-1',
  server_name: 'docs-hub',
  duration_ms: 58,
  output_text: '{"items":["年假制度"]}',
  content_blocks: [{ type: 'text', text: '{"items":["年假制度"]}' }],
  structured_content: null,
  truncated: false,
  error: '',
})
const mockInvalidate = vi.fn().mockResolvedValue(undefined)

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockRouterPush }),
  }
})

vi.mock('@/api/mcp', () => ({
  updateMcpServer: (...args: unknown[]) => mockUpdateMcpServer(...args),
  createMcpServer: (...args: unknown[]) => mockCreateMcpServer(...args),
  deleteMcpServer: (...args: unknown[]) => mockDeleteMcpServer(...args),
  testMcpServer: (...args: unknown[]) => mockTestMcpServer(...args),
  testMcpDraft: (...args: unknown[]) => mockTestMcpDraft(...args),
  testAllMcpServers: (...args: unknown[]) => mockTestAllMcpServers(...args),
  invokeMcpTool: (...args: unknown[]) => mockInvokeMcpTool(...args),
}))

const serversRef = ref<McpServer[]>([
  {
    id: 'srv-1',
    name: 'docs-hub',
    description: '企业文档检索连接器',
    transport: 'streamable_http',
    url: 'https://docs.example.com/mcp',
    headers_masked: { Authorization: 'Bear••••9999' },
    category: 'collaboration',
    auth_type: 'bearer',
    tool_prefix: 'docs',
    enabled: true,
    require_approval: false,
    timeout_seconds: 30,
    latency_ms: 42,
    hitl_tools: ['search_docs'],
    disabled_tools: [],
    cached_tools: [
      {
        name: 'search_docs',
        description: '检索企业文档',
        input_schema: {
          type: 'object',
          properties: {
            query: { type: 'string', description: '关键词' },
          },
          required: ['query'],
        },
        annotations: { readOnlyHint: true },
      },
    ],
    cached_resources: [{ uri: 'docs://policy', name: '员工制度', mime_type: 'text/markdown' }],
    cached_prompts: [],
    server_info: { name: 'DocsMCP', version: '2.0.0' },
    tags: ['docs'],
    effective_tool_count: 1,
    disabled_tool_count: 0,
    resource_count: 1,
    prompt_count: 0,
    bound_agent_count: 1,
    calls_7d: 12,
    conflict_tools: [],
    last_status: 'connected',
    last_error: '',
    last_checked_at: '2026-12-29T10:00:00Z',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-29T10:00:00Z',
  },
  {
    id: 'srv-2',
    name: 'legacy-erp',
    description: 'ERP 接口服务',
    transport: 'sse',
    url: 'https://erp.example.com/sse',
    headers_masked: {},
    category: 'data',
    auth_type: 'none',
    tool_prefix: '',
    enabled: true,
    require_approval: true,
    timeout_seconds: 30,
    latency_ms: 0,
    hitl_tools: [],
    disabled_tools: [],
    cached_tools: [{ name: 'query_order', description: '查询订单' }],
    cached_resources: [],
    cached_prompts: [],
    tags: ['erp'],
    effective_tool_count: 1,
    disabled_tool_count: 0,
    resource_count: 0,
    prompt_count: 0,
    bound_agent_count: 0,
    calls_7d: 0,
    conflict_tools: ['query_order'],
    last_status: 'error',
    last_error: 'Connection refused',
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-29T10:00:00Z',
  },
])

const summaryRef = ref<McpSummaryResponse>({
  total_servers: 2,
  enabled_servers: 2,
  disabled_servers: 0,
  connected_servers: 1,
  error_servers: 1,
  unknown_servers: 0,
  total_tools: 2,
  effective_tools: 2,
  disabled_tools: 0,
  total_resources: 1,
  total_prompts: 0,
  hitl_protected_tools: 2,
  conflict_count: 1,
  conflicts: [{ tool_name: 'query_order', servers: [{ id: 'srv-2', name: 'legacy-erp' }] }],
  calls_7d: 12,
  calls_30d: 30,
  errors_30d: 2,
  avg_latency_ms: 88,
  enable_mcp_tools: false,
  hitl_enforced: true,
})

vi.mock('@/queries/mcp', () => ({
  useMcpServersQuery: () => ({ data: serversRef }),
  useMcpSummaryQuery: () => ({ data: summaryRef }),
  useMcpServerDetailQuery: (serverIdRef: { value: string | null }) => ({
    data: computed<McpServerDetailResponse>(() => {
      const target = serversRef.value.find((s) => s.id === serverIdRef.value) ?? serversRef.value[0]
      return {
        server: target,
        conflicts: [],
        bound_agents: [{ id: 'ag-1', name: '行政助理', status: 'active', is_default: false }],
        stats: {
          calls_7d: 12,
          calls_30d: 30,
          errors_30d: 1,
          success_rate: 96.7,
          avg_latency_ms: 65,
        },
        top_tools: [{ name: 'docs__search_docs', calls: 30, errors: 1, avg_latency_ms: 65 }],
        recent_calls: [],
        recent_audits: [],
      }
    }),
  }),
  useInvalidateMcpServers: () => mockInvalidate,
}))

import AdminMcpView from '@/views/AdminMcpView.vue'
import McpServerDetailSheet from '@/components/mcp/McpServerDetailSheet.vue'
import McpServerFormDialog from '@/components/mcp/McpServerFormDialog.vue'
import McpToolPlaygroundDialog from '@/components/mcp/McpToolPlaygroundDialog.vue'

describe('AdminMcpView & MCP components', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('shows disabled banner, KPI cards, and filters by search/KPI', async () => {
    const wrapper = mount(AdminMcpView, {
      global: {
        stubs: {
          McpServerFormDialog: true,
          McpServerDetailSheet: true,
          McpToolPlaygroundDialog: true,
          ConfirmDialog: true,
        },
      },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('enable_mcp_tools')
    expect(wrapper.text()).toContain('docs-hub')
    expect(wrapper.text()).toContain('legacy-erp')

    // Click runtime settings button inside banner
    const bannerBtn = wrapper.findAll('button').find((b) => b.text().includes('前往系统设置开启'))
    expect(bannerBtn).toBeDefined()
    await bannerBtn!.trigger('click')
    expect(mockRouterPush).toHaveBeenCalledWith({ path: '/settings', query: { tab: 'runtime' } })

    // Filter by error KPI card
    const errCard = wrapper.findAll('button').find((b) => b.text().includes('7d 调用与异常'))
    await errCard!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('docs-hub')
    expect(wrapper.text()).toContain('legacy-erp')

    // Reset and search
    await wrapper
      .findAll('button')
      .find((b) => b.text() === '重置')!
      .trigger('click')
    await wrapper.find('input[placeholder*="搜索名称"]').setValue('docs-hub')
    await flushPromises()
    expect(wrapper.text()).toContain('docs-hub')
    expect(wrapper.text()).not.toContain('legacy-erp')

    // Batch health check
    const batchBtn = wrapper.findAll('button').find((b) => b.text().includes('批量巡检'))
    await batchBtn!.trigger('click')
    expect(mockTestAllMcpServers).toHaveBeenCalledWith(false)
  })

  it('supports pre-save draft probe in McpServerFormDialog', async () => {
    const wrapper = mount(McpServerFormDialog, {
      props: { open: true, server: null },
      global: {
        stubs: {
          Dialog: { template: '<div><slot /></div>' },
          DialogContent: { template: '<div><slot /></div>' },
          DialogHeader: { template: '<div><slot /></div>' },
          DialogTitle: { template: '<div><slot /></div>' },
          DialogDescription: { template: '<div><slot /></div>' },
          DialogFooter: { template: '<div><slot /></div>' },
        },
      },
    })
    await flushPromises()
    const urlInput = wrapper.find('input[placeholder*="mcp.example.com"]')
    await urlInput.setValue('https://probe.example.com/mcp')
    const probeBtn = wrapper.findAll('button').find((b) => b.text().includes('测试草稿连通性'))
    await probeBtn!.trigger('click')
    await flushPromises()
    expect(mockTestMcpDraft).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('发现 1 工具')
  })

  it('locks HITL switch when require_approval is enabled in McpServerDetailSheet', async () => {
    const wrapper = mount(McpServerDetailSheet, {
      props: { open: true, serverId: 'srv-2', initialServer: serversRef.value[1] },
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
    expect(wrapper.text()).toContain('query_order')
    expect(wrapper.text()).toContain('整服强制人工审批')
    expect(wrapper.text()).toContain('审批(整服锁定)')
    const lockedSwitch = wrapper.find('button[role="switch"][disabled]')
    expect(lockedSwitch.exists()).toBe(true)
  })

  it('renders prefixed tool and toggles disabled_tools in McpServerDetailSheet', async () => {
    const wrapper = mount(McpServerDetailSheet, {
      props: { open: true, serverId: 'srv-1', initialServer: serversRef.value[0] },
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
    expect(wrapper.text()).toContain('docs__search_docs')
    expect(wrapper.text()).toContain('在线试跑')
    const switches = wrapper.findAll('button[role="switch"]')
    expect(switches.length).toBeGreaterThanOrEqual(2)
    await switches[1].trigger('click')
    await flushPromises()
    expect(mockUpdateMcpServer).toHaveBeenCalledWith('srv-1', {
      disabled_tools: ['search_docs'],
    })
  })

  it('runs tool via form schema in McpToolPlaygroundDialog', async () => {
    const wrapper = mount(McpToolPlaygroundDialog, {
      props: {
        open: true,
        server: serversRef.value[0],
        tool: serversRef.value[0].cached_tools[0],
      },
      global: {
        stubs: {
          Dialog: { template: '<div><slot /></div>' },
          DialogContent: { template: '<div><slot /></div>' },
          DialogHeader: { template: '<div><slot /></div>' },
          DialogTitle: { template: '<div><slot /></div>' },
          DialogDescription: { template: '<div><slot /></div>' },
          DialogFooter: { template: '<div><slot /></div>' },
        },
      },
    })
    await flushPromises()
    await wrapper.find('input[placeholder*="输入 query"]').setValue('年假')
    const runBtn = wrapper.findAll('button').find((b) => b.text().includes('执行试跑'))
    await runBtn!.trigger('click')
    await flushPromises()
    expect(mockInvokeMcpTool).toHaveBeenCalledWith('srv-1', 'search_docs', { query: '年假' })
    expect(wrapper.text()).toContain('执行成功')
    expect(wrapper.text()).toContain('年假制度')
  })
})
