import axios, { type InternalAxiosRequestConfig } from 'axios'

const STALE_EVENT = 'stale-session'
const AUTH_EXPIRED_EVENT = 'auth-expired'
const TOKEN_KEY = 'token'
const REFRESH_TOKEN_KEY = 'refresh_token'

export interface ApiErrorOptions {
  code?: string
  status?: number
  requestId?: string
  meta?: Record<string, unknown>
  retryAfter?: number
}

export class ApiError extends Error {
  code?: string
  status?: number
  requestId?: string
  meta?: Record<string, unknown>
  retryAfter?: number

  constructor(message: string, options: ApiErrorOptions = {}) {
    super(message)
    this.name = 'ApiError'
    this.code = options.code
    this.status = options.status
    this.requestId = options.requestId
    this.meta = options.meta
    this.retryAfter = options.retryAfter
  }
}

export function dispatchStaleSession() {
  window.dispatchEvent(new CustomEvent(STALE_EVENT))
}

export function onStaleSession(cb: () => void) {
  window.addEventListener(STALE_EVENT, cb)
  return () => window.removeEventListener(STALE_EVENT, cb)
}

export function dispatchAuthExpired() {
  window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT))
}

export function onAuthExpired(cb: () => void) {
  window.addEventListener(AUTH_EXPIRED_EVENT, cb)
  return () => window.removeEventListener(AUTH_EXPIRED_EVENT, cb)
}

function resolveActiveTokenStorage(): Storage {
  if (sessionStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(REFRESH_TOKEN_KEY)) {
    return sessionStorage
  }
  return localStorage
}

export function getStoredToken(): string {
  return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || ''
}

export function getStoredRefreshToken(): string {
  return sessionStorage.getItem(REFRESH_TOKEN_KEY) || localStorage.getItem(REFRESH_TOKEN_KEY) || ''
}

export function setStoredTokens(accessToken: string, refreshToken?: string, persist?: boolean) {
  const target =
    typeof persist === 'boolean'
      ? persist
        ? localStorage
        : sessionStorage
      : resolveActiveTokenStorage()
  const other = target === localStorage ? sessionStorage : localStorage
  other.removeItem(TOKEN_KEY)
  other.removeItem(REFRESH_TOKEN_KEY)

  target.setItem(TOKEN_KEY, accessToken)
  if (refreshToken) {
    target.setItem(REFRESH_TOKEN_KEY, refreshToken)
  }
  apiClient.defaults.headers.common.Authorization = `Bearer ${accessToken}`
}

export function clearStoredTokens() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
  sessionStorage.removeItem(TOKEN_KEY)
  sessionStorage.removeItem(REFRESH_TOKEN_KEY)
  delete apiClient.defaults.headers.common.Authorization
}

const apiClient = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
})

interface RetryableRequestConfig extends InternalAxiosRequestConfig {
  _retried?: boolean
}

let refreshPromise: Promise<string | null> | null = null

export function isRevokedResponse(code?: unknown, detail?: unknown): boolean {
  const codeStr = typeof code === 'string' ? code : ''
  const detailStr = typeof detail === 'string' ? detail : ''
  return codeStr === 'SESSION_REVOKED' || detailStr.includes('已在其他地方登录')
}

export async function tryRefreshAccessToken(): Promise<string | null> {
  const refreshToken = getStoredRefreshToken()
  if (!refreshToken) return null

  if (!refreshPromise) {
    refreshPromise = axios
      .post<{ access_token: string; refresh_token?: string }>('/api/v1/auth/refresh', {
        refresh_token: refreshToken,
      })
      .then(({ data }) => {
        if (!data?.access_token) return null
        setStoredTokens(data.access_token, data.refresh_token)
        return data.access_token
      })
      .catch((err: unknown) => {
        if (axios.isAxiosError(err)) {
          const data = err.response?.data as { code?: unknown; detail?: unknown } | undefined
          if (isRevokedResponse(data?.code, data?.detail)) {
            dispatchStaleSession()
            throw new ApiError(
              typeof data?.detail === 'string' ? data.detail : '账号已在其他地方登录，请重新登录',
              {
                code: typeof data?.code === 'string' ? data.code : 'SESSION_REVOKED',
                status: err.response?.status,
              },
            )
          }
        }
        clearStoredTokens()
        dispatchAuthExpired()
        return null
      })
      .finally(() => {
        refreshPromise = null
      })
  }

  return refreshPromise
}

