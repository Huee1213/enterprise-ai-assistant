<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { toast } from 'vue-sonner'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  CircleAlert,
  Copy,
  Eye,
  EyeOff,
  History,
  KeyRound,
  Laptop,
  Loader2,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Sparkles,
  X,
} from '@lucide/vue'
import { fetchUserSessions, revokeOtherSessions, revokeUserSession } from '@/api/auth'
import { useProfileSecurityLogsQuery, useInvalidateProfile } from '@/queries/profile'
import { useAuthStore } from '@/stores/auth'
import type { ProfileOverview, UserSessionItem } from '@/types'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import { checkPasswordRules, generateSecurePassword, validatePassword } from '@/utils/password'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Progress } from '@/components/ui/progress'
import { Switch } from '@/components/ui/switch'

const props = defineProps<{
  overview: ProfileOverview | null
}>()

const emit = defineEmits<{
  updated: []
}>()

const auth = useAuthStore()
const invalidateProfile = useInvalidateProfile()

// Password change state
const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const showCurrent = ref(false)
const showNew = ref(false)
const showConfirm = ref(false)
const revokeOthersOnPwdChange = ref(true)
const changingPwd = ref(false)
const pwdError = ref('')

// Sessions state
const sessions = ref<UserSessionItem[]>([])
const loadingSessions = ref(false)
const revokeTarget = ref<UserSessionItem | null>(null)
const revokeOthersOpen = ref(false)
const revoking = ref(false)

// Security logs state
const actionFilter = ref('')
const securityLogsQuery = useProfileSecurityLogsQuery(actionFilter, true)

const LOG_FILTERS = [
  { key: '', label: '全部记录' },
  { key: 'auth.login', label: '登录' },
  { key: 'auth.password_change', label: '改密' },
  { key: 'auth.profile.update', label: '资料修改' },
  { key: 'auth.session.', label: '会话安全' },
]

const securityInfo = computed(() => props.overview?.security ?? null)
const securityScore = computed(() => securityInfo.value?.security_score ?? 0)
const scoreBarClass = computed(() => {
  if (securityScore.value >= 80) return 'bg-emerald-500'
  if (securityScore.value >= 55) return 'bg-amber-500'
  return 'bg-destructive'
})

const pwRules = computed(() => checkPasswordRules(newPassword.value))
const passwordMismatch = computed(() =>
  Boolean(
    newPassword.value && confirmPassword.value && newPassword.value !== confirmPassword.value,
  ),
)
const passwordMatched = computed(() =>
  Boolean(
    newPassword.value && confirmPassword.value && newPassword.value === confirmPassword.value,
  ),
)
const canSubmitPwd = computed(
  () =>
    Boolean(currentPassword.value && newPassword.value && confirmPassword.value) &&
    !passwordMismatch.value &&
    !changingPwd.value,
)

const otherActiveCount = computed(
  () =>
    sessions.value.filter((s) => !s.is_current && !s.is_revoked && s.status !== 'expired').length,
)

const securityLogs = computed(() => securityLogsQuery.data.value ?? [])

function parseDeviceLabel(ua: string): { label: string; mobile: boolean } {
  const lower = (ua || '').toLowerCase()
  const mobile = /mobile|android|iphone|ipad/.test(lower)
  let os = '未知系统'
  if (lower.includes('windows')) os = 'Windows'
  else if (lower.includes('mac os') || lower.includes('macintosh')) os = 'macOS'
  else if (lower.includes('iphone') || lower.includes('ipad')) os = 'iOS'
  else if (lower.includes('android')) os = 'Android'
  else if (lower.includes('linux')) os = 'Linux'

  let browser = '客户端'
  if (lower.includes('edg/')) browser = 'Edge'
  else if (lower.includes('chrome/')) browser = 'Chrome'
  else if (lower.includes('firefox/')) browser = 'Firefox'
  else if (lower.includes('safari/') && !lower.includes('chrome/')) browser = 'Safari'
  else if (lower.includes('curl') || lower.includes('python') || lower.includes('httpx')) {
    browser = 'API 客户端'
  }
  return { label: `${browser} · ${os}`, mobile }
}

function sessionBadge(s: UserSessionItem): { text: string; cls: string } {
  if (s.is_current && !s.is_revoked) {
    return {
      text: '当前会话',
      cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
    }
  }
  if (s.status === 'active') {
    return {
      text: '活跃',
      cls: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400',
    }
  }
  if (s.status === 'expired') {
    return {
      text: '已过期',
      cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
    }
  }
  if (s.status === 'replaced') {
    return { text: '已被替代', cls: 'bg-muted text-muted-foreground' }
  }
  return { text: '已撤销', cls: 'bg-muted text-muted-foreground' }
}

