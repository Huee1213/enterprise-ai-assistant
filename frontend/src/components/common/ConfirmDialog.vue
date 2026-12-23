<script setup lang="ts">
import { Loader2 } from '@lucide/vue'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface Props {
  open?: boolean
  title?: string
  message?: string
  confirmText?: string
  cancelText?: string
  destructive?: boolean
  loading?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  open: true,
  title: '确认',
  message: '确定执行此操作？',
  confirmText: '确定',
  cancelText: '取消',
  destructive: false,
  loading: false,
})

const emit = defineEmits<{
  confirm: []
  cancel: []
}>()

function onOpenChange(val: boolean) {
  if (!val && !props.loading) {
    emit('cancel')
  }
}
</script>

<template>
  <AlertDialog :open="props.open" @update:open="onOpenChange">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle :class="props.destructive ? 'text-destructive' : ''">
          {{ props.title }}
        </AlertDialogTitle>
        <AlertDialogDescription class="whitespace-pre-line">
          {{ props.message }}
        </AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel :disabled="props.loading" @click="emit('cancel')">
          {{ props.cancelText }}
        </AlertDialogCancel>
        <AlertDialogAction
          :disabled="props.loading"
          :class="cn(props.destructive && buttonVariants({ variant: 'destructive' }))"
          @click="emit('confirm')"
        >
          <Loader2 v-if="props.loading" class="size-3.5 animate-spin" />
          {{ props.confirmText }}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