function isAuthEndpoint(url?: string): boolean {
  if (!url) return false
  return (
    url.includes('/auth/login') ||
    url.includes('/auth/force-login') ||
    url.includes('/auth/refresh') ||
    url.includes('/auth/public-config')
  )
}

function parseRetryAfter(headerValue: unknown, meta?: Record<string, unknown>): number | undefined {
  if (headerValue !== undefined && headerValue !== null && String(headerValue).trim() !== '') {
    const parsed = Number.parseInt(String(headerValue).trim(), 10)
    if (Number.isFinite(parsed) && parsed > 0) return parsed
  }
  const metaRetry = meta?.retry_after_seconds
  if (typeof metaRetry === 'number' && Number.isFinite(metaRetry) && metaRetry > 0) {
    return Math.ceil(metaRetry)
  }
  return undefined
}

// Always read token from storage to avoid reload race conditions
// where router guards run before app initialization hooks.
apiClient.interceptors.request.use((config) => {
  const token = getStoredToken()
  if (token) {
    config.headers = config.headers ?? {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const status = error.response?.status as number | undefined
    const body = error.response?.data as
      { code?: unknown; detail?: unknown; request_id?: unknown; meta?: unknown } | undefined
    const detailStr =
      typeof body?.detail === 'string'
        ? body.detail
        : Array.isArray(body?.detail)
          ? body.detail
              .map((d) =>
                typeof d === 'object' && d && 'msg' in d
                  ? String((d as { msg: unknown }).msg)
                  : String(d),
              )
              .join('；')
          : ''
    const codeStr = typeof body?.code === 'string' ? body.code : ''
    const requestId = typeof body?.request_id === 'string' ? body.request_id : undefined
    const meta =
      body?.meta && typeof body.meta === 'object' && !Array.isArray(body.meta)
        ? (body.meta as Record<string, unknown>)
        : undefined
    const retryAfter = parseRetryAfter(error.response?.headers?.['retry-after'], meta)
    const errOptions: ApiErrorOptions = {
      code: codeStr || undefined,
      status,
      requestId,
      meta,
      retryAfter,
    }
    const token = getStoredToken()
    const originalRequest = error.config as RetryableRequestConfig | undefined

    // Session conflict / revoked — token valid or rotated out by another login
    if (status === 401 && isRevokedResponse(codeStr, detailStr) && token) {
      dispatchStaleSession()
      return Promise.reject(
        new ApiError(detailStr || '账号已在其他地方登录，请重新登录', errOptions),
      )
    }

    // Automatic refresh token rotation queue on normal 401
    if (
      status === 401 &&
      originalRequest &&
      !originalRequest._retried &&
      !isAuthEndpoint(originalRequest.url) &&
      getStoredRefreshToken()
    ) {
      originalRequest._retried = true
      try {
        const newToken = await tryRefreshAccessToken()
        if (newToken) {
          originalRequest.headers = originalRequest.headers ?? {}
          originalRequest.headers.Authorization = `Bearer ${newToken}`
          return apiClient(originalRequest)
        }
      } catch (refreshErr) {
        return Promise.reject(
          refreshErr instanceof ApiError
            ? refreshErr
            : refreshErr instanceof Error
              ? refreshErr
              : new ApiError('账号已在其他地方登录，请重新登录', { code: 'SESSION_REVOKED' }),
        )
      }
      return Promise.reject(new ApiError(detailStr || '登录已过期，请重新登录', errOptions))
    }

    // Normal 401 — expired or invalid token (skip redirect when already unauthenticated)
    if (status === 401) {
      if (token && !isAuthEndpoint(originalRequest?.url)) {
        clearStoredTokens()
        dispatchAuthExpired()
      }
      return Promise.reject(new ApiError(detailStr || '登录已过期，请重新登录', errOptions))
    }

    const message = detailStr || error.message || '请求失败，请稍后重试'
    console.error('[API Error]', message)
    return Promise.reject(new ApiError(message, errOptions))
  },
)

export default apiClient
