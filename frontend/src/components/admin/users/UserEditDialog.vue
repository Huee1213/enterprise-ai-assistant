<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Camera, Check, Eye, EyeOff, Loader2, Sparkles, X } from '@lucide/vue'
import { updateUser } from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import { avatarUrlInputValue, isExternalImageUrl, isUploadedAvatar } from '@/utils/avatar'
import { checkPasswordRules, generateSecurePassword, validatePassword } from '@/utils/password'
import type { UserInfo } from '@/types'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

interface Props {
  user: UserInfo | null
}

const props = defineProps<Props>()
const emit = defineEmits<{
  close: []
  saved: []
}>()

const auth = useAuthStore()

const displayName = ref('')
const employeeId = ref('')
const phone = ref('')
const avatarUrl = ref('')
const avatarUrlInput = ref('')
const avatarRemoved = ref(false)
const password = ref('')
const password2 = ref('')
const showPassword = ref(false)
const showPassword2 = ref(false)
const uploading = ref(false)
const saving = ref(false)
const editError = ref('')
const fileInput = useTemplateRef<HTMLInputElement>('fileInput')

const isSelf = computed(() => Boolean(props.user && auth.user?.id === props.user.id))

watch(
  () => props.user,
  (u) => {
    if (!u) return
    displayName.value = u.display_name || ''
    employeeId.value = u.employee_id || ''
    phone.value = u.phone || ''
    avatarUrl.value = u.avatar_url || ''
    avatarUrlInput.value = avatarUrlInputValue(u.avatar_url)
    avatarRemoved.value = false
    password.value = ''
    password2.value = ''
    showPassword.value = false
    showPassword2.value = false
    editError.value = ''
  },
  { immediate: true },
)

const pwRules = computed(() => checkPasswordRules(password.value))
const passwordMismatch = computed(() =>
  Boolean(password.value && password2.value && password.value !== password2.value),
)

// Backend POST /api/auth/avatar always writes to current_user['user_id'].
// Restrict local upload strictly to self-editing to avoid overwriting the admin's own avatar.
async function handleSelfAvatarUpload(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !isSelf.value) return
  if (!file.type.startsWith('image/')) {
    editError.value = '请选择图片文件'
    return
  }
  uploading.value = true
  editError.value = ''
  try {
    const data = await auth.uploadAvatar(file)
    avatarUrl.value = data.url
    avatarUrlInput.value = ''
    avatarRemoved.value = false
    toast.success('头像已更新')
    emit('saved')
  } catch (err) {
    editError.value = err instanceof Error ? err.message : '头像上传失败'
  } finally {
    uploading.value = false
  }
}

function handleRemoveAvatar() {
  avatarUrl.value = ''
  avatarUrlInput.value = ''
  avatarRemoved.value = true
}

function fillPassword() {
  const pw = generateSecurePassword(12)
  password.value = pw
  password2.value = pw
  showPassword.value = true
  showPassword2.value = true
}

