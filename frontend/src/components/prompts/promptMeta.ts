import type { PromptVariableType } from '@/types'

export const PROMPT_STATUS_META: Record<string, { label: string; badgeClass: string }> = {
  published: {
    label: '已发布',
    badgeClass: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
  },
  draft: {
    label: '草稿',
    badgeClass: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
  },
  archived: {
    label: '已归档',
    badgeClass: 'bg-muted text-muted-foreground',
  },
}

export function resolvePromptStatusMeta(status?: string | null) {
  return (
    PROMPT_STATUS_META[status || 'draft'] ?? {
      label: status || '草稿',
      badgeClass: 'bg-muted text-muted-foreground',
    }
  )
}

export const PROMPT_VISIBILITY_OPTIONS: {
  key: 'workspace' | 'department' | 'private'
  label: string
  shortLabel: string
  description: string
}[] = [
  {
    key: 'workspace',
    label: '工作空间公开',
    shortLabel: '共享',
    description: '全员可读与调试，仅具备 prompts.manage 权限者可修改与发布。',
  },
  {
    key: 'department',
    label: '指定部门',
    shortLabel: '部门',
    description: '仅所选部门成员及管理员可读与调试。',
  },
  {
    key: 'private',
    label: '仅自己私有',
    shortLabel: '私有',
    description: '仅创建者本人及超级管理员可见、编辑与发布。',
  },
]

export function normalizePromptVisibility(
  raw?: string | null,
): 'workspace' | 'department' | 'private' {
  const v = (raw || '').trim().toLowerCase()
  if (v === 'private') return 'private'
  if (v === 'department') return 'department'
  return 'workspace'
}

export function resolvePromptVisibilityMeta(raw?: string | null) {
  const key = normalizePromptVisibility(raw)
  return PROMPT_VISIBILITY_OPTIONS.find((o) => o.key === key) ?? PROMPT_VISIBILITY_OPTIONS[0]!
}

export function formatPromptVersion(ver?: number | null): string {
  const n = Number(ver ?? 0)
  return n > 0 ? `v${n}` : '草稿'
}

export const VARIABLE_TYPE_OPTIONS: { key: PromptVariableType; label: string }[] = [
  { key: 'string', label: '单行文本' },
  { key: 'text', label: '多行文本' },
  { key: 'number', label: '数字' },
  { key: 'enum', label: '枚举下拉' },
  { key: 'boolean', label: '布尔开关' },
  { key: 'json', label: 'JSON 片段' },
]

export const RESPONSE_FORMAT_OPTIONS: {
  key: 'text' | 'json_object' | 'json_schema'
  label: string
  hint: string
}[] = [
  { key: 'text', label: '自由文本 / Markdown', hint: '适合问答、写作与报告生成' },
  { key: 'json_object', label: 'JSON 对象', hint: '强制输出合法 JSON，不限制键名' },
  { key: 'json_schema', label: 'JSON Schema 严格校验', hint: '按指定 Schema 校验结构与字段类型' },
]

export const JSON_SCHEMA_STARTER = {
  type: 'object',
  properties: {
    summary: { type: 'string', description: '核心结论摘要' },
    key_points: { type: 'array', items: { type: 'string' }, description: '关键要点列表' },
    risks: { type: 'array', items: { type: 'string' }, description: '潜在风险与注意事项' },
  },
  required: ['summary', 'key_points', 'risks'],
}

export function estimateTokensClient(text: string): number {
  if (!text) return 0
  let ascii = 0
  for (let i = 0; i < text.length; i += 1) {
    if (text.charCodeAt(i) < 128) ascii += 1
  }
  const nonAscii = text.length - ascii
  return Math.max(1, Math.round(ascii / 4 + nonAscii * 1.15))
}

export function formatCostUsd(usd?: number | null): string {
  const val = Number(usd ?? 0)
  if (!Number.isFinite(val) || val <= 0) return '$0.0000'
  if (val < 0.0001) return '<$0.0001'
  return `$${val.toFixed(val < 0.01 ? 5 : 4)}`
}

export function downloadPromptJson(filename: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}
