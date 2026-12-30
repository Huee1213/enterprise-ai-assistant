import { describe, it, expect } from 'vitest'
import { extractCitationIndexFromClick, renderMarkdown } from '../markdown'

describe('markdown utils', () => {
  it('strips dangerous scripts and inline handlers (XSS protection)', () => {
    const dirty = '<script>alert(1)</script>\n\n<img src="x" onerror="alert(2)">\n\n**安全文本**'
    const html = renderMarkdown(dirty)
    expect(html).not.toContain('<script')
    expect(html).not.toContain('onerror=')
    expect(html).toContain('<strong>安全文本</strong>')
  })

  it('renders highlighted code block with delegated copy button and no inline onclick', () => {
    const md = '```ts\nconst answer = 42\n```'
    const html = renderMarkdown(md)
    expect(html).toContain('data-copy-code')
    expect(html).not.toContain('onclick=')
    expect(html).toContain('hljs')
    expect(html).toContain('TypeScript')
  })

  it('highlights search keywords outside code blocks', () => {
    const md = '企业知识助手支持检索\n\n```js\nconst 企业 = 1\n```'
    const html = renderMarkdown(md, '企业')
    expect(html).toContain('<mark data-search-hit="true">企业</mark>')
    // Code block contents should remain untouched by search <mark> injection
    expect(html).not.toMatch(/<code[^>]*>.*<mark/s)
  })

  it('wraps GFM tables in rounded card container with delegated copy button', () => {
    const md = '| 术语 | 英文 |\n| --- | --- |\n| 滚动条 | Scrollbar |'
    const html = renderMarkdown(md)
    expect(html).toContain('markdown-table-wrap')
    expect(html).toContain('data-copy-table')
    expect(html).not.toContain('onclick=')
    expect(html).toContain('<th>术语</th>')
    expect(html).toContain('<td>Scrollbar</td>')
  })

  it('renders clickable inline citation badges inside range and skips code blocks', () => {
    const md = '根据规定 [1] 和 [9]，示例代码 `arr[1]` 不应转换。'
    const html = renderMarkdown(md, '', { citationCount: 2 })
    expect(html).toContain('data-citation-index="1"')
    expect(html).toContain('class="inline-citation-badge"')
    expect(html).toContain('[9]')
    expect(html).not.toMatch(/<code[^>]*>.*inline-citation-badge/s)

    const container = document.createElement('div')
    container.innerHTML = html
    const btn = container.querySelector('button[data-citation-index="1"]') as HTMLButtonElement
    expect(btn).not.toBeNull()
    const ev = { target: btn } as unknown as MouseEvent
    expect(extractCitationIndexFromClick(ev)).toBe(1)
  })
})
