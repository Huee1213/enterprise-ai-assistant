<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Check, Copy, Eye, EyeOff, RefreshCw, Shield, Sparkles, User } from '@lucide/vue'
import { createAdmin, createEmployee } from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import {
  checkPasswordRules,
  generateEmployeeId,
  generateSecurePassword,
  validatePassword,
} from '@/utils/password'
import type { PermissionGroup, PermissionTemplate } from '@/types'
import ComboboxInput from '@/components/common/ComboboxInput.vue'
import PermissionSelector from '@/components/common/PermissionSelector.vue'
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
import { Switch } from '@/components/ui/switch'

interface Props {
  open: boolean
  departments: string[]
  permissionGroups: PermissionGroup[]
  permissionTemplates: PermissionTemplate[]
  permissionsLoading?: boolean
  initialRole?: 'employee' | 'admin'
  initialPermissions?: string[]
}

const props = withDefaults(defineProps<Props>(), {
  permissionsLoading: false,
  initialRole: 'employee',
  initialPermissions: () => [],
})

const emit = defineEmits<{
  'update:open': [value: boolean]
  created: []
}>()

const QUOTA_PRESETS = [
  { key: 'inherit', label: '继承空间', value: null },
  { key: '500k', label: '500K', value: 500_000 },
  { key: '2m', label: '2M', value: 2_000_000 },
  { key: '10m', label: '10M', value: 10_000_000 },
  { key: 'custom', label: '自定义', value: undefined },
] as const

const auth = useAuthStore()

const role = ref<'employee' | 'admin'>('employee')
const displayName = ref('')
const username = ref('')
const employeeId = ref('')
const department = ref('默认部门')
const phone = ref('')
const password = ref('')
const showPassword = ref(false)
const quotaPreset = ref<'inherit' | '500k' | '2m' | '10m' | 'custom'>('inherit')
const customQuota = ref<string | number>('2000000')
const quotaEnforce = ref(false)
const selectedPerms = ref<string[]>([])
const submitting = ref(false)

const USERNAME_RE = /^[a-zA-Z0-9_-]{3,50}$/
const EMPLOYEE_ID_RE = /^(EMP|ADM)-\d{6}$/

const passwordRules = computed(() => checkPasswordRules(password.value))
const passwordError = computed(() => (password.value ? validatePassword(password.value) : ''))

const usernameError = computed(() => {
  const val = username.value.trim()
  if (!val) return ''
  return USERNAME_RE.test(val) ? '' : '账号需为 3-50 位字母、数字、下划线或连字符'
})

const employeeIdError = computed(() => {
  const val = employeeId.value.trim()
  if (!val) return ''
  return EMPLOYEE_ID_RE.test(val) ? '' : '工号格式须为 EMP-XXXXXX 或 ADM-XXXXXX（6 位数字）'
})

const resolvedQuota = computed<number | null>(() => {
  if (quotaPreset.value === 'inherit') return null
  if (quotaPreset.value === '500k') return 500_000
  if (quotaPreset.value === '2m') return 2_000_000
  if (quotaPreset.value === '10m') return 10_000_000
  const raw = String(customQuota.value ?? '').trim()
  if (!/^\d+$/.test(raw)) return -1
  const parsed = Number.parseInt(raw, 10)
  if (!Number.isFinite(parsed) || parsed < 1_000 || parsed > 1_000_000_000) return -1
  return parsed
})

const canSubmit = computed(() => {
  if (submitting.value) return false
  if (!displayName.value.trim() || !username.value.trim()) return false
  if (usernameError.value || employeeIdError.value) return false
  if (!password.value || !passwordRules.value.allValid) return false
  if (resolvedQuota.value === -1) return false
  return true
})

function resetForm() {
  role.value = auth.isSuperAdmin ? props.initialRole : 'employee'
  displayName.value = ''
  username.value = ''
  employeeId.value = ''
  department.value = '默认部门'
  phone.value = ''
  password.value = ''
  showPassword.value = false
  quotaPreset.value = 'inherit'
  customQuota.value = '2000000'
  quotaEnforce.value = false
  selectedPerms.value = [...(props.initialPermissions || [])]
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) resetForm()
  },
)

function selectRole(next: 'employee' | 'admin') {
  if (next === 'admin' && !auth.isSuperAdmin) return
  role.value = next
}

