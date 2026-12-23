<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Loader2, RefreshCw, UserPlus } from '@lucide/vue'
import { createAdmin, createEmployee } from '@/api/users'
import { useAuthStore } from '@/stores/auth'
import { useTabDirection } from '@/composables/useTabDirection'
import { usePermissionsCatalogQuery } from '@/queries/users'
import {
  checkPasswordRules,
  generateEmployeeId,
  generateSecurePassword,
  validatePassword,
} from '@/utils/password'
import PermissionSelector from '@/components/common/PermissionSelector.vue'
import UserBatchImportPanel from './UserBatchImportPanel.vue'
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
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

interface Props {
  open: boolean
  roleTab: 'employee' | 'admin'
  initialMode: 'single' | 'import'
}

const props = defineProps<Props>()
const emit = defineEmits<{
  'update:open': [value: boolean]
  created: []
}>()

const auth = useAuthStore()
const permQuery = usePermissionsCatalogQuery(
  computed(() => props.open && props.roleTab === 'admin' && auth.isSuperAdmin),
)

const mode = ref<'single' | 'import'>('single')
const tabTransition = useTabDirection(mode, ['single', 'import'] as const)
const username = ref('')
const employeeId = ref('')
const password = ref('')
const displayName = ref('')
const selectedPerms = ref<string[]>([])
const creating = ref(false)
const createError = ref('')

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) return
    mode.value =
      props.roleTab === 'employee' && auth.hasPermission('users.import')
        ? props.initialMode
        : 'single'
    username.value = ''
    displayName.value = ''
    employeeId.value = generateEmployeeId(props.roleTab === 'admin' ? 'ADM' : 'EMP')
    password.value = generateSecurePassword(12)
    selectedPerms.value = []
    createError.value = ''
  },
)

const usernameError = computed(() => {
  const v = username.value.trim()
  if (!v) return ''
  if (v.length < 3) return '用户名至少 3 个字符'
  if (v.length > 50) return '用户名不超过 50 个字符'
  if (!/^[a-zA-Z0-9_-]+$/.test(v)) return '仅允许字母、数字、下划线和连字符'
  return ''
})

const employeeIdError = computed(() => {
  const v = employeeId.value.trim()
  if (!v) return '工号不能为空'
  if (!/^(EMP|ADM)-\d{6}$/.test(v)) return '工号格式：EMP/ADM-六位数字'
  return ''
})

const passwordError = computed(() => validatePassword(password.value))
const pwRules = computed(() => checkPasswordRules(password.value))
const displayNameError = computed(() =>
  displayName.value.trim().length > 100 ? '显示名称不超过 100 个字符' : '',
)

const formValid = computed(
  () =>
    Boolean(username.value.trim()) &&
    !usernameError.value &&
    !employeeIdError.value &&
    Boolean(password.value) &&
    !passwordError.value &&
    !displayNameError.value,
)

