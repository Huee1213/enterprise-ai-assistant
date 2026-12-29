import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import type { BackgroundJobItem, JobsPageResponse, WorkerDiagnosticsResponse } from '@/types'

const mockJobs = ref<BackgroundJobItem[]>([])
const mockDiagnostics = ref<WorkerDiagnosticsResponse>({
  broker_mode: 'redis_streams',
  worker_alive: true,
  nodes: [
    {
      node_id: 'worker-host-42',
      service: 'taskiq-worker',
      hostname: 'worker-host',
      pid: 42,
      uptime_seconds: 3600,
      active_tasks: 1,
      completed_tasks: 12,
      failed_tasks: 1,
      ts: Date.now() / 1000,
    },
  ],
  queued_count: 1,
  running_count: 1,
  stale_running_count: 0,
  checked_at: '2026-12-29T06:00:00Z',
})

const mockInvalidate = vi.fn().mockResolvedValue(undefined)
const mockRetryJob = vi.fn()
const mockCancelJob = vi.fn()
const mockBatchRetry = vi.fn()
const mockCleanup = vi.fn()
const mockTriggerReindex = vi.fn()
const mockPush = vi.fn()

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockPush }),
  }
})

vi.mock('@/queries/jobs', () => ({
  useJobsPageQuery: () => ({
    data: computed<JobsPageResponse>(() => ({
      items: mockJobs.value,
      total: mockJobs.value.length,
      page: 1,
      page_size: 15,
      stats: {
        total: mockJobs.value.length,
        queued: mockJobs.value.filter((j) => j.status === 'queued').length,
        running: mockJobs.value.filter((j) => j.status === 'running').length,
        active: mockJobs.value.filter((j) => j.status === 'queued' || j.status === 'running')
          .length,
        completed: mockJobs.value.filter((j) => j.status === 'completed').length,
        failed: mockJobs.value.filter((j) => j.status === 'failed').length,
        cancelled: mockJobs.value.filter((j) => j.status === 'cancelled').length,
        success_rate: 50,
        avg_duration_seconds: 12.5,
        by_type: { doc_ingest: 1, eval_run: 1, embedding_reindex: 0 },
      },
    })),
    isLoading: computed(() => false),
  }),
  useWorkerDiagnosticsQuery: () => ({
    data: computed(() => mockDiagnostics.value),
    isLoading: computed(() => false),
  }),
  useInvalidateJobs: () => mockInvalidate,
}))

vi.mock('@/queries/health', () => ({
  useHealthQuery: () => ({
    data: computed(() => ({ worker_alive: true })),
  }),
}))

vi.mock('@/api/jobs', () => ({
  retryJob: (...args: unknown[]) => mockRetryJob(...args),
  cancelJob: (...args: unknown[]) => mockCancelJob(...args),
  deleteJob: vi.fn().mockResolvedValue(undefined),
  batchRetryJobs: (...args: unknown[]) => mockBatchRetry(...args),
  cleanupJobs: (...args: unknown[]) => mockCleanup(...args),
  triggerReindexJob: (...args: unknown[]) => mockTriggerReindex(...args),
  consumeJobsEvents: vi.fn().mockResolvedValue(undefined),
}))

import BatchesView from '@/views/BatchesView.vue'

function seedJobs(): BackgroundJobItem[] {
  return [
    {
      id: 'job-doc-1',
      job_type: 'doc_ingest',
      name: '制度手册.pdf 解析与向量化',
      status: 'failed',
      progress: 50,
      processed: 0,
      total: 8,
      target_id: 'doc-1',
      triggered_by: 'alice',
      logs: ['[10:00:00] 开始解析文档内容', '[10:00:05] ERROR: embedding service unavailable'],
      error_message: 'embedding service unavailable',
      retry_count: 1,
      cancel_requested: false,
      metadata: { kb_name: '行政制度库' },
      duration_label: '00:05',
      created_at: '2026-12-29T05:50:00Z',
    },
    {
      id: 'job-eval-2',
      job_type: 'eval_run',
      name: '评测任务 · 回归对比',
      status: 'running',
      progress: 60,
      processed: 3,
      total: 5,
      target_id: 'eval-99',
      triggered_by: 'admin',
      logs: ['[10:01:00] 开始执行评测', '[10:01:10] 已完成 3/5'],
      error_message: '',
      retry_count: 0,
      cancel_requested: false,
      metadata: {},
      duration_label: '00:10',
      created_at: '2026-12-29T05:55:00Z',
    },
  ]
}