function riskBadgeClass(risk: string): string {
  if (risk === 'high') return 'bg-destructive/10 text-destructive'
  if (risk === 'medium') return 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
  return 'bg-muted text-muted-foreground'
}

function riskLabel(risk: string): string {
  if (risk === 'high') return '高风险'
  if (risk === 'medium') return '中风险'
  return '常规'
}

function toggleShowCurrent() {
  showCurrent.value = !showCurrent.value
}

function toggleShowNew() {
  showNew.value = !showNew.value
}

function toggleShowConfirm() {
  showConfirm.value = !showConfirm.value
}

function handleGeneratePassword() {
  const generated = generateSecurePassword(12)
  newPassword.value = generated
  confirmPassword.value = generated
  showNew.value = true
  showConfirm.value = true
}

async function copyNewPassword() {
  if (!newPassword.value) return
  try {
    await navigator.clipboard.writeText(newPassword.value)
    toast.success('已复制新密码')
  } catch {
    toast.error('复制失败，请手动复制')
  }
}

async function submitPasswordChange() {
  pwdError.value = ''
  if (!currentPassword.value) {
    pwdError.value = '请输入当前密码'
    return
  }
  const policyErr = validatePassword(newPassword.value)
  if (policyErr) {
    pwdError.value = policyErr
    return
  }
  if (newPassword.value !== confirmPassword.value) {
    pwdError.value = '两次输入的新密码不一致'
    return
  }
  changingPwd.value = true
  try {
    const res = await auth.changePassword({
      current_password: currentPassword.value,
      new_password: newPassword.value,
      revoke_other_sessions: revokeOthersOnPwdChange.value,
    })
    currentPassword.value = ''
    newPassword.value = ''
    confirmPassword.value = ''
    showCurrent.value = false
    showNew.value = false
    showConfirm.value = false
    const tip =
      res.revoked_other_sessions > 0
        ? `密码已更新，并已注销 ${res.revoked_other_sessions} 个其他会话`
        : '密码已更新'
    toast.success(tip)
    await Promise.all([loadSessions(), invalidateProfile(), securityLogsQuery.refetch()])
    emit('updated')
  } catch (err) {
    pwdError.value = err instanceof Error ? err.message : '修改密码失败'
  } finally {
    changingPwd.value = false
  }
}

async function loadSessions() {
  loadingSessions.value = true
  try {
    sessions.value = await fetchUserSessions()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '获取登录会话失败')
  } finally {
    loadingSessions.value = false
  }
}

function askRevokeSession(session: UserSessionItem) {
  revokeTarget.value = session
}

function cancelRevokeSession() {
  revokeTarget.value = null
}

function askRevokeOthers() {
  revokeOthersOpen.value = true
}

function cancelRevokeOthers() {
  revokeOthersOpen.value = false
}

async function confirmRevokeSession() {
  if (!revokeTarget.value || revoking.value) return
  const target = revokeTarget.value
  revoking.value = true
  try {
    const res = await revokeUserSession(target.id)
    revokeTarget.value = null
    if (res.revoked_active || target.is_current) {
      toast.success('已撤销当前会话，即将返回登录页')
      await auth.logout()
      return
    }
    toast.success('已撤销该登录会话')
    await Promise.all([loadSessions(), invalidateProfile(), securityLogsQuery.refetch()])
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '撤销会话失败')
  } finally {
    revoking.value = false
  }
}

async function confirmRevokeOthers() {
  if (revoking.value) return
  revoking.value = true
  try {
    const res = await revokeOtherSessions()
    revokeOthersOpen.value = false
    toast.success(`已撤销 ${res.revoked_count} 条其他会话记录`)
    await Promise.all([loadSessions(), invalidateProfile(), securityLogsQuery.refetch()])
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量撤销会话失败')
  } finally {
    revoking.value = false
  }
}

function setLogFilter(key: string) {
  actionFilter.value = key
}

function refreshLogs() {
  void securityLogsQuery.refetch()
}

onMounted(() => {
  void loadSessions()
})
</script>

