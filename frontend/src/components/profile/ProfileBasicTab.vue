<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Check, Copy, Loader2, RotateCcw, Save } from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime } from '@/utils/format'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

const emit = defineEmits<{
  saved: []
}>()

const auth = useAuthStore()
const user = computed(() => auth.user)

const displayName = ref('')
const email = ref('')
const title = ref('')
const phone = ref('')
const bio = ref('')
const saving = ref(false)
const errorMsg = ref('')
const copiedKey = ref('')

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const PHONE_RE = /^[+\d\-\s()]{5,30}$/

function syncFromUser() {
  displayName.value = user.value?.display_name || ''
  email.value = user.value?.email || ''
  title.value = user.value?.title || ''
  phone.value = user.value?.phone || ''
  bio.value = user.value?.bio || ''
  errorMsg.value = ''
}

watch(
  () => user.value,
  () => {
    syncFromUser()
  },
  { immediate: true },
)

const roleLabel = computed(() => {
  const u = user.value
  if (!u) return '成员'
  if (u.is_super_admin || u.role === 'super_admin') return '超级管理员'
  if (u.role === 'admin') return '管理员'
  return '普通成员'
})

const emailError = computed(() => {
  const val = email.value.trim()
  if (!val) return ''
  return EMAIL_RE.test(val) ? '' : '请输入有效的企业邮箱地址'
})

const phoneError = computed(() => {
  const val = phone.value.trim()
  if (!val) return ''
  return PHONE_RE.test(val) ? '' : '电话号码格式无效'
})

const isDirty = computed(() => {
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

const canSave = computed(
  () => isDirty.value && !emailError.value && !phoneError.value && !saving.value,
)

async function copyField(key: string, value: string | null | undefined) {
  if (!value) return
  try {
    await navigator.clipboard.writeText(value)
    copiedKey.value = key
    toast.success('已复制到剪贴板')
    window.setTimeout(() => {
      if (copiedKey.value === key) copiedKey.value = ''
    }, 1800)
  } catch {
    toast.error('复制失败，请手动复制')
  }
}

async function handleSave() {
  if (!canSave.value) return
  errorMsg.value = ''
  saving.value = true
  try {
    await auth.updateSelfProfile({
      display_name: displayName.value.trim(),
      email: email.value.trim(),
      title: title.value.trim(),
      phone: phone.value.trim(),
      bio: bio.value.trim(),
    })
    toast.success('基本资料已保存')
    emit('saved')
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '保存资料失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="space-y-5">
    <!-- Editable Basic Profile -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="text-sm font-semibold">基本资料</h2>
          <p class="mt-0.5 text-[11.5px] text-muted-foreground">
            维护你在协作空间中展示的身份信息与联系方式。
          </p>
        </div>
        <Badge v-if="isDirty" variant="secondary" class="rounded-full text-[10.5px]">
          有未保存变更
        </Badge>
      </div>

      <div class="grid gap-4 border-t border-border/60 pt-4 sm:grid-cols-2">
        <div class="space-y-1.5">
          <Label class="text-xs">显示名称</Label>
          <Input v-model="displayName" maxlength="100" placeholder="输入显示名称" class="text-xs" />
        </div>
        <div class="space-y-1.5">
          <Label class="text-xs">职位 / 头衔</Label>
          <Input v-model="title" maxlength="100" placeholder="例如：高级产品经理" class="text-xs" />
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
          <p v-if="emailError" class="text-[11px] text-destructive">{{ emailError }}</p>
        </div>
        <div class="space-y-1.5">
          <Label class="text-xs">联系电话</Label>
          <Input
            v-model="phone"
            maxlength="30"
            placeholder="选填，例如：138-0000-0000"
            class="text-xs"
          />
          <p v-if="phoneError" class="text-[11px] text-destructive">{{ phoneError }}</p>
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
          rows="3"
          placeholder="简要介绍你的职责方向、擅长领域或协作偏好..."
          class="resize-none text-xs"
        />
      </div>

      <p v-if="errorMsg" class="rounded-xl bg-destructive/10 px-3 py-2 text-xs text-destructive">
        {{ errorMsg }}
      </p>

      <div class="flex flex-wrap items-center justify-end gap-2 border-t border-border/60 pt-3.5">
        <Button
          type="button"
          variant="outline"
          size="sm"
          class="rounded-full text-xs"
          :disabled="!isDirty || saving"
          @click="syncFromUser"
        >
          <RotateCcw class="size-3.5" />
          重置
        </Button>
        <Button
          type="button"
          size="sm"
          class="rounded-full px-5 text-xs"
          :disabled="!canSave"
          @click="handleSave"
        >
          <Loader2 v-if="saving" class="size-3.5 animate-spin" />
          <Save v-else class="size-3.5" />
          {{ saving ? '保存中...' : '保存资料' }}
        </Button>
      </div>
    </div>

    <!-- Read-only Organization Identity -->
    <div
      class="space-y-4 rounded-2xl border border-border bg-card p-5 transition-colors duration-200 hover:border-foreground/15"
    >
      <div>
        <h2 class="text-sm font-semibold">组织与账号身份（只读）</h2>
        <p class="mt-0.5 text-[11.5px] text-muted-foreground">
          所属部门直接关联部门知识库访问权限与部门月度配额，如需调整请联系系统管理员在「成员与权限」中变更。
        </p>
      </div>

      <div class="grid gap-3 border-t border-border/60 pt-4 sm:grid-cols-2 lg:grid-cols-3">
        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">用户名</p>
          <div class="mt-1 flex items-center justify-between gap-2">
            <span class="truncate font-mono text-xs font-medium">{{ user?.username || '-' }}</span>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              aria-label="复制用户名"
              @click="copyField('username', user?.username)"
            >
              <Check v-if="copiedKey === 'username'" class="size-3.5 text-emerald-600" />
              <Copy v-else class="size-3.5 text-muted-foreground" />
            </Button>
          </div>
        </div>

        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">工号</p>
          <div class="mt-1 flex items-center justify-between gap-2">
            <span class="truncate font-mono text-xs font-medium">{{
              user?.employee_id || '-'
            }}</span>
            <Button
              v-if="user?.employee_id"
              type="button"
              variant="ghost"
              size="icon-xs"
              aria-label="复制工号"
              @click="copyField('employee_id', user?.employee_id)"
            >
              <Check v-if="copiedKey === 'employee_id'" class="size-3.5 text-emerald-600" />
              <Copy v-else class="size-3.5 text-muted-foreground" />
            </Button>
          </div>
        </div>

        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">所属部门</p>
          <p class="mt-1.5 truncate text-xs font-medium">{{ user?.department || '默认部门' }}</p>
        </div>

        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">账号角色</p>
          <p class="mt-1.5 text-xs font-medium">{{ roleLabel }}</p>
        </div>

        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">注册时间</p>
          <p class="mt-1.5 text-xs font-medium tabular-nums">
            {{ user?.created_at ? formatDateTime(user.created_at) : '-' }}
          </p>
        </div>

        <div class="rounded-xl border border-border/70 bg-surface-subtle p-3">
          <p class="text-[11px] text-muted-foreground">上次登录</p>
          <p class="mt-1.5 text-xs font-medium tabular-nums">
            {{ user?.last_login_at ? formatDateTime(user.last_login_at) : '-' }}
          </p>
        </div>
      </div>
    </div>
  </div>
</template>
