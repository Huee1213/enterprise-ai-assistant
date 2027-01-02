import type { LoginReason } from '@/types'

export const REMEMBERED_IDENTIFIER_KEY = 'eai_remembered_login_id'
export const REMEMBER_SESSION_PREF_KEY = 'eai_remember_session_pref'

export type IdentifierKind = 'employee_id' | 'email' | 'username'

const EMPLOYEE_PREFIX_RE = /^(EMP|ADM)-/i

export function sanitizeRedirectPath(raw: unknown): string {
  const candidate = Array.isArray(raw) ? raw[0] : raw
  if (typeof candidate !== 'string') return '/'
  const trimmed = candidate.trim()
  if (!trimmed.startsWith('/')) return '/'
  if (trimmed.startsWith('//') || trimmed.startsWith('/\\')) return '/'
  if (trimmed.includes('://')) return '/'
  for (let i = 0; i < trimmed.length; i++) {
    const code = trimmed.charCodeAt(i)
    if (code <= 0x1f || code === 0x7f) return '/'
  }
  const pathOnly = trimmed.split(/[?#]/, 1)[0] ?? ''
  if (pathOnly === '/login' || pathOnly.startsWith('/login/')) return '/'
  return trimmed
}

export function detectIdentifierKind(value: string): IdentifierKind | null {
  const trimmed = value.trim()
  if (!trimmed) return null
  if (EMPLOYEE_PREFIX_RE.test(trimmed)) return 'employee_id'
  if (trimmed.includes('@')) return 'email'
  return 'username'
}

export function formatLockoutCountdown(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds))
  const mins = Math.floor(safe / 60)
  const secs = safe % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

export const LOGIN_REASON_BANNERS: Record<
  LoginReason,
  { title: string; description: string; tone: 'amber' | 'destructive' | 'emerald' }
> = {
  expired: {
    title: '登录会话已过期',
    description: '为保障账号安全，请重新验证身份后继续访问。',
    tone: 'amber',
  },
  revoked: {
    title: '当前会话已下线',
    description: '检测到您的账号已在其他设备登录，当前浏览器会话已被替代。',
    tone: 'destructive',
  },
  logout: {
    title: '已安全退出登录',
    description: '您的本地会话凭据已清理，如需继续工作请重新登录。',
    tone: 'emerald',
  },
}

export function parseLoginReason(raw: unknown): LoginReason | null {
  const val = Array.isArray(raw) ? raw[0] : raw
  if (val === 'expired' || val === 'revoked' || val === 'logout') {
    return val
  }
  return null
}
