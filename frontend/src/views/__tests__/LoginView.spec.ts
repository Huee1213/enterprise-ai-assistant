import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { h, ref } from 'vue'
import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { HealthStatus, PublicLoginConfig } from '@/types'

const mockRouteQuery = ref<Record<string, string>>({})
const mockRouterReplace = vi.fn().mockResolvedValue(undefined)

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ query: mockRouteQuery.value, path: '/login' }),
    useRouter: () => ({ replace: mockRouterReplace }),
  }
})

const mockPublicConfig: PublicLoginConfig = {
  app_name: '企业 AI 知识助手',
  app_version: '2.5.0',
  workspace_name: '研发中心空间',
  sso_conflict_enabled: true,
  supported_identifiers: ['username', 'employee_id', 'email'],
  access_token_expire_minutes: 30,
  refresh_token_expire_days: 7,
  login_max_attempts: 5,
  login_lockout_seconds: 300,
  password_min_length: 8,
  password_max_length: 128,
}

const mockFetchPublicLoginConfig = vi.fn().mockResolvedValue(mockPublicConfig)

vi.mock('@/api/auth', () => ({
  fetchPublicLoginConfig: () => mockFetchPublicLoginConfig(),
}))

const mockHealthData = ref<HealthStatus | null>({
  status: 'healthy',
  version: '2.5.0',
  server_time: '2027-01-02 00:00:00 UTC',
  uptime_seconds: 120,
  services: [
    { name: 'PostgreSQL / pgvector', status: 'connected', info: 'PostgreSQL + pgvector 1.0' },
    { name: 'Valkey / Redis', status: 'connected', info: 'connected' },
    { name: 'Taskiq Worker', status: 'connected', info: 'heartbeat active' },
    { name: 'SearXNG', status: 'connected', info: 'HTTP 200' },
    { name: 'Embedding', status: 'configured', info: 'local/bge-small' },
    { name: 'LLM', status: 'not configured', info: 'gpt-4o-mini' },
  ],
  db_connected: true,
  pgvector_enabled: true,
  redis_connected: true,
  worker_alive: true,
  llm_configured: false,
  embedding_ready: true,
})

const mockRefetchHealth = vi.fn()

vi.mock('@/queries/health', () => ({
  useHealthQuery: () => ({
    data: mockHealthData,
    isPending: ref(false),
    isLoading: ref(false),
    error: ref(null),
    refetch: mockRefetchHealth,
  }),
}))

import LoginView from '../LoginView.vue'
import {
  REMEMBER_SESSION_PREF_KEY,
  REMEMBERED_IDENTIFIER_KEY,
  sanitizeRedirectPath,
} from '@/components/login/loginMeta'

const mountedWrappers: Array<ReturnType<typeof mount>> = []

function mountLoginView() {
  const wrapper = mount({
    render() {
      return h(TooltipProvider, null, {
        default: () => h(LoginView),
      })
    },
  })
  mountedWrappers.push(wrapper)
  return wrapper
}

