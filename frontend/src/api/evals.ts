import apiClient from './client'
import type { EvalCaseSpec, EvalDataset, EvalRunItem } from '@/types'

export async function listEvalDatasets(): Promise<EvalDataset[]> {
  const { data } = await apiClient.get<{ items: EvalDataset[] }>('/evals/datasets')
  return data.items || []
}

export async function createEvalDataset(payload: {
  name: string
  description?: string
  cases: EvalCaseSpec[]
}): Promise<EvalDataset> {
  const { data } = await apiClient.post<EvalDataset>('/evals/datasets', payload)
  return data
}

export async function deleteEvalDataset(datasetId: string): Promise<void> {
  await apiClient.delete(`/evals/datasets/${datasetId}`)
}

export async function listEvalRuns(): Promise<EvalRunItem[]> {
  const { data } = await apiClient.get<{ items: EvalRunItem[] }>('/evals/runs')
  return data.items || []
}

export async function getEvalRun(runId: string): Promise<EvalRunItem> {
  const { data } = await apiClient.get<EvalRunItem>(`/evals/runs/${runId}`)
  return data
}

export async function createEvalRun(payload: {
  name: string
  dataset_id?: string | null
  dataset_name?: string
  baseline_label?: string
  candidate_label?: string
  baseline_prompt_id?: string | null
  candidate_prompt_id?: string | null
}): Promise<EvalRunItem> {
  const { data } = await apiClient.post<EvalRunItem>('/evals/runs', payload)
  return data
}

export async function deleteEvalRun(runId: string): Promise<void> {
  await apiClient.delete(`/evals/runs/${runId}`)
}
