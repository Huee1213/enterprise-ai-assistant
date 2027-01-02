<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  CircleAlert,
  Eye,
  EyeOff,
  HelpCircle,
  IdCard,
  Loader2,
  Lock,
  Mail,
  ShieldCheck,
  User,
  X,
} from '@lucide/vue'
import { fetchPublicLoginConfig } from '@/api/auth'
import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import type { ActiveSessionSummary, PublicLoginConfig } from '@/types'
import BrandIcon from '@/components/common/BrandIcon.vue'
import ThemeToggle from '@/components/layout/ThemeToggle.vue'
import LoginBrandPanel from '@/components/login/LoginBrandPanel.vue'
import LoginConflictDialog from '@/components/login/LoginConflictDialog.vue'
import LoginHelpDialog from '@/components/login/LoginHelpDialog.vue'
import LoginServiceStatus from '@/components/login/LoginServiceStatus.vue'
import {
  detectIdentifierKind,
  formatLockoutCountdown,
  LOGIN_REASON_BANNERS,
  parseLoginReason,
  REMEMBER_SESSION_PREF_KEY,
  REMEMBERED_IDENTIFIER_KEY,
  sanitizeRedirectPath,
} from '@/components/login/loginMeta'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const publicConfig = ref<PublicLoginConfig | null>(null)
const username = ref('')
const password = ref('')
const rememberAccount = ref(false)
const rememberSession = ref(true)
const error = ref('')
const errorCode = ref('')
const remainingAttempts = ref<number | null>(null)
const shakeCount = ref(0)
const loading = ref(false)
const isTransitioning = computed(
  () => auth.authTransition.visible && auth.authTransition.mode === 'login',
)
const showPassword = ref(false)
const capsLockOn = ref(false)
const bannerDismissed = ref(false)

const lockoutRemaining = ref(0)
let lockoutTimer: ReturnType<typeof setInterval> | null = null

const showReLoginDialog = ref(false)
const conflictSession = ref<ActiveSessionSummary | null>(null)
const helpDialogOpen = ref(false)
let pendingLogin = { username: '', password: '', rememberSession: true }

const appName = computed(() => publicConfig.value?.app_name || '企业 AI 知识助手')
const workspaceName = computed(() => publicConfig.value?.workspace_name || '默认企业空间')
const ssoEnabled = computed(() => publicConfig.value?.sso_conflict_enabled ?? true)
const refreshDays = computed(() => publicConfig.value?.refresh_token_expire_days ?? 7)

const targetRedirect = computed(() => sanitizeRedirectPath(route.query.redirect))
const loginReason = computed(() => parseLoginReason(route.query.reason))
const activeBanner = computed(() => {
  if (bannerDismissed.value || !loginReason.value) return null
  return LOGIN_REASON_BANNERS[loginReason.value]
})

const identifierKind = computed(() => detectIdentifierKind(username.value))
const identifierBadge = computed(() => {
  if (identifierKind.value === 'employee_id') return '工号'
  if (identifierKind.value === 'email') return '邮箱'
  return ''
})
const identifierIcon = computed(() => {
  if (identifierKind.value === 'employee_id') return IdCard
  if (identifierKind.value === 'email') return Mail
  return User
})

const isLocked = computed(() => lockoutRemaining.value > 0)
const formattedLockout = computed(() => formatLockoutCountdown(lockoutRemaining.value))
const canSubmit = computed(
  () =>
    !loading.value && !isLocked.value && Boolean(username.value.trim()) && Boolean(password.value),
)

const bannerToneClass = computed(() => {
  const tone = activeBanner.value?.tone
  if (tone === 'destructive') {
    return 'border-destructive/30 bg-destructive/5 text-destructive'
  }
  if (tone === 'emerald') {
    return 'border-emerald-500/30 bg-emerald-500/5 text-emerald-700 dark:text-emerald-400'
  }
  return 'border-amber-500/35 bg-amber-500/5 text-amber-700 dark:text-amber-300'
})

watch(
  () => route.query.reason,
  () => {
    bannerDismissed.value = false
  },
)

function stopLockoutTimer() {
  if (lockoutTimer !== null) {
    clearInterval(lockoutTimer)
    lockoutTimer = null
  }
}

