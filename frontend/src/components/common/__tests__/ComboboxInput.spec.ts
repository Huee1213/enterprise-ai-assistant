import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import ComboboxInput, { type ComboboxOption } from '../ComboboxInput.vue'

const SAMPLE_OPTIONS: ComboboxOption[] = [
  { value: 'openrouter', description: '多模型聚合路由', badge: '推荐' },
  { value: 'openai', description: 'OpenAI 官方接口' },
  { value: 'deepseek', description: 'DeepSeek 官方接口' },
]

describe('ComboboxInput', () => {
  let wrapper: VueWrapper | null = null

  beforeAll(() => {
    if (!Element.prototype.scrollIntoView) {
      Element.prototype.scrollIntoView = vi.fn()
    }
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    document.body.innerHTML = ''
  })

  async function flushPortal() {
    await nextTick()
    await flushPromises()
    await nextTick()
  }

  it('shows all options on focus even when modelValue matches an option', async () => {
    wrapper = mount(ComboboxInput, {
      props: {
        modelValue: 'openrouter',
        options: SAMPLE_OPTIONS,
        placeholder: '选择服务商',
      },
      attachTo: document.body,
    })

    const input = wrapper.find('input[role="combobox"]')
    expect((input.element as HTMLInputElement).value).toBe('openrouter')

    await input.trigger('focus')
    await flushPortal()

    expect(input.attributes('aria-expanded')).toBe('true')
    const items = document.body.querySelectorAll('[role="option"]')
    expect(items.length).toBe(3)
    expect(items[0].getAttribute('aria-selected')).toBe('true')
  })

  it('filters options while typing and emits custom value', async () => {
    wrapper = mount(ComboboxInput, {
      props: {
        modelValue: '',
        options: SAMPLE_OPTIONS,
      },
      attachTo: document.body,
    })

    const input = wrapper.find('input[role="combobox"]')
    await input.trigger('focus')
    await flushPortal()

    await input.setValue('deep')
    await wrapper.setProps({ modelValue: 'deep' })
    await flushPortal()

    const items = document.body.querySelectorAll('[role="option"]')
    expect(items.length).toBe(1)
    expect(items[0].textContent).toContain('deepseek')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual(['deep'])
  })

  it('selects option on click and via keyboard navigation', async () => {
    wrapper = mount(ComboboxInput, {
      props: {
        modelValue: 'openrouter',
        options: SAMPLE_OPTIONS,
      },
      attachTo: document.body,
    })

    const input = wrapper.find('input[role="combobox"]')
    await input.trigger('focus')
    await flushPortal()

    // Keyboard ArrowDown -> openai, Enter selects it
    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    await flushPortal()

    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['openai'])
    expect(wrapper.emitted('select')?.at(-1)).toEqual(['openai'])
    expect(document.body.querySelectorAll('[role="option"]').length).toBe(0)

    // Re-open and click deepseek
    await input.trigger('click')
    await flushPortal()
    const items = Array.from(document.body.querySelectorAll<HTMLButtonElement>('[role="option"]'))
    const deepseekBtn = items.find((el) => el.textContent?.includes('deepseek'))
    expect(deepseekBtn).toBeTruthy()
    deepseekBtn?.click()
    await flushPortal()

    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual(['deepseek'])
    expect(wrapper.emitted('select')?.at(-1)).toEqual(['deepseek'])
  })

  it('shows custom value confirmation when no option matches', async () => {
    wrapper = mount(ComboboxInput, {
      props: {
        modelValue: '',
        options: SAMPLE_OPTIONS,
      },
      attachTo: document.body,
    })

    const input = wrapper.find('input[role="combobox"]')
    await input.trigger('focus')
    await input.setValue('custom/my-model')
    await wrapper.setProps({ modelValue: 'custom/my-model' })
    await flushPortal()

    expect(document.body.querySelectorAll('[role="option"]').length).toBe(0)
    expect(document.body.textContent).toContain('使用自定义值「custom/my-model」')
  })
})
