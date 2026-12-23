import { ref } from 'vue'
import { useQuery } from '@pinia/colada'
import { useIntervalFn } from '@vueuse/core'
import { fetchHealthStatus } from '@/api/health'

const healthRefreshSeconds = ref(30)
const healthPollingEnabled = ref(false)
let activeConsumers = 0

export function useHealthRefreshSettings() {
  function setRefreshSeconds(seconds: number) {
    const clamped = Math.max(5, Math.min(300, Math.floor(seconds)))
    healthRefreshSeconds.value = clamped
  }
  return {
    refreshSeconds: healthRefreshSeconds,
    setRefreshSeconds,
  }
}

export function useHealthQuery(options?: { poll?: boolean }) {
  const query = useQuery({
    key: ['health'],
    query: fetchHealthStatus,
    staleTime: 5_000,
  })

  if (options?.poll) {
    const { pause, resume } = useIntervalFn(
      () => {
        if (!query.isLoading.value && !query.isPending.value) {
          query.refetch()
        }
      },
      () => healthRefreshSeconds.value * 1000,
      { immediate: false },
    )

    const startPolling = () => {
      activeConsumers++
      healthPollingEnabled.value = true
      resume()
    }

    const stopPolling = () => {
      activeConsumers = Math.max(0, activeConsumers - 1)
      if (activeConsumers === 0) {
        healthPollingEnabled.value = false
        pause()
      }
    }

    return {
      ...query,
      refreshSeconds: healthRefreshSeconds,
      setRefreshSeconds: (seconds: number) => {
        healthRefreshSeconds.value = Math.max(5, Math.min(300, Math.floor(seconds)))
        query.refetch()
        if (healthPollingEnabled.value) {
          pause()
          resume()
        }
      },
      startPolling,
      stopPolling,
    }
  }

  return {
    ...query,
    refreshSeconds: healthRefreshSeconds,
    setRefreshSeconds: (seconds: number) => {
      healthRefreshSeconds.value = Math.max(5, Math.min(300, Math.floor(seconds)))
      query.refetch()
    },
    startPolling: () => {},
    stopPolling: () => {},
  }
}
