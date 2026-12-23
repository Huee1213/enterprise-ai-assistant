<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'
import { Database, Loader2, Trash2, Users } from '@lucide/vue'
import {
  createKnowledgeBase,
  listKbMembers,
  updateKbMembers,
  updateKnowledgeBase,
} from '@/api/knowledge'
import { useUsersQuery } from '@/queries/users'
import { useAuthStore } from '@/stores/auth'
import { useTabDirection } from '@/composables/useTabDirection'
import type { KBMember, KnowledgeBase } from '@/types'
import { Badge } from '@/components/ui/badge'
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
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

interface Props {
  open: boolean
  kb: KnowledgeBase | null
  initialTab?: 'settings' | 'members'
}

const props = withDefaults(defineProps<Props>(), {
  initialTab: 'settings',
})

const emit = defineEmits<{
  'update:open': [value: boolean]
  saved: [kb: KnowledgeBase]
}>()

const auth = useAuthStore()
const isEditing = computed(() => Boolean(props.kb))
const activeTab = ref<'settings' | 'members'>('settings')
const tabTransition = useTabDirection(activeTab, ['settings', 'members'] as const)

const name = ref('')
const description = ref('')
const visibility = ref<'public' | 'restricted'>('public')
const chunkSize = ref(1000)
const chunkOverlap = ref(200)
const saving = ref(false)
const errorMsg = ref('')

const canViewUsers = computed(
  () => props.open && Boolean(props.kb) && auth.hasPermission('users.view'),
)
const usersQuery = useUsersQuery(canViewUsers)
const members = ref<KBMember[]>([])
const loadingMembers = ref(false)
const savingMembers = ref(false)
const selectedUserId = ref('')
const selectedMemberRole = ref<'viewer' | 'editor' | 'owner'>('viewer')

const availableUsers = computed(() => {
  const existingIds = new Set(members.value.map((m) => m.user_id))
  return (usersQuery.data.value ?? []).filter((u) => !existingIds.has(u.id))
})

async function loadMembers(kbId: string) {
  loadingMembers.value = true
  try {
    members.value = await listKbMembers(kbId)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '加载成员列表失败')
  } finally {
    loadingMembers.value = false
  }
}

watch(
  () => [props.open, props.kb, props.initialTab] as const,
  ([isOpen, kb, initTab]) => {
    if (!isOpen) return
    errorMsg.value = ''
    selectedUserId.value = ''
    selectedMemberRole.value = 'viewer'
    if (kb) {
      name.value = kb.name
      description.value = kb.description || ''
      visibility.value = kb.visibility
      chunkSize.value = kb.chunk_size
      chunkOverlap.value = kb.chunk_overlap
      activeTab.value =
        kb.visibility === 'restricted' && initTab === 'members' ? 'members' : 'settings'
      void loadMembers(kb.id)
    } else {
      name.value = ''
      description.value = ''
      visibility.value = 'public'
      chunkSize.value = 1000
      chunkOverlap.value = 200
      activeTab.value = 'settings'
      members.value = []
    }
  },
  { immediate: true },
)

async function saveSettings() {
  const trimmedName = name.value.trim()
  if (!trimmedName) {
    errorMsg.value = '请输入知识库名称'
    return
  }
  saving.value = true
  errorMsg.value = ''
  try {
    const payload = {
      name: trimmedName,
      description: description.value.trim(),
      visibility: visibility.value,
      chunk_size: Math.max(100, Math.min(8000, Number(chunkSize.value) || 1000)),
      chunk_overlap: Math.max(0, Math.min(2000, Number(chunkOverlap.value) || 200)),
    }
    const saved = props.kb
      ? await updateKnowledgeBase(props.kb.id, payload)
      : await createKnowledgeBase(payload)
    toast.success(props.kb ? '知识库已更新' : '知识库已创建')
    emit('saved', saved)
    emit('update:open', false)
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : '保存失败'
  } finally {
    saving.value = false
  }
}

