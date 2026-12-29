import apiClient from './client'
import { consumeSSEStream } from './sse'
import type {
  EvalCaseSpec,
  EvalDataset,
  EvalDatasetGenerateResult,
  EvalDatasetImportResult,
  EvalDatasetTemplate,
  EvalJudgeConfig,
  EvalRunItem,
  EvalSideConfig,
  EvalSSEEvent,
} from '@/types'

export async function listEvalDatasets(params?: {
  q?: string
  tag?: string
}): Promise<EvalDataset[]> {
  const { data } = await apiClient.get<{ items: EvalDataset[] }>('/evals/datasets', {
    params: {
      ...(params?.q ? { q: params.q } : {}),
      ...(params?.tag ? { tag: params.tag } : {}),
    },
  })
  return data.items || []
}

export async function getEvalDataset(datasetId: string): Promise<EvalDataset> {
  const { data } = await apiClient.get<EvalDataset>(`/evals/datasets/${datasetId}`)
  return data
}

export async function getEvalSampleTemplate(): Promise<EvalDatasetTemplate> {
  const { data } = await apiClient.get<EvalDatasetTemplate>('/evals/datasets/sample-template')
  return data
}

export async function createEvalDataset(payload: {
  name: string
  description?: string
  tags?: string[]
  default_kb_ids?: string[]
  cases: EvalCaseSpec[]
}): Promise<EvalDataset> {
  const { data } = await apiClient.post<EvalDataset>('/evals/datasets', payload)
  return data
}

export async function updateEvalDataset(
  datasetId: string,
  payload: {
    name?: string
    description?: string
    tags?: string[]
    default_kb_ids?: string[]
    cases?: EvalCaseSpec[]
  },
): Promise<EvalDataset> {
  const { data } = await apiClient.put<EvalDataset>(`/evals/datasets/${datasetId}`, payload)
  return data
}

export async function duplicateEvalDataset(datasetId: string): Promise<EvalDataset> {
  const { data } = await apiClient.post<EvalDataset>(`/evals/datasets/${datasetId}/duplicate`)
  return data
}

export async function importEvalDatasetCases(
  datasetId: string,
  payload: { format: 'csv' | 'jsonl' | 'json'; content: string; mode: 'append' | 'replace' },
): Promise<EvalDatasetImportResult> {
  const { data } = await apiClient.post<EvalDatasetImportResult>(
    `/evals/datasets/${datasetId}/import`,
    payload,
  )
  return data
}

export async function generateEvalDatasetCases(payload: {
  topic?: string
  kb_ids?: string[]
  count?: number
  categories?: string[]
}): Promise<EvalDatasetGenerateResult> {
  const { data } = await apiClient.post<EvalDatasetGenerateResult>(
    '/evals/datasets/generate-cases',
    payload,
  )
  return data
}

export async function deleteEvalDataset(datasetId: string): Promise<void> {
  await apiClient.delete(`/evals/datasets/${datasetId}`)
}

export async function listEvalRuns(datasetId?: string): Promise<EvalRunItem[]> {
  const { data } = await apiClient.get<{ items: EvalRunItem[] }>('/evals/runs', {
    params: datasetId ? { dataset_id: datasetId } : undefined,
  })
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
  baseline_config?: EvalSideConfig
  candidate_config?: EvalSideConfig
  judge_config?: EvalJudgeConfig
  allow_simulated?: boolean
}): Promise<EvalRunItem> {
  const { data } = await apiClient.post<EvalRunItem>('/evals/runs', payload)
  return data
}

export async function rerunEval(
  runId: string,
  payload: { mode: 'clone' | 'retry_failed'; name?: string },
): Promise<EvalRunItem> {
  const { data } = await apiClient.post<EvalRunItem>(`/evals/runs/${runId}/rerun`, payload)
  return data
}

export async function cancelEvalRun(runId: string): Promise<EvalRunItem> {
  const { data } = await apiClient.post<EvalRunItem>(`/evals/runs/${runId}/cancel`)
  return data
}

export async function reviewEvalCase(
  runId: string,
  caseId: string,
  payload: {
    score_a?: number
    score_b?: number
    winner?: 'baseline' | 'candidate' | 'tie'
    note?: string
    clear?: boolean
  },
): Promise<EvalRunItem> {
  const { data } = await apiClient.patch<EvalRunItem>(
    `/evals/runs/${runId}/cases/${caseId}/review`,
    payload,
  )
  return data
}

export async function deleteEvalRun(runId: string): Promise<void> {
  await apiClient.delete(`/evals/runs/${runId}`)
}

export function consumeEvalRunEvents(
  runId: string,
  onEvent: (ev: EvalSSEEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return consumeSSEStream<EvalSSEEvent>(`/api/v1/evals/runs/${runId}/events`, undefined, {
    method: 'GET',
    signal,
    onEvent,
  })
}

export async function downloadEvalReport(
  runId: string,
  format: 'markdown' | 'csv' | 'json',
  fallbackName = 'eval_report',
): Promise<void> {
  const ext = format === 'markdown' ? 'md' : format
  const response = await apiClient.get<Blob>(`/evals/runs/${runId}/export`, {
    params: { format },
    responseType: 'blob',
  })
  const disposition = String(response.headers['content-disposition'] || '')
  let filename = `${fallbackName}.${ext}`
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i)
  if (utf8Match && utf8Match[1]) {
    try {
      filename = decodeURIComponent(utf8Match[1])
    } catch {
      filename = utf8Match[1]
    }
  }
  const url = URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
