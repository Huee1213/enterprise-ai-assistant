import { Marked, Renderer } from 'marked'
import hljs from 'highlight.js'
import DOMPurify from 'dompurify'

const LANG_LABELS: Record<string, string> = {
  js: 'JavaScript',
  javascript: 'JavaScript',
  ts: 'TypeScript',
  typescript: 'TypeScript',
  py: 'Python',
  python: 'Python',
  java: 'Java',
  go: 'Go',
  golang: 'Go',
  rs: 'Rust',
  rust: 'Rust',
  cpp: 'C++',
  c: 'C',
  cs: 'C#',
  csharp: 'C#',
  rb: 'Ruby',
  ruby: 'Ruby',
  php: 'PHP',
  swift: 'Swift',
  kt: 'Kotlin',
  kotlin: 'Kotlin',
  sh: 'Shell',
  bash: 'Bash',
  zsh: 'Zsh',
  ps1: 'PowerShell',
  powershell: 'PowerShell',
  pwsh: 'PowerShell',
  cmd: 'CMD',
  bat: 'Batch',
  sql: 'SQL',
  html: 'HTML',
  xml: 'XML',
  json: 'JSON',
  yaml: 'YAML',
  yml: 'YAML',
  md: 'Markdown',
  markdown: 'Markdown',
  dockerfile: 'Dockerfile',
  docker: 'Docker',
  nginx: 'Nginx',
  conf: 'Config',
  diff: 'Diff',
  text: 'Text',
  plain: 'Plain',
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function langLabel(lang?: string): string {
  if (!lang) return 'Code'
  return LANG_LABELS[lang.toLowerCase()] || lang
}

const renderer = new Renderer()

renderer.code = function ({ text, lang }) {
  const normalizedLang = (lang || '').trim().split(/\s+/)[0]
  const label = escapeHtml(langLabel(normalizedLang))
  let highlighted: string
  if (normalizedLang && hljs.getLanguage(normalizedLang)) {
    highlighted = hljs.highlight(text, { language: normalizedLang, ignoreIllegals: true }).value
  } else if (text.length < 20000) {
    highlighted = hljs.highlightAuto(text).value
  } else {
    highlighted = escapeHtml(text)
  }

  return `<div class="code-block group relative my-4 overflow-hidden rounded-xl border border-border/80 bg-muted/25 dark:bg-card">
    <div class="flex items-center justify-between border-b border-border/70 bg-muted/50 px-4 py-2 text-xs text-muted-foreground">
      <span class="font-medium">${label}</span>
      <button type="button" data-copy-code class="opacity-100 sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 transition-opacity px-1.5 py-0.5 rounded hover:bg-muted-foreground/15 cursor-pointer">复制</button>
    </div>
    <pre class="p-4 overflow-x-auto text-[13px] leading-relaxed"><code class="hljs">${highlighted}</code></pre>
  </div>`
}

renderer.table = function (token) {
  const tableHtml = Renderer.prototype.table.call(this, token)
  return `<div class="markdown-table-wrap group relative my-4 overflow-hidden rounded-2xl border border-border/80 bg-card/60 dark:bg-card/40">
    <button type="button" data-copy-table class="absolute top-2.5 right-2.5 z-10 cursor-pointer rounded-lg border border-border/70 bg-background/90 px-2 py-1 text-[11px] font-medium text-muted-foreground opacity-100 shadow-2xs backdrop-blur-xs transition-all hover:bg-accent hover:text-foreground sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100">复制表格</button>
    <div class="overflow-x-auto">${tableHtml}</div>
  </div>`
}

renderer.link = function ({ href, title, text }) {
  const safeHref = href ? escapeHtml(href) : '#'
  const safeTitle = title ? ` title="${escapeHtml(title)}"` : ''
  return `<a href="${safeHref}"${safeTitle} target="_blank" rel="noopener noreferrer">${text}</a>`
}

const markedInstance = new Marked({
  renderer,
  gfm: true,
  breaks: true,
})

const PURIFY_CONFIG = {
  ADD_ATTR: [
    'data-copy-code',
    'data-copy-table',
    'data-search-hit',
    'data-citation-index',
    'target',
    'rel',
  ],
}

export function sanitizeHtml(rawHtml: string): string {
  return DOMPurify.sanitize(rawHtml, PURIFY_CONFIG)
}

function applySearchHighlight(html: string, query: string): string {
  const q = query.trim()
  if (!q || typeof DOMParser === 'undefined') return html

  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, 'text/html')
  const root = doc.body.firstElementChild
  if (!root) return html

  const regex = new RegExp(`(${escapeRegExp(q)})`, 'gi')
  const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  const targets: Text[] = []

  let current = walker.nextNode()
  while (current) {
    const parent = current.parentElement
    if (
      parent &&
      !parent.closest('pre, code, button, script, style, mark[data-search-hit]') &&
      current.textContent &&
      regex.test(current.textContent)
    ) {
      targets.push(current as Text)
    }
    regex.lastIndex = 0
    current = walker.nextNode()
  }

  for (const node of targets) {
    const text = node.textContent || ''
    const parts = text.split(regex)
    if (parts.length <= 1) continue
    const frag = doc.createDocumentFragment()
    for (const part of parts) {
      if (!part) continue
      if (part.toLowerCase() === q.toLowerCase()) {
        const mark = doc.createElement('mark')
        mark.setAttribute('data-search-hit', 'true')
        mark.textContent = part
        frag.appendChild(mark)
      } else {
        frag.appendChild(doc.createTextNode(part))
      }
    }
    node.replaceWith(frag)
  }

  return root.innerHTML
}

