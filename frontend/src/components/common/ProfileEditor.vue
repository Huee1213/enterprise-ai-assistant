<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  ArrowUpRight,
  Camera,
  Check,
  Copy,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Sparkles,
  User as UserIcon,
  X,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { avatarUrlInputValue, isExternalImageUrl, isUploadedAvatar } from '@/utils/avatar'
import { checkPasswordRules, generateSecurePassword, validatePassword } from '@/utils/password'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

const auth = useAuthStore()
const router = useRouter()

const visible = ref(false)
const activeTab = ref<'basic' | 'password'>('basic')
const saving = ref(false)
const uploading = ref(false)
const errorMsg = ref('')

const displayName = ref('')
const email = ref('')
const title = ref('')
const phone = ref('')
const bio = ref('')
const avatarUrl = ref('')
const avatarUrlInput = ref('')

const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const showCurrent = ref(false)
const showNew = ref(false)
const showConfirm = ref(false)
const revokeOtherSessions = ref(true)

const fileInput = useTemplateRef<HTMLInputElement>('fileInput')

const user = computed(() => auth.user)

const roleLabel = computed(() => {
  const u = user.value
  if (!u) return ''
  if (u.is_super_admin || u.role === 'super_admin') return '超级管理员'
  if (u.role === 'admin') return '管理员'
  return '普通成员'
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

const isBasicDirty = computed(() => {
  const u = user.value
  if (!u) return false
  return (
    displayName.value !== (u.display_name || '') ||
    email.value !== (u.email || '') ||
    title.value !== (u.title || '') ||
    phone.value !== (u.phone || '') ||
    bio.value !== (u.bio || '')
  )
})

const canSubmitPassword = computed(
  () =>
    Boolean(currentPassword.value && newPassword.value && confirmPassword.value) &&
    !passwordMismatch.value &&
    !saving.value,
)

function open() {
  activeTab.value = 'basic'
  displayName.value = user.value?.display_name || ''
  email.value = user.value?.email || ''
  title.value = user.value?.title || ''
  phone.value = user.value?.phone || ''
  bio.value = user.value?.bio || ''
  avatarUrl.value = user.value?.avatar_url || ''
  avatarUrlInput.value = avatarUrlInputValue(user.value?.avatar_url)
  currentPassword.value = ''
  newPassword.value = ''
  confirmPassword.value = ''
  showCurrent.value = false
  showNew.value = false
  showConfirm.value = false
  revokeOtherSessions.value = true
  errorMsg.value = ''
  visible.value = true
}

function close() {
  visible.value = false
}

function goFullProfile() {
  visible.value = false
  void router.push(activeTab.value === 'password' ? '/profile?tab=security' : '/profile')
}

function handleTabChange(val: string | number) {
  const s = String(val)
  if (s === 'basic' || s === 'password') {
    activeTab.value = s
    errorMsg.value = ''
  }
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

function triggerFileInput() {
  fileInput.value?.click()
}

function handleGeneratePassword() {
  const generated = generateSecurePassword(12)
  newPassword.value = generated
  confirmPassword.value = generated
  showNew.value = true
  showConfirm.value = true
}

async function copyPassword() {
  if (!newPassword.value) return
  try {
    await navigator.clipboard.writeText(newPassword.value)
    toast.success('已复制新密码')
  } catch {
    toast.error('复制失败，请手动复制')
  }
}

async function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!file.type.startsWith('image/')) {
    errorMsg.value = '请选择图片文件'
    return
  }
  uploading.value = true
  errorMsg.value = ''
  try {
    const data = await auth.uploadAvatar(file)
    avatarUrl.value = data.url
    avatarUrlInput.value = ''
    toast.success('头像已更新')
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '头像上传失败'
  } finally {
    uploading.value = false
  }
}

async function applyExternalUrl() {
  const url = avatarUrlInput.value.trim()
  if (!url) return
  if (!isExternalImageUrl(url)) {
    errorMsg.value = '请输入以 http(s):// 开头的图片链接'
    return
  }
  errorMsg.value = ''
  saving.value = true
  try {
    await auth.updateSelfProfile({ avatar_url: url })
    avatarUrl.value = url
    toast.success('头像已更新')
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '更新头像失败'
  } finally {
    saving.value = false
  }
}

async function removeAvatar() {
  errorMsg.value = ''
  saving.value = true
  try {
    await auth.deleteAvatar()
    avatarUrl.value = ''
    avatarUrlInput.value = ''
    toast.success('头像已移除')
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '移除头像失败'
  } finally {
    saving.value = false
  }
}

async function saveBasic() {
  errorMsg.value = ''
  if (!isBasicDirty.value) return
  saving.value = true
  try {
    await auth.updateSelfProfile({
      display_name: displayName.value.trim(),
      email: email.value.trim(),
      title: title.value.trim(),
      phone: phone.value.trim(),
      bio: bio.value.trim(),
    })
    toast.success('个人资料已更新')
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}

async function savePassword() {
  errorMsg.value = ''
  if (!currentPassword.value) {
    errorMsg.value = '请输入当前密码'
    return
  }
  const pwErr = validatePassword(newPassword.value)
  if (pwErr) {
    errorMsg.value = pwErr
    return
  }
  if (newPassword.value !== confirmPassword.value) {
    errorMsg.value = '两次密码输入不一致'
    return
  }
  saving.value = true
  try {
    const res = await auth.changePassword({
      current_password: currentPassword.value,
      new_password: newPassword.value,
      revoke_other_sessions: revokeOtherSessions.value,
    })
    currentPassword.value = ''
    newPassword.value = ''
    confirmPassword.value = ''
    showCurrent.value = false
    showNew.value = false
    showConfirm.value = false
    toast.success(
      res.revoked_other_sessions > 0
        ? `密码已更新，并已注销 ${res.revoked_other_sessions} 个其他会话`
        : '密码已更新',
    )
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '修改密码失败'
  } finally {
    saving.value = false
  }
}

defineExpose({ open, close })
</script>

<template>
  <Dialog v-model:open="visible">
    <DialogContent class="max-h-[88vh] max-w-md overflow-y-auto rounded-2xl">
      <DialogHeader>
        <div class="flex items-start justify-between gap-3 pr-5">
          <div class="flex items-center gap-2.5">
            <div
              class="flex size-8 items-center justify-center rounded-lg bg-surface-pill text-foreground"
            >
              <UserIcon class="size-4" />
            </div>
            <div>
              <DialogTitle class="text-base font-semibold">个人资料</DialogTitle>
              <DialogDescription class="text-xs">
                <span class="font-mono">@{{ user?.username }}</span> · {{ roleLabel }}
              </DialogDescription>
            </div>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            class="rounded-full text-[11px] text-muted-foreground hover:text-foreground"
            @click="goFullProfile"
          >
            前往个人中心
            <ArrowUpRight class="size-3.5" />
          </Button>
        </div>
      </DialogHeader>

      <Tabs :model-value="activeTab" class="w-full" @update:model-value="handleTabChange">
        <TabsList class="grid w-full grid-cols-2 rounded-full bg-surface-subtle p-0.5">
          <TabsTrigger value="basic" class="rounded-full text-xs">
            <UserIcon class="mr-1.5 size-3.5" />
            基本资料
          </TabsTrigger>
          <TabsTrigger value="password" class="rounded-full text-xs">
            <KeyRound class="mr-1.5 size-3.5" />
            修改密码
          </TabsTrigger>
        </TabsList>

        <TabsContent value="basic" class="mt-4 space-y-4">
          <div
            class="flex items-center gap-3.5 rounded-xl border border-border bg-surface-subtle p-3"
          >
            <button
              type="button"
              class="group relative shrink-0 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              aria-label="上传新头像"
              @click="triggerFileInput"
            >
              <Avatar class="size-14 border border-border">
                <AvatarImage
                  v-if="avatarUrl"
                  :src="avatarUrl"
                  :alt="user?.display_name || user?.username"
                />
                <AvatarFallback class="bg-surface-pill text-lg font-semibold">
                  {{ (user?.display_name || user?.username || '?')[0] }}
                </AvatarFallback>
              </Avatar>
              <span
                class="absolute inset-0 flex items-center justify-center rounded-full bg-black/45 text-white opacity-0 transition-opacity duration-150 group-hover:opacity-100"
              >
                <Loader2 v-if="uploading" class="size-4 animate-spin" />
                <Camera v-else class="size-4" />
              </span>
            </button>
            <input
              ref="fileInput"
              type="file"
              accept="image/png,image/jpeg,image/gif,image/webp"
              class="hidden"
              @change="handleFileChange"
            />
            <div class="min-w-0 flex-1 space-y-1.5">
              <div class="flex gap-1.5">
                <Input
                  v-model="avatarUrlInput"
                  placeholder="https://example.com/avatar.png"
                  class="h-8 flex-1 text-xs"
                  @keydown.enter="applyExternalUrl"
                />
                <Button
                  type="button"
                  size="sm"
                  class="h-8 rounded-full px-3 text-xs"
                  :disabled="saving || !avatarUrlInput.trim()"
                  @click="applyExternalUrl"
                >
                  应用
                </Button>
              </div>
              <div class="flex items-center justify-between text-[10.5px] text-muted-foreground">
                <span>
                  {{ isUploadedAvatar(avatarUrl) ? '当前为本地上传头像' : '点击头像可上传新图' }}
                </span>
                <button
                  v-if="avatarUrl"
                  type="button"
                  class="text-destructive hover:underline"
                  :disabled="saving"
                  @click="removeAvatar"
                >
                  移除头像
                </button>
              </div>
            </div>
          </div>

          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div class="space-y-1.5">
              <Label class="text-xs">显示名称</Label>
              <Input
                v-model="displayName"
                maxlength="100"
                placeholder="输入显示名称"
                class="text-xs"
              />
            </div>
            <div class="space-y-1.5">
              <Label class="text-xs">职位 / 头衔</Label>
              <Input v-model="title" maxlength="100" placeholder="选填" class="text-xs" />
            </div>
            <div class="space-y-1.5">
              <Label class="text-xs">企业邮箱</Label>
              <Input
                v-model="email"
                type="email"
                maxlength="160"
                placeholder="name@company.com"
                class="text-xs"
              />
            </div>
            <div class="space-y-1.5">
              <Label class="text-xs">电话</Label>
              <Input v-model="phone" maxlength="30" placeholder="选填" class="text-xs" />
            </div>
          </div>

          <div class="space-y-1.5">
            <div class="flex items-center justify-between">
              <Label class="text-xs">个人简介</Label>
              <span class="font-mono text-[10.5px] text-muted-foreground tabular-nums">
                {{ bio.length }} / 500
              </span>
            </div>
            <Textarea
              v-model="bio"
              maxlength="500"
              rows="2"
              placeholder="简要介绍职责方向..."
              class="resize-none text-xs"
            />
          </div>

          <p
            v-if="errorMsg"
            class="rounded-xl bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            {{ errorMsg }}
          </p>

          <Button
            type="button"
            class="w-full rounded-full text-xs"
            :disabled="saving || !isBasicDirty"
            @click="saveBasic"
          >
            <Loader2 v-if="saving" class="size-3.5 animate-spin" />
            {{ saving ? '保存中...' : '保存资料' }}
          </Button>
        </TabsContent>

        <TabsContent value="password" class="mt-4 space-y-3.5">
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

          <div class="space-y-1.5">
            <Label class="text-xs">新密码</Label>
            <div class="flex gap-1.5">
              <div class="relative flex-1">
                <Input
                  v-model="newPassword"
                  :type="showNew ? 'text' : 'password'"
                  placeholder="输入新密码"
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
                title="复制密码"
                @click="copyPassword"
              >
                <Copy class="size-4" />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                class="rounded-full text-xs"
                @click="handleGeneratePassword"
              >
                <Sparkles class="size-3.5" />
                生成
              </Button>
            </div>
            <div v-if="newPassword" class="flex flex-wrap gap-1 pt-0.5">
              <Badge
                v-for="rule in [
                  { ok: pwRules.lower, label: '小写' },
                  { ok: pwRules.upper, label: '大写' },
                  { ok: pwRules.digit, label: '数字' },
                  { ok: pwRules.special, label: '特殊字符' },
                  { ok: pwRules.longEnough, label: '≥8位' },
                ]"
                :key="rule.label"
                :variant="rule.ok ? 'default' : 'secondary'"
                class="rounded-full px-1.5 py-0 text-[10px]"
              >
                <Check v-if="rule.ok" class="mr-0.5 size-2.5" />
                {{ rule.label }}
              </Badge>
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
            <p v-if="passwordMismatch" class="flex items-center gap-1 text-[11px] text-destructive">
              <X class="size-3" /> 两次密码输入不一致
            </p>
            <p
              v-else-if="passwordMatched"
              class="flex items-center gap-1 text-[11px] text-emerald-600 dark:text-emerald-400"
            >
              <Check class="size-3" /> 两次密码一致
            </p>
          </div>

          <div
            class="flex items-center justify-between gap-3 rounded-xl bg-surface-subtle px-3 py-2.5"
          >
            <div>
              <p class="text-xs font-medium">注销其他设备会话</p>
              <p class="text-[10.5px] text-muted-foreground">改密后仅保留当前设备登录</p>
            </div>
            <Switch v-model="revokeOtherSessions" />
          </div>

          <p
            v-if="errorMsg"
            class="rounded-xl bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            {{ errorMsg }}
          </p>

          <Button
            type="button"
            class="w-full rounded-full text-xs"
            :disabled="!canSubmitPassword"
            @click="savePassword"
          >
            <Loader2 v-if="saving" class="size-3.5 animate-spin" />
            {{ saving ? '更新中...' : '更新密码' }}
          </Button>
        </TabsContent>
      </Tabs>
    </DialogContent>
  </Dialog>
</template>