function fillRandomEmpId() {
  employeeId.value = generateEmployeeId(role.value === 'admin' ? 'ADM' : 'EMP')
}

function fillRandomPassword() {
  password.value = generateSecurePassword(12)
  showPassword.value = true
}

async function copyPassword() {
  if (!password.value) return
  try {
    await navigator.clipboard.writeText(password.value)
    toast.success('已复制初始密码')
  } catch {
    toast.info('请手动选中复制密码')
  }
}

function selectQuotaPreset(key: (typeof QUOTA_PRESETS)[number]['key']) {
  quotaPreset.value = key
  if (key === 'inherit') {
    quotaEnforce.value = false
  }
}

function applyTemplate(tpl: PermissionTemplate) {
  selectedPerms.value = [...tpl.permissions]
}

function clearPermissions() {
  selectedPerms.value = []
}

function isTemplateActive(tpl: PermissionTemplate): boolean {
  if (selectedPerms.value.length !== tpl.permissions.length) return false
  const cur = new Set(selectedPerms.value)
  return tpl.permissions.every((p) => cur.has(p))
}

function closeDialog() {
  emit('update:open', false)
}

async function handleSubmit() {
  if (!canSubmit.value) return
  const quota = resolvedQuota.value === -1 ? null : resolvedQuota.value
  const enforce = quota !== null ? quotaEnforce.value : false
  submitting.value = true
  try {
    if (role.value === 'admin' && auth.isSuperAdmin) {
      await createAdmin({
        display_name: displayName.value.trim(),
        username: username.value.trim(),
        employee_id: employeeId.value.trim() || undefined,
        department: department.value.trim() || '默认部门',
        phone: phone.value.trim() || undefined,
        password: password.value,
        permissions: selectedPerms.value,
        monthly_token_quota: quota,
        quota_enforce: enforce,
      })
      toast.success(`已创建授权管理员「${displayName.value.trim()}」`)
    } else {
      await createEmployee({
        display_name: displayName.value.trim(),
        username: username.value.trim(),
        employee_id: employeeId.value.trim() || undefined,
        department: department.value.trim() || '默认部门',
        phone: phone.value.trim() || undefined,
        password: password.value,
        role: 'employee',
        monthly_token_quota: quota,
        quota_enforce: enforce,
      })
      toast.success(`已添加成员「${displayName.value.trim()}」`)
    }
    emit('update:open', false)
    emit('created')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '创建账号失败')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Dialog :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent
      class="flex max-h-[88vh] flex-col gap-0 overflow-hidden p-0"
      :class="role === 'admin' ? 'sm:max-w-2xl' : 'sm:max-w-md'"
    >
      <DialogHeader class="border-b border-border px-6 py-4">
        <DialogTitle class="text-sm font-semibold">
          {{ role === 'admin' ? '创建授权管理员' : '添加企业成员' }}
        </DialogTitle>
        <DialogDescription class="text-xs">
          {{
            role === 'admin'
              ? '创建管理员账号，一键套用内置权限模板或精细勾选 21 项 RBAC 权限。'
              : '创建普通成员账号，配置部门归属与可选的 30 日 Token 配额策略。'
          }}
        </DialogDescription>
      </DialogHeader>

      <div class="flex-1 space-y-5 overflow-y-auto px-6 py-5">
        <div v-if="auth.isSuperAdmin" class="grid grid-cols-2 gap-2">
          <button
            type="button"
            class="flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-xs transition-colors"
            :class="
              role === 'employee'
                ? 'border-primary bg-primary/5 font-medium text-foreground'
                : 'border-border text-muted-foreground hover:bg-surface-subtle'
            "
            @click="selectRole('employee')"
          >
            <User class="size-3.5 shrink-0" />
            <div>
              <p class="leading-tight">普通成员</p>
              <p class="mt-0.5 text-[10.5px] font-normal text-muted-foreground">
                对话问答与公共/授权知识库
              </p>
            </div>
          </button>
          <button
            type="button"
            class="flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-xs transition-colors"
            :class="
              role === 'admin'
                ? 'border-primary bg-primary/5 font-medium text-foreground'
                : 'border-border text-muted-foreground hover:bg-surface-subtle'
            "
            @click="selectRole('admin')"
          >
            <Shield class="size-3.5 shrink-0" />
            <div>
              <p class="leading-tight">授权管理员</p>
              <p class="mt-0.5 text-[10.5px] font-normal text-muted-foreground">
                按 RBAC 模板授予控制台权限
              </p>
            </div>
          </button>
        </div>

        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div class="space-y-1.5">
            <Label for="member-create-display-name" class="text-[11.5px] text-muted-foreground"
              >姓名 *</Label
            >
            <Input
              id="member-create-display-name"
              v-model="displayName"
              name="displayName"
              placeholder="例如：林知夏"
              class="h-9 text-sm"
            />
          </div>
          <div class="space-y-1.5">
            <Label for="member-create-username" class="text-[11.5px] text-muted-foreground"
              >登录账号 *</Label
            >
            <Input
              id="member-create-username"
              v-model="username"
              name="username"
              placeholder="3-50 位字母/数字/_/-"
              class="h-9 font-mono text-xs"
            />
            <p v-if="usernameError" class="text-[11px] text-destructive">{{ usernameError }}</p>
          </div>
          <div class="space-y-1.5">
            <Label for="member-create-emp-id" class="text-[11.5px] text-muted-foreground"
              >工号（留空自动生成）</Label
            >
            <div class="flex gap-1.5">
              <Input
                id="member-create-emp-id"
                v-model="employeeId"
                name="employeeId"
                :placeholder="role === 'admin' ? 'ADM-000002' : 'EMP-001024'"
                class="h-9 font-mono text-xs"
              />
              <Button
                type="button"
                variant="outline"
                size="icon"
                class="size-9 shrink-0"
                title="随机生成工号"
                aria-label="随机生成工号"
                @click="fillRandomEmpId"
              >
                <RefreshCw class="size-3.5" />
              </Button>
            </div>
            <p v-if="employeeIdError" class="text-[11px] text-destructive">{{ employeeIdError }}</p>
          </div>
          <div class="space-y-1.5">
            <Label for="member-create-dept" class="text-[11.5px] text-muted-foreground"
              >所属部门</Label
            >
            <ComboboxInput
              v-model="department"
              input-id="member-create-dept"
              :options="props.departments"
              placeholder="选择或输入部门"
              :mono="false"
            />
          </div>
          <div class="space-y-1.5 sm:col-span-2">
            <Label for="member-create-phone" class="text-[11.5px] text-muted-foreground"
              >手机号（选填）</Label
            >
            <Input
              id="member-create-phone"
              v-model="phone"
              name="phone"
              placeholder="例如：13800000000"
              class="h-9 font-mono text-xs"
            />
          </div>
        </div>

        <div class="space-y-2">
          <div class="flex items-center justify-between gap-2">
            <Label for="member-create-password" class="text-[11.5px] text-muted-foreground"
              >初始密码 *</Label
            >
            <div class="flex items-center gap-1">
              <Button
                type="button"
                variant="ghost"
                size="xs"
                class="h-6 rounded-full px-2 text-[11px]"
                @click="fillRandomPassword"
              >
                <Sparkles class="size-3" />
                生成强密码
              </Button>
              <Button
                v-if="password"
                type="button"
                variant="ghost"
                size="icon-xs"
                title="复制密码"
                aria-label="复制密码"
                @click="copyPassword"
              >
                <Copy class="size-3" />
              </Button>
            </div>
          </div>
          <div class="relative">
            <Input
              id="member-create-password"
              v-model="password"
              name="password"
              autocomplete="new-password"
              :type="showPassword ? 'text' : 'password'"
              placeholder="至少 8 位，含大小写字母、数字及特殊字符"
              class="h-9 pr-9 font-mono text-xs"
            />
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              class="absolute top-1.5 right-1.5 text-muted-foreground"
              :aria-label="showPassword ? '隐藏密码' : '显示密码'"
              :title="showPassword ? '隐藏密码' : '显示密码'"
              @click="showPassword = !showPassword"
            >
              <EyeOff v-if="showPassword" class="size-3.5" />
              <Eye v-else class="size-3.5" />
            </Button>
          </div>
          <div class="flex flex-wrap gap-1.5 text-[10.5px]">
            <span
              class="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
              :class="
                passwordRules.longEnough
                  ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  : 'bg-muted text-muted-foreground'
              "
            >
              <Check v-if="passwordRules.longEnough" class="size-2.5" />
              8-128 位
            </span>
            <span
              class="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
              :class="
                passwordRules.upper && passwordRules.lower
                  ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  : 'bg-muted text-muted-foreground'
              "
            >
              <Check v-if="passwordRules.upper && passwordRules.lower" class="size-2.5" />
              大小写字母
            </span>
            <span
              class="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
              :class="
                passwordRules.digit
                  ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  : 'bg-muted text-muted-foreground'
              "
            >
              <Check v-if="passwordRules.digit" class="size-2.5" />
              数字
            </span>
            <span
              class="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
              :class="
                passwordRules.special
                  ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                  : 'bg-muted text-muted-foreground'
              "
            >
              <Check v-if="passwordRules.special" class="size-2.5" />
              特殊字符
            </span>
          </div>
          <p v-if="passwordError && !passwordRules.allValid" class="text-[11px] text-destructive">
            {{ passwordError }}
          </p>
        </div>

        <div class="space-y-3 rounded-xl border border-border bg-surface-subtle p-3.5">
          <div class="flex items-center justify-between gap-2">
            <div>
              <p class="text-xs font-medium text-foreground">个人 30 日 Token 配额</p>
              <p class="text-[11px] text-muted-foreground">
                默认继承企业空间月配额，也可为成员设置独立上限
              </p>
            </div>
          </div>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="preset in QUOTA_PRESETS"
              :key="preset.key"
              type="button"
              class="rounded-full border px-2.5 py-1 text-[11px] transition-colors"
              :class="
                quotaPreset === preset.key
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'border-border bg-background text-muted-foreground hover:text-foreground'
              "
              @click="selectQuotaPreset(preset.key)"
            >
              {{ preset.label }}
            </button>
          </div>
          <div v-if="quotaPreset === 'custom'" class="space-y-1">
            <Input
              id="member-create-custom-quota"
              v-model="customQuota"
              name="customQuota"
              aria-label="自定义月度 Token 配额"
              type="number"
              min="1000"
              max="1000000000"
              placeholder="输入 Token 数量（1,000 ~ 1,000,000,000）"
              class="h-8 bg-background font-mono text-xs tabular-nums"
            />
            <p v-if="resolvedQuota === -1" class="text-[11px] text-destructive">
              请输入 1,000 至 1,000,000,000 之间的整数
            </p>
          </div>
          <div
            v-if="quotaPreset !== 'inherit'"
            class="flex items-center justify-between border-t border-border/70 pt-2.5"
          >
            <div>
              <p class="text-xs font-medium text-foreground">超额硬限流</p>
              <p class="text-[10.5px] text-muted-foreground">
                关闭时仅做 80% / 100% 预警；开启后超额对话返回 429 拦截
              </p>
            </div>
            <Switch v-model="quotaEnforce" />
          </div>
        </div>

        <div v-if="role === 'admin' && auth.isSuperAdmin" class="space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-xs font-semibold text-foreground">RBAC 细粒度权限</p>
            <Button
              v-if="selectedPerms.length > 0"
              type="button"
              variant="ghost"
              size="xs"
              class="h-6 rounded-full text-[11px] text-muted-foreground"
              @click="clearPermissions"
            >
              清空已选
            </Button>
          </div>
          <div v-if="props.permissionTemplates.length" class="flex flex-wrap gap-1.5">
            <button
              v-for="tpl in props.permissionTemplates"
              :key="tpl.key"
              type="button"
              class="rounded-full border px-2.5 py-1 text-[11px] transition-colors"
              :class="
                isTemplateActive(tpl)
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'border-border bg-surface-pill text-foreground hover:bg-accent'
              "
              :title="tpl.description"
              @click="applyTemplate(tpl)"
            >
              {{ tpl.label }}
              <span class="ml-0.5 font-mono text-[10px] opacity-75">
                {{ tpl.permissions.length }}
              </span>
            </button>
          </div>
          <div class="rounded-xl border border-border bg-card p-3">
            <PermissionSelector
              v-model="selectedPerms"
              :groups="props.permissionGroups"
              :loading="props.permissionsLoading"
              :columns="2"
              show-code
            />
          </div>
        </div>
      </div>

      <DialogFooter class="border-t border-border px-6 py-3.5">
        <Button type="button" variant="outline" size="sm" class="rounded-full" @click="closeDialog">
          取消
        </Button>
        <Button
          type="button"
          size="sm"
          class="rounded-full px-5"
          :disabled="!canSubmit"
          @click="handleSubmit"
        >
          {{ submitting ? '创建中...' : role === 'admin' ? '创建管理员' : '确认添加' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
