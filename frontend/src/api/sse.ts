import {
  clearStoredTokens,
  dispatchAuthExpired,
  dispatchStaleSession,
  getStoredRefreshToken,
  getStoredToken,
  isRevokedResponse,
  tryRefreshAccessToken,
} from './client'

export interface SSEStreamOptions<T> {
  method?: 'GET' | 'POST'
  signal?: AbortSignal
  onEvent: (data: T) => void
}

/**
 * Consume a GET or POST SSE stream emitting `data: <JSON>\n\n` frames.
 * Handles Bearer token injection, 401 token refresh retry, stale-session /
 * auth-expired events, chunked UTF-8 decoding, and trailing buffered frames.
 */
export async function consumeSSEStream<T = unknown>(
  url: string,
  body: unknown,
  options: SSEStreamOptions<T>,
  _retried = false,
): Promise<void> {
  const method = options.method ?? 'POST'
  const token = getStoredToken()
  const headers: Record<string, string> = {}
  if (method !== 'GET') {
    headers['Content-Type'] = 'application/json'
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }

  const response = await fetch(url, {
    method,
    headers,
    body: method === 'GET' ? undefined : JSON.stringify(body),
    signal: options.signal,
  })

  if (!response.ok) {
    let detail = ''
    let code = ''
    const rawText = await response.text().catch(() => '')
    if (rawText) {
      try {
        const json = JSON.parse(rawText) as { detail?: unknown; code?: unknown }
        if (typeof json?.detail === 'string') {
          detail = json.detail
        } else if (Array.isArray(json?.detail)) {
          detail = json.detail
            .map((d) =>
              typeof d === 'object' && d && 'msg' in d
                ? String((d as { msg: unknown }).msg)
                : String(d),
            )
            .join('；')
        }
        code = typeof json?.code === 'string' ? json.code : ''
      } catch {
        detail = rawText
      }
    }
    if (!detail) {
      detail = `HTTP ${response.status}`
    }
    if (response.status === 401) {
      if (isRevokedResponse(code, detail) && token) {
        dispatchStaleSession()
      } else if (!_retried && getStoredRefreshToken()) {
        const refreshed = await tryRefreshAccessToken()
        if (refreshed) {
          return consumeSSEStream<T>(url, body, options, true)
        }
      } else if (token) {
        clearStoredTokens()
        dispatchAuthExpired()
      }
    }
    throw new Error(detail.slice(0, 300))
  }

  const reader = response.body?.getReader()
  if (!reader) {
    throw new Error('响应流为空')
  }

  const decoder = new TextDecoder()
  let buffer = ''

  const processLine = (rawLine: string) => {
    const line = rawLine.trim()
    if (!line.startsWith('data:')) return
    const payload = line.slice(5).trim()
    if (!payload) return
    try {
      const parsed = JSON.parse(payload) as T
      options.onEvent(parsed)
    } catch {
      // skip malformed JSON frames
    }
  }

  while (true) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      processLine(line)
    }
  }

  if (buffer.trim()) {
    processLine(buffer)
  }
}
