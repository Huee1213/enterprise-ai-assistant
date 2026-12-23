import { describe, it, expect } from 'vitest'
import { isUploadedAvatar, isExternalImageUrl, avatarUrlInputValue } from '../avatar'

describe('avatar utils', () => {
  it('identifies internal uploaded avatar paths vs external URLs', () => {
    expect(isUploadedAvatar('/api/files/avatars/user1.png')).toBe(true)
    expect(isUploadedAvatar('https://example.com/a.png')).toBe(false)
    expect(isUploadedAvatar('http://example.com/a.png')).toBe(false)
    expect(isUploadedAvatar('')).toBe(false)
    expect(isUploadedAvatar(null)).toBe(false)
  })

  it('validates external image URLs', () => {
    expect(isExternalImageUrl('')).toBe(true)
    expect(isExternalImageUrl('https://cdn.example.com/pic.jpg')).toBe(true)
    expect(isExternalImageUrl('http://cdn.example.com/pic.jpg')).toBe(true)
    expect(isExternalImageUrl('/api/files/avatars/x.png')).toBe(false)
    expect(isExternalImageUrl('javascript:alert(1)')).toBe(false)
  })

  it('never prefills internal avatar paths into URL input', () => {
    expect(avatarUrlInputValue('/api/files/avatars/user1.png')).toBe('')
    expect(avatarUrlInputValue('https://example.com/a.png')).toBe('https://example.com/a.png')
    expect(avatarUrlInputValue(undefined)).toBe('')
  })
})
