import type { ChatMetaOption, Source } from '@/types'

export const DEFAULT_FEEDBACK_REASONS: ChatMetaOption[] = [
  { key: 'inaccurate', label: '事实不准确' },
  { key: 'citation_mismatch', label: '引用不匹配' },
  { key: 'incomplete', label: '回答不完整' },
  { key: 'format_error', label: '格式不符合要求' },
  { key: 'hallucination', label: '存在幻觉' },
  { key: 'other', label: '其他' },
]

export const DEFAULT_CANVAS_AI_ACTIONS: ChatMetaOption[] = [
  { key: 'polish', label: '润色表达', description: '优化语言流畅度与专业性，保留原意' },
  { key: 'expand', label: '扩写细节', description: '补充论证要点、执行细节与示例' },
  { key: 'shorten', label: '精简要点', description: '压缩冗余描述，提炼核心结论' },
  { key: 'formal', label: '正式公文风', description: '改写为严谨规范的企业公文语气' },
  { key: 'fix_grammar', label: '纠错校对', description: '修正错别字、标点与语病' },
  {
    key: 'summarize_table',
    label: '提炼行动项表格',
    description: '将要点整理为结构化 Markdown 表格',
  },
  { key: 'custom', label: '自定义指令', description: '按你的具体要求改写当前内容' },
]

export type SourceKind = 'kb' | 'web' | 'attachment'

export function resolveSourceType(src: Source | null | undefined): SourceKind {
  if (!src) return 'kb'
  if (src.source_type === 'web' || src.match_type === 'web' || Boolean(src.url)) return 'web'
  if (src.source_type === 'attachment' || src.kb_name === '对话附件') return 'attachment'
  return 'kb'
}

export function resolveSourceTypeLabel(kind: SourceKind): string {
  if (kind === 'web') return '网页检索'
  if (kind === 'attachment') return '临时附件'
  return '企业知识库'
}

export function formatSourceScore(src: Source | null | undefined): string {
  if (!src) return '0.00'
  const val = src.rerank_score ?? src.score ?? src.rrf_score ?? 0
  return Number(val).toFixed(2)
}

export function formatUsdMicros(micros?: number): string {
  const val = Number(micros || 0) / 1_000_000
  if (val <= 0) return '$0.0000'
  if (val < 0.01) return `$${val.toFixed(4)}`
  return `$${val.toFixed(3)}`
}