function startLockoutCountdown(seconds: number) {
  stopLockoutTimer()
  const initial = Math.max(1, Math.ceil(seconds))
  lockoutRemaining.value = initial
  lockoutTimer = setInterval(() => {
    if (lockoutRemaining.value <= 1) {
      lockoutRemaining.value = 0
      stopLockoutTimer()
      if (errorCode.value === 'LOGIN_LOCKED' || errorCode.value === 'RATE_LIMITED') {
        error.value = ''
        errorCode.value = ''
      }
      return
    }
    lockoutRemaining.value -= 1
  }, 1000)
}

function persistLoginPreferences(identifier: string) {
  try {
    if (rememberAccount.value && identifier) {
      localStorage.setItem(REMEMBERED_IDENTIFIER_KEY, identifier)
    } else {
      localStorage.removeItem(REMEMBERED_IDENTIFIER_KEY)
    }
    localStorage.setItem(REMEMBER_SESSION_PREF_KEY, rememberSession.value ? '1' : '0')
  } catch {
    // Ignore storage errors in restricted browser contexts
  }
}

function restoreLoginPreferences() {
  try {
    const savedId = localStorage.getItem(REMEMBERED_IDENTIFIER_KEY)
    if (savedId) {
      username.value = savedId
      rememberAccount.value = true
    }
    const savedPersist = localStorage.getItem(REMEMBER_SESSION_PREF_KEY)
    if (savedPersist === '0') {
      rememberSession.value = false
    } else if (savedPersist === '1') {
      rememberSession.value = true
    }
  } catch {
    // Ignore storage errors
  }
}

async function navigateAfterLogin(fallbackUser: string) {
  await auth.completeLoginTransition(() => router.replace(targetRedirect.value), {
    userName: auth.user?.display_name || auth.user?.username || fallbackUser,
    workspaceName: workspaceName.value,
    targetPath: targetRedirect.value,
  })
}

function parseActiveSession(meta?: Record<string, unknown>): ActiveSessionSummary | null {
  const raw = meta?.active_session
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const record = raw as Record<string, unknown>
  return {
    device_label: typeof record.device_label === 'string' ? record.device_label : '未知设备',
    ip_masked: typeof record.ip_masked === 'string' ? record.ip_masked : '',
    logged_in_at: typeof record.logged_in_at === 'string' ? record.logged_in_at : '',
  }
}

function applyLoginError(err: unknown) {
  shakeCount.value += 1
  if (err instanceof ApiError) {
    errorCode.value = err.code || ''
    if (err.code === 'LOGIN_LOCKED' || err.code === 'RATE_LIMITED') {
      const waitSecs =
        err.retryAfter ??
        (typeof err.meta?.retry_after_seconds === 'number'
          ? err.meta.retry_after_seconds
          : (publicConfig.value?.login_lockout_seconds ?? 300))
      remainingAttempts.value = null
      error.value =
        err.code === 'RATE_LIMITED'
          ? '登录请求过于频繁，请稍候再试'
          : '连续失败次数过多，当前账号已临时锁定'
      startLockoutCountdown(waitSecs)
      return
    }
    if (typeof err.meta?.remaining_attempts === 'number') {
      remainingAttempts.value = err.meta.remaining_attempts
    } else {
      remainingAttempts.value = null
    }
    error.value = err.message || '登录失败'
    return
  }
  errorCode.value = ''
  remainingAttempts.value = null
  error.value = err instanceof Error ? err.message : '登录失败'
}

async function handleSubmit() {
  if (isLocked.value || loading.value) return
  error.value = ''
  errorCode.value = ''
  remainingAttempts.value = null
  loading.value = true
  const user = username.value.trim()
  const pass = password.value
  const persist = rememberSession.value
  try {
    await auth.login(user, pass, { rememberSession: persist })
    persistLoginPreferences(user)
    stopLockoutTimer()
    lockoutRemaining.value = 0
    await navigateAfterLogin(user)
  } catch (err) {
    const isConflict =
      (err instanceof ApiError && err.code === 'SESSION_CONFLICT') ||
      (err instanceof Error && err.message.includes('已在别处登录'))
    if (isConflict) {
      pendingLogin = { username: user, password: pass, rememberSession: persist }
      conflictSession.value = err instanceof ApiError ? parseActiveSession(err.meta) : null
      showReLoginDialog.value = true
    } else {
      applyLoginError(err)
    }
    loading.value = false
  }
}