describe('BatchesView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    mockJobs.value = seedJobs()
    const auth = useAuthStore()
    auth.user = {
      id: 'u-admin',
      username: 'admin',
      role: 'super_admin',
      is_super_admin: true,
      display_name: '管理员',
      permissions: ['batches.view', 'agent.config'],
      created_at: '2026-12-29T00:00:00Z',
    }
  })

  it('renders KPI cards, retries count badge, and expands worker diagnostics panel', async () => {
    const wrapper = mount(BatchesView)
    await flushPromises()

    expect(wrapper.text()).toContain('异步任务')
    expect(wrapper.text()).toContain('成功率 50%')
    expect(wrapper.text()).toContain('×1')

    const workerBtn = wrapper.findAll('button').find((b) => b.text().includes('节点在线'))
    expect(workerBtn).toBeTruthy()
    await workerBtn!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Worker 节点与队列诊断')
    expect(wrapper.text()).toContain('worker-host-42')
  })

  it('shows contextual batch action bar when selecting a row and triggers batch retry', async () => {
    mockBatchRetry.mockResolvedValue({ retried_count: 1, skipped_count: 0, job_ids: ['job-doc-1'] })
    const wrapper = mount(BatchesView)
    await flushPromises()

    const rowCheckbox = wrapper.find('button[aria-label*="制度手册.pdf"]')
    expect(rowCheckbox.exists()).toBe(true)
    await rowCheckbox.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('已选择 1 项任务')
    const batchRetryBtn = wrapper.findAll('button').find((b) => b.text().includes('批量重试'))
    expect(batchRetryBtn).toBeTruthy()
    await batchRetryBtn!.trigger('click')
    await flushPromises()

    expect(mockBatchRetry).toHaveBeenCalledWith({ job_ids: ['job-doc-1'] })
  })

  it('opens JobDetailSheet, filters error logs, and triggers retry or cancel', async () => {
    mockRetryJob.mockResolvedValue({ ...mockJobs.value[0], status: 'completed', retry_count: 2 })
    const wrapper = mount(BatchesView, {
      global: {
        stubs: {
          Sheet: { props: ['open'], template: '<div v-if="open"><slot /></div>' },
          SheetContent: { template: '<div><slot /></div>' },
          SheetHeader: { template: '<div><slot /></div>' },
          SheetTitle: { template: '<div><slot /></div>' },
          SheetDescription: { template: '<div><slot /></div>' },
        },
      },
    })
    await flushPromises()

    const logBtns = wrapper.findAll('button').filter((b) => b.text().trim() === '日志')
    await logBtns[0]!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('行政制度库')
    expect(wrapper.text()).toContain('开始解析文档内容')
    expect(wrapper.text()).toContain('ERROR: embedding service unavailable')

    // Filter logs by keyword
    const logSearch = wrapper.find('input[placeholder="筛选日志关键字..."]')
    await logSearch.setValue('embedding')
    await flushPromises()
    expect(wrapper.text()).not.toContain('开始解析文档内容')
    expect(wrapper.text()).toContain('ERROR: embedding service unavailable')

    const retryBtn = wrapper.findAll('button').find((b) => b.text().includes('重试任务'))
    expect(retryBtn).toBeTruthy()
    await retryBtn!.trigger('click')
    await flushPromises()
    expect(mockRetryJob).toHaveBeenCalledWith('job-doc-1')
  })

  it('navigates directly to eval report from eval_run job row', async () => {
    const wrapper = mount(BatchesView)
    await flushPromises()

    const reportBtn = wrapper.findAll('button').find((b) => b.text().includes('查看报告'))
    expect(reportBtn).toBeTruthy()
    await reportBtn!.trigger('click')
    expect(mockPush).toHaveBeenCalledWith({ path: '/evaluations', query: { run: 'eval-99' } })
  })
})
