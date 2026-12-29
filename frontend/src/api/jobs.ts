import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  BackgroundJobItem,
  JobSSEEvent,
  JobsPageResponse,
  WorkerDiagnosticsResponse,
} from '@/types'

export interface ListJobsParams {
  status?: string
  job_type?: string
  q?: string
  page?: number
  page_size?: number
}

export async function listJobs(status = ''): Promise<BackgroundJobItem[]> {
  const { data } = await apiClient.get<{ items: BackgroundJobItem[] }>('/jobs', {
    params: status ? { status, page_size: 100 } : { page_size: 100 },
  })
  return data.items || []
}

export async function fetchJobsPage(params: ListJobsParams = {}): Promise<JobsPageResponse> {
  const { data } = await apiClient.get<JobsPageResponse>('/jobs', {
    params: {
      ...(params.status ? { status: params.status } : {}),
      ...(params.job_type ? { job_type: params.job_type } : {}),
      ...(params.q ? { q: params.q } : {}),
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
    },
  })
  return data
}

export async function fetchWorkerDiagnostics(): Promise<WorkerDiagnosticsResponse> {
  const { data } = await apiClient.get<WorkerDiagnosticsResponse>('/jobs/workers')
  return data
}

export async function getJob(jobId: string): Promise<BackgroundJobItem> {
  const { data } = await apiClient.get<BackgroundJobItem>(`/jobs/${jobId}`)
  return data
}

export async function retryJob(jobId: string): Promise<BackgroundJobItem> {
  const { data } = await apiClient.post<BackgroundJobItem>(`/jobs/${jobId}/retry`)
  return data
}

export async function batchRetryJobs(payload: {
  job_ids?: string[]
  retry_all_failed?: boolean
}): Promise<{ retried_count: number; skipped_count: number; job_ids: string[] }> {
  const { data } = await apiClient.post<{
    retried_count: number
    skipped_count: number
    job_ids: string[]
  }>('/jobs/batch-retry', payload)
  return data
}

export async function cancelJob(jobId: string, force = false): Promise<BackgroundJobItem> {
  const { data } = await apiClient.post<BackgroundJobItem>(`/jobs/${jobId}/cancel`, { force })
  return data
}

export async function deleteJob(jobId: string): Promise<void> {
  await apiClient.delete(`/jobs/${jobId}`)
}

export async function cleanupJobs(payload: {
  statuses?: Array<'completed' | 'failed' | 'cancelled'>
  older_than_days?: number
  job_ids?: string[]
}): Promise<{ deleted_count: number }> {
  const { data } = await apiClient.post<{ deleted_count: number }>('/jobs/cleanup', payload)
  return data
}

export async function triggerReindexJob(): Promise<BackgroundJobItem> {
  const { data } = await apiClient.post<BackgroundJobItem>('/jobs/reindex')
  return data
}

export function consumeJobsEvents(
  onEvent: (ev: JobSSEEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return consumeSSEStream<JobSSEEvent>('/api/v1/jobs/events', undefined, {
    method: 'GET',
    signal,
    onEvent,
  })
}
