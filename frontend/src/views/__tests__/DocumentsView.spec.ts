import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'
import type { DocumentInfo, KnowledgeBase, KnowledgeSummary, StorageDiagnostics } from '@/types'

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

const mockRouterPush = vi.fn()
const mockInvalidate = vi.fn().mockResolvedValue(undefined)
const mockCleanupOrphans = vi.fn().mockResolvedValue({
  deleted_count: 1,
  freed_bytes: 2048,
  deleted_keys: ['orphan/old.txt'],
})
const mockReindexKb = vi.fn().mockResolvedValue({
  status: 'accepted',
  job_id: 'job-1',
  kb_id: 'kb-1',
  mode: 'reembed',
})
const mockBatchActionDocs = vi.fn().mockResolvedValue({
  status: 'ok',
  action: 'disable',
  affected: 1,
  skipped: 0,
})
const mockTestRetrievalDetailed = vi.fn().mockResolvedValue({
  hits: [
    {
      chunk_id: 'c-1',
      kb_id: 'kb-1',
      kb_name: '默认知识库',
      doc_id: 'doc-1',
      source: 'policy.md',
      chunk_index: 0,
      content: '员工每年享有 10 天带薪年假。',
      score: 0.032,
      vec_score: 0.88,
      lex_score: 0.65,
      vector_score: 0.88,
      bm25_score: 0.65,
      rrf_score: 0.032,
      rerank_score: 0.91,
      match_type: 'hybrid',
      metadata: { h1: '休假制度' },
    },
  ],
  latencyMs: 28,
  mode: 'hybrid',
})

const kbsRef = ref<KnowledgeBase[]>([
  {
    id: 'kb-1',
    name: '默认知识库',
    description: '全员制度与手册',
    visibility: 'public',
    allowed_departments: [],
    chunk_size: 1000,
    chunk_overlap: 200,
    chunk_strategy: 'smart_markdown',
    custom_separator: '',
    storage_quota_mb: 50,
    tags: ['制度'],
    is_archived: false,
    embedding_model: 'text-embedding-3-small',
    doc_count: 1,
    ready_doc_count: 1,
    processing_doc_count: 0,
    failed_doc_count: 0,
    disabled_doc_count: 0,
    chunk_count: 3,
    vectorized_chunk_count: 2,
    vector_coverage_pct: 66.7,
    storage_bytes: 1024 * 1024,
    member_count: 0,
    bound_agent_count: 1,
    bound_api_key_count: 0,
    bound_eval_dataset_count: 0,
    index_health: 'partial_vector',
    created_at: '2026-12-20T00:00:00Z',
    updated_at: '2026-12-29T00:00:00Z',
  },
])

const docsRef = ref<DocumentInfo[]>([
  {
    id: 'doc-1',
    kb_id: 'kb-1',
    kb_name: '默认知识库',
    filename: 'policy.md',
    content_type: 'md',
    size: 2048,
    file_hash: 'abc123',
    status: 'ready',
    progress: 100,
    error_message: '',
    chunk_count: 3,
    is_enabled: true,
    source_type: 'upload',
    tags: ['HR'],
    version: 2,
    char_count: 500,
    token_count: 180,
    embedding_model: 'text-embedding-3-small',
    embedding_dim: 1536,
    uploaded_at: '2026-12-28T00:00:00Z',
    updated_at: '2026-12-29T00:00:00Z',
  },
])

const summaryRef = ref<KnowledgeSummary>({
  total_kbs: 1,
  active_kbs: 1,
  archived_kbs: 0,
  drifted_kb_count: 1,
  total_docs: 1,
  ready_docs: 1,
  processing_docs: 0,
  failed_docs: 0,
  disabled_docs: 0,
  total_chunks: 3,
  vectorized_chunks: 2,
  vector_coverage_pct: 66.7,
  total_storage_bytes: 1024 * 1024,
  storage_backend: 'local',
  disk_free_bytes: 10 * 1024 * 1024 * 1024,
  disk_total_bytes: 50 * 1024 * 1024 * 1024,
  current_embedding_model: 'text-embedding-3-small',
  embedding_status: {
    provider: 'openai',
    model: 'text-embedding-3-small',
    ready: false,
    reason: 'no_api_key',
  },
})

