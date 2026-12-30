<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Search, Trash2, UserPlus, Users } from '@lucide/vue'
import { listKbMembers, updateKbMembers } from '@/api/knowledge'
import { useKbMemberCandidatesQuery } from '@/queries/documents'
import type { KBMember, KbMemberCandidate, KnowledgeBase } from '@/types'
import { KB_ROLE_OPTIONS } from './kbMeta'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const props = defineProps<{
  open: boolean
  kb: KnowledgeBase | null
}>()

const emit = defineEmits<{
  'update:open': [val: boolean]
  saved: []
}>()

const candidatesQuery = useKbMemberCandidatesQuery(computed(() => props.open))
const loading = ref(false)
const saving = ref(false)
const searchText = ref('')
const members = ref<KBMember[]>([])

const candidates = computed(() => candidatesQuery.data.value ?? [])
const memberIds = computed(() => new Set(members.value.map((m) => m.user_id)))

const filteredCandidates = computed(() => {
  const kw = searchText.value.trim().toLowerCase()
  return candidates.value
    .filter((u) => !memberIds.value.has(u.id))
    .filter((u) => {
      if (!kw) return true
      return (
        u.display_name.toLowerCase().includes(kw) ||
        u.username.toLowerCase().includes(kw) ||
        u.department.toLowerCase().includes(kw)
      )
    })
    .slice(0, 8)
})

watch(
  () => [props.open, props.kb?.id],
  async ([isOpen]) => {
    if (!isOpen || !props.kb) return
    searchText.value = ''
    loading.value = true
    try {
      members.value = await listKbMembers(props.kb.id)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : '加载知识库成员失败')
      members.value = []
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)

function addCandidate(user: KbMemberCandidate) {
  if (memberIds.value.has(user.id)) return
  members.value = [
    ...members.value,
    {
      user_id: user.id,
      username: user.username,
      display_name: user.display_name,
      department: user.department,
      role: 'viewer',
    },
  ]
}

function updateMemberRole(userId: string, val: unknown) {
  const role = val === 'owner' || val === 'editor' ? val : 'viewer'
  members.value = members.value.map((m) => (m.user_id === userId ? { ...m, role } : m))
}

function removeMember(userId: string) {
  members.value = members.value.filter((m) => m.user_id !== userId)
}

function closeDialog() {
  emit('update:open', false)
}

async function saveMembers() {
  if (!props.kb || saving.value) return
  saving.value = true
  try {
    await updateKbMembers(
      props.kb.id,
      members.value.map((m) => ({ user_id: m.user_id, role: m.role })),
    )
    toast.success(`已保存「${props.kb.name}」的成员权限`)
    emit('saved')
    emit('update:open', false)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存成员权限失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Dialog :open="open" @update:open="closeDialog">
    <DialogContent class="max-h-[88vh] overflow-y-auto sm:max-w-lg">
      <DialogHeader>
        <div class="flex items-center gap-2">
          <Users class="size-4 text-muted-foreground" />
          <DialogTitle class="text-base">成员与访问权限</DialogTitle>
        </div>
        <DialogDescription class="text-xs">
          为「{{
            kb?.name
          }}」配置授权成员与角色（只读仅可检索，可编辑可上传/修订，所有者全权维护）。
        </DialogDescription>
      </DialogHeader>

      <div class="space-y-4 py-1">
        <div class="space-y-2">
          <div class="relative">
            <Search
              class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              v-model="searchText"
              placeholder="搜索姓名、账号或部门以添加成员..."
              class="h-9 pl-8 text-xs"
            />
          </div>
          <div
            v-if="filteredCandidates.length"
            class="flex flex-wrap gap-1.5 rounded-xl border border-border bg-surface-subtle p-2"
          >
            <button
              v-for="u in filteredCandidates"
              :key="u.id"
              type="button"
              class="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border bg-card px-2.5 py-1 text-[11px] transition-colors hover:border-foreground/40 hover:bg-accent"
              @click="addCandidate(u)"
            >
              <UserPlus class="size-3 text-muted-foreground" />
              <span class="font-medium">{{ u.display_name }}</span>
              <span class="text-muted-foreground">· {{ u.department }}</span>
            </button>
          </div>
        </div>

        <div class="space-y-2">
          <p class="text-[11.5px] font-medium text-muted-foreground">
            已授权成员（{{ members.length }}）
          </p>
          <div v-if="loading" class="py-6 text-center text-xs text-muted-foreground">加载中...</div>
          <div
            v-else-if="!members.length"
            class="rounded-xl border border-dashed border-border py-6 text-center text-xs text-muted-foreground"
          >
            暂无显式授权成员
          </div>
          <div v-else class="divide-y divide-border/70 rounded-xl border border-border">
            <div
              v-for="m in members"
              :key="m.user_id"
              class="flex items-center justify-between gap-2 px-3 py-2.5"
            >
              <div class="min-w-0">
                <p class="truncate text-xs font-medium">{{ m.display_name }}</p>
                <p class="truncate text-[11px] text-muted-foreground">
                  {{ m.username }} · {{ m.department || '默认部门' }}
                </p>
              </div>
              <div class="flex shrink-0 items-center gap-1.5">
                <Select
                  :model-value="m.role"
                  @update:model-value="(val) => updateMemberRole(m.user_id, val)"
                >
                  <SelectTrigger class="h-8 w-24 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem
                      v-for="opt in KB_ROLE_OPTIONS"
                      :key="opt.value"
                      :value="opt.value"
                      class="text-xs"
                    >
                      {{ opt.label }}
                    </SelectItem>
                  </SelectContent>
                </Select>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  class="text-muted-foreground hover:text-destructive"
                  aria-label="移除成员"
                  @click="removeMember(m.user_id)"
                >
                  <Trash2 class="size-3.5" />
                </Button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <DialogFooter class="gap-2">
        <Button variant="outline" size="sm" class="rounded-full" @click="closeDialog">取消</Button>
        <Button size="sm" class="rounded-full px-5" :disabled="saving" @click="saveMembers">
          {{ saving ? '保存中...' : '保存权限' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
