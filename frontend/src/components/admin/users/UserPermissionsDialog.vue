<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Loader2, ShieldCheck } from '@lucide/vue'
import { updateAdminPermissions } from '@/api/users'
import { usePermissionsCatalogQuery } from '@/queries/users'
import type { UserInfo } from '@/types'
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

interface Props {
  admin: UserInfo | null
}

const props = defineProps<Props>()
const emit = defineEmits<{
  close: []
  saved: []
}>()

const permQuery = usePermissionsCatalogQuery(computed(() => Boolean(props.admin)))
const selected = ref<string[]>([])
const saving = ref(false)
const errorMsg = ref('')

watch(
  () => props.admin,
  (admin) => {
    if (!admin) return
    selected.value = [...(admin.permissions || [])]
    errorMsg.value = ''
  },
  { immediate: true },
)

const visibleGroups = computed(() => {
  const groups = permQuery.data.value?.groups || []
  if (props.admin?.is_super_admin) return groups
  return groups.filter((g) => g.group !== 'system.admins')
})

async function save() {
  if (!props.admin) return
  saving.value = true
  errorMsg.value = ''
  try {
    await updateAdminPermissions(props.admin.id, selected.value)
    toast.success('管理员权限已更新')
    emit('saved')
    emit('close')
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="Boolean(props.admin)" @update:open="(v) => !v && emit('close')">
    <DialogContent v-if="props.admin" class="flex max-h-[85vh] max-w-lg flex-col overflow-hidden">
      <DialogHeader>
        <div class="flex items-center gap-2.5">
          <div
            class="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary"
          >
            <ShieldCheck class="size-4" />
          </div>
          <div>
            <DialogTitle>编辑权限</DialogTitle>
            <DialogDescription class="text-xs">
              {{ props.admin.display_name }} · @{{ props.admin.username }}
            </DialogDescription>
          </div>
        </div>
      </DialogHeader>

      <div class="min-h-0 flex-1 overflow-y-auto py-1 pr-1">
        <p class="mb-3 rounded-lg bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
          勾选该管理员拥有的权限，未勾选的权限将不可用（依赖权限会自动联动）。
        </p>
        <PermissionSelector
          v-model="selected"
          :groups="visibleGroups"
          :loading="permQuery.isPending.value"
          show-code
        />
        <p
          v-if="errorMsg"
          class="mt-3 rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive"
        >
          {{ errorMsg }}
        </p>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="emit('close')">取消</Button>
        <Button :disabled="saving" @click="save">
          <Loader2 v-if="saving" class="size-4 animate-spin" />
          {{ saving ? '保存中...' : '保存权限' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