const diagRef = ref<StorageDiagnostics>({
  storage: {
    backend: 'local',
    root_dir: '/app/data/documents',
    disk_total_bytes: 50 * 1024 * 1024 * 1024,
    disk_used_bytes: 40 * 1024 * 1024 * 1024,
    disk_free_bytes: 10 * 1024 * 1024 * 1024,
    object_count: 2,
    objects_total_bytes: 4096,
  },
  orphan_count: 1,
  orphan_total_bytes: 2048,
  orphan_files: [{ key: 'orphan/old.txt', size_bytes: 2048, updated_at: '2026-12-29T00:00:00Z' }],
  missing_count: 0,
  missing_files: [],
  embedding_distribution: [
    { model: 'text-embedding-3-small', dim: 1536, chunk_count: 2, is_current: true },
    { model: '未向量化', dim: 0, chunk_count: 1, is_current: false },
  ],
  current_embedding_model: 'text-embedding-3-small',
  embedding_status: {
    provider: 'openai',
    model: 'text-embedding-3-small',
    ready: false,
    reason: 'no_api_key',
  },
  per_kb_breakdown: kbsRef.value,
})

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRouter: () => ({ push: mockRouterPush }),
  }
})

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    hasPermission: () => true,
    isAdmin: true,
    effectiveIsAdmin: true,
  }),
}))

vi.mock('@/api/knowledge', () => ({
  cleanupOrphanFiles: (...args: unknown[]) => mockCleanupOrphans(...args),
  deleteKnowledgeBase: vi.fn().mockResolvedValue({ status: 'deleted' }),
  getKbBindings: vi.fn().mockResolvedValue({
    kb_id: 'kb-1',
    kb_name: '默认知识库',
    agents: [],
    api_keys: [],
    eval_datasets: [],
    total_bindings: 0,
  }),
  reindexKnowledgeBase: (...args: unknown[]) => mockReindexKb(...args),
  retryDocument: vi.fn().mockResolvedValue(undefined),
  testRetrievalDetailed: (...args: unknown[]) => mockTestRetrievalDetailed(...args),
  updateKnowledgeBase: vi.fn().mockResolvedValue({}),
  listKbDepartments: vi.fn().mockResolvedValue(['研发部', '默认部门']),
  listKbMemberCandidates: vi.fn().mockResolvedValue([]),
  listKbMembers: vi.fn().mockResolvedValue([]),
  updateKbMembers: vi.fn().mockResolvedValue([]),
  previewChunks: vi.fn().mockResolvedValue({
    strategy: 'smart_markdown',
    chunk_size: 1000,
    chunk_overlap: 200,
    total_chunks: 1,
    total_tokens: 10,
    avg_tokens: 10,
    min_tokens: 10,
    max_tokens: 10,
    truncated: false,
    chunks: [],
  }),
  createKnowledgeBase: vi.fn().mockImplementation(async () => kbsRef.value[0]),
  saveRetrievalToEval: vi.fn().mockResolvedValue({
    dataset_id: 'ds-1',
    dataset_name: '回归集',
    created_dataset: true,
    case_id: 'c-1',
    case_count: 1,
  }),
}))

vi.mock('@/api/documents', () => ({
  batchActionDocuments: (...args: unknown[]) => mockBatchActionDocs(...args),
  deleteDocument: vi.fn().mockResolvedValue(undefined),
  fetchDocumentBlob: vi.fn().mockResolvedValue(new Blob(['test'])),
  updateDocument: vi.fn().mockResolvedValue({}),
  getDocumentDetail: vi.fn().mockImplementation(async () => ({
    ...docsRef.value[0],
    original_content: '正文',
    chunks: [],
  })),
  listDocumentChunks: vi
    .fn()
    .mockResolvedValue({ doc_id: 'doc-1', total: 0, page: 1, page_size: 20, items: [] }),
  createDocumentChunk: vi.fn().mockResolvedValue({}),
  updateDocumentChunk: vi.fn().mockResolvedValue({}),
  deleteDocumentChunk: vi.fn().mockResolvedValue(undefined),
  replaceDocumentFile: vi.fn().mockImplementation(async () => docsRef.value[0]),
  uploadDocumentsBulk: vi
    .fn()
    .mockResolvedValue({ total: 1, success: 1, skipped: 0, failed: 0, results: [] }),
  createTextDocument: vi.fn().mockImplementation(async () => docsRef.value[0]),
}))

