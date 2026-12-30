import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { computed, ref } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import type { ConversationFolder } from '@/types'

if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

const mockFolders = ref<ConversationFolder[]>([])
const mockInvalidateFolders = vi.fn().mockResolvedValue(undefined)
const mockRouterPush = vi.fn()

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ path: '/' }),
    useRouter: () => ({ push: mockRouterPush }),
  }
})

vi.mock('@/queries/folders', () => ({
  useFoldersQuery: () => ({
    data: computed(() => mockFolders.value),
    isLoading: ref(false),
  }),
  useInvalidateFolders: () => mockInvalidateFolders,
}))

vi.mock('@/queries/documents', () => ({
  useKnowledgeBasesQuery: () => ({
    data: computed(() => []),
    isLoading: ref(false),
  }),
}))

vi.mock('@/api/folders', () => ({
  createFolder: vi.fn(),
  updateFolder: vi.fn(),
  reorderFolders: vi.fn().mockResolvedValue([]),
  deleteFolder: vi.fn().mockResolvedValue({
    status: 'deleted',
    mode: 'uncategorize',
    affected_conversations: 0,
    target_folder_id: null,
  }),
}))

vi.mock('@/api/chat', () => ({
  createChatStream: vi.fn(),
  resumeChatStream: vi.fn(),
  createConversationApi: vi.fn(),
  generateTitle: vi.fn().mockResolvedValue('新标题'),
  fetchConversations: vi.fn().mockResolvedValue([]),
  fetchConversationListPayload: vi.fn().mockResolvedValue({ conversations: [], archived_count: 0 }),
  fetchConversationMessages: vi.fn().mockResolvedValue([]),
  deleteConversation: vi.fn().mockResolvedValue(undefined),
  saveConversationTitle: vi.fn().mockResolvedValue(undefined),
  updateConversationMeta: vi.fn(),
  bulkConversationAction: vi.fn().mockResolvedValue({
    status: 'ok',
    action: 'archive',
    affected: 0,
    folder_id: null,
  }),
  regenerateConversationTitle: vi.fn().mockResolvedValue('AI 标题'),
  bulkDeleteMessages: vi.fn().mockResolvedValue(undefined),
  clearConversationMessages: vi.fn().mockResolvedValue(undefined),
  deleteMessagesFrom: vi.fn().mockResolvedValue(undefined),
  resolveMessageHitl: vi.fn().mockResolvedValue({ hitl: null }),
  forkConversationApi: vi.fn(),
  switchMessageVariantApi: vi.fn(),
  updateMessageFeedbackApi: vi.fn(),
}))

import SidebarFoldersSection from '../SidebarFoldersSection.vue'

function mountSection(collapsed = false) {
  return mount(
    {
      components: { SidebarFoldersSection, TooltipProvider },
      template: `<TooltipProvider><SidebarFoldersSection :collapsed="${collapsed}" /></TooltipProvider>`,
    },
    {
      attachTo: document.body,
    },
  )
}

describe('SidebarFoldersSection', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
    vi.clearAllMocks()

    const auth = useAuthStore()
    auth.token = 'tok'

    mockFolders.value = [
      {
        id: 'f-budget',
        name: 'Q3 预算评审',
        description: '财务分析',
        icon: 'briefcase',
        color: 'emerald',
        is_pinned: true,
        sort_order: 0,
        default_mode: 'rag',
        default_kb_ids: ['kb-1'],
        system_prompt: '以财务视角作答',
        has_instructions: true,
        conversation_count: 1,
        archived_count: 0,
        pinned_count: 0,
        created_at: '2026-12-20T00:00:00Z',
        updated_at: '2026-12-29T00:00:00Z',
      },
      {
        id: 'f-empty',
        name: '研发规范',
        description: '',
        icon: 'code',
        color: 'sky',
        is_pinned: false,
        sort_order: 1,
        default_mode: null,
        default_kb_ids: [],
        system_prompt: '',
        has_instructions: false,
        conversation_count: 0,
        archived_count: 0,
        pinned_count: 0,
        created_at: '2026-12-21T00:00:00Z',
        updated_at: '2026-12-21T00:00:00Z',
      },
    ]

    const chat = useChatStore()
    const now = new Date()
    const old = new Date(now.getTime() - 10 * 24 * 60 * 60 * 1000)
    chat.conversations = [
      {
        id: 'c-in-folder',
        title: '预算偏差分析报告',
        folder_id: 'f-budget',
        messages: [],
        is_pinned: false,
        createdAt: now,
        updatedAt: now,
      },
      {
        id: 'c-pinned',
        title: '重要置顶问题',
        folder_id: null,
        messages: [],
        is_pinned: true,
        createdAt: old,
        updatedAt: old,
      },
      {
        id: 'c-today',
        title: '今日临时问答',
        folder_id: null,
        messages: [],
        is_pinned: false,
        createdAt: now,
        updatedAt: now,
      },
      {
        id: 'c-older',
        title: '历史旧对话',
        folder_id: null,
        messages: [],
        is_pinned: false,
        createdAt: old,
        updatedAt: old,
      },
    ]
  })

  it('renders folders with counts and groups uncategorized conversations by time buckets', () => {
    const wrapper = mountSection(false)
    const text = wrapper.text()

    expect(text).toContain('Q3 预算评审')
    expect(text).toContain('研发规范')
    expect(text).toContain('预算偏差分析报告')
    expect(text).toContain('未归类对话')
    expect(text).toContain('置顶')
    expect(text).toContain('今天')
    expect(text).toContain('更早')
    wrapper.unmount()
  })

  it('persists folder collapse state in localStorage and auto-expands on filter', async () => {
    const wrapper = mountSection(false)
    const folderBtn = wrapper.findAll('button').find((b) => b.text().includes('Q3 预算评审'))
    expect(folderBtn).toBeTruthy()
    await folderBtn!.trigger('click')
    await flushPromises()

    const saved = JSON.parse(localStorage.getItem('eai_collapsed_folders_v1') || '{}')
    expect(saved['f-budget']).toBe(true)

    // Toggle filter and search for conversation title inside collapsed folder
    await wrapper.find('button[aria-label="筛选对话"]').trigger('click')
    await flushPromises()
    const input = wrapper.find('input[placeholder="筛选文件夹或对话..."]')
    await input.setValue('偏差分析')
    await flushPromises()

    expect(wrapper.text()).toContain('Q3 预算评审')
    expect(wrapper.text()).toContain('预算偏差分析报告')
    // Non-matching empty folder should be hidden during search
    expect(wrapper.text()).not.toContain('研发规范')

    // Searching non-matching string shows empty hint + ⌘K search action
    await input.setValue('绝对不存在的关键词XYZ')
    await flushPromises()
    expect(wrapper.text()).toContain('用 ⌘K 搜索历史消息正文')
    wrapper.unmount()
  })

  it('toggles batch selection toolbar and renders collapsed Popover trigger', async () => {
    const wrapper = mountSection(false)
    await wrapper.find('button[aria-label="批量整理对话"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('全选')
    expect(wrapper.find('button[aria-label="批量移动"]').exists()).toBe(true)
    expect(wrapper.find('button[aria-label="批量归档"]').exists()).toBe(true)
    expect(wrapper.find('button[aria-label="批量删除"]').exists()).toBe(true)
    wrapper.unmount()

    const collapsedWrapper = mountSection(true)
    const trigger = collapsedWrapper.find('button[aria-label="对话文件夹"]')
    expect(trigger.exists()).toBe(true)
    expect(trigger.classes()).toContain('size-8')
    collapsedWrapper.unmount()
  })
})
