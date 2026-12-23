import { nextTick, ref } from 'vue'
import { describe, expect, it } from 'vitest'
import { useTabDirection } from '../useTabDirection'

describe('useTabDirection', () => {
  it('defaults to tab-forward and switches direction based on tab order', async () => {
    const order = ['llm', 'embed', 'retrieval', 'agent'] as const
    const active = ref<(typeof order)[number]>('llm')
    const transitionName = useTabDirection(active, order)

    expect(transitionName.value).toBe('tab-forward')

    active.value = 'retrieval'
    await nextTick()
    expect(transitionName.value).toBe('tab-forward')

    active.value = 'embed'
    await nextTick()
    expect(transitionName.value).toBe('tab-backward')

    active.value = 'agent'
    await nextTick()
    expect(transitionName.value).toBe('tab-forward')
  })

  it('keeps previous direction when new value is outside the declared order', async () => {
    const active = ref('a')
    const transitionName = useTabDirection(active, ['a', 'b', 'c'] as const)

    active.value = 'c'
    await nextTick()
    active.value = 'a'
    await nextTick()
    expect(transitionName.value).toBe('tab-backward')

    active.value = 'unknown'
    await nextTick()
    expect(transitionName.value).toBe('tab-backward')
  })
})