async function confirmReLogin() {
  showReLoginDialog.value = false
  loading.value = true
  error.value = ''
  try {
    await auth.forceLogin(pendingLogin.username, pendingLogin.password, {
      rememberSession: pendingLogin.rememberSession,
    })
    persistLoginPreferences(pendingLogin.username)
    stopLockoutTimer()
    lockoutRemaining.value = 0
    await navigateAfterLogin(pendingLogin.username)
  } catch (err) {
    applyLoginError(err)
    loading.value = false
  }
}

function cancelReLogin() {
  showReLoginDialog.value = false
  conflictSession.value = null
  loading.value = false
}

function togglePassword() {
  showPassword.value = !showPassword.value
}

function handlePasswordKeyEvent(event: KeyboardEvent) {
  if (typeof event.getModifierState === 'function') {
    capsLockOn.value = event.getModifierState('CapsLock')
  }
}

function handlePasswordBlur() {
  capsLockOn.value = false
}

function handleRememberAccountChange(val: boolean | 'indeterminate') {
  rememberAccount.value = val === true
  if (!rememberAccount.value) {
    try {
      localStorage.removeItem(REMEMBERED_IDENTIFIER_KEY)
    } catch {
      // ignore
    }
  }
}

function handleRememberSessionChange(val: boolean | 'indeterminate') {
  rememberSession.value = val === true
}

function dismissBanner() {
  bannerDismissed.value = true
}

function openHelpDialog() {
  helpDialogOpen.value = true
}

function handleHelpOpenChange(val: boolean) {
  helpDialogOpen.value = val
}

onMounted(async () => {
  restoreLoginPreferences()
  try {
    publicConfig.value = await fetchPublicLoginConfig()
  } catch {
    // Non-blocking fallback to defaults so login always works
  }
})

onUnmounted(() => {
  stopLockoutTimer()
})
</script>

