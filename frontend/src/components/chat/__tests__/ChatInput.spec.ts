import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import type { KnowledgeBase } from '@/types'
import ChatInput from '../ChatInput.vue'

describe('ChatInput', () => {
  it('emits send on Enter without Shift or IME composition', async () => {
    const wrapper = mount(ChatInput)
    const textarea = wrapper.find('textarea')
    await textarea.setValue('你好，请问年假政策？')
    await textarea.trigger('keydown', { key: 'Enter', shiftKey: false, isComposing: false })
    expect(wrapper.emitted('send')).toEqual([['你好，请问年假政策？']])
  })

  it('does not emit send on Shift+Enter', async () => {
    const wrapper = mount(ChatInput)
    const textarea = wrapper.find('textarea')
    await textarea.setValue('多行输入')
    await textarea.trigger('keydown', { key: 'Enter', shiftKey: true, isComposing: false })
    expect(wrapper.emitted('send')).toBeUndefined()
  })

  it('does not emit send during IME composition (e.g. Chinese pinyin Enter)', async () => {
    const wrapper = mount(ChatInput)
    const textarea = wrapper.find('textarea')
    await textarea.setValue('pinyin')
    await textarea.trigger('keydown', { key: 'Enter', shiftKey: false, isComposing: true })
    expect(wrapper.emitted('send')).toBeUndefined()
  })

  it('shows stop button while streaming and emits stop on click', async () => {
    const wrapper = mount(ChatInput, { props: { isStreaming: true, disabled: true } })
    const stopBtn = wrapper.find('button[aria-label="停止响应"]')
    expect(stopBtn.exists()).toBe(true)
    await stopBtn.trigger('click')
    expect(wrapper.emitted('stop')).toHaveLength(1)
  })

  it('disables send button when input is empty and enables it with text', async () => {
    const wrapper = mount(ChatInput)
    const sendBtn = wrapper.find('button[aria-label="发送消息"]')
    expect(sendBtn.attributes('disabled')).toBeDefined()
    await wrapper.find('textarea').setValue('测试消息')
    expect(sendBtn.attributes('disabled')).toBeUndefined()
  })

  it('emits toggleCanvas when clicking 协作画布 button', async () => {
    const wrapper = mount(ChatInput, { props: { canvasOpen: false } })
    const canvasBtn = wrapper.findAll('button').find((b) => b.text().includes('协作画布'))
    expect(canvasBtn).toBeDefined()
    await canvasBtn!.trigger('click')
    expect(wrapper.emitted('toggleCanvas')).toHaveLength(1)
  })

  it('displays Agent 模式 or 纯 RAG 模式 based on agentMode prop', () => {
    const agentWrapper = mount(ChatInput, { props: { agentMode: true } })
    expect(agentWrapper.text()).toContain('Agent 模式')
    const ragWrapper = mount(ChatInput, { props: { agentMode: false } })
    expect(ragWrapper.text()).toContain('纯 RAG 模式')
  })

  it('displays total KB count when none selected and selected count otherwise', () => {
    const knowledgeBases: KnowledgeBase[] = [
      {
        id: 'kb-1',
        name: '规章制度',
        description: '',
        visibility: 'public',
        allowed_departments: [],
        chunk_size: 1000,
        chunk_overlap: 200,
        chunk_strategy: 'smart_markdown',
        custom_separator: '',
        storage_quota_mb: null,
        tags: [],
        is_archived: false,
        embedding_model: 'local/BAAI/bge-small-en-v1.5',
        doc_count: 5,
        ready_doc_count: 5,
        processing_doc_count: 0,
        failed_doc_count: 0,
        disabled_doc_count: 0,
        chunk_count: 20,
        vectorized_chunk_count: 20,
        vector_coverage_pct: 100,
        storage_bytes: 0,
        member_count: 0,
        bound_agent_count: 0,
        bound_api_key_count: 0,
        bound_eval_dataset_count: 0,
        index_health: 'healthy',
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      },
      {
        id: 'kb-2',
        name: '产品手册',
        description: '',
        visibility: 'public',
        allowed_departments: [],
        chunk_size: 1000,
        chunk_overlap: 200,
        chunk_strategy: 'smart_markdown',
        custom_separator: '',
        storage_quota_mb: null,
        tags: [],
        is_archived: false,
        embedding_model: 'local/BAAI/bge-small-en-v1.5',
        doc_count: 3,
        ready_doc_count: 3,
        processing_doc_count: 0,
        failed_doc_count: 0,
        disabled_doc_count: 0,
        chunk_count: 12,
        vectorized_chunk_count: 12,
        vector_coverage_pct: 100,
        storage_bytes: 0,
        member_count: 0,
        bound_agent_count: 0,
        bound_api_key_count: 0,
        bound_eval_dataset_count: 0,
        index_health: 'healthy',
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      },
    ]
    const allWrapper = mount(ChatInput, { props: { knowledgeBases, selectedKbIds: [] } })
    expect(allWrapper.text()).toContain('全部知识库 (2)')
    const selectedWrapper = mount(ChatInput, {
      props: { knowledgeBases, selectedKbIds: ['kb-1'] },
    })
    expect(selectedWrapper.text()).toContain('已选知识库 (1)')
  })

  it('renders upload button instead of lightning icon and configures file/folder inputs', () => {
    const wrapper = mount(ChatInput)
    const uploadBtn = wrapper.find('button[aria-label="上传文件或文件夹"]')
    expect(uploadBtn.exists()).toBe(true)

    const inputs = wrapper.findAll('input[type="file"]')
    expect(inputs).toHaveLength(2)

    const fileInput = inputs[0]
    expect(fileInput.attributes('multiple')).toBeDefined()
    const accept = fileInput.attributes('accept') || ''
    for (const ext of ['.pdf', '.docx', '.xlsx', '.pptx', '.md', '.json', '.png', '.jpg']) {
      expect(accept).toContain(ext)
    }

    const folderInput = inputs[1]
    expect(folderInput.attributes('multiple')).toBeDefined()
    expect(folderInput.attributes('webkitdirectory')).toBeDefined()
  })

  it('emits uploadFiles with source file when selecting files', async () => {
    const wrapper = mount(ChatInput)
    const fileInput = wrapper.findAll('input[type="file"]')[0]
    const file = new File(['hello'], 'policy.pdf', { type: 'application/pdf' })
    Object.defineProperty(fileInput.element, 'files', { value: [file], configurable: true })
    await fileInput.trigger('change')

    const emitted = wrapper.emitted('uploadFiles')
    expect(emitted).toHaveLength(1)
    expect(emitted![0]).toEqual([{ files: [file], source: 'file' }])
  })

  it('emits uploadFiles with source folder when selecting a folder', async () => {
    const wrapper = mount(ChatInput)
    const folderInput = wrapper.findAll('input[type="file"]')[1]
    const file = new File(['# doc'], 'guide.md', { type: 'text/markdown' })
    Object.defineProperty(file, 'webkitRelativePath', {
      value: 'docs/guide.md',
      configurable: true,
    })
    Object.defineProperty(folderInput.element, 'files', { value: [file], configurable: true })
    await folderInput.trigger('change')

    const emitted = wrapper.emitted('uploadFiles')
    expect(emitted).toHaveLength(1)
    expect(emitted![0]).toEqual([{ files: [file], source: 'folder' }])
  })

  it('renders uploadedItems chips and emits dismissUpload on close click', async () => {
    const wrapper = mount(ChatInput, {
      props: {
        uploadedItems: [
          {
            id: 'up-1',
            label: '研发文档',
            kind: 'folder',
            fileCount: 3,
            status: 'done',
            detail: '已解析',
          },
        ],
      },
    })
    expect(wrapper.text()).toContain('研发文档')
    expect(wrapper.text()).toContain('3 个文件')
    expect(wrapper.text()).toContain('已解析')
    await wrapper.find('button[aria-label="移除提示"]').trigger('click')
    expect(wrapper.emitted('dismissUpload')).toEqual([['up-1']])
  })

  it('allows sending with empty text when hasPendingAttachments is true', async () => {
    const wrapper = mount(ChatInput, { props: { hasPendingAttachments: true } })
    const sendBtn = wrapper.find('button[aria-label="发送消息"]')
    expect(sendBtn.attributes('disabled')).toBeUndefined()
    await sendBtn.trigger('click')
    expect(wrapper.emitted('send')).toEqual([['']])
  })

  it('respects ctrl_enter sendShortcut mode and preserves IME guard', async () => {
    const wrapper = mount(ChatInput, { props: { sendShortcut: 'ctrl_enter' } })
    const textarea = wrapper.find('textarea')
    await textarea.setValue('快捷键测试')

    await textarea.trigger('keydown', { key: 'Enter', ctrlKey: false, metaKey: false })
    expect(wrapper.emitted('send')).toBeUndefined()

    await textarea.trigger('keydown', { key: 'Enter', ctrlKey: true, isComposing: true })
    expect(wrapper.emitted('send')).toBeUndefined()

    await textarea.trigger('keydown', { key: 'Enter', ctrlKey: true, isComposing: false })
    expect(wrapper.emitted('send')).toEqual([['快捷键测试']])

    await textarea.setValue('Mac 快捷键')
    await textarea.trigger('keydown', { key: 'Enter', metaKey: true, isComposing: false })
    expect(wrapper.emitted('send')).toEqual([['快捷键测试'], ['Mac 快捷键']])
  })

  it('emits uploadFiles with source drop on clipboard paste containing files', async () => {
    const wrapper = mount(ChatInput)
    const textarea = wrapper.find('textarea')
    const file = new File(['png-bytes'], 'screenshot.png', { type: 'image/png' })
    await textarea.trigger('paste', {
      clipboardData: {
        items: [{ kind: 'file', getAsFile: () => file }],
        files: [file],
      },
    })

    const emitted = wrapper.emitted('uploadFiles')
    expect(emitted).toHaveLength(1)
    expect(emitted![0]).toEqual([{ files: [file], source: 'drop' }])
  })

  it('emits openPromptPicker and clears input when typing a single slash', async () => {
    const wrapper = mount(ChatInput)
    const textarea = wrapper.find('textarea')
    await textarea.setValue('/')
    expect(wrapper.emitted('openPromptPicker')).toHaveLength(1)
    expect((textarea.element as HTMLTextAreaElement).value).toBe('')
  })

  it('emits toggleWebSearch when clicking web search toggle in Agent mode', async () => {
    const wrapper = mount(ChatInput, {
      props: { agentMode: true, webSearchEnabled: true },
    })
    const btn = wrapper.find('button[aria-label="联网搜索"]')
    expect(btn.exists()).toBe(true)
    expect(btn.attributes('aria-pressed')).toBe('true')
    await btn.trigger('click')
    expect(wrapper.emitted('toggleWebSearch')).toHaveLength(1)

    const ragWrapper = mount(ChatInput, { props: { agentMode: false } })
    expect(ragWrapper.find('button[aria-label="联网搜索"]').exists()).toBe(false)
  })

  it('renders and toggles canvas context button only when hasCanvasArtifact is true', async () => {
    const hiddenWrapper = mount(ChatInput, { props: { hasCanvasArtifact: false } })
    expect(hiddenWrapper.find('button[aria-label="附带画布上下文"]').exists()).toBe(false)

    const wrapper = mount(ChatInput, {
      props: { hasCanvasArtifact: true, includeCanvasContext: true },
    })
    const btn = wrapper.find('button[aria-label="附带画布上下文"]')
    expect(btn.exists()).toBe(true)
    expect(btn.attributes('aria-pressed')).toBe('true')
    await btn.trigger('click')
    expect(wrapper.emitted('toggleCanvasContext')).toHaveLength(1)
  })

  it('renders runtimeOverrideCount badge and emits openContextDrawer on click', async () => {
    const wrapper = mount(ChatInput, { props: { runtimeOverrideCount: 3 } })
    const btn = wrapper.find('button[aria-label="会话参数设置"]')
    expect(btn.exists()).toBe(true)
    expect(btn.text()).toContain('3')
    await btn.trigger('click')
    expect(wrapper.emitted('openContextDrawer')).toHaveLength(1)
  })
})