<template>
  <div class="space-y-5">
    <!-- Default password alert -->
    <div
      v-if="securityInfo?.using_default_password"
      class="flex items-start gap-2.5 rounded-2xl border border-amber-500/35 bg-amber-500/5 px-4 py-3 text-xs text-amber-700 dark:text-amber-300"
    >
      <AlertTriangle class="mt-0.5 size-4 shrink-0" />
      <div>
        <p class="font-medium">检测到当前仍在使用系统默认初始密码</p>
        <p class="mt-0.5 opacity-90">
          为防止未授权访问，请在下方「修改密码」中立即更换为高强度密码。
        </p>
      </div>
    </div>

    <!-- Security Posture Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <ShieldCheck class="size-4" />
            账号安全态势
          </h2>
          <p class="mt-0.5 text-[11.5px] text-muted-foreground">
            上次改密：{{
              securityInfo?.password_updated_at
                ? formatDateTime(securityInfo.password_updated_at)
                : '尚未自主更新'
            }}
            <span v-if="securityInfo?.last_login_ip" class="font-mono">
              · 最近登录 IP：{{ securityInfo.last_login_ip }}
            </span>
          </p>
        </div>

        <div class="text-right">
          <p class="text-2xl font-bold tracking-tight tabular-nums">{{ securityScore }}</p>
          <p class="text-[10.5px] text-muted-foreground">安全评分 / 100</p>
        </div>
      </div>

      <Progress :model-value="securityScore" class="h-1.5" :indicator-class="scoreBarClass" />

      <div class="grid gap-2.5 sm:grid-cols-2">
        <div
          v-for="item in securityInfo?.checklist ?? []"
          :key="item.key"
          class="flex items-start gap-2.5 rounded-xl border border-border/70 bg-surface-subtle p-3"
        >
          <CheckCircle2 v-if="item.ok" class="mt-0.5 size-4 shrink-0 text-emerald-500" />
          <CircleAlert v-else class="mt-0.5 size-4 shrink-0 text-amber-500" />
          <div class="min-w-0">
            <p class="text-xs font-medium">{{ item.label }}</p>
            <p class="mt-0.5 text-[11px] text-muted-foreground">{{ item.hint }}</p>
          </div>
        </div>
      </div>
    </div>

    <!-- Change Password Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div>
        <h2 class="flex items-center gap-2 text-sm font-semibold">
          <KeyRound class="size-4" />
          修改密码
        </h2>
        <p class="mt-0.5 text-[11.5px] text-muted-foreground">
          自助改密须校验当前密码，且新密码不得与当前密码相同。
        </p>
      </div>

      <div class="space-y-3 border-t border-border/60 pt-4">
        <div class="space-y-1.5">
          <Label class="text-xs">当前密码</Label>
          <div class="relative">
            <Input
              v-model="currentPassword"
              :type="showCurrent ? 'text' : 'password'"
              placeholder="输入当前登录密码"
              autocomplete="current-password"
              class="pr-9 text-xs"
            />
            <button
              type="button"
              class="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              :aria-label="showCurrent ? '隐藏当前密码' : '显示当前密码'"
              @click="toggleShowCurrent"
            >
              <EyeOff v-if="showCurrent" class="size-4" />
              <Eye v-else class="size-4" />
            </button>
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label class="text-xs">新密码</Label>
            <div class="flex gap-1.5">
              <div class="relative flex-1">
                <Input
                  v-model="newPassword"
                  :type="showNew ? 'text' : 'password'"
                  placeholder="至少 8 位且含大小写/数字/特殊字符"
                  autocomplete="new-password"
                  class="pr-9 text-xs"
                />
                <button
                  type="button"
                  class="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  :aria-label="showNew ? '隐藏新密码' : '显示新密码'"
                  @click="toggleShowNew"
                >
                  <EyeOff v-if="showNew" class="size-4" />
                  <Eye v-else class="size-4" />
                </button>
              </div>
              <Button
                v-if="newPassword"
                type="button"
                variant="outline"
                size="icon"
                class="shrink-0"
                title="复制新密码"
                aria-label="复制新密码"
                @click="copyNewPassword"
              >
                <Copy class="size-3.5" />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                class="shrink-0 rounded-full text-xs"
                @click="handleGeneratePassword"
              >
                <Sparkles class="size-3.5" />
                生成
              </Button>
            </div>
          </div>

          <div class="space-y-1.5">
            <Label class="text-xs">确认新密码</Label>
            <div class="relative">
              <Input
                v-model="confirmPassword"
                :type="showConfirm ? 'text' : 'password'"
                placeholder="再次输入新密码"
                autocomplete="new-password"
                class="pr-9 text-xs"
              />
              <button
                type="button"
                class="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                :aria-label="showConfirm ? '隐藏确认密码' : '显示确认密码'"
                @click="toggleShowConfirm"
              >
                <EyeOff v-if="showConfirm" class="size-4" />
                <Eye v-else class="size-4" />
              </button>
            </div>
          </div>
        </div>

        <div v-if="newPassword" class="flex flex-wrap items-center gap-1.5">
          <Badge
            v-for="rule in [
              { ok: pwRules.lower, label: '小写字母' },
              { ok: pwRules.upper, label: '大写字母' },
              { ok: pwRules.digit, label: '数字' },
              { ok: pwRules.special, label: '特殊字符' },
              { ok: pwRules.longEnough, label: '≥8 位' },
            ]"
            :key="rule.label"
            :variant="rule.ok ? 'default' : 'secondary'"
            class="rounded-full px-2 py-0 text-[10.5px]"
          >
            <Check v-if="rule.ok" class="mr-0.5 size-2.5" />
            {{ rule.label }}
          </Badge>
          <span
            v-if="passwordMismatch"
            class="ml-1 flex items-center gap-1 text-[11px] text-destructive"
          >
            <X class="size-3" /> 两次密码不一致
          </span>
          <span
            v-else-if="passwordMatched"
            class="ml-1 flex items-center gap-1 text-[11px] text-emerald-600 dark:text-emerald-400"
          >
            <Check class="size-3" /> 两次密码一致
          </span>
        </div>

        <div
          class="flex items-center justify-between gap-4 rounded-xl bg-surface-subtle px-3.5 py-2.5"
        >
          <div>
            <p class="text-xs font-medium">改密后自动注销其他设备会话</p>
            <p class="text-[11px] text-muted-foreground">推荐开启，确保旧凭据无法继续访问。</p>
          </div>
          <Switch v-model="revokeOthersOnPwdChange" />
        </div>

        <p v-if="pwdError" class="rounded-xl bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {{ pwdError }}
        </p>

        <div class="flex justify-end">
          <Button
            type="button"
            size="sm"
            class="rounded-full px-5 text-xs"
            :disabled="!canSubmitPwd"
            @click="submitPasswordChange"
          >
            <Loader2 v-if="changingPwd" class="size-3.5 animate-spin" />
            {{ changingPwd ? '更新中...' : '更新密码' }}
          </Button>
        </div>
      </div>
    </div>

    <!-- Active Sessions Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="text-sm font-semibold">登录会话与设备安全</h2>
          <p class="mt-0.5 text-[11.5px] text-muted-foreground">
            查看近期登录记录并及时撤销可疑或其他设备的会话授权。
          </p>
        </div>
        <div class="flex items-center gap-2">
          <Button
            variant="ghost"
            size="xs"
            class="rounded-full px-3 text-xs"
            :disabled="loadingSessions"
            @click="loadSessions"
          >
            <RefreshCw class="size-3.5" :class="loadingSessions ? 'animate-spin' : ''" />
            刷新
          </Button>
          <Button
            variant="outline"
            size="xs"
            class="rounded-full px-3 text-xs"
            :disabled="otherActiveCount === 0 || revoking"
            @click="askRevokeOthers"
          >
            <LogOut class="size-3.5" />
            撤销其他会话
          </Button>
        </div>
      </div>

      <div
        v-if="loadingSessions && !sessions.length"
        class="flex items-center justify-center py-8 text-xs text-muted-foreground"
      >
        <Loader2 class="mr-2 size-4 animate-spin" />
        正在加载会话记录...
      </div>
      <div
        v-else-if="!sessions.length"
        class="rounded-xl border border-dashed border-border py-8 text-center text-xs text-muted-foreground"
      >
        暂无登录会话记录
      </div>
      <div v-else class="overflow-hidden rounded-xl border border-border">
        <div class="divide-y divide-border/70">
          <div
            v-for="s in sessions"
            :key="s.id"
            class="flex flex-wrap items-center justify-between gap-3 px-4 py-3 transition-colors duration-150 hover:bg-surface-subtle"
          >
            <div class="flex min-w-0 items-start gap-2.5">
              <div
                class="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-surface-pill text-muted-foreground"
              >
                <Smartphone v-if="parseDeviceLabel(s.user_agent).mobile" class="size-4" />
                <Laptop v-else class="size-4" />
              </div>
              <div class="min-w-0">
                <div class="flex flex-wrap items-center gap-2">
                  <p class="truncate text-xs font-medium text-foreground">
                    {{ parseDeviceLabel(s.user_agent).label }}
                  </p>
                  <span
                    class="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                    :class="sessionBadge(s).cls"
                  >
                    {{ sessionBadge(s).text }}
                  </span>
                </div>
                <p class="mt-0.5 text-[11px] text-muted-foreground tabular-nums">
                  <span class="font-mono">{{ s.ip_address || '未知 IP' }}</span>
                  <span> · 登录于 {{ formatRelativeTime(s.created_at) }}</span>
                  <span class="hidden sm:inline">（{{ formatDateTime(s.created_at) }}）</span>
                </p>
              </div>
            </div>

            <Button
              v-if="!s.is_revoked && s.status !== 'expired'"
              variant="ghost"
              size="xs"
              class="rounded-full px-2.5 text-xs text-muted-foreground hover:text-destructive"
              @click="askRevokeSession(s)"
            >
              {{ s.is_current ? '下线当前' : '撤销' }}
            </Button>
          </div>
        </div>
      </div>
    </div>

    <!-- Personal Security Logs Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <History class="size-4" />
            近期个人安全活动
          </h2>
          <p class="mt-0.5 text-[11.5px] text-muted-foreground">
            仅展示你本人触发的登录、改密、会话撤销、资料与密钥操作记录。
          </p>
        </div>
        <Button
          variant="ghost"
          size="xs"
          class="rounded-full px-3 text-xs"
          :disabled="securityLogsQuery.isLoading.value"
          @click="refreshLogs"
        >
          <RefreshCw
            class="size-3.5"
            :class="securityLogsQuery.isLoading.value ? 'animate-spin' : ''"
          />
          刷新
        </Button>
      </div>

      <div class="flex flex-wrap gap-1.5">
        <button
          v-for="f in LOG_FILTERS"
          :key="f.key || 'all'"
          type="button"
          class="rounded-full border px-3 py-1 text-[11px] font-medium transition-colors"
          :class="
            actionFilter === f.key
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-card text-muted-foreground hover:text-foreground'
          "
          @click="setLogFilter(f.key)"
        >
          {{ f.label }}
        </button>
      </div>

      <div
        v-if="!securityLogs.length"
        class="rounded-xl border border-dashed border-border py-8 text-center text-xs text-muted-foreground"
      >
        暂无匹配的个人安全记录
      </div>
      <div v-else class="overflow-hidden rounded-xl border border-border">
        <div class="divide-y divide-border/70">
          <div
            v-for="log in securityLogs"
            :key="log.id"
            class="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs transition-colors hover:bg-surface-subtle"
          >
            <div class="flex min-w-0 items-center gap-2">
              <span class="truncate font-medium">{{ log.action_label }}</span>
              <span
                class="rounded-full px-2 py-0.5 text-[10px] font-medium"
                :class="riskBadgeClass(log.risk)"
              >
                {{ riskLabel(log.risk) }}
              </span>
              <span class="hidden font-mono text-[10.5px] text-muted-foreground sm:inline">
                {{ log.action }}
              </span>
            </div>
            <div class="text-[11px] text-muted-foreground tabular-nums">
              <span v-if="log.ip_address" class="mr-2 font-mono">{{ log.ip_address }}</span>
              <span>{{ formatDateTime(log.created_at) }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <ConfirmDialog
      :open="!!revokeTarget"
      :title="revokeTarget?.is_current ? '撤销当前登录会话' : '撤销登录会话'"
      :message="
        revokeTarget?.is_current
          ? '撤销当前会话后你将立即退出登录，需要重新输入账号密码。是否继续？'
          : '撤销后该会话将无法继续刷新令牌或访问接口。是否继续？'
      "
      confirm-text="确认撤销"
      destructive
      :loading="revoking"
      @confirm="confirmRevokeSession"
      @cancel="cancelRevokeSession"
    />

    <ConfirmDialog
      :open="revokeOthersOpen"
      title="撤销其他全部会话"
      :message="`确定将除当前会话外的其余 ${otherActiveCount} 条未失效会话全部标记为已撤销？`"
      confirm-text="确认撤销"
      destructive
      :loading="revoking"
      @confirm="confirmRevokeOthers"
      @cancel="cancelRevokeOthers"
    />
  </div>
</template>
