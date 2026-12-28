import axios, { type InternalAxiosRequestConfig } from 'axios'

const STALE_EVENT = 'stale-session'
const AUTH_EXPIRED_EVENT = 'auth-expired'
const TOKEN_KEY = 'token'
const REFRESH_TOKEN_KEY = 'refresh_token'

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

export function getStoredToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function getStoredRefreshToken(): string {
  return localStorage.getItem(REFRESH_TOKEN_KEY) || ''
}

export function setStoredTokens(accessToken: string, refreshToken?: string) {
  localStorage.setItem(TOKEN_KEY, accessToken)
  if (refreshToken) {
    localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
  }
  apiClient.defaults.headers.common.Authorization = `Bearer ${accessToken}`
}

export function clearStoredTokens() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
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
            throw new Error(
              typeof data?.detail === 'string' ? data.detail : '账号已在其他地方登录，请重新登录',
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
    url.includes('/auth/refresh')
  )
}

// Always read token from localStorage to avoid reload race conditions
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
    const status = error.response?.status
    const body = error.response?.data as { code?: unknown; detail?: unknown } | undefined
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
    const token = getStoredToken()
    const originalRequest = error.config as RetryableRequestConfig | undefined

    // Session conflict / revoked — token valid or rotated out by another login
    if (status === 401 && isRevokedResponse(codeStr, detailStr) && token) {
      dispatchStaleSession()
      return Promise.reject(new Error(detailStr || '账号已在其他地方登录，请重新登录'))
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
          refreshErr instanceof Error ? refreshErr : new Error('账号已在其他地方登录，请重新登录'),
        )
      }
      return Promise.reject(new Error(detailStr || '登录已过期，请重新登录'))
    }

    // Normal 401 — expired or invalid token (skip redirect when already unauthenticated)
    if (status === 401) {
      if (token && !isAuthEndpoint(originalRequest?.url)) {
        clearStoredTokens()
        dispatchAuthExpired()
      }
      return Promise.reject(new Error(detailStr || '登录已过期，请重新登录'))
    }

    const message = detailStr || error.message || '请求失败，请稍后重试'
    console.error('[API Error]', message)
    return Promise.reject(new Error(message))
  },
)

export default apiClient
