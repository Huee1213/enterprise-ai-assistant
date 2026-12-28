<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import { toast } from 'vue-sonner'
import {
  Camera,
  Check,
  Copy,
  Eye,
  EyeOff,
  Loader2,
  Sparkles,
  User as UserIcon,
  X,
} from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { avatarUrlInputValue, isExternalImageUrl, isUploadedAvatar } from '@/utils/avatar'
import { checkPasswordRules, generateSecurePassword, validatePassword } from '@/utils/password'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Badge } from '@/components/ui/badge'

const auth = useAuthStore()

const visible = ref(false)
const saving = ref(false)
const uploading = ref(false)
const errorMsg = ref('')

const displayName = ref('')
const phone = ref('')
const password = ref('')
const password2 = ref('')
const showPassword = ref(false)
const showPassword2 = ref(false)
const avatarUrl = ref('')
const avatarUrlInput = ref('')
const fileInput = useTemplateRef<HTMLInputElement>('fileInput')

const user = computed(() => auth.user)

const roleLabel = computed(() => {
  const u = user.value
  if (!u) return ''
  if (u.is_super_admin || u.role === 'super_admin') return '系统管理员'
  if (u.role === 'admin') return '管理员'
  return '员工'
})

const joinedAt = computed(() => {
  const c = user.value?.created_at
  if (!c) return ''
  const d = new Date(c)
  return Number.isNaN(d.getTime()) ? String(c).slice(0, 10) : d.toLocaleDateString('zh-CN')
})

const pwRules = computed(() => checkPasswordRules(password.value))
const passwordMismatch = computed(() =>
  Boolean(password.value && password2.value && password.value !== password2.value),
)
const passwordMatched = computed(() =>
  Boolean(password.value && password2.value && password.value === password2.value),
)

const isDirty = computed(() => {
  if (!user.value) return false
  return (
    displayName.value !== (user.value.display_name || '') ||
    phone.value !== (user.value.phone || '') ||
    Boolean(password.value)
  )
})

function open() {
  displayName.value = user.value?.display_name || ''
  phone.value = user.value?.phone || ''
  avatarUrl.value = user.value?.avatar_url || ''
  avatarUrlInput.value = avatarUrlInputValue(user.value?.avatar_url)
  password.value = ''
  password2.value = ''
  showPassword.value = false
  showPassword2.value = false
  errorMsg.value = ''
  visible.value = true
}

function close() {
  visible.value = false
}

function handleGeneratePassword() {
  const generated = generateSecurePassword(12)
  password.value = generated
  password2.value = generated
  showPassword.value = true
  showPassword2.value = true
}

async function copyPassword() {
  if (!password.value) return
  try {
    await navigator.clipboard.writeText(password.value)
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
    await auth.updateSelfProfile({ avatar_url: '' })
    avatarUrl.value = ''
    avatarUrlInput.value = ''
    toast.success('头像已移除')
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '移除头像失败'
  } finally {
    saving.value = false
  }
}

