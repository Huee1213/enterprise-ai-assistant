import { describe, it, expect } from 'vitest'
import { checkPasswordRules, validatePassword, generateSecurePassword } from '../password'

describe('password utils', () => {
  it('checks all 5 password rules accurately', () => {
    expect(checkPasswordRules('Admin@123').allValid).toBe(true)
    expect(checkPasswordRules('weak').allValid).toBe(false)
    expect(checkPasswordRules('alllower123!').upper).toBe(false)
    expect(checkPasswordRules('ALLUPPER123!').lower).toBe(false)
    expect(checkPasswordRules('NoDigits!!!aA').digit).toBe(false)
    expect(checkPasswordRules('NoSpecial123aA').special).toBe(false)
  })

  it('returns clear validation messages', () => {
    expect(validatePassword('')).toBe('')
    expect(validatePassword('Ab1!')).toContain('至少 8')
    expect(validatePassword('Admin@123')).toBe('')
  })

  it('generates secure passwords satisfying all rules', () => {
    for (let i = 0; i < 20; i++) {
      const pw = generateSecurePassword(12)
      expect(pw.length).toBe(12)
      expect(checkPasswordRules(pw).allValid).toBe(true)
    }
  })
})
