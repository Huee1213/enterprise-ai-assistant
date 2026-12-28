<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { CheckCircle2, Eye, EyeOff, Loader2, ShieldAlert } from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import BrandIcon from '@/components/common/BrandIcon.vue'
import ThemeToggle from '@/components/layout/ThemeToggle.vue'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'

const router = useRouter()
const auth = useAuthStore()

const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)
const showOverlay = ref(false)
const showPassword = ref(false)

const showReLoginDialog = ref(false)
let pendingLogin = { username: '', password: '' }

async function navigateAfterLogin() {
  showOverlay.value = true
  await new Promise((r) => setTimeout(r, 350))
  await router.replace('/')
}

async function handleSubmit() {
  error.value = ''
  loading.value = true
  const user = username.value.trim()
  const pass = password.value
  try {
    await auth.login(user, pass)
    await navigateAfterLogin()
  } catch (err) {
    const msg = err instanceof Error ? err.message : '登录失败'
    if (msg.includes('已在别处登录')) {
      pendingLogin = { username: user, password: pass }
      showReLoginDialog.value = true
    } else {
      error.value = msg
    }
    loading.value = false
  }
}

async function confirmReLogin() {
  showReLoginDialog.value = false
  loading.value = true
  try {
    await auth.forceLogin(pendingLogin.username, pendingLogin.password)
    await navigateAfterLogin()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '登录失败'
    loading.value = false
  }
}

function cancelReLogin() {
  showReLoginDialog.value = false
  loading.value = false
}

function togglePassword() {
  showPassword.value = !showPassword.value
}
</script>

<template>
  <div
    class="relative flex min-h-screen items-center justify-center overflow-hidden bg-surface-subtle p-4"
  >
    <!-- Subtle warm-neutral ambient gradient -->
    <div
      aria-hidden="true"
      class="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_60%_50%_at_50%_0%,rgba(20,20,19,0.045),transparent_70%)] dark:bg-[radial-gradient(ellipse_60%_50%_at_50%_0%,rgba(244,244,242,0.06),transparent_70%)]"
    />

    <!-- Top-right theme switcher -->
    <div class="fixed top-4 right-4 z-20">
      <ThemeToggle />
    </div>

    <!-- Success overlay -->
    <Transition name="fade">
      <div
        v-if="showOverlay"
        class="fixed inset-0 z-50 flex items-center justify-center bg-background/80 backdrop-blur-sm"
      >
        <div class="flex flex-col items-center gap-3">
          <CheckCircle2 class="size-10 animate-scale-in text-emerald-600 dark:text-emerald-400" />
          <p class="text-sm font-medium text-foreground">登录成功，正在进入工作台...</p>
        </div>
      </div>
    </Transition>

    <!-- 409 force-login confirmation -->
    <AlertDialog :open="showReLoginDialog" @update:open="(v) => !v && cancelReLogin()">
      <AlertDialogContent>
        <AlertDialogHeader>
          <div class="flex items-center gap-3">
            <div
              class="flex size-9 shrink-0 items-center justify-center rounded-lg bg-amber-500/15 text-amber-600 dark:text-amber-400"
            >
              <ShieldAlert class="size-4" />
            </div>
            <div>
              <AlertDialogTitle>账号已在别处登录</AlertDialogTitle>
              <p class="mt-0.5 text-xs text-muted-foreground">该账户当前已在其他设备在线</p>
            </div>
          </div>
          <AlertDialogDescription class="pt-2">
            重新登录将使其他设备下线，是否继续强制登录？
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel @click="cancelReLogin">取消</AlertDialogCancel>
          <Button @click="confirmReLogin">重新登录</Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>

    <div class="relative z-10 w-full max-w-sm space-y-6">
      <div class="animate-fade-in-up space-y-2 text-center">
        <div
          class="mx-auto flex size-11 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-xs"
        >
          <BrandIcon class="size-5" />
        </div>
        <h1 class="text-2xl font-semibold tracking-tight text-foreground">企业 AI 知识助手</h1>
        <p class="text-[13px] text-muted-foreground">安全登录以访问企业知识库智能工作台</p>
      </div>

      <Card
        class="animate-fade-in-up gap-0 overflow-hidden rounded-2xl border-border bg-card py-0 shadow-xs"
      >
        <CardHeader class="px-6 pt-6 pb-4">
          <CardTitle class="text-base font-semibold">账号登录</CardTitle>
          <CardDescription class="text-xs">
            员工使用员工账号或工号，管理员使用管理员账号
          </CardDescription>
        </CardHeader>
        <CardContent class="px-6 pb-6">
          <form class="space-y-4" @submit.prevent="handleSubmit">
            <div class="space-y-1.5" :class="{ 'animate-shake': Boolean(error) }">
              <Label for="login-username" class="text-xs font-medium">用户名 / 工号</Label>
              <Input
                id="login-username"
                v-model="username"
                required
                autocomplete="username"
                placeholder="输入用户名或工号"
                class="h-10 rounded-xl bg-surface-subtle"
                :class="error ? 'border-destructive focus-visible:ring-destructive/30' : ''"
              />
            </div>

            <div class="space-y-1.5" :class="{ 'animate-shake': Boolean(error) }">
              <Label for="login-password" class="text-xs font-medium">密码</Label>
              <div class="relative">
                <Input
                  id="login-password"
                  v-model="password"
                  :type="showPassword ? 'text' : 'password'"
                  required
                  autocomplete="current-password"
                  placeholder="输入密码"
                  class="h-10 rounded-xl bg-surface-subtle pr-9"
                  :class="error ? 'border-destructive focus-visible:ring-destructive/30' : ''"
                />
                <button
                  type="button"
                  class="absolute top-1/2 right-2.5 -translate-y-1/2 cursor-pointer text-muted-foreground transition-colors duration-150 hover:text-foreground"
                  :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                  @click="togglePassword"
                >
                  <Transition name="icon-swap" mode="out-in">
                    <EyeOff v-if="showPassword" key="hide" class="size-4" />
                    <Eye v-else key="show" class="size-4" />
                  </Transition>
                </button>
              </div>
            </div>

            <Transition name="slide-down">
              <p v-if="error" :key="error" class="text-xs text-destructive">
                {{ error }}
              </p>
            </Transition>

            <Button type="submit" :disabled="loading" class="h-10 w-full rounded-full shadow-xs">
              <Loader2 v-if="loading" class="size-4 animate-spin" />
              {{ loading ? '登录中...' : '登录' }}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  </div>
</template>