function addMember() {
  if (!selectedUserId.value) return
  const u = (usersQuery.data.value ?? []).find((x) => x.id === selectedUserId.value)
  if (!u) return
  members.value = [
    ...members.value,
    {
      user_id: u.id,
      username: u.username,
      display_name: u.display_name || u.username,
      role: selectedMemberRole.value,
    },
  ]
  selectedUserId.value = ''
}

function removeMember(userId: string) {
  members.value = members.value.filter((m) => m.user_id !== userId)
}

function updateMemberRole(userId: string, role: string) {
  const nextRole = role === 'owner' || role === 'editor' ? role : 'viewer'
  members.value = members.value.map((m) => (m.user_id === userId ? { ...m, role: nextRole } : m))
}

async function saveMembers() {
  if (!props.kb) return
  savingMembers.value = true
  try {
    members.value = await updateKbMembers(
      props.kb.id,
      members.value.map((m) => ({ user_id: m.user_id, role: m.role })),
    )
    toast.success('知识库成员权限已保存')
    emit('update:open', false)
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '保存成员失败')
  } finally {
    savingMembers.value = false
  }
}
</script>

<template>
  <Dialog :open="props.open" @update:open="(v) => emit('update:open', v)">
    <DialogContent class="flex max-h-[88vh] max-w-lg flex-col overflow-hidden">
      <DialogHeader>
        <div class="flex items-center gap-2.5">
          <div
            class="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary"
          >
            <Database class="size-4" />
          </div>
          <div>
            <DialogTitle>{{ isEditing ? '编辑知识库' : '新建知识库' }}</DialogTitle>
            <DialogDescription class="text-xs">
              {{ isEditing ? props.kb?.name : '配置知识库可见范围与默认分块策略' }}
            </DialogDescription>
          </div>
        </div>
      </DialogHeader>

      <Tabs
        v-if="isEditing && props.kb?.visibility === 'restricted'"
        v-model="activeTab"
        class="shrink-0"
      >
        <TabsList class="w-fit">
          <TabsTrigger value="settings">基本设置</TabsTrigger>
          <TabsTrigger value="members">
            <Users class="size-3.5" />
            成员权限 ({{ members.length }})
          </TabsTrigger>
        </TabsList>
      </Tabs>

      <div class="min-h-0 flex-1 overflow-y-auto py-1 pr-1">
        <Transition :name="tabTransition" mode="out-in">
          <div v-if="activeTab === 'settings'" key="settings" class="space-y-4">
            <div class="space-y-1.5">
              <Label for="kb-name" class="text-xs">名称</Label>
              <Input id="kb-name" v-model="name" placeholder="例如：人事制度库" maxlength="120" />
            </div>

            <div class="space-y-1.5">
              <Label for="kb-desc" class="text-xs">描述</Label>
              <Textarea
                id="kb-desc"
                v-model="description"
                rows="3"
                placeholder="简要说明该知识库的适用范围和文档类型"
                class="resize-none text-xs"
              />
            </div>

            <div class="space-y-1.5">
              <Label class="text-xs">可见范围</Label>
              <Select
                :model-value="visibility"
                @update:model-value="
                  (v) => (visibility = v === 'restricted' ? 'restricted' : 'public')
                "
              >
                <SelectTrigger class="h-9 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="public" class="text-xs">公开（所有登录用户可检索）</SelectItem>
                  <SelectItem value="restricted" class="text-xs">
                    受限（仅授权成员可检索）
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div class="grid grid-cols-2 gap-3">
              <div class="space-y-1.5">
                <Label for="kb-chunk-size" class="text-xs">分块大小（字符）</Label>
                <Input
                  id="kb-chunk-size"
                  v-model.number="chunkSize"
                  type="number"
                  min="100"
                  max="8000"
                  step="50"
                  class="tabular-nums text-xs"
                />
              </div>
              <div class="space-y-1.5">
                <Label for="kb-chunk-overlap" class="text-xs">分块重叠（字符）</Label>
                <Input
                  id="kb-chunk-overlap"
                  v-model.number="chunkOverlap"
                  type="number"
                  min="0"
                  max="2000"
                  step="10"
                  class="tabular-nums text-xs"
                />
              </div>
            </div>

            <p v-if="errorMsg" class="text-xs text-destructive">{{ errorMsg }}</p>
          </div>

          <div v-else key="members" class="space-y-3">
            <div v-if="auth.hasPermission('users.view')" class="flex flex-wrap items-center gap-2">
              <Select
                :model-value="selectedUserId"
                @update:model-value="(v) => (selectedUserId = String(v))"
              >
                <SelectTrigger class="h-8 flex-1 min-w-[160px] text-xs">
                  <SelectValue placeholder="选择要添加的用户" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem v-for="u in availableUsers" :key="u.id" :value="u.id" class="text-xs">
                    {{ u.display_name || u.username }} (@{{ u.username }})
                  </SelectItem>
                </SelectContent>
              </Select>
              <Select
                :model-value="selectedMemberRole"
                @update:model-value="
                  (v) => (selectedMemberRole = v === 'owner' || v === 'editor' ? v : 'viewer')
                "
              >
                <SelectTrigger class="h-8 w-24 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="viewer" class="text-xs">只读</SelectItem>
                  <SelectItem value="editor" class="text-xs">编辑</SelectItem>
                  <SelectItem value="owner" class="text-xs">拥有者</SelectItem>
                </SelectContent>
              </Select>
              <Button size="sm" class="h-8" :disabled="!selectedUserId" @click="addMember">
                添加
              </Button>
            </div>
            <p v-else class="text-xs text-muted-foreground">
              需要 `users.view` 权限以浏览并添加用户。
            </p>

            <div v-if="loadingMembers" class="flex justify-center py-6">
              <Loader2 class="size-5 animate-spin text-primary" />
            </div>
            <p
              v-else-if="members.length === 0"
              class="rounded-lg border border-dashed border-border py-6 text-center text-xs text-muted-foreground"
            >
              暂无授权成员
            </p>
            <div v-else class="space-y-1.5">
              <div
                v-for="m in members"
                :key="m.user_id"
                class="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2"
              >
                <div class="min-w-0">
                  <p class="truncate text-xs font-medium">{{ m.display_name }}</p>
                  <p class="truncate text-[11px] text-muted-foreground">@{{ m.username }}</p>
                </div>
                <div class="flex shrink-0 items-center gap-1.5">
                  <Select
                    :model-value="m.role"
                    @update:model-value="(v) => updateMemberRole(m.user_id, String(v))"
                  >
                    <SelectTrigger class="h-7 w-22 text-[11px]">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="viewer" class="text-xs">只读</SelectItem>
                      <SelectItem value="editor" class="text-xs">编辑</SelectItem>
                      <SelectItem value="owner" class="text-xs">拥有者</SelectItem>
                    </SelectContent>
                  </Select>
                  <Badge v-if="m.role === 'owner'" variant="secondary" class="text-[10px]">
                    拥有者
                  </Badge>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    class="text-muted-foreground hover:text-destructive"
                    @click="removeMember(m.user_id)"
                  >
                    <Trash2 class="size-3.5" />
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </Transition>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="emit('update:open', false)">取消</Button>
        <Button v-if="activeTab === 'settings'" :disabled="saving" @click="saveSettings">
          <Loader2 v-if="saving" class="size-4 animate-spin" />
          {{ saving ? '保存中...' : isEditing ? '保存设置' : '创建' }}
        </Button>
        <Button v-else :disabled="savingMembers" @click="saveMembers">
          <Loader2 v-if="savingMembers" class="size-4 animate-spin" />
          {{ savingMembers ? '保存中...' : '保存成员' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
