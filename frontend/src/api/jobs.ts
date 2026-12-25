import apiClient from './client'
import type { BackgroundJobItem } from '@/types'

export async function listJobs(status = ''): Promise<BackgroundJobItem[]> {
  const { data } = await apiClient.get<{ items: BackgroundJobItem[] }>('/jobs', {
    params: status ? { status } : undefined,
  })
  return data.items || []
}

export async function getJob(jobId: string): Promise<BackgroundJobItem> {
  const { data } = await apiClient.get<BackgroundJobItem>(`/jobs/${jobId}`)
  return data
}

export async function retryJob(jobId: string): Promise<BackgroundJobItem> {
  const { data } = await apiClient.post<BackgroundJobItem>(`/jobs/${jobId}/retry`)
  return data
}
