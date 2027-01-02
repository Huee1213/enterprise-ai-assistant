<script setup lang="ts">
import { computed } from 'vue'
import { ShieldCheck } from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import BrandIcon from '@/components/common/BrandIcon.vue'

const auth = useAuthStore()
const state = computed(() => auth.authTransition)
const hasCustomTarget = computed(() =>
  Boolean(state.value.targetPath && state.value.targetPath !== '/'),
)
const loginTitle = computed(() =>
  state.value.userName ? `欢迎回来，${state.value.userName}` : '登录成功',
)
</script>

<template>
  <Transition name="auth-curtain">
    <div
      v-if="state.visible"
      role="status"
      aria-live="polite"
      :data-mode="state.mode"
      class="fixed inset-0 z-[9999] flex items-center justify-center overflow-hidden bg-background/94 px-4 backdrop-blur-md"
    >
      <!-- Editorial Paper subtle texture & neutral spotlight -->
      <div aria-hidden="true" class="login-grid-bg pointer-events-none absolute inset-0" />
      <div
        aria-hidden="true"
        class="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_55%_45%_at_50%_45%,rgba(20,20,19,0.045),transparent_72%)] dark:bg-[radial-gradient(ellipse_55%_45%_at_50%_45%,rgba(244,244,242,0.06),transparent_72%)]"
      />

      <!-- Unified auth transition card -->
      <div
        class="auth-curtain-card relative z-10 w-full max-w-[320px] rounded-2xl border border-border bg-card/95 px-6 py-6 text-center shadow-sm"
      >
        <!-- Login success mode -->
        <div v-if="state.mode === 'login'" class="flex flex-col items-center">
          <div class="relative mb-4 flex size-14 items-center justify-center">
            <span
              aria-hidden="true"
              class="auth-ring-expand pointer-events-none absolute inset-0 rounded-2xl border border-emerald-500/40"
            />
            <div
              class="relative flex size-14 items-center justify-center rounded-2xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2.2"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
                class="size-7"
              >
                <path class="auth-check-path" d="M5.5 12.5l4.2 4.2L18.5 7.5" />
              </svg>
            </div>
          </div>

          <p class="truncate text-[15px] font-semibold tracking-tight text-foreground">
            {{ loginTitle }}
          </p>
          <p
            v-if="hasCustomTarget"
            class="mt-1.5 flex items-center justify-center gap-1.5 text-xs text-muted-foreground"
          >
            <span>正在前往</span>
            <span
              class="max-w-[160px] truncate rounded-full border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[10.5px] text-foreground/85"
            >
              {{ state.targetPath }}
            </span>
          </p>
          <p v-else class="mt-1.5 text-xs text-muted-foreground">
            正在进入 {{ state.workspaceName || '默认企业空间' }}
          </p>

          <div class="mt-5 h-0.5 w-full overflow-hidden rounded-full bg-border">
            <div class="auth-progress-fill h-full w-full rounded-full bg-primary" />
          </div>
        </div>

        <!-- Logout two-phase mode -->
        <div v-else class="flex flex-col items-center">
          <Transition name="auth-phase" mode="out-in">
            <div
              v-if="state.phase === 'verifying'"
              key="verifying"
              class="flex flex-col items-center"
            >
              <div class="relative mb-4 flex size-14 items-center justify-center">
                <svg
                  viewBox="0 0 56 56"
                  fill="none"
                  aria-hidden="true"
                  class="auth-arc-spin pointer-events-none absolute inset-0 size-14 text-foreground/75"
                >
                  <rect
                    x="1"
                    y="1"
                    width="54"
                    height="54"
                    rx="16"
                    stroke="currentColor"
                    stroke-opacity="0.12"
                    stroke-width="1.5"
                  />
                  <path
                    d="M28 1h12a15 15 0 0 1 15 15v6"
                    stroke="currentColor"
                    stroke-width="1.75"
                    stroke-linecap="round"
                  />
                </svg>
                <div
                  class="flex size-11 items-center justify-center rounded-xl border border-border bg-surface-subtle text-foreground"
                >
                  <BrandIcon class="size-5" />
                </div>
              </div>
              <p class="text-[15px] font-semibold tracking-tight text-foreground">正在安全退出</p>
              <p class="mt-1.5 text-xs text-muted-foreground">清理会话凭据与实时连接...</p>
            </div>

            <div v-else key="done" class="flex flex-col items-center">
              <div
                class="mb-4 flex size-14 items-center justify-center rounded-2xl border border-border bg-surface-pill text-foreground"
              >
                <ShieldCheck class="size-6" />
              </div>
              <p class="text-[15px] font-semibold tracking-tight text-foreground">已安全退出</p>
              <p class="mt-1.5 text-xs text-muted-foreground">会话已清除，正在返回登录页</p>
            </div>
          </Transition>

          <div class="mt-5 h-0.5 w-full overflow-hidden rounded-full bg-border">
            <div
              class="h-full w-full rounded-full bg-foreground/65"
              :class="state.phase === 'verifying' ? 'auth-progress-recede' : 'scale-x-0'"
            />
          </div>
        </div>
      </div>
    </div>
  </Transition>
</template>
