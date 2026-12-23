import axios from 'axios'

const STALE_EVENT = 'stale-session'
const AUTH_EXPIRED_EVENT = 'auth-expired'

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

const apiClient = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// Always read token from localStorage to avoid reload race conditions
// where router guards run before app initialization hooks.
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers = config.headers ?? {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const detail = error.response?.data?.detail
    const detailStr = typeof detail === 'string' ? detail : ''
    const token = localStorage.getItem('token')

    // Session conflict — token valid but Redis has a newer one
    if (status === 401 && detailStr.includes('已在其他地方登录') && token) {
      dispatchStaleSession()
      return Promise.reject(new Error(detailStr))
    }

    // Normal 401 — expired or invalid token (skip redirect when already unauthenticated)
    if (status === 401) {
      if (token) {
        localStorage.removeItem('token')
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