<template>
  <div class="grid min-h-screen bg-background lg:grid-cols-[minmax(440px,1.08fr)_1fr]">
    <!-- Left editorial brand panel (desktop) -->
    <LoginBrandPanel :config="publicConfig" />

    <!-- Right authentication panel -->
    <main
      class="relative flex min-h-screen flex-col justify-between overflow-hidden bg-background px-5 py-5 sm:px-8 sm:py-6"
    >
      <div
        aria-hidden="true"
        class="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_65%_45%_at_50%_0%,rgba(20,20,19,0.035),transparent_70%)] dark:bg-[radial-gradient(ellipse_65%_45%_at_50%_0%,rgba(244,244,242,0.05),transparent_70%)]"
      />

      <!-- Top toolbar -->
      <header class="relative z-10 flex items-center justify-between gap-3">
        <div class="flex items-center gap-2.5 lg:hidden">
          <div
            class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-xs"
          >
            <BrandIcon class="size-4" />
          </div>
          <div class="min-w-0">
            <p class="truncate text-[13px] font-semibold text-foreground">{{ appName }}</p>
            <p class="truncate text-[11px] text-muted-foreground">{{ workspaceName }}</p>
          </div>
        </div>
        <div class="ml-auto flex items-center gap-2">
          <div class="lg:hidden">
            <LoginServiceStatus compact />
          </div>
          <ThemeToggle />
        </div>
      </header>

      <!-- Centered form container -->
      <div
        class="relative z-10 mx-auto flex w-full max-w-[400px] flex-1 flex-col justify-center py-8 transition-all duration-200 ease-out"
        :class="isTransitioning ? 'scale-[0.985] opacity-75' : ''"
      >
        <div class="space-y-5">
          <!-- Session context banner -->
          <Transition name="slide-down">
            <div
              v-if="activeBanner"
              role="status"
              class="flex items-start gap-2.5 rounded-2xl border px-3.5 py-3 text-xs"
              :class="bannerToneClass"
            >
              <CheckCircle2 v-if="activeBanner.tone === 'emerald'" class="mt-0.5 size-4 shrink-0" />
              <AlertTriangle v-else class="mt-0.5 size-4 shrink-0" />
              <div class="min-w-0 flex-1 space-y-0.5">
                <p class="font-semibold">{{ activeBanner.title }}</p>
                <p class="leading-relaxed opacity-90">{{ activeBanner.description }}</p>
              </div>
              <button
                type="button"
                aria-label="关闭提示"
                class="cursor-pointer rounded-md p-0.5 opacity-70 transition-opacity hover:opacity-100"
                @click="dismissBanner"
              >
                <X class="size-3.5" />
              </button>
            </div>
          </Transition>

          <!-- Heading -->
          <div class="login-stagger space-y-1.5" style="--stagger-delay: 40ms">
            <div
              class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] font-medium text-muted-foreground"
            >
              <Building2 class="size-3" />
              <span>{{ workspaceName }}</span>
            </div>
            <h1 class="text-2xl font-semibold tracking-tight text-foreground">账号登录</h1>
            <p class="text-[13px] text-muted-foreground">
              使用企业用户名、工号或已绑定邮箱进入智能工作台
            </p>
          </div>

          <!-- Login form card -->
          <Card
            class="login-stagger gap-0 overflow-hidden rounded-2xl border-border bg-card py-0 shadow-xs"
            style="--stagger-delay: 90ms"
          >
            <CardHeader class="sr-only">
              <CardTitle>账号登录</CardTitle>
              <CardDescription>输入凭据登录企业 AI 知识助手</CardDescription>
            </CardHeader>
            <CardContent class="p-6">
              <form class="space-y-4" @submit.prevent="handleSubmit">
                <!-- Identifier -->
                <div
                  class="space-y-1.5"
                  :class="{ 'animate-shake': Boolean(error) }"
                  :key="`u-${shakeCount}`"
                >
                  <div class="flex items-center justify-between gap-2">
                    <Label for="login-username" class="text-xs font-medium">
                      用户名 / 工号 / 邮箱
                    </Label>
                    <Transition name="fade">
                      <span
                        v-if="identifierBadge"
                        class="rounded-full border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[10px] font-medium text-muted-foreground"
                      >
                        {{ identifierBadge }}
                      </span>
                    </Transition>
                  </div>
                  <div class="relative">
                    <component
                      :is="identifierIcon"
                      class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
                    />
                    <Input
                      id="login-username"
                      v-model="username"
                      required
                      autofocus
                      autocomplete="username"
                      placeholder="用户名 / 工号 / 企业邮箱"
                      class="h-10 rounded-xl bg-surface-subtle pl-9"
                      :class="error ? 'border-destructive focus-visible:ring-destructive/30' : ''"
                    />
                  </div>
                </div>

                <!-- Password -->
                <div
                  class="space-y-1.5"
                  :class="{ 'animate-shake': Boolean(error) }"
                  :key="`p-${shakeCount}`"
                >
                  <div class="flex items-center justify-between gap-2">
                    <Label for="login-password" class="text-xs font-medium">密码</Label>
                    <button
                      type="button"
                      class="cursor-pointer text-[11.5px] font-medium text-muted-foreground transition-colors hover:text-foreground"
                      @click="openHelpDialog"
                    >
                      忘记密码？
                    </button>
                  </div>
                  <div class="relative">
                    <Lock
                      class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
                    />
                    <Input
                      id="login-password"
                      v-model="password"
                      :type="showPassword ? 'text' : 'password'"
                      required
                      autocomplete="current-password"
                      placeholder="输入登录密码"
                      class="h-10 rounded-xl bg-surface-subtle pr-10 pl-9"
                      :class="error ? 'border-destructive focus-visible:ring-destructive/30' : ''"
                      @keydown="handlePasswordKeyEvent"
                      @keyup="handlePasswordKeyEvent"
                      @blur="handlePasswordBlur"
                    />
                    <button
                      type="button"
                      class="absolute top-1/2 right-2.5 -translate-y-1/2 cursor-pointer rounded-md p-1 text-muted-foreground transition-colors duration-150 hover:text-foreground"
                      :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                      @click="togglePassword"
                    >
                      <Transition name="icon-swap" mode="out-in">
                        <EyeOff v-if="showPassword" key="hide" class="size-4" />
                        <Eye v-else key="show" class="size-4" />
                      </Transition>
                    </button>
                  </div>
                  <Transition name="slide-down">
                    <p
                      v-if="capsLockOn"
                      class="flex items-center gap-1.5 pt-0.5 text-[11px] font-medium text-amber-600 dark:text-amber-400"
                    >
                      <CircleAlert class="size-3.5 shrink-0" />
                      <span>大写锁定（Caps Lock）已开启</span>
                    </p>
                  </Transition>
                </div>

                <!-- Persistence options -->
                <div class="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                  <label
                    for="login-remember-account"
                    class="inline-flex cursor-pointer items-center gap-2 text-xs text-muted-foreground select-none hover:text-foreground"
                  >
                    <Checkbox
                      id="login-remember-account"
                      :model-value="rememberAccount"
                      @update:model-value="handleRememberAccountChange"
                    />
                    <span>记住账号</span>
                  </label>

                  <Tooltip>
                    <TooltipTrigger as-child>
                      <label
                        for="login-remember-session"
                        class="inline-flex cursor-pointer items-center gap-2 text-xs text-muted-foreground select-none hover:text-foreground"
                      >
                        <Checkbox
                          id="login-remember-session"
                          :model-value="rememberSession"
                          @update:model-value="handleRememberSessionChange"
                        />
                        <span>保持登录（{{ refreshDays }}天）</span>
                      </label>
                    </TooltipTrigger>
                    <TooltipContent side="bottom" class="max-w-[220px] text-center">
                      取消勾选后，会话仅保存在当前浏览器窗口，关闭即自动退出。
                    </TooltipContent>
                  </Tooltip>
                </div>

                <!-- Structured error / lockout feedback -->
                <Transition name="slide-down">
                  <div
                    v-if="error"
                    role="alert"
                    class="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2.5 text-xs text-destructive"
                  >
                    <AlertTriangle class="mt-0.5 size-3.5 shrink-0" />
                    <div class="min-w-0 flex-1 space-y-0.5">
                      <p class="font-medium">{{ error }}</p>
                      <p v-if="isLocked" class="text-[11px] opacity-90 tabular-nums">
                        请等待
                        <span class="font-mono font-semibold">{{ formattedLockout }}</span>
                        后重试
                      </p>
                      <p
                        v-else-if="
                          remainingAttempts !== null &&
                          remainingAttempts > 0 &&
                          remainingAttempts <= 3
                        "
                        class="text-[11px] opacity-90 tabular-nums"
                      >
                        剩余可尝试 {{ remainingAttempts }} 次，连续失败将临时锁定
                      </p>
                    </div>
                  </div>
                </Transition>

                <!-- Submit -->
                <Button
                  type="submit"
                  :disabled="!canSubmit"
                  class="group h-10 w-full rounded-full shadow-xs transition-transform active:scale-[0.98]"
                >
                  <Loader2 v-if="loading" class="size-4 animate-spin" />
                  <span v-if="loading">验证登录中...</span>
                  <span v-else-if="isLocked" class="font-mono tabular-nums">
                    已锁定 ({{ formattedLockout }})
                  </span>
                  <template v-else>
                    <span>登录工作台</span>
                    <ArrowRight
                      class="size-4 transition-transform duration-150 group-hover:translate-x-0.5"
                    />
                  </template>
                </Button>

                <!-- Safe redirect destination hint -->
                <p
                  v-if="targetRedirect !== '/'"
                  class="truncate text-center text-[11px] text-muted-foreground"
                >
                  登录后将自动前往
                  <span class="font-mono text-foreground/80">{{ targetRedirect }}</span>
                </p>
              </form>
            </CardContent>
          </Card>

          <!-- Footer helper row -->
          <div
            class="login-stagger flex items-center justify-between gap-3 px-1 text-xs text-muted-foreground"
            style="--stagger-delay: 140ms"
          >
            <button
              type="button"
              class="inline-flex cursor-pointer items-center gap-1.5 transition-colors hover:text-foreground"
              @click="openHelpDialog"
            >
              <HelpCircle class="size-3.5" />
              <span>登录遇到问题？</span>
            </button>
            <span class="inline-flex items-center gap-1.5">
              <ShieldCheck class="size-3.5 text-emerald-600 dark:text-emerald-400" />
              <span>{{ ssoEnabled ? '单点会话保护' : '多端会话并行' }}</span>
            </span>
          </div>
        </div>
      </div>

      <!-- Bottom subtle spacer / legal note -->
      <footer class="relative z-10 text-center text-[11px] text-muted-foreground lg:text-right">
        请使用本人企业账号登录，切勿在公共设备勾选「保持登录」。
      </footer>
    </main>

    <!-- 409 session conflict dialog -->
    <LoginConflictDialog
      :open="showReLoginDialog"
      :active-session="conflictSession"
      :loading="loading"
      @confirm="confirmReLogin"
      @cancel="cancelReLogin"
    />

    <!-- Help & forgot password dialog -->
    <LoginHelpDialog
      :open="helpDialogOpen"
      :config="publicConfig"
      @update:open="handleHelpOpenChange"
    />
  </div>
</template>
