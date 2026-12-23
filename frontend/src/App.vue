<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { AlertTriangle, Loader2, LogOut } from '@lucide/vue'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { onAuthExpired, onStaleSession } from '@/api/client'
import { TooltipProvider } from '@/components/ui/tooltip'
import { Toaster } from '@/components/ui/sonner'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'

const theme = useThemeStore()
const auth = useAuthStore()
const router = useRouter()

const showStaleDialog = ref(false)
const staleMessage = ref('该账户已在别处登录，请重新登录')
const routeTransitionMsg = ref('')

let unsubStale: (() => void) | null = null
let unsubExpired: (() => void) | null = null
let unsubBeforeEach: (() => void) | null = null
let unsubAfterEach: (() => void) | null = null
let transitionTimer: ReturnType<typeof setTimeout> | null = null

function clearTransitionTimer() {
  if (transitionTimer) {
    clearTimeout(transitionTimer)
    transitionTimer = null
  }
}

function onStaleConfirm() {
  showStaleDialog.value = false
  auth.clearAuth()
  void router.replace('/login')
}

onMounted(async () => {
  theme.init()

  unsubStale = onStaleSession(() => {
    staleMessage.value = '该账户已在别处登录，请重新登录'
    showStaleDialog.value = true
  })

  unsubExpired = onAuthExpired(() => {
    auth.clearAuth()
    if (router.currentRoute.value.path !== '/login') {
      void router.replace('/login')
    }
  })

  await auth.init()

  unsubBeforeEach = router.beforeEach((to, from) => {
    clearTransitionTimer()
    if (to.path === '/login' || from.path === '/login') {
      routeTransitionMsg.value = ''
      return true
    }
    const fromAdmin = from.path.startsWith('/admin')
    const toAdmin = to.path.startsWith('/admin')
    if (fromAdmin && !toAdmin) {
      routeTransitionMsg.value = '正在进入对话页面'
    } else if (!fromAdmin && toAdmin) {
      routeTransitionMsg.value = '正在进入管理后台'
    } else {
      routeTransitionMsg.value = ''
    }
    return true
  })

  unsubAfterEach = router.afterEach(() => {
    clearTransitionTimer()
    if (routeTransitionMsg.value) {
      transitionTimer = setTimeout(() => {
        routeTransitionMsg.value = ''
        transitionTimer = null
      }, 350)
    }
  })
})

onUnmounted(() => {
  clearTransitionTimer()
  unsubStale?.()
  unsubExpired?.()
  unsubBeforeEach?.()
  unsubAfterEach?.()
})
</script>

<template>
  <TooltipProvider :delay-duration="200">
    <Toaster position="top-right" rich-colors :theme="theme.isDark ? 'dark' : 'light'" />

    <!-- Stale session alert dialog (cannot be dismissed by clicking outside) -->
    <AlertDialog :open="showStaleDialog">
      <AlertDialogContent
        @escape-key-down.prevent
        @pointer-down-outside.prevent
        @interact-outside.prevent
      >
        <AlertDialogHeader>
          <div class="flex items-center gap-3">
            <div
              class="flex size-9 shrink-0 items-center justify-center rounded-lg bg-destructive/10 text-destructive"
            >
              <AlertTriangle class="size-4" />
            </div>
            <div>
              <AlertDialogTitle>会话已失效</AlertDialogTitle>
              <p class="text-xs text-muted-foreground mt-0.5">{{ staleMessage }}</p>
            </div>
          </div>
          <AlertDialogDescription class="pt-2">
            你的账号已在其他设备登录，当前会话已过期，请重新登录以继续使用。
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogAction @click="onStaleConfirm">重新登录</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>

    <!-- Logout overlay -->
    <Transition name="fade">
      <div
        v-if="auth.showLogoutOverlay"
        class="fixed inset-0 z-[9999] flex items-center justify-center bg-background/80 backdrop-blur-sm"
      >
        <div class="flex flex-col items-center gap-3">
          <LogOut class="size-7 animate-pulse text-muted-foreground" />
          <p class="text-sm text-muted-foreground">正在退出...</p>
        </div>
      </div>
    </Transition>

    <!-- Route transition overlay -->
    <Transition name="fade">
      <div
        v-if="routeTransitionMsg"
        class="fixed inset-0 z-[9998] flex items-center justify-center bg-background/80 backdrop-blur-sm"
      >
        <div class="flex flex-col items-center gap-3">
          <Loader2 class="size-6 animate-spin text-primary" />
          <p class="text-sm text-muted-foreground">{{ routeTransitionMsg }}</p>
        </div>
      </div>
    </Transition>

    <div class="min-h-screen bg-background text-foreground">
      <router-view v-slot="{ Component }">
        <Transition name="page" mode="out-in">
          <component :is="Component" />
        </Transition>
      </router-view>
    </div>
  </TooltipProvider>
</template>
