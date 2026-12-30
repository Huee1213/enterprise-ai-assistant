import {
  MAX_UPLOAD_FILE_BYTES,
  SUPPORTED_UPLOAD_EXTENSIONS,
  IMAGE_UPLOAD_EXTENSIONS,
} from '@/utils/upload'
import type { ChunkStrategy, KbIndexHealth } from '@/types'

const IMAGE_EXT_SET = new Set<string>(IMAGE_UPLOAD_EXTENSIONS)

export const KB_SUPPORTED_EXTENSIONS = SUPPORTED_UPLOAD_EXTENSIONS.filter(
  (ext) => !IMAGE_EXT_SET.has(ext),
)

const KB_EXT_SET = new Set<string>(KB_SUPPORTED_EXTENSIONS)

export const KB_UPLOAD_ACCEPT_ATTR = KB_SUPPORTED_EXTENSIONS.join(',')
export const KB_SUPPORTED_FORMAT_HINT =
  'PDF、Word、Excel、PPT、Markdown、TXT、CSV/TSV、HTML、JSON/YAML 及常见源码文件（不含图片）'

export const CHUNK_STRATEGY_OPTIONS: Array<{
  value: ChunkStrategy
  label: string
  description: string
}> = [
  {
    value: 'smart_markdown',
    label: '智能 Markdown',
    description: '感知 H1-H3 标题层级并结合递归切分，适合技术文档与制度手册',
  },
  {
    value: 'recursive',
    label: '通用递归',
    description: '按自定义分隔符与中英文标点递归切分，适合纯文本与混合资料',
  },
  {
    value: 'paragraph',
    label: '按段落聚合',
    description: '按空行或自定义分隔符切段并聚合至目标长度，保持语义完整',
  },
  {
    value: 'qa_pair',
    label: 'Q&A 问答对',
    description: '识别 Q:/A: 或 问:/答: 结构独立成片，适合 FAQ 与客服知识库',
  },
]

export const VISIBILITY_OPTIONS: Array<{
  value: 'public' | 'department' | 'private' | 'restricted'
  label: string
  description: string
}> = [
  { value: 'public', label: '公开', description: '空间内所有成员均可检索' },
  { value: 'department', label: '部门', description: '指定部门成员与授权人员可见' },
  { value: 'private', label: '私有', description: '仅创建者与管理员可见' },
  { value: 'restricted', label: '受限', description: '仅白名单授权成员按角色访问' },
]

export const KB_ROLE_OPTIONS: Array<{ value: 'viewer' | 'editor' | 'owner'; label: string }> = [
  { value: 'viewer', label: '只读' },
  { value: 'editor', label: '可编辑' },
  { value: 'owner', label: '所有者' },
]

export const DUPLICATE_POLICY_OPTIONS: Array<{
  value: 'skip' | 'overwrite' | 'keep_both' | 'reject'
  label: string
  description: string
}> = [
  { value: 'skip', label: '跳过重复', description: '同库检测到相同 SHA-256 内容时忽略' },
  { value: 'overwrite', label: '覆盖更新版本', description: '替换原文件并自动递增版本号 v+1' },
  { value: 'keep_both', label: '保留副本', description: '始终作为独立新文档入库' },
]

export function visibilityLabel(vis: string): string {
  if (vis === 'public') return '公开'
  if (vis === 'department') return '部门'
  if (vis === 'private') return '私有'
  return '受限'
}

export function chunkStrategyLabel(strategy: string): string {
  const found = CHUNK_STRATEGY_OPTIONS.find((o) => o.value === strategy)
  return found ? found.label : strategy || '智能 Markdown'
}

export function indexHealthMeta(health: KbIndexHealth | string): {
  label: string
  dotClass: string
  badgeClass: string
} {
  if (health === 'healthy') {
    return {
      label: '健康',
      dotClass: 'bg-emerald-500',
      badgeClass: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
    }
  }
  if (health === 'error') {
    return {
      label: '存在失败',
      dotClass: 'bg-destructive',
      badgeClass: 'bg-destructive/10 text-destructive',
    }
  }
  if (health === 'needs_reindex') {
    return {
      label: '待重索引',
      dotClass: 'bg-amber-500',
      badgeClass: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
    }
  }
  if (health === 'partial_vector') {
    return {
      label: '部分向量化',
      dotClass: 'bg-sky-500',
      badgeClass: 'bg-sky-500/10 text-sky-700 dark:text-sky-400',
    }
  }
  return {
    label: '空库',
    dotClass: 'bg-muted-foreground/40',
    badgeClass: 'bg-muted text-muted-foreground',
  }
}