async function save() {
  errorMsg.value = ''
  if (!isDirty.value) return
  if (password.value) {
    const pwErr = validatePassword(password.value)
    if (pwErr) {
      errorMsg.value = pwErr
      return
    }
    if (password.value !== password2.value) {
      errorMsg.value = '两次密码输入不一致'
      return
    }
  }
  saving.value = true
  try {
    const updates: { display_name?: string; phone?: string; password?: string } = {}
    if (displayName.value !== (user.value?.display_name || '')) {
      updates.display_name = displayName.value
    }
    if (phone.value !== (user.value?.phone || '')) {
      updates.phone = phone.value
    }
    if (password.value) {
      updates.password = password.value
    }
    await auth.updateSelfProfile(updates)
    password.value = ''
    password2.value = ''
    showPassword.value = false
    showPassword2.value = false
    toast.success('个人资料已更新')
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}

defineExpose({ open, close })
</script>

<template>
  <Dialog v-model:open="visible">
    <DialogContent class="max-w-md max-h-[88vh] overflow-y-auto">
      <DialogHeader>
        <div class="flex items-center gap-2.5">
          <div
            class="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary"
          >
            <UserIcon class="size-4" />
          </div>
          <div>
            <DialogTitle>个人资料</DialogTitle>
            <DialogDescription class="text-xs">
              {{ user?.username }} · {{ roleLabel }}
            </DialogDescription>
          </div>
        </div>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <!-- Avatar upload -->
        <div class="flex flex-col items-center gap-2">
          <button
            type="button"
            class="group relative rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label="上传新头像"
            @click="fileInput?.click()"
          >
            <Avatar
              class="size-20 ring-2 ring-border transition-shadow group-hover:ring-primary/50"
            >
              <AvatarImage
                v-if="avatarUrl"
                :src="avatarUrl"
                :alt="user?.display_name || user?.username"
              />
              <AvatarFallback class="bg-primary/10 text-2xl font-bold text-primary">
                {{ (user?.display_name || user?.username || '?')[0] }}
              </AvatarFallback>
            </Avatar>
            <div
              class="absolute inset-0 flex items-center justify-center rounded-full bg-black/45 text-white opacity-0 transition-opacity duration-200 group-hover:opacity-100"
            >
              <Loader2 v-if="uploading" class="size-5 animate-spin" />
              <Camera v-else class="size-5" />
            </div>
          </button>
          <input
            ref="fileInput"
            type="file"
            accept="image/*"
            class="hidden"
            @change="handleFileChange"
          />
          <p class="text-[11px] text-muted-foreground">
            点击头像上传新头像（支持 PNG / JPG / WebP）
          </p>
        </div>

        <!-- External URL -->
        <div class="flex items-center gap-2">
          <Separator class="flex-1" />
          <span class="shrink-0 text-[10px] text-muted-foreground">或使用在线图片链接</span>
          <Separator class="flex-1" />
        </div>
        <div class="flex gap-2">
          <Input
            v-model="avatarUrlInput"
            placeholder="https://example.com/avatar.png"
            class="flex-1"
            @keydown.enter="applyExternalUrl"
          />
          <Button size="sm" :disabled="saving || !avatarUrlInput.trim()" @click="applyExternalUrl">
            应用
          </Button>
        </div>
        <p v-if="isUploadedAvatar(avatarUrl)" class="text-[11px] text-muted-foreground">
          当前为本地上传头像，输入链接可切换为在线头像。
        </p>
        <Button
          v-if="avatarUrl"
          variant="outline"
          size="sm"
          class="w-full border-destructive/40 text-destructive hover:bg-destructive/5 hover:text-destructive"
          :disabled="saving"
          @click="removeAvatar"
        >
          移除头像
        </Button>

        <Separator />

        <!-- Read-only info -->
        <div class="grid grid-cols-2 gap-3">
          <div class="space-y-1.5">
            <Label class="text-xs text-muted-foreground">用户名</Label>
            <Input :model-value="user?.username || ''" disabled />
          </div>
          <div class="space-y-1.5">
            <Label class="text-xs text-muted-foreground">角色</Label>
            <Input :model-value="roleLabel" disabled />
          </div>
          <div v-if="user?.employee_id" class="space-y-1.5">
            <Label class="text-xs text-muted-foreground">工号</Label>
            <Input :model-value="user.employee_id" disabled class="font-mono" />
          </div>
          <div class="space-y-1.5">
            <Label class="text-xs text-muted-foreground">注册时间</Label>
            <Input :model-value="joinedAt" disabled />
          </div>
        </div>

        <!-- Editable fields -->
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div class="space-y-1.5">
            <Label class="text-xs">显示名称</Label>
            <Input v-model="displayName" placeholder="输入显示名称" />
          </div>
          <div class="space-y-1.5">
            <Label class="text-xs">电话</Label>
            <Input v-model="phone" placeholder="选填" />
          </div>
        </div>

        <!-- New password -->
        <div class="space-y-1.5">
          <Label class="text-xs">新密码（留空不修改）</Label>
          <div class="flex gap-1.5">
            <div class="relative flex-1">
              <Input
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                placeholder="留空则不修改"
                autocomplete="new-password"
                class="pr-9"
              />
              <button
                type="button"
                class="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                @click="showPassword = !showPassword"
              >
                <Transition name="icon-swap" mode="out-in">
                  <EyeOff v-if="showPassword" key="hide" class="size-4" />
                  <Eye v-else key="show" class="size-4" />
                </Transition>
              </button>
            </div>
            <Button
              v-if="password"
              type="button"
              variant="outline"
              size="icon"
              title="复制密码"
              @click="copyPassword"
            >
              <Copy class="size-4" />
            </Button>
            <Button type="button" variant="outline" size="sm" @click="handleGeneratePassword">
              <Sparkles class="size-3.5" />
              生成
            </Button>
          </div>
          <Transition name="slide-down">
            <div v-if="password" class="flex flex-wrap gap-1.5 pt-0.5">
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
                class="px-1.5 py-0 text-[10px] transition-colors duration-200"
              >
                <Check v-if="rule.ok" class="size-2.5" />
                {{ rule.label }}
              </Badge>
            </div>
          </Transition>
        </div>

        <div class="space-y-1.5">
          <Label class="text-xs">确认新密码</Label>
          <div class="relative">
            <Input
              v-model="password2"
              :type="showPassword2 ? 'text' : 'password'"
              :placeholder="password ? '再次输入新密码' : '留空则不修改'"
              autocomplete="new-password"
              class="pr-9"
            />
            <button
              type="button"
              class="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground transition-colors duration-150 hover:text-foreground"
              :aria-label="showPassword2 ? '隐藏确认密码' : '显示确认密码'"
              @click="showPassword2 = !showPassword2"
            >
              <Transition name="icon-swap" mode="out-in">
                <EyeOff v-if="showPassword2" key="hide" class="size-4" />
                <Eye v-else key="show" class="size-4" />
              </Transition>
            </button>
          </div>
          <Transition name="slide-down" mode="out-in">
            <p
              v-if="passwordMismatch"
              key="mismatch"
              class="flex items-center gap-1 text-[11px] text-destructive"
            >
              <X class="size-3" /> 两次密码输入不一致
            </p>
            <p
              v-else-if="passwordMatched"
              key="matched"
              class="flex items-center gap-1 text-[11px] text-green-600 dark:text-green-400"
            >
              <Check class="size-3" /> 两次密码一致
            </p>
          </Transition>
        </div>

        <Transition name="slide-down">
          <p
            v-if="errorMsg"
            class="rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            {{ errorMsg }}
          </p>
        </Transition>

        <Button class="w-full" :disabled="saving || !isDirty || passwordMismatch" @click="save">
          <Loader2 v-if="saving" class="size-4 animate-spin" />
          {{ saving ? '保存中...' : '保存资料' }}
        </Button>
      </div>
    </DialogContent>
  </Dialog>
</template>