async function handleCreate() {
  createError.value = ''
  if (!formValid.value) {
    createError.value =
      usernameError.value || employeeIdError.value || passwordError.value || '请检查输入'
    return
  }
  creating.value = true
  try {
    const payload = {
      username: username.value.trim(),
      password: password.value,
      display_name: displayName.value.trim() || username.value.trim(),
      employee_id: employeeId.value.trim(),
    }
    if (props.roleTab === 'admin' && auth.isSuperAdmin) {
      await createAdmin({ ...payload, permissions: selectedPerms.value })
      toast.success('管理员账号已创建')
    } else {
      await createEmployee(payload)
      toast.success('员工账号已创建')
    }
    emit('created')
    emit('update:open', false)
  } catch (err) {
    createError.value = err instanceof Error ? err.message : '创建失败'
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <Dialog :open="props.open" @update:open="(v) => emit('update:open', v)">
    <DialogContent class="flex max-h-[90vh] max-w-2xl flex-col overflow-hidden">
      <DialogHeader>
        <div class="flex items-center gap-2.5">
          <div
            class="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary"
          >
            <UserPlus class="size-4" />
          </div>
          <div>
            <DialogTitle>添加{{ props.roleTab === 'employee' ? '员工' : '管理员' }}</DialogTitle>
            <DialogDescription class="text-xs">
              逐个创建账号或通过 CSV/TXT 批量导入员工工号
            </DialogDescription>
          </div>
        </div>
      </DialogHeader>

      <Tabs v-model="mode" class="flex min-h-0 flex-1 flex-col overflow-hidden">
        <TabsList class="w-fit shrink-0">
          <TabsTrigger value="single">单个添加</TabsTrigger>
          <TabsTrigger
            v-if="props.roleTab === 'employee' && auth.hasPermission('users.import')"
            value="import"
          >
            批量导入工号
          </TabsTrigger>
        </TabsList>

        <div
          class="mt-4 min-h-0 flex-1 overflow-y-auto overflow-x-clip pr-1 [scrollbar-gutter:stable]"
        >
          <Transition :name="tabTransition" mode="out-in">
            <div v-if="mode === 'single'" key="single" role="tabpanel" class="space-y-4">
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div class="space-y-1.5">
                  <Label class="text-xs">用户名 *</Label>
                  <Input
                    v-model="username"
                    maxlength="50"
                    placeholder="3-50 位字母/数字/_/-"
                    :class="username && usernameError ? 'border-destructive' : ''"
                    @input="createError = ''"
                  />
                  <p v-if="username && usernameError" class="text-[11px] text-destructive">
                    {{ usernameError }}
                  </p>
                </div>

                <div class="space-y-1.5">
                  <Label class="text-xs">工号 *</Label>
                  <div class="flex gap-1.5">
                    <Input
                      v-model="employeeId"
                      maxlength="30"
                      placeholder="EMP-000123"
                      class="flex-1 font-mono"
                      :class="employeeId && employeeIdError ? 'border-destructive' : ''"
                      @input="createError = ''"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="icon"
                      title="随机生成工号"
                      @click="
                        employeeId = generateEmployeeId(props.roleTab === 'admin' ? 'ADM' : 'EMP')
                      "
                    >
                      <RefreshCw class="size-3.5" />
                    </Button>
                  </div>
                  <p v-if="employeeId && employeeIdError" class="text-[11px] text-destructive">
                    {{ employeeIdError }}
                  </p>
                </div>

                <div class="space-y-1.5">
                  <Label class="text-xs">初始密码 *</Label>
                  <div class="flex gap-1.5">
                    <Input
                      v-model="password"
                      type="text"
                      maxlength="128"
                      placeholder="8-128 位强密码"
                      class="flex-1 font-mono"
                      :class="password && passwordError ? 'border-destructive' : ''"
                      @input="createError = ''"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="icon"
                      title="重新生成随机密码"
                      @click="password = generateSecurePassword(12)"
                    >
                      <RefreshCw class="size-3.5" />
                    </Button>
                  </div>
                  <p v-if="password && passwordError" class="text-[11px] text-destructive">
                    {{ passwordError }}
                  </p>
                </div>

                <div class="space-y-1.5">
                  <Label class="text-xs">显示名称（选填）</Label>
                  <Input v-model="displayName" maxlength="100" placeholder="设置用户显示名称" />
                  <p v-if="displayNameError" class="text-[11px] text-destructive">
                    {{ displayNameError }}
                  </p>
                </div>
              </div>

              <div v-if="password" class="flex flex-wrap gap-1.5">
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
                  {{ rule.label }}
                </Badge>
              </div>

              <div
                v-if="props.roleTab === 'admin' && auth.isSuperAdmin"
                class="border-t border-border pt-3 space-y-2"
              >
                <p class="text-xs font-medium text-muted-foreground">授予以下管理权限：</p>
                <PermissionSelector
                  v-model="selectedPerms"
                  :groups="permQuery.data.value?.groups || []"
                  :loading="permQuery.isPending.value"
                  :columns="2"
                />
              </div>

              <p v-if="createError" class="text-xs text-destructive">{{ createError }}</p>

              <div class="flex justify-end gap-2 pt-2">
                <Button variant="outline" @click="emit('update:open', false)">取消</Button>
                <Button :disabled="creating || !formValid" @click="handleCreate">
                  <Loader2 v-if="creating" class="size-4 animate-spin" />
                  {{ creating ? '创建中...' : '创建账号' }}
                </Button>
              </div>
            </div>

            <div v-else key="import" role="tabpanel">
              <UserBatchImportPanel @imported="emit('created')" />
            </div>
          </Transition>
        </div>
      </Tabs>
    </DialogContent>
  </Dialog>
</template>