function applyInlineCitations(html: string, citationCount: number): string {
  if (!citationCount || citationCount <= 0 || typeof DOMParser === 'undefined') return html
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, 'text/html')
  const root = doc.body.firstElementChild
  if (!root) return html

  const regex = /\[(\d+)\]/g
  const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  const targets: Text[] = []
  let current = walker.nextNode()
  while (current) {
    const parent = current.parentElement
    if (
      parent &&
      !parent.closest('pre, code, a, button, script, style') &&
      current.textContent &&
      regex.test(current.textContent)
    ) {
      targets.push(current as Text)
    }
    regex.lastIndex = 0
    current = walker.nextNode()
  }

  for (const node of targets) {
    const text = node.textContent || ''
    let lastIdx = 0
    let matched = false
    const frag = doc.createDocumentFragment()
    regex.lastIndex = 0
    let m: RegExpExecArray | null
    while ((m = regex.exec(text)) !== null) {
      const idxNum = Number(m[1])
      if (idxNum >= 1 && idxNum <= citationCount) {
        matched = true
        if (m.index > lastIdx) {
          frag.appendChild(doc.createTextNode(text.slice(lastIdx, m.index)))
        }
        const btn = doc.createElement('button')
        btn.setAttribute('type', 'button')
        btn.setAttribute('data-citation-index', String(idxNum))
        btn.setAttribute('class', 'inline-citation-badge')
        btn.setAttribute('aria-label', `查看引用 ${idxNum}`)
        btn.textContent = String(idxNum)
        frag.appendChild(btn)
        lastIdx = m.index + m[0].length
      }
    }
    if (matched) {
      if (lastIdx < text.length) {
        frag.appendChild(doc.createTextNode(text.slice(lastIdx)))
      }
      node.replaceWith(frag)
    }
  }

  return root.innerHTML
}

export function extractCitationIndexFromClick(event: MouseEvent): number | null {
  const target = event.target as HTMLElement | null
  const btn = target?.closest<HTMLButtonElement>('button[data-citation-index]')
  if (!btn) return null
  const val = Number(btn.dataset.citationIndex)
  return Number.isInteger(val) && val >= 1 ? val : null
}

export interface RenderMarkdownOptions {
  citationCount?: number
}

export function renderMarkdown(
  content: string,
  highlightQuery = '',
  options?: RenderMarkdownOptions,
): string {
  if (!content) return ''
  const rawHtml = markedInstance.parse(content, { async: false }) as string
  let safeHtml = sanitizeHtml(rawHtml)
  if (highlightQuery.trim()) {
    safeHtml = applySearchHighlight(safeHtml, highlightQuery)
  }
  if (options?.citationCount && options.citationCount > 0) {
    safeHtml = applyInlineCitations(safeHtml, options.citationCount)
  }
  return safeHtml
}

export function splitHighlightParts(
  text: string,
  query: string,
): { text: string; match: boolean }[] {
  const q = query.trim()
  if (!q) return [{ text, match: false }]
  const regex = new RegExp(`(${escapeRegExp(q)})`, 'gi')
  return text
    .split(regex)
    .filter(Boolean)
    .map((part) => ({
      text: part,
      match: part.toLowerCase() === q.toLowerCase(),
    }))
}

function showCopiedFeedback(btn: HTMLButtonElement) {
  const original = btn.dataset.origLabel || btn.textContent || '复制'
  btn.dataset.origLabel = original
  btn.textContent = '已复制'
  btn.classList.add('text-green-600', 'dark:text-green-400')
  window.setTimeout(() => {
    btn.textContent = original
    btn.classList.remove('text-green-600', 'dark:text-green-400')
  }, 2000)
}

export async function handleMarkdownCopyClick(event: MouseEvent): Promise<boolean> {
  const target = event.target as HTMLElement | null
  const codeBtn = target?.closest<HTMLButtonElement>('button[data-copy-code]')
  if (codeBtn) {
    const codeEl = codeBtn.closest('.code-block')?.querySelector('pre code')
    const text = codeEl?.textContent || ''
    if (!text) return false
    try {
      await navigator.clipboard.writeText(text)
      showCopiedFeedback(codeBtn)
      return true
    } catch {
      return false
    }
  }

  const tableBtn = target?.closest<HTMLButtonElement>('button[data-copy-table]')
  if (tableBtn) {
    const tableEl = tableBtn.closest('.markdown-table-wrap')?.querySelector('table')
    if (!tableEl) return false
    const rows = Array.from(tableEl.querySelectorAll('tr'))
    const tsv = rows
      .map((row) =>
        Array.from(row.querySelectorAll('th, td'))
          .map((cell) => (cell.textContent || '').replace(/\s+/g, ' ').trim())
          .join('\t'),
      )
      .join('\n')
    if (!tsv) return false
    try {
      await navigator.clipboard.writeText(tsv)
      showCopiedFeedback(tableBtn)
      return true
    } catch {
      return false
    }
  }

  return false
}