vi.mock('@/queries/documents', () => ({
  useKnowledgeBasesQuery: () => ({ data: kbsRef, refetch: vi.fn() }),
  useDocumentsQuery: () => ({ data: docsRef, refetch: vi.fn() }),
  useKnowledgeSummaryQuery: () => ({ data: summaryRef, refetch: vi.fn() }),
  useStorageDiagnosticsQuery: () => ({ data: diagRef, refetch: vi.fn() }),
  useKbDepartmentsQuery: () => ({ data: ref(['研发部', '默认部门']) }),
  useKbMemberCandidatesQuery: () => ({ data: ref([]) }),
  useInvalidateKnowledgeBases: () => mockInvalidate,
  useInvalidateDocuments: () => mockInvalidate,
  useInvalidateKnowledgeSummary: () => mockInvalidate,
  useInvalidateStorageDiagnostics: () => mockInvalidate,
}))

vi.mock('@/queries/evals', () => ({
  useEvalDatasetsQuery: () => ({ data: ref([]) }),
  useInvalidateEvals: () => mockInvalidate,
}))

import DocumentsView from '../DocumentsView.vue'

describe('DocumentsView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('renders KPI cards, embedding warning banner, KB card, and document row', async () => {
    const wrapper = mount(DocumentsView, {
      global: {
        stubs: {
          TransitionGroup: { template: '<div><slot /></div>' },
        },
      },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('知识库存储')
    expect(wrapper.text()).toContain('嵌入引擎当前未就绪')
    expect(wrapper.text()).toContain('默认知识库')
    expect(wrapper.text()).toContain('policy.md')
    expect(wrapper.text()).toContain('v2')
    expect(wrapper.text()).toContain('66.7%')
  })

  it('runs retrieval playground and displays latency and highlighted hit', async () => {
    const wrapper = mount(DocumentsView, {
      global: {
        stubs: {
          TransitionGroup: { template: '<div><slot /></div>' },
        },
      },
    })
    await flushPromises()

    const playgroundTab = wrapper.findAll('button').find((b) => b.text().includes('召回测试工坊'))
    expect(playgroundTab).toBeTruthy()
    await playgroundTab!.trigger('mousedown', { button: 0 })
    await playgroundTab!.trigger('click')
    await flushPromises()

    const input = wrapper.find('input[placeholder*="测试混合检索"]')
    await input.setValue('年假')
    await input.trigger('keydown.enter')
    await flushPromises()

    expect(mockTestRetrievalDetailed).toHaveBeenCalled()
    expect(wrapper.text()).toContain('28ms')
    expect(wrapper.text()).toContain('员工每年享有 10 天带薪年假')
    expect(wrapper.text()).toContain('沉淀至评测集')
  })

  it('renders storage health tab with diagnostics and orphan count', async () => {
    const wrapper = mount(DocumentsView, {
      global: {
        stubs: {
          TransitionGroup: { template: '<div><slot /></div>' },
        },
      },
    })
    await flushPromises()

    const healthTab = wrapper.findAll('button').find((b) => b.text().includes('存储与索引健康'))
    expect(healthTab).toBeTruthy()
    await healthTab!.trigger('mousedown', { button: 0 })
    await healthTab!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('孤儿磁盘文件')
    expect(wrapper.text()).toContain('orphan/old.txt')
    expect(wrapper.text()).toContain('嵌入模型与维度分布')
    expect(wrapper.text()).toContain('重算向量')
  })
})