async function save() {
  const u = props.user
  if (!u) return
  editError.value = ''

  const empId = employeeId.value.trim()
  if (empId && !/^(EMP|ADM)-\d{6}$/.test(empId)) {
    editError.value = '工号格式：EMP/ADM-六位数字'
    return
  }

  const urlInput = avatarUrlInput.value.trim()
  if (urlInput && !isExternalImageUrl(urlInput)) {
    editError.value = '请输入以 http(s):// 开头的图片链接'
    return
  }

  if (password.value) {
    const pwErr = validatePassword(password.value)
    if (pwErr) {
      editError.value = pwErr
      return
    }
    if (password.value !== password2.value) {
      editError.value = '两次密码输入不一致'
      return
    }
  }

  const payload: {
    display_name?: string
    employee_id?: string
    avatar_url?: string
    phone?: string
    password?: string
  } = {
    display_name: displayName.value.trim() || u.username,
  }
  if (empId) payload.employee_id = empId
  if (phone.value !== (u.phone || '')) payload.phone = phone.value
  if (urlInput) payload.avatar_url = urlInput
  else if (avatarRemoved.value) payload.avatar_url = ''
  if (password.value) payload.password = password.value

  saving.value = true
  try {
    await updateUser(u.id, payload)
    toast.success('用户信息已更新')
    emit('saved')
    emit('close')
  } catch (err) {
    editError.value = err instanceof Error ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="Boolean(props.user)" @update:open="(v) => !v && emit('close')">
    <DialogContent v-if="props.user" class="max-w-lg max-h-[88vh] overflow-y-auto">
      <DialogHeader>
        <DialogTitle>
          编辑{{
            props.user.role === 'admin' || props.user.role === 'super_admin' ? '管理员' : '员工'
          }}
          — {{ props.user.username }}
        </DialogTitle>
        <DialogDescription class="text-xs">
          修改基础信息、联系方式、头像外链或重置密码
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="flex items-center gap-4">
          <div class="relative shrink-0">
            <Avatar class="size-12 ring-2 ring-border">
              <AvatarImage v-if="avatarUrl && !avatarRemoved" :src="avatarUrl" />
              <AvatarFallback class="bg-primary/10 text-lg font-bold text-primary">
                {{ (displayName || props.user.username)[0] }}
              </AvatarFallback>
            </Avatar>
            <button
              v-if="isSelf"
              type="button"
              class="absolute inset-0 flex cursor-pointer items-center justify-center rounded-full bg-black/45 text-white opacity-0 transition-opacity hover:opacity-100"
              aria-label="上传个人头像"
              @click="fileInput?.click()"
            >
              <Loader2 v-if="uploading" class="size-4 animate-spin" />
              <Camera v-else class="size-4" />
            </button>
            <input
              v-if="isSelf"
              ref="fileInput"
              type="file"
              accept="image/*"
              class="hidden"
              @change="handleSelfAvatarUpload"
            />
          </div>
          <div class="min-w-0 flex-1">
            <p class="truncate text-sm font-medium">{{ displayName || props.user.username }}</p>
            <p class="text-xs text-muted-foreground">
              {{
                props.user.role === 'super_admin'
                  ? '系统管理员'
                  : props.user.role === 'admin'
                    ? '管理员'
                    : '员工'
              }}
            </p>
          </div>
          <Button
            v-if="avatarUrl && !avatarRemoved"
            type="button"
            variant="ghost"
            size="xs"
            class="text-destructive hover:text-destructive"
            @click="handleRemoveAvatar"
          >
            移除头像
          </Button>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div class="space-y-1.5">
            <Label class="text-xs">显示名称</Label>
            <Input v-model="displayName" />
          </div>
          <div class="space-y-1.5">
            <Label class="text-xs">工号</Label>
            <Input v-model="employeeId" placeholder="EMP-000123" class="font-mono" />
          </div>
          <div class="space-y-1.5 sm:col-span-2">
            <Label class="text-xs">头像 URL（外链）</Label>
            <div class="flex gap-1.5">
              <Input
                v-model="avatarUrlInput"
                placeholder="https://example.com/avatar.png"
                class="flex-1"
              />
              <Button
                v-if="isSelf"
                type="button"
                variant="outline"
                size="sm"
                @click="fileInput?.click()"
              >
                <Camera class="size-3.5" />
                上传
              </Button>
            </div>
            <p v-if="!isSelf" class="text-[11px] text-muted-foreground">
              为避免覆盖当前管理员头像，编辑其他用户时仅支持填写在线图片链接或移除头像。
            </p>
            <p v-else-if="isUploadedAvatar(avatarUrl)" class="text-[11px] text-muted-foreground">
              当前为本地上传头像，填写链接可切换为在线头像。
            </p>
          </div>
          <div class="space-y-1.5 sm:col-span-2">
            <Label class="text-xs">电话</Label>
            <Input v-model="phone" placeholder="留空可清除电话" />
          </div>

          <div class="space-y-1.5 sm:col-span-2">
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
                  class="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  @click="showPassword = !showPassword"
                >
                  <EyeOff v-if="showPassword" class="size-4" />
                  <Eye v-else class="size-4" />
                </button>
              </div>
              <Button type="button" variant="outline" size="sm" @click="fillPassword">
                <Sparkles class="size-3.5" />
                生成
              </Button>
            </div>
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
                class="px-1.5 py-0 text-[10px]"
              >
                <Check v-if="rule.ok" class="size-2.5" />
                {{ rule.label }}
              </Badge>
            </div>
          </div>

          <div class="space-y-1.5 sm:col-span-2">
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
                class="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                @click="showPassword2 = !showPassword2"
              >
                <EyeOff v-if="showPassword2" class="size-4" />
                <Eye v-else class="size-4" />
              </button>
            </div>
            <p v-if="passwordMismatch" class="flex items-center gap-1 text-[11px] text-destructive">
              <X class="size-3" /> 两次密码输入不一致
            </p>
          </div>
        </div>

        <p v-if="editError" class="text-xs text-destructive">{{ editError }}</p>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="emit('close')">取消</Button>
        <Button :disabled="saving || passwordMismatch" @click="save">
          <Loader2 v-if="saving" class="size-4 animate-spin" />
          {{ saving ? '保存中...' : '保存' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
