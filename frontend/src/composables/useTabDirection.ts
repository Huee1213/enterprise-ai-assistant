import { computed, ref, watch, type Ref } from 'vue'

export type TabTransitionName = 'tab-forward' | 'tab-backward'

export function useTabDirection<T>(activeTab: Ref<T>, order: readonly T[]) {
  const direction = ref<TabTransitionName>('tab-forward')

  watch(activeTab, (next, prev) => {
    const nextIdx = order.indexOf(next)
    const prevIdx = order.indexOf(prev)
    if (nextIdx === -1 || prevIdx === -1 || nextIdx === prevIdx) return
    direction.value = nextIdx > prevIdx ? 'tab-forward' : 'tab-backward'
  })

  return computed<TabTransitionName>(() => direction.value)
}
