<script setup lang="ts">
import { computed } from 'vue'
import { IdCard, KeyRound, Mail, ShieldCheck, User } from '@lucide/vue'
import type { PublicLoginConfig } from '@/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

const props = defineProps<{
  open: boolean
  config: PublicLoginConfig | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
}>()

const maxAttempts = computed(() => props.config?.login_max_attempts ?? 5)
const lockoutMinutes = computed(() =>
  Math.max(1, Math.round((props.config?.login_lockout_seconds ?? 300) / 60)),
)
const minLen = computed(() => props.config?.password_min_length ?? 8)
const maxLen = computed(() => props.config?.password_max_length ?? 128)
const ssoEnabled = computed(() => props.config?.sso_conflict_enabled ?? true)

function closeDialog() {
  emit('update:open', false)
}
</script>

<template>
  <Dialog :open="open" @update:open="(v) => emit('update:open', v)">
    <DialogContent class="rounded-2xl sm:max-w-md">
      <DialogHeader>
        <DialogTitle class="text-base font-semibold">无法登录或忘记密码</DialogTitle>
        <DialogDescription class="text-xs leading-relaxed">
          请对照以下账号格式与企业安全策略进行排查，或联系空间管理员协助处理。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1 text-xs">
        <div class="space-y-2">
          <p class="font-medium text-foreground">支持的登录方式</p>
          <div class="grid gap-2">
            <div
              class="flex items-start gap-2.5 rounded-xl border border-border bg-surface-subtle p-2.5"
            >
              <User class="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
              <div>
                <p class="font-medium text-foreground">企业用户名</p>
                <p class="text-[11px] text-muted-foreground">3-50 位字母、数字、下划线或连字符</p>
              </div>
            </div>
            <div
              class="flex items-start gap-2.5 rounded-xl border border-border bg-surface-subtle p-2.5"
            >
              <IdCard class="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
              <div>
                <p class="font-medium text-foreground">员工工号</p>
                <p class="text-[11px] text-muted-foreground">
                  标准格式 <span class="font-mono">EMP-XXXXXX</span> 或
                  <span class="font-mono">ADM-XXXXXX</span>
                </p>
              </div>
            </div>
            <div
              class="flex items-start gap-2.5 rounded-xl border border-border bg-surface-subtle p-2.5"
            >
              <Mail class="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
              <div>
                <p class="font-medium text-foreground">已绑定的企业邮箱</p>
                <p class="text-[11px] text-muted-foreground">
                  仅支持在空间内唯一绑定的邮箱地址（忽略大小写）
                </p>
              </div>
            </div>
          </div>
        </div>

        <div class="space-y-1.5 rounded-xl border border-border bg-surface-subtle p-3">
          <p class="flex items-center gap-1.5 font-medium text-foreground">
            <KeyRound class="size-3.5 text-muted-foreground" />
            忘记密码或账号被停用
          </p>
          <p class="leading-relaxed text-[11.5px] text-muted-foreground">
            请联系企业空间管理员在后台「成员与权限」中为您重置临时密码或恢复账号状态；重新登录后，请尽快前往「个人中心
            → 账号安全」修改为个人强密码。
          </p>
        </div>

        <div class="space-y-1.5 rounded-xl border border-border bg-surface-subtle p-3">
          <p class="flex items-center gap-1.5 font-medium text-foreground">
            <ShieldCheck class="size-3.5 text-muted-foreground" />
            当前安全策略说明
          </p>
          <ul class="space-y-1 text-[11.5px] text-muted-foreground">
            <li>
              · 防爆破锁定：连续失败
              <span class="font-mono font-medium text-foreground tabular-nums">{{
                maxAttempts
              }}</span>
              次后临时锁定
              <span class="font-mono font-medium text-foreground tabular-nums">{{
                lockoutMinutes
              }}</span>
              分钟
            </li>
            <li>
              · 会话策略：{{
                ssoEnabled ? '已启用单点登录冲突保护（新设备登录需确认接管）' : '允许多设备会话并行'
              }}
            </li>
            <li>· 密码要求：{{ minLen }}-{{ maxLen }} 位，须包含大小写字母、数字与特殊字符</li>
          </ul>
        </div>
      </div>

      <DialogFooter>
        <Button class="rounded-full" @click="closeDialog">我知道了</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
