export const IMAGE_UPLOAD_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.gif'] as const

export const SUPPORTED_UPLOAD_EXTENSIONS = [
  '.txt',
  '.md',
  '.markdown',
  '.json',
  '.yaml',
  '.yml',
  '.xml',
  '.log',
  '.ini',
  '.conf',
  '.toml',
  '.sql',
  '.py',
  '.js',
  '.ts',
  '.tsx',
  '.jsx',
  '.vue',
  '.css',
  '.scss',
  '.java',
  '.go',
  '.rs',
  '.c',
  '.cpp',
  '.h',
  '.sh',
  '.html',
  '.htm',
  '.csv',
  '.tsv',
  '.pdf',
  '.docx',
  '.xlsx',
  '.pptx',
  ...IMAGE_UPLOAD_EXTENSIONS,
] as const

const SUPPORTED_UPLOAD_EXTENSIONS_SET = new Set<string>(SUPPORTED_UPLOAD_EXTENSIONS)
const IMAGE_UPLOAD_EXTENSIONS_SET = new Set<string>(IMAGE_UPLOAD_EXTENSIONS)

export const UPLOAD_ACCEPT_ATTR = SUPPORTED_UPLOAD_EXTENSIONS.join(',')
export const MAX_UPLOAD_FILE_BYTES = 100 * 1024 * 1024
export const MAX_IMAGE_FILE_BYTES = 8 * 1024 * 1024
export const UPLOAD_BATCH_SIZE = 20
export const SUPPORTED_FORMAT_HINT =
  'PDF、Word、Excel、PPT、图片(PNG/JPG/WebP)、Markdown、TXT、CSV/TSV、HTML、JSON/YAML 及常见代码文件'

const IGNORED_DIR_NAMES = new Set(['node_modules', '__pycache__', 'venv', 'dist', 'build'])
const IGNORED_FILE_NAMES = new Set(['thumbs.db', 'desktop.ini'])

export interface FilteredUploadResult {
  accepted: File[]
  skippedUnsupported: File[]
  skippedIgnored: number
  skippedOversized: File[]
  folderName: string | null
}

function normalizePath(file: File): string {
  return (file.webkitRelativePath || file.name).replace(/\\/g, '/')
}

function isIgnoredPath(relPath: string): boolean {
  const segments = relPath.split('/').filter(Boolean)
  if (!segments.length) return true
  const filename = segments[segments.length - 1]
  const lowerName = filename.toLowerCase()

  if (filename.startsWith('~$') || IGNORED_FILE_NAMES.has(lowerName)) {
    return true
  }

  for (let i = 0; i < segments.length; i++) {
    const seg = segments[i]
    if (seg.startsWith('.')) return true
    if (i < segments.length - 1 && IGNORED_DIR_NAMES.has(seg.toLowerCase())) {
      return true
    }
  }
  return false
}

function getExtension(path: string): string {
  const lastSlash = path.lastIndexOf('/')
  const name = lastSlash >= 0 ? path.slice(lastSlash + 1) : path
  const dot = name.lastIndexOf('.')
  return dot >= 0 ? name.slice(dot).toLowerCase() : ''
}

export function filterUploadFiles(rawFiles: File[]): FilteredUploadResult {
  const accepted: File[] = []
  const skippedUnsupported: File[] = []
  const skippedOversized: File[] = []
  let skippedIgnored = 0

  const topLevelFolders = new Set<string>()
  let allHaveFolderPrefix = rawFiles.length > 0

  for (const file of rawFiles) {
    const relPath = normalizePath(file)
    const slashIdx = relPath.indexOf('/')
    if (slashIdx > 0) {
      topLevelFolders.add(relPath.slice(0, slashIdx))
    } else {
      allHaveFolderPrefix = false
    }

    if (isIgnoredPath(relPath)) {
      skippedIgnored += 1
      continue
    }

    const ext = getExtension(relPath)
    if (!SUPPORTED_UPLOAD_EXTENSIONS_SET.has(ext)) {
      skippedUnsupported.push(file)
      continue
    }

    const maxBytes = IMAGE_UPLOAD_EXTENSIONS_SET.has(ext)
      ? MAX_IMAGE_FILE_BYTES
      : MAX_UPLOAD_FILE_BYTES
    if (file.size > maxBytes) {
      skippedOversized.push(file)
      continue
    }

    accepted.push(file)
  }

  const folderName =
    allHaveFolderPrefix && topLevelFolders.size === 1 ? [...topLevelFolders][0] : null

  return {
    accepted,
    skippedUnsupported,
    skippedIgnored,
    skippedOversized,
    folderName,
  }
}

interface EntryLike {
  isFile: boolean
  isDirectory: boolean
  name: string
}

interface FileEntryLike extends EntryLike {
  isFile: true
  file: (success: (file: File) => void, error?: (err: DOMException) => void) => void
}

interface DirectoryReaderLike {
  readEntries: (
    success: (entries: EntryLike[]) => void,
    error?: (err: DOMException) => void,
  ) => void
}

interface DirEntryLike extends EntryLike {
  isDirectory: true
  createReader: () => DirectoryReaderLike
}

function readAllDirectoryEntries(reader: DirectoryReaderLike): Promise<EntryLike[]> {
  return new Promise((resolve) => {
    const entries: EntryLike[] = []
    const readBatch = () => {
      reader.readEntries(
        (batch) => {
          if (!batch.length) {
            resolve(entries)
            return
          }
          entries.push(...batch)
          readBatch()
        },
        () => resolve(entries),
      )
    }
    readBatch()
  })
}

async function traverseEntry(entry: EntryLike, prefix: string, out: File[]): Promise<void> {
  if (entry.isFile) {
    const fileEntry = entry as FileEntryLike
    const file = await new Promise<File | null>((resolve) => {
      fileEntry.file(
        (f) => resolve(f),
        () => resolve(null),
      )
    })
    if (!file) return
    const relPath = prefix ? `${prefix}/${file.name}` : file.name
    if (!file.webkitRelativePath) {
      try {
        Object.defineProperty(file, 'webkitRelativePath', {
          value: relPath,
          configurable: true,
        })
      } catch {
        // Ignore if runtime marks property non-configurable
      }
    }
    out.push(file)
    return
  }

  if (entry.isDirectory) {
    if (entry.name.startsWith('.') || IGNORED_DIR_NAMES.has(entry.name.toLowerCase())) {
      return
    }
    const dirEntry = entry as DirEntryLike
    const nextPrefix = prefix ? `${prefix}/${entry.name}` : entry.name
    const children = await readAllDirectoryEntries(dirEntry.createReader())
    for (const child of children) {
      await traverseEntry(child, nextPrefix, out)
    }
  }
}

export async function extractFilesFromDataTransfer(dataTransfer: DataTransfer): Promise<File[]> {
  const items = Array.from(dataTransfer.items ?? [])
  const hasEntryApi = items.some(
    (item) => typeof (item as { webkitGetAsEntry?: unknown }).webkitGetAsEntry === 'function',
  )

  if (!hasEntryApi) {
    return Array.from(dataTransfer.files ?? [])
  }

  const collected: File[] = []
  for (const item of items) {
    if (item.kind !== 'file') continue
    const getEntry = (item as { webkitGetAsEntry?: () => EntryLike | null }).webkitGetAsEntry
    const entry = getEntry ? getEntry.call(item) : null
    if (entry) {
      await traverseEntry(entry, '', collected)
    } else {
      const fallback = item.getAsFile()
      if (fallback) collected.push(fallback)
    }
  }
  return collected
}