export function docStatusMeta(status?: string): {
  label: string
  badgeClass: string
} {
  if (status === 'ready') {
    return {
      label: '已就绪',
      badgeClass: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
    }
  }
  if (status === 'failed') {
    return {
      label: '解析失败',
      badgeClass: 'bg-destructive/10 text-destructive',
    }
  }
  if (status === 'parsing') {
    return {
      label: '解析中',
      badgeClass: 'bg-sky-500/10 text-sky-700 dark:text-sky-400',
    }
  }
  if (status === 'pending') {
    return {
      label: '排队中',
      badgeClass: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
    }
  }
  return {
    label: '向量化中',
    badgeClass: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
  }
}

export function sourceTypeLabel(source?: string): string {
  if (source === 'manual_text') return '在线录入'
  if (source === 'canvas_artifact') return '画布归档'
  return '文件上传'
}

export function fileExt(filename: string): string {
  const idx = filename.lastIndexOf('.')
  return idx >= 0 ? filename.slice(idx + 1).toUpperCase() : 'FILE'
}

export function isProcessingStatus(status?: string): boolean {
  return status === 'pending' || status === 'parsing' || status === 'embedding'
}

const IGNORED_DIRS = new Set(['node_modules', '__pycache__', 'venv', 'dist', 'build'])
const IGNORED_FILES = new Set(['thumbs.db', 'desktop.ini'])

export interface KbFilteredFiles {
  accepted: File[]
  skippedUnsupported: File[]
  skippedOversized: File[]
  skippedIgnored: number
}

export function filterKbUploadFiles(rawFiles: File[]): KbFilteredFiles {
  const accepted: File[] = []
  const skippedUnsupported: File[] = []
  const skippedOversized: File[] = []
  let skippedIgnored = 0

  for (const file of rawFiles) {
    const rel = (file.webkitRelativePath || file.name).replace(/\\/g, '/')
    const segs = rel.split('/').filter(Boolean)
    const fname = segs[segs.length - 1] ?? ''
    if (
      !fname ||
      fname.startsWith('~$') ||
      IGNORED_FILES.has(fname.toLowerCase()) ||
      segs.some(
        (s, i) => s.startsWith('.') || (i < segs.length - 1 && IGNORED_DIRS.has(s.toLowerCase())),
      )
    ) {
      skippedIgnored += 1
      continue
    }
    const dot = fname.lastIndexOf('.')
    const ext = dot >= 0 ? fname.slice(dot).toLowerCase() : ''
    if (!KB_EXT_SET.has(ext)) {
      skippedUnsupported.push(file)
      continue
    }
    if (file.size > MAX_UPLOAD_FILE_BYTES) {
      skippedOversized.push(file)
      continue
    }
    accepted.push(file)
  }

  return { accepted, skippedUnsupported, skippedOversized, skippedIgnored }
}

export function splitHighlightParts(
  text: string,
  query: string,
): Array<{ text: string; match: boolean }> {
  const rawText = text || ''
  const terms = Array.from(
    new Set(
      (query || '')
        .trim()
        .split(/[\s,，。？！?!;；、]+/)
        .map((t) => t.trim())
        .filter((t) => t.length >= 1),
    ),
  ).sort((a, b) => b.length - a.length)

  if (!terms.length || !rawText) {
    return [{ text: rawText, match: false }]
  }

  const escaped = terms.slice(0, 12).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const regex = new RegExp(`(${escaped.join('|')})`, 'gi')
  const parts: Array<{ text: string; match: boolean }> = []
  let lastIndex = 0
  let m: RegExpExecArray | null = regex.exec(rawText)
  while (m !== null) {
    if (m.index > lastIndex) {
      parts.push({ text: rawText.slice(lastIndex, m.index), match: false })
    }
    parts.push({ text: m[0], match: true })
    lastIndex = m.index + m[0].length
    if (m.index === regex.lastIndex) regex.lastIndex += 1
    m = regex.exec(rawText)
  }
  if (lastIndex < rawText.length) {
    parts.push({ text: rawText.slice(lastIndex), match: false })
  }
  return parts.length ? parts : [{ text: rawText, match: false }]
}
