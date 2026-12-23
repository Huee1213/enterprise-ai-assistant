import type { HealthStatus } from '@/types'

export async function fetchHealthStatus(): Promise<HealthStatus> {
  const resp = await window.fetch('/health')
  if (!resp.ok) {
    throw new Error(`健康检查失败 (HTTP ${resp.status})`)
  }
  return (await resp.json()) as HealthStatus
}
