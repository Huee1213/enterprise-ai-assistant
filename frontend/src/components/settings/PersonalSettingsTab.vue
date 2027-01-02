<script setup lang="ts">
import { computed, onMounted, ref, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  ArrowUpRight,
  Bot,
  Database,
  Laptop,
  Loader2,
  LogOut,
  Monitor,
  Moon,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Sun,
  User as UserIcon,
} from '@lucide/vue'
import { fetchUserSessions, revokeOtherSessions, revokeUserSession } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'
import { usePreferencesStore } from '@/stores/preferences'
import { useThemeStore } from '@/stores/theme'
import type { SendShortcut, ThemeMode, UserSessionItem } from '@/types'
import { formatDateTime, formatRelativeTime } from '@/utils/format'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import ProfileEditor from '@/components/common/ProfileEditor.vue'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'

const auth = useAuthStore()
const router = useRouter()
const theme = useThemeStore()
const preferences = usePreferencesStore()

const profileEditorRef = useTemplateRef<{ open: () => void }>('profileEditorRef')

const sessions = ref<UserSessionItem[]>([])
const loadingSessions = ref(false)
const revokeTarget = ref<UserSessionItem | null>(null)
const revokeOthersOpen = ref(false)
const revoking = ref(false)

const user = computed(() => auth.user)

const roleLabel = computed(() => {
  const u = user.value
  if (!u) return '成员'
  if (u.is_super_admin || u.role === 'super_admin') return '超级管理员'
  if (u.role === 'admin') return '管理员'
  return '普通成员'
})

const userInitial = computed(() => {
  const name = user.value?.display_name || user.value?.username || 'A'
  return name.trim().slice(0, 1).toUpperCase()
})

const otherActiveCount = computed(
  () =>
    sessions.value.filter((s) => !s.is_current && !s.is_revoked && s.status !== 'expired').length,
)

const THEME_OPTIONS: Array<{ value: ThemeMode; label: string; desc: string; icon: typeof Sun }> = [
  { value: 'system', label: '跟随系统', desc: '自动匹配操作系统外观', icon: Monitor },
  { value: 'light', label: '浅色模式', desc: '纸感高对比阅读体验', icon: Sun },
  { value: 'dark', label: '深色模式', desc: '暖炭低眩光夜间体验', icon: Moon },
]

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

function openProfileEditor() {
  profileEditorRef.value?.open()
}

function goProfileCenter() {
  void router.push('/profile')
}

async function selectTheme(mode: ThemeMode) {
  try {
    await preferences.savePreferences({ theme_mode: mode })
    const label = mode === 'system' ? '跟随系统' : mode === 'light' ? '浅色模式' : '深色模式'
    toast.success(`已切换外观为「${label}」并同步`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存主题偏好失败')
  }
}

async function selectChatMode(mode: 'agent' | 'rag') {
  try {
    await preferences.savePreferences({ default_chat_mode: mode })
    toast.success(`新对话默认模式已设为「${mode === 'agent' ? 'Agent 智能体' : '纯 RAG 检索'}」`)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存对话偏好失败')
  }
}

async function selectShortcut(shortcut: SendShortcut) {
  try {
    await preferences.savePreferences({ send_shortcut: shortcut })
    toast.success(
      `发送快捷键已设为「${shortcut === 'enter' ? 'Enter 发送' : 'Ctrl/⌘ + Enter 发送'}」`,
    )
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存快捷键偏好失败')
  }
}

async function toggleAutoCanvas(checked: boolean) {
  try {
    await preferences.savePreferences({ auto_create_canvas: checked })
    toast.success(checked ? '新建对话时将默认创建协作画布' : '新建对话时不再自动创建画布')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存画布偏好失败')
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
    await loadSessions()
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
    await loadSessions()
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '批量撤销会话失败')
  } finally {
    revoking.value = false
  }
}

onMounted(() => {
  void loadSessions()
})
</script>

