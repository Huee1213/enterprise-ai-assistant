import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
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
})
