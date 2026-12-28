import { describe, it, expect } from 'vitest'
import { filterUploadFiles, MAX_IMAGE_FILE_BYTES, MAX_UPLOAD_FILE_BYTES } from '../upload'

function makeFile(name: string, options?: { relativePath?: string; size?: number }): File {
  const file = new File(['sample'], name, { type: 'application/octet-stream' })
  if (options?.relativePath) {
    Object.defineProperty(file, 'webkitRelativePath', {
      value: options.relativePath,
      configurable: true,
    })
  }
  if (options?.size !== undefined) {
    Object.defineProperty(file, 'size', {
      value: options.size,
      configurable: true,
    })
  }
  return file
}

describe('filterUploadFiles', () => {
  it('accepts common office, image, text, data, and source file formats', () => {
    const files = [
      makeFile('manual.pdf'),
      makeFile('spec.docx'),
      makeFile('budget.xlsx'),
      makeFile('slides.pptx'),
      makeFile('chart.png'),
      makeFile('photo.jpg'),
      makeFile('diagram.webp'),
      makeFile('README.md'),
      makeFile('config.json'),
      makeFile('script.py'),
    ]
    const result = filterUploadFiles(files)
    expect(result.accepted).toHaveLength(10)
    expect(result.skippedUnsupported).toHaveLength(0)
    expect(result.skippedIgnored).toBe(0)
    expect(result.skippedOversized).toHaveLength(0)
    expect(result.folderName).toBeNull()
  })

  it('skips hidden files, node_modules, and Office lock files as ignored', () => {
    const files = [
      makeFile('.DS_Store', { relativePath: 'kb/.DS_Store' }),
      makeFile('config', { relativePath: 'kb/.git/config' }),
      makeFile('index.js', { relativePath: 'kb/node_modules/pkg/index.js' }),
      makeFile('~$report.docx', { relativePath: 'kb/~$report.docx' }),
      makeFile('guide.md', { relativePath: 'kb/guide.md' }),
    ]
    const result = filterUploadFiles(files)
    expect(result.accepted.map((f) => f.name)).toEqual(['guide.md'])
    expect(result.skippedIgnored).toBe(4)
    expect(result.folderName).toBe('kb')
  })

  it('classifies unsupported extensions and oversized files separately', () => {
    const files = [
      makeFile('archive.zip'),
      makeFile('installer.exe'),
      makeFile('huge.pdf', { size: MAX_UPLOAD_FILE_BYTES + 1 }),
      makeFile('huge.png', { size: MAX_IMAGE_FILE_BYTES + 1 }),
      makeFile('valid.txt'),
    ]
    const result = filterUploadFiles(files)
    expect(result.accepted.map((f) => f.name)).toEqual(['valid.txt'])
    expect(result.skippedUnsupported.map((f) => f.name)).toEqual(['archive.zip', 'installer.exe'])
    expect(result.skippedOversized.map((f) => f.name)).toEqual(['huge.pdf', 'huge.png'])
  })

  it('returns null folderName when files come from multiple top-level folders or loose files', () => {
    const mixed = [
      makeFile('a.md', { relativePath: 'dir1/a.md' }),
      makeFile('b.md', { relativePath: 'dir2/b.md' }),
    ]
    expect(filterUploadFiles(mixed).folderName).toBeNull()

    const looseAndFolder = [makeFile('a.md', { relativePath: 'dir1/a.md' }), makeFile('b.md')]
    expect(filterUploadFiles(looseAndFolder).folderName).toBeNull()
  })
})