<template>
  <div class="space-y-5">
    <!-- Profile Summary Card -->
    <div
      class="rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-4">
        <div class="flex min-w-0 items-center gap-3.5">
          <Avatar class="size-12 border border-border">
            <AvatarImage
              v-if="user?.avatar_url"
              :src="user.avatar_url"
              :alt="user.display_name || user.username"
            />
            <AvatarFallback class="bg-surface-pill text-sm font-semibold text-foreground">
              {{ userInitial }}
            </AvatarFallback>
          </Avatar>
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="truncate text-sm font-semibold text-foreground">
                {{ user?.display_name || user?.username }}
              </h2>
              <Badge variant="secondary" class="rounded-full text-[10.5px]">
                {{ roleLabel }}
              </Badge>
            </div>
            <p class="mt-0.5 truncate text-xs text-muted-foreground">
              <span class="font-mono">@{{ user?.username }}</span>
              <span v-if="user?.department"> · {{ user.department }}</span>
              <span v-if="user?.title"> · {{ user.title }}</span>
              <span v-if="user?.employee_id" class="font-mono"> · {{ user.employee_id }}</span>
            </p>
            <p v-if="user?.email" class="mt-0.5 truncate text-[11px] text-muted-foreground">
              {{ user.email }}
            </p>
            <p v-if="user?.last_login_at" class="mt-1 text-[11px] text-muted-foreground">
              上次登录：{{ formatDateTime(user.last_login_at) }}
            </p>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <Button size="sm" class="rounded-full px-4 text-xs" @click="goProfileCenter">
            前往个人中心
            <ArrowUpRight class="size-3.5" />
          </Button>
          <Button
            variant="outline"
            size="sm"
            class="rounded-full px-4 text-xs"
            @click="openProfileEditor"
          >
            <UserIcon class="size-3.5" />
            快捷编辑资料
          </Button>
        </div>
      </div>
    </div>

    <!-- Preferences Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div>
        <h2 class="text-sm font-semibold">外观与交互偏好</h2>
        <p class="mt-0.5 text-[11.5px] text-muted-foreground">
          偏好设置自动同步至云端账号（<code class="font-mono text-[10.5px]">/auth/preferences</code
          >），跨设备保持一致。
        </p>
      </div>

      <!-- Theme Mode -->
      <div class="space-y-2 border-t border-border/60 pt-3.5">
        <p class="text-xs font-medium">界面主题</p>
        <div class="grid gap-2 sm:grid-cols-3">
          <button
            v-for="opt in THEME_OPTIONS"
            :key="opt.value"
            type="button"
            class="flex items-start gap-2.5 rounded-xl border p-3 text-left transition-all duration-150 active:scale-[0.98]"
            :class="
              theme.mode === opt.value
                ? 'border-foreground/45 bg-surface-subtle shadow-xs'
                : 'border-border bg-card hover:bg-surface-subtle'
            "
            @click="selectTheme(opt.value)"
          >
            <component :is="opt.icon" class="mt-0.5 size-4 shrink-0 text-foreground" />
            <div class="min-w-0">
              <p class="text-xs font-medium">{{ opt.label }}</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">{{ opt.desc }}</p>
            </div>
          </button>
        </div>
      </div>

      <!-- Default Chat Mode -->
      <div class="space-y-2 border-t border-border/60 pt-3.5">
        <p class="text-xs font-medium">默认对话模式</p>
        <div class="grid gap-2 sm:grid-cols-2">
          <button
            type="button"
            class="flex items-start gap-2.5 rounded-xl border p-3 text-left transition-all duration-150 active:scale-[0.98]"
            :class="
              preferences.defaultChatMode === 'agent'
                ? 'border-foreground/45 bg-surface-subtle shadow-xs'
                : 'border-border bg-card hover:bg-surface-subtle'
            "
            @click="selectChatMode('agent')"
          >
            <Bot class="mt-0.5 size-4 shrink-0" />
            <div>
              <p class="text-xs font-medium">Agent 智能体模式</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">
                自主规划调用知识库检索、联网搜索、MCP 与工具审批。
              </p>
            </div>
          </button>
          <button
            type="button"
            class="flex items-start gap-2.5 rounded-xl border p-3 text-left transition-all duration-150 active:scale-[0.98]"
            :class="
              preferences.defaultChatMode === 'rag'
                ? 'border-foreground/45 bg-surface-subtle shadow-xs'
                : 'border-border bg-card hover:bg-surface-subtle'
            "
            @click="selectChatMode('rag')"
          >
            <Database class="mt-0.5 size-4 shrink-0" />
            <div>
              <p class="text-xs font-medium">纯 RAG 知识库模式</p>
              <p class="mt-0.5 text-[11px] text-muted-foreground">
                直接基于所选知识库检索回答，延迟更低、来源更聚焦。
              </p>
            </div>
          </button>
        </div>
      </div>

      <!-- Send Shortcut -->
      <div
        class="flex flex-wrap items-center justify-between gap-3 border-t border-border/60 pt-3.5"
      >
        <div>
          <p class="text-xs font-medium">对话发送快捷键</p>
          <p class="text-[11px] text-muted-foreground">
            始终自动守卫中文输入法拼音合成态，避免误发。
          </p>
        </div>
        <div
          class="flex items-center gap-1 rounded-full border border-border bg-surface-subtle p-0.5"
        >
          <button
            type="button"
            class="rounded-full px-3 py-1 text-[11.5px] font-medium transition-all duration-150"
            :class="
              preferences.sendShortcut === 'enter'
                ? 'bg-primary text-primary-foreground'
                : 'text-muted-foreground hover:text-foreground'
            "
            @click="selectShortcut('enter')"
          >
            Enter 发送
          </button>
          <button
            type="button"
            class="rounded-full px-3 py-1 text-[11.5px] font-medium transition-all duration-150"
            :class="
              preferences.sendShortcut === 'ctrl_enter'
                ? 'bg-primary text-primary-foreground'
                : 'text-muted-foreground hover:text-foreground'
            "
            @click="selectShortcut('ctrl_enter')"
          >
            Ctrl/⌘ + Enter
          </button>
        </div>
      </div>

      <!-- Auto Create Canvas -->
      <div class="flex items-center justify-between gap-4 border-t border-border/60 pt-3.5">
        <div>
          <p class="text-xs font-medium">新建对话时默认创建协作画布</p>
          <p class="text-[11px] text-muted-foreground">
            点击侧边栏「+ 新建对话」时自动关联可协作编辑的 Tiptap 文档画布。
          </p>
        </div>
        <Switch
          :model-value="preferences.autoCreateCanvas"
          @update:model-value="toggleAutoCanvas"
        />
      </div>
    </div>

    <!-- Active Sessions Card -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="flex items-center gap-2 text-sm font-semibold">
            <ShieldCheck class="size-4" />
            登录会话与设备安全
          </h2>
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

    <ProfileEditor ref="profileEditorRef" />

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