describe('LoginView', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
    setActivePinia(createPinia())
    mockRouteQuery.value = {}
    mockRouterReplace.mockClear()
    mockFetchPublicLoginConfig.mockClear()
    mockFetchPublicLoginConfig.mockResolvedValue(mockPublicConfig)
  })

  afterEach(() => {
    while (mountedWrappers.length > 0) {
      mountedWrappers.pop()?.unmount()
    }
    vi.useRealTimers()
  })

  it('sanitizes redirect paths to prevent open redirects', () => {
    expect(sanitizeRedirectPath('/prompts?tab=mine')).toBe('/prompts?tab=mine')
    expect(sanitizeRedirectPath('//evil.com')).toBe('/')
    expect(sanitizeRedirectPath('https://evil.com')).toBe('/')
    expect(sanitizeRedirectPath('/\\evil.com')).toBe('/')
    expect(sanitizeRedirectPath('/login?reason=expired')).toBe('/')
    expect(sanitizeRedirectPath('')).toBe('/')
  })

  it('renders split-screen brand panel, workspace name, and service status trigger', async () => {
    const wrapper = mountLoginView()
    await flushPromises()

    expect(wrapper.text()).toContain('面向企业的知识检索与智能体工作台')
    expect(wrapper.text()).toContain('研发中心空间')
    expect(wrapper.text()).toContain('私有知识库混合检索')
    expect(wrapper.text()).toContain('单点会话风控已启用')
    expect(wrapper.text()).toContain('核心服务就绪')
  })

  it('displays and dismisses login reason banners', async () => {
    mockRouteQuery.value = { reason: 'expired' }
    const wrapper = mountLoginView()
    await flushPromises()

    expect(wrapper.text()).toContain('登录会话已过期')
    await wrapper.find('button[aria-label="关闭提示"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('登录会话已过期')
  })

  it('restores remembered account and detects identifier kind badges', async () => {
    localStorage.setItem(REMEMBERED_IDENTIFIER_KEY, 'EMP-000123')
    const wrapper = mountLoginView()
    await flushPromises()

    const userInput = wrapper.find('#login-username')
    expect((userInput.element as HTMLInputElement).value).toBe('EMP-000123')
    expect(wrapper.text()).toContain('工号')

    await userInput.setValue('alice@corp.com')
    await flushPromises()
    expect(wrapper.text()).toContain('邮箱')
  })

  it('toggles password visibility and shows Caps Lock warning', async () => {
    const wrapper = mountLoginView()
    await flushPromises()

    const pwInput = wrapper.find('#login-password')
    expect(pwInput.attributes('type')).toBe('password')

    await wrapper.find('button[aria-label="显示密码"]').trigger('click')
    await flushPromises()
    expect(pwInput.attributes('type')).toBe('text')

    const keyEvt = new KeyboardEvent('keydown', { key: 'A', modifierCapsLock: true })
    pwInput.element.dispatchEvent(keyEvt)
    await flushPromises()
    expect(wrapper.text()).toContain('大写锁定（Caps Lock）已开启')

    await pwInput.trigger('blur')
    await flushPromises()
    expect(wrapper.text()).not.toContain('大写锁定（Caps Lock）已开启')
  })

  it('saves remembered identifier and forwards rememberSession=false on submit', async () => {
    vi.useFakeTimers()
    mockRouteQuery.value = { redirect: '/prompts' }
    const auth = useAuthStore()
    const loginSpy = vi.spyOn(auth, 'login').mockResolvedValue({ access_token: 'tok' })

    const wrapper = mountLoginView()
    await flushPromises()

    await wrapper.find('#login-username').setValue('alice')
    await wrapper.find('#login-password').setValue('Strong@123')
    await wrapper.find('#login-remember-account').trigger('click')
    await wrapper.find('#login-remember-session').trigger('click')
    await flushPromises()

    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(loginSpy).toHaveBeenCalledWith('alice', 'Strong@123', { rememberSession: false })
    expect(localStorage.getItem(REMEMBERED_IDENTIFIER_KEY)).toBe('alice')
    expect(localStorage.getItem(REMEMBER_SESSION_PREF_KEY)).toBe('0')
    expect(auth.authTransition.visible).toBe(true)
    expect(auth.authTransition.mode).toBe('login')
    expect(auth.authTransition.targetPath).toBe('/prompts')

    await vi.advanceTimersByTimeAsync(700)
    await flushPromises()
    expect(mockRouterReplace).toHaveBeenCalledWith('/prompts')
    expect(auth.authTransition.visible).toBe(false)
  })

  it('rejects open redirect targets and falls back to root path', async () => {
    vi.useFakeTimers()
    mockRouteQuery.value = { redirect: '//evil.com/phish' }
    const auth = useAuthStore()
    vi.spyOn(auth, 'login').mockResolvedValue({ access_token: 'tok' })

    const wrapper = mountLoginView()
    await flushPromises()

    await wrapper.find('#login-username').setValue('alice')
    await wrapper.find('#login-password').setValue('Strong@123')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    await vi.advanceTimersByTimeAsync(700)
    await flushPromises()
    expect(mockRouterReplace).toHaveBeenCalledWith('/')
    expect(auth.authTransition.visible).toBe(false)
  })

  it('shows 409 session conflict dialog with active device summary and force-logins on confirm', async () => {
    vi.useFakeTimers()
    const auth = useAuthStore()
    vi.spyOn(auth, 'login').mockRejectedValue(
      new ApiError('该账号已在别处登录，是否强制登录？', {
        code: 'SESSION_CONFLICT',
        status: 409,
        meta: {
          active_session: {
            device_label: 'Chrome · macOS',
            ip_masked: '10.0.*.*',
            logged_in_at: '2027-01-01T10:00:00Z',
          },
        },
      }),
    )
    const forceSpy = vi.spyOn(auth, 'forceLogin').mockResolvedValue({ access_token: 'tok2' })

    const wrapper = mountLoginView()
    await flushPromises()

    await wrapper.find('#login-username').setValue('alice')
    await wrapper.find('#login-password').setValue('Strong@123')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(document.body.textContent).toContain('账号已在别处登录')
    expect(document.body.textContent).toContain('Chrome · macOS')
    expect(document.body.textContent).toContain('10.0.*.*')

    const confirmBtn = Array.from(document.body.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('强制接管并登录'),
    )
    expect(confirmBtn).toBeTruthy()
    confirmBtn!.click()
    await flushPromises()

    expect(forceSpy).toHaveBeenCalledWith('alice', 'Strong@123', { rememberSession: true })
    await vi.advanceTimersByTimeAsync(700)
    await flushPromises()
    expect(mockRouterReplace).toHaveBeenCalledWith('/')
    expect(auth.authTransition.visible).toBe(false)
  })

  it('shows lockout countdown on 429 LOGIN_LOCKED and unlocks when timer reaches zero', async () => {
    vi.useFakeTimers()
    const auth = useAuthStore()
    vi.spyOn(auth, 'login').mockRejectedValue(
      new ApiError('连续登录失败次数过多，请 3 秒后重试', {
        code: 'LOGIN_LOCKED',
        status: 429,
        retryAfter: 3,
        meta: { retry_after_seconds: 3, max_attempts: 5 },
      }),
    )

    const wrapper = mountLoginView()
    await flushPromises()

    await wrapper.find('#login-username').setValue('alice')
    await wrapper.find('#login-password').setValue('Wrong@123')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(wrapper.text()).toContain('00:03')
    const submitBtn = wrapper.find('button[type="submit"]')
    expect(submitBtn.attributes('disabled')).toBeDefined()

    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(submitBtn.attributes('disabled')).toBeUndefined()
    expect(wrapper.text()).toContain('登录工作台')
  })

  it('opens help dialog with dynamic lockout policy', async () => {
    const wrapper = mountLoginView()
    await flushPromises()

    const helpTrigger = wrapper.findAll('button').find((b) => b.text().includes('忘记密码？'))
    expect(helpTrigger).toBeTruthy()
    await helpTrigger!.trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('无法登录或忘记密码')
    expect(document.body.textContent).toContain('EMP-XXXXXX')
    expect(document.body.textContent).toContain('5')
    expect(document.body.textContent).toContain('分钟')
  })
})

describe('AuthTransitionOverlay', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('renders login greeting and logout two-phase states cleanly', async () => {
    const { default: AuthTransitionOverlay } =
      await import('@/components/layout/AuthTransitionOverlay.vue')
    const auth = useAuthStore()
    const wrapper = mount(AuthTransitionOverlay)

    auth.authTransition = {
      visible: true,
      mode: 'login',
      phase: 'done',
      userName: 'Alice',
      workspaceName: '研发中心空间',
      targetPath: '/prompts',
    }
    await flushPromises()
    expect(wrapper.text()).toContain('欢迎回来，Alice')
    expect(wrapper.text()).toContain('/prompts')

    auth.authTransition = {
      visible: true,
      mode: 'logout',
      phase: 'verifying',
      userName: 'Alice',
      workspaceName: '',
      targetPath: '/login',
    }
    await flushPromises()
    expect(wrapper.text()).toContain('正在安全退出')

    auth.authTransition = { ...auth.authTransition, phase: 'done' }
    await flushPromises()
    expect(wrapper.text()).toContain('已安全退出')
  })
})
