import { describe, it, expect } from 'vitest'
import { parseCsvLine, parseCsvTable } from '../csv'

describe('csv utils', () => {
  it('parses quoted commas and escaped quotes per RFC-4180', () => {
    expect(parseCsvLine('a,"b, c","d""e",f')).toEqual(['a', 'b, c', 'd"e', 'f'])
  })

  it('parses table with BOM, CRLF, and empty lines', () => {
    const csv =
      '\uFEFF工号,姓名,备注\r\n\r\nEMP-000001,"张, 三",正常\r\nEMP-000002,李四,"含""引号"""\r\n'
    const table = parseCsvTable(csv)
    expect(table.headers).toEqual(['工号', '姓名', '备注'])
    expect(table.rows).toEqual([
      ['EMP-000001', '张, 三', '正常'],
      ['EMP-000002', '李四', '含"引号"'],
    ])
  })
})
