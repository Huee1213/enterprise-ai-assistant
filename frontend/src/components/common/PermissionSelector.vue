<script setup lang="ts">
import { computed } from 'vue'
import { Checkbox } from '@/components/ui/checkbox'
import { Badge } from '@/components/ui/badge'
import { Separator } from '@/components/ui/separator'
import type { PermissionGroup } from '@/types'

const PERM_DEPS: Record<string, string[]> = {
  'documents.upload': ['documents.view'],
  'documents.delete': ['documents.view'],
  'documents.download': ['documents.view'],
  'knowledge.manage': ['knowledge.view'],
  'knowledge.upload': ['knowledge.view'],
  'knowledge.delete': ['knowledge.view'],
  'knowledge.download': ['knowledge.view'],
  'users.create': ['users.view'],
  'users.edit': ['users.view'],
  'users.delete': ['users.view'],
  'users.import': ['users.view'],
  'users.view_data': ['users.view'],
  'system.admins.manage': ['system.admins.view'],
}

const CHILD_PERMS: Record<string, string[]> = {}
for (const [child, parents] of Object.entries(PERM_DEPS)) {
  for (const parent of parents) {
    if (!CHILD_PERMS[parent]) CHILD_PERMS[parent] = []
    CHILD_PERMS[parent].push(child)
  }
}

interface Props {
  groups: PermissionGroup[]
  modelValue: string[]
  loading?: boolean
  columns?: 1 | 2
  showCode?: boolean
  disabled?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  loading: false,
  columns: 1,
  showCode: false,
  disabled: false,
})

const emit = defineEmits<{
  'update:modelValue': [value: string[]]
}>()

const selectedSet = computed(() => new Set(props.modelValue))
const totalCount = computed(() => props.groups.reduce((sum, g) => sum + g.perms.length, 0))

function isGroupAllSelected(group: PermissionGroup): boolean {
  return group.perms.length > 0 && group.perms.every((p) => selectedSet.value.has(p.key))
}

function toggle(key: string) {
  if (props.disabled) return
  const next = new Set(props.modelValue)
  if (next.has(key)) {
    next.delete(key)
    for (const child of CHILD_PERMS[key] || []) {
      next.delete(child)
    }
  } else {
    next.add(key)
    for (const parent of PERM_DEPS[key] || []) {
      next.add(parent)
    }
  }
  emit('update:modelValue', Array.from(next))
}

function toggleGroup(group: PermissionGroup) {
  if (props.disabled) return
  const next = new Set(props.modelValue)
  if (isGroupAllSelected(group)) {
    for (const p of group.perms) {
      next.delete(p.key)
      for (const child of CHILD_PERMS[p.key] || []) {
        next.delete(child)
      }
    }
  } else {
    for (const p of group.perms) {
      next.add(p.key)
      for (const parent of PERM_DEPS[p.key] || []) {
        next.add(parent)
      }
    }
  }
  emit('update:modelValue', Array.from(next))
}
</script>

<template>
  <div v-if="props.loading" class="py-4 text-center text-xs text-muted-foreground">
    权限项加载中...
  </div>
  <div v-else class="space-y-4">
    <div v-for="group in props.groups" :key="group.group" class="space-y-2">
      <div class="flex items-center gap-2">
        <Separator class="flex-1" />
        <span
          class="shrink-0 text-[10px] font-semibold uppercase tracking-widest text-muted-foreground/70"
        >
          {{ group.label }}
        </span>
        <button
          v-if="!props.disabled && group.perms.length > 1"
          type="button"
          class="shrink-0 rounded-full px-1.5 py-0.5 text-[10px] text-muted-foreground transition-colors hover:bg-surface-pill hover:text-foreground"
          @click="toggleGroup(group)"
        >
          {{ isGroupAllSelected(group) ? '取消' : '全选' }}
        </button>
        <Separator class="flex-1" />
      </div>
      <div
        :class="
          props.columns === 2
            ? 'grid grid-cols-1 gap-1.5 sm:grid-cols-2'
            : 'grid grid-cols-1 gap-1.5'
        "
      >
        <label
          v-for="perm in group.perms"
          :key="perm.key"
          class="flex select-none items-center gap-2.5 rounded-lg border px-3 py-2 transition-colors"
          :class="[
            props.disabled ? 'cursor-not-allowed opacity-70' : 'cursor-pointer',
            selectedSet.has(perm.key)
              ? 'border-primary/40 bg-primary/5 text-foreground'
              : 'border-border text-muted-foreground hover:border-muted-foreground/30 hover:bg-muted/30',
          ]"
        >
          <Checkbox
            :model-value="selectedSet.has(perm.key)"
            :disabled="props.disabled"
            @update:model-value="toggle(perm.key)"
          />
          <span class="flex-1 text-xs font-medium">{{ perm.label }}</span>
          <Badge v-if="props.showCode" variant="outline" class="px-1.5 py-0 font-mono text-[9px]">
            {{ perm.key.split('.').pop() }}
          </Badge>
        </label>
      </div>
    </div>
    <p class="text-center text-[11px] text-muted-foreground/70 tabular-nums">
      已选 {{ selectedSet.size }} / {{ totalCount }} 项
    </p>
  </div>
</template>
