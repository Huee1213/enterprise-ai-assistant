import { describe, it, expect } from 'vitest'
import { formatFileSize, formatUptime } from '../format'

describe('format utils', () => {
  it('formats bytes up to GB/TB', () => {
    expect(formatFileSize(0)).toBe('0 B')
    expect(formatFileSize(512)).toBe('512 B')
    expect(formatFileSize(1536)).toBe('1.5 KB')
    expect(formatFileSize(1024 * 1024 * 2)).toBe('2 MB')
    expect(formatFileSize(1024 * 1024 * 1024 * 1.5)).toBe('1.5 GB')
  })

  it('formats uptime cleanly', () => {
    expect(formatUptime(0)).toBe('—')
    expect(formatUptime(45)).toBe('45s')
    expect(formatUptime(125)).toBe('2m 5s')
    expect(formatUptime(3700)).toBe('1h 1m')
  })
})
