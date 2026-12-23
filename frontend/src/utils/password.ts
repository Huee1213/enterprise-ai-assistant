export interface PasswordRuleState {
  lower: boolean
  upper: boolean
  digit: boolean
  special: boolean
  longEnough: boolean
  withinMax: boolean
  allValid: boolean
}

const SPECIAL_REGEX = /[!@#$%^&*()_+\-=[\]{};':"\\|,.<>/?]/

export function checkPasswordRules(password: string): PasswordRuleState {
  const lower = /[a-z]/.test(password)
  const upper = /[A-Z]/.test(password)
  const digit = /[0-9]/.test(password)
  const special = SPECIAL_REGEX.test(password)
  const longEnough = password.length >= 8
  const withinMax = password.length <= 128
  return {
    lower,
    upper,
    digit,
    special,
    longEnough,
    withinMax,
    allValid: lower && upper && digit && special && longEnough && withinMax,
  }
}

export function validatePassword(password: string): string {
  if (!password) return ''
  if (password.length < 8) return '密码至少 8 个字符'
  if (password.length > 128) return '密码不超过 128 个字符'
  if (!/[a-z]/.test(password)) return '密码必须包含小写字母'
  if (!/[A-Z]/.test(password)) return '密码必须包含大写字母'
  if (!/[0-9]/.test(password)) return '密码必须包含数字'
  if (!SPECIAL_REGEX.test(password)) return '密码必须包含至少一个特殊字符'
  return ''
}

function randomInt(max: number): number {
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    const buf = new Uint32Array(1)
    crypto.getRandomValues(buf)
    return buf[0] % max
  }
  return Math.floor(Math.random() * max)
}

export function generateSecurePassword(length = 12): string {
  const targetLen = Math.max(8, Math.min(128, length))
  const lower = 'abcdefghijklmnopqrstuvwxyz'
  const upper = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
  const digits = '0123456789'
  const special = '!@#$%^&*()_+-=[]{};:,.<>?'
  const all = lower + upper + digits + special

  const chars = [
    lower[randomInt(lower.length)],
    upper[randomInt(upper.length)],
    digits[randomInt(digits.length)],
    special[randomInt(special.length)],
  ]

  while (chars.length < targetLen) {
    chars.push(all[randomInt(all.length)])
  }

  // Fisher-Yates shuffle
  for (let i = chars.length - 1; i > 0; i--) {
    const j = randomInt(i + 1)
    ;[chars[i], chars[j]] = [chars[j], chars[i]]
  }

  return chars.join('')
}

export function generateEmployeeId(prefix: 'EMP' | 'ADM'): string {
  let digits = ''
  for (let i = 0; i < 6; i++) {
    digits += randomInt(10).toString()
  }
  return `${prefix}-${digits}`
}
