<script setup lang="ts">
import { computed } from 'vue'
import { Clock, Globe, Laptop, Loader2, ShieldAlert, Smartphone } from '@lucide/vue'
import type { ActiveSessionSummary } from '@/types'
import { formatDateTime } from '@/utils/format'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'

const props = withDefaults(
  defineProps<{
    open: boolean
    activeSession: ActiveSessionSummary | null
    loading?: boolean
  }>(),
  {
    loading: false,
  },
)

const emit = defineEmits<{
  confirm: []
  cancel: []
}>()

const isMobileDevice = computed(() => {
  const label = (props.activeSession?.device_label || '').toLowerCase()
  return label.includes('ios') || label.includes('android')
})

function handleOpenChange(nextOpen: boolean) {
  if (!nextOpen) {
    emit('cancel')
  }
}

function handleCancel() {
  emit('cancel')
}

function handleConfirm() {
  emit('confirm')
}
</script>

<template>
  <AlertDialog :open="open" @update:open="handleOpenChange">
    <AlertDialogContent class="sm:max-w-md rounded-2xl">
      <AlertDialogHeader>
        <div class="flex items-center gap-3">
          <div
            class="flex size-10 shrink-0 items-center justify-center rounded-xl bg-amber-500/15 text-amber-600 dark:text-amber-400"
          >
            <ShieldAlert class="size-5" />
          </div>
          <div>
            <AlertDialogTitle class="text-base">账号已在别处登录</AlertDialogTitle>
            <p class="mt-0.5 text-xs text-muted-foreground">当前空间启用了单点会话保护风控</p>
          </div>
        </div>

        <AlertDialogDescription class="pt-2 text-xs leading-relaxed">
          继续登录将立即下线以下活跃设备会话。如非本人操作，建议登录后立即前往「个人中心 →
          账号安全」修改密码。
        </AlertDialogDescription>

        <div
          v-if="activeSession"
          class="mt-3 space-y-2 rounded-xl border border-border bg-surface-subtle p-3.5 text-left"
        >
          <div class="flex items-center gap-2.5">
            <div
              class="flex size-8 shrink-0 items-center justify-center rounded-lg border border-border bg-card text-foreground"
            >
              <Smartphone v-if="isMobileDevice" class="size-4" />
              <Laptop v-else class="size-4" />
            </div>
            <div class="min-w-0">
              <p class="truncate text-[13px] font-medium text-foreground">
                {{ activeSession.device_label || '未知设备' }}
              </p>
              <div
                class="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] text-muted-foreground"
              >
                <span
                  v-if="activeSession.ip_masked"
                  class="inline-flex items-center gap-1 font-mono tabular-nums"
                >
                  <Globe class="size-3" />
                  {{ activeSession.ip_masked }}
                </span>
                <span
                  v-if="activeSession.logged_in_at"
                  class="inline-flex items-center gap-1 tabular-nums"
                >
                  <Clock class="size-3" />
                  {{ formatDateTime(activeSession.logged_in_at) }}
                </span>
              </div>
            </div>
          </div>
        </div>
      </AlertDialogHeader>

      <AlertDialogFooter class="gap-2 sm:gap-2">
        <AlertDialogCancel class="rounded-full" @click="handleCancel">取消</AlertDialogCancel>
        <Button class="rounded-full" :disabled="loading" @click="handleConfirm">
          <Loader2 v-if="loading" class="size-4 animate-spin" />
          强制接管并登录
        </Button>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
