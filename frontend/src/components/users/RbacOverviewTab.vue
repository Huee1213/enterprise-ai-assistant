<script setup lang="ts">
import { computed, ref } from 'vue'
import { Crown, Plus, Search, Shield, User } from '@lucide/vue'
import { useAuthStore } from '@/stores/auth'
import type { PermissionGroup, PermissionTemplate, UserInfo } from '@/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

interface Props {
  users: UserInfo[]
  groups: PermissionGroup[]
  templates: PermissionTemplate[]
  loading?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  loading: false,
})

const emit = defineEmits<{
  'create-from-template': [template: PermissionTemplate]
  'inspect-admin': [user: UserInfo]
}>()

const auth = useAuthStore()
const matrixQuery = ref('')

const superAdmins = computed(() => props.users.filter((u) => u.role === 'super_admin'))
const admins = computed(() => props.users.filter((u) => u.role === 'admin'))
const employees = computed(() => props.users.filter((u) => u.role === 'employee'))

const totalPermissions = computed(() => props.groups.reduce((sum, g) => sum + g.perms.length, 0))

const groupLabelMap = computed(() => {
  const map: Record<string, string> = {}
  for (const g of props.groups) {
    map[g.group] = g.label
  }
  return map
})

function templateGroupLabels(tpl: PermissionTemplate): string[] {
  const seen = new Set<string>()
  for (const key of tpl.permissions) {
    const matched = props.groups.find((g) => g.perms.some((p) => p.key === key))
    if (matched) seen.add(matched.label)
    else {
      const prefix = key.split('.')[0]
      if (groupLabelMap.value[prefix]) seen.add(groupLabelMap.value[prefix])
    }
  }
  return Array.from(seen)
}

function adminsWithPermission(permKey: string): UserInfo[] {
  return admins.value.filter((u) => (u.permissions ?? []).includes(permKey))
}

const filteredGroups = computed(() => {
  const kw = matrixQuery.value.trim().toLowerCase()
  if (!kw) return props.groups
  return props.groups
    .map((group) => {
      if (group.label.toLowerCase().includes(kw) || group.group.toLowerCase().includes(kw)) {
        return group
      }
      const matchedPerms = group.perms.filter((perm) => {
        if (perm.label.toLowerCase().includes(kw) || perm.key.toLowerCase().includes(kw)) {
          return true
        }
        return adminsWithPermission(perm.key).some(
          (a) =>
            (a.display_name || '').toLowerCase().includes(kw) ||
            a.username.toLowerCase().includes(kw),
        )
      })
      return { ...group, perms: matchedPerms }
    })
    .filter((group) => group.perms.length > 0)
})
</script>

<template>
  <div class="space-y-6">
    <div class="grid grid-cols-1 gap-3 md:grid-cols-3">
      <div class="rounded-2xl border border-border bg-card p-4">
        <div class="flex items-center justify-between">
          <span class="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <Crown class="size-3.5 text-foreground" />
            超级管理员
          </span>
          <span class="font-mono text-lg font-bold tabular-nums">{{ superAdmins.length }}</span>
        </div>
        <p class="mt-1.5 text-[11.5px] leading-5 text-muted-foreground">
          默认持有全部
          {{ totalPermissions || 21 }} 项系统权限，支持管理管理员角色、停用保护与个人配额豁免。
        </p>
      </div>

      <div class="rounded-2xl border border-border bg-card p-4">
        <div class="flex items-center justify-between">
          <span class="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <Shield class="size-3.5 text-muted-foreground" />
            授权管理员
          </span>
          <span class="font-mono text-lg font-bold tabular-nums">{{ admins.length }}</span>
        </div>
        <p class="mt-1.5 text-[11.5px] leading-5 text-muted-foreground">
          按职责授予细粒度权限集合，变更后实时生效无需重新登录；不可编辑或停用同级管理员与超管。
        </p>
      </div>

      <div class="rounded-2xl border border-border bg-card p-4">
        <div class="flex items-center justify-between">
          <span class="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <User class="size-3.5 text-muted-foreground" />
            普通成员
          </span>
          <span class="font-mono text-lg font-bold tabular-nums">{{ employees.length }}</span>
        </div>
        <p class="mt-1.5 text-[11.5px] leading-5 text-muted-foreground">
          使用智能问答、提示词工作台与已授权的公共/部门/受限知识库，受个人 30 日配额策略约束。
        </p>
      </div>
    </div>

    <div class="space-y-3">
      <div>
        <h2 class="text-sm font-semibold">内置权限模板</h2>
        <p class="text-xs text-muted-foreground">
          覆盖企业常见管理分工，创建管理员或编辑权限时可一键套用
        </p>
      </div>

      <div
        v-if="!props.templates.length && !props.loading"
        class="rounded-2xl border border-border bg-surface-subtle py-8 text-center text-xs text-muted-foreground"
      >
        暂无内置权限模板
      </div>

      <div v-else class="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
        <div
          v-for="tpl in props.templates"
          :key="tpl.key"
          class="flex flex-col justify-between gap-3 rounded-2xl border border-border bg-card p-4"
        >
          <div class="space-y-2">
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-[13px] font-semibold text-foreground">{{ tpl.label }}</h3>
              <span
                class="rounded-full bg-surface-pill px-2 py-0.5 font-mono text-[10.5px] tabular-nums"
              >
                {{ tpl.permissions.length }} 项
              </span>
            </div>
            <p class="text-[11.5px] leading-5 text-muted-foreground">{{ tpl.description }}</p>
            <div class="flex flex-wrap gap-1">
              <span
                v-for="label in templateGroupLabels(tpl)"
                :key="label"
                class="rounded-full bg-surface-subtle px-2 py-0.5 text-[10.5px] text-muted-foreground ring-1 ring-border/70"
              >
                {{ label }}
              </span>
            </div>
          </div>

          <div v-if="auth.isSuperAdmin" class="pt-1">
            <Button
              type="button"
              variant="outline"
              size="xs"
              class="w-full rounded-full text-[11.5px]"
              @click="emit('create-from-template', tpl)"
            >
              <Plus class="size-3" />
              按此模板新建管理员
            </Button>
          </div>
        </div>
      </div>
    </div>

    <div class="space-y-3">
      <div class="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 class="text-sm font-semibold">
            细粒度权限矩阵（{{ props.groups.length }} 组 / {{ totalPermissions }} 项）
          </h2>
          <p class="text-xs text-muted-foreground">
            超级管理员默认拥有所有权限；点击已授权管理员胶囊可直接打开其权限抽屉。
          </p>
        </div>
        <div class="relative w-full sm:w-64">
          <Search
            class="pointer-events-none absolute top-1/2 left-3 size-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            v-model="matrixQuery"
            placeholder="搜索权限名称、标识或管理员..."
            class="h-8 pl-8 text-xs"
          />
        </div>
      </div>

      <div class="overflow-x-auto rounded-2xl border border-border bg-card">
        <table class="w-full text-left text-[13px]">
          <thead
            class="border-b border-border bg-surface-subtle text-[11.5px] font-medium text-muted-foreground"
          >
            <tr>
              <th class="w-40 px-4 py-3">权限分组</th>
              <th class="px-4 py-3">权限项与标识</th>
              <th class="px-4 py-3">当前已授权管理员</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border/70">
            <template v-for="group in filteredGroups" :key="group.group">
              <tr
                v-for="(perm, idx) in group.perms"
                :key="perm.key"
                class="transition-colors duration-150 hover:bg-surface-subtle"
              >
                <td class="px-4 py-2.5 text-xs font-medium text-foreground">
                  <div v-if="idx === 0" class="flex items-center gap-1.5">
                    <span>{{ group.label }}</span>
                    <span
                      class="rounded-full bg-surface-pill px-1.5 py-0 font-mono text-[10px] text-muted-foreground tabular-nums"
                    >
                      {{ group.perms.length }}
                    </span>
                  </div>
                </td>
                <td class="px-4 py-2.5">
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="text-xs text-foreground">{{ perm.label }}</span>
                    <code
                      class="rounded bg-surface-pill px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                    >
                      {{ perm.key }}
                    </code>
                  </div>
                </td>
                <td class="px-4 py-2.5">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <button
                      v-for="adm in adminsWithPermission(perm.key)"
                      :key="adm.id"
                      type="button"
                      class="rounded-full border border-border bg-background px-2 py-0.5 text-[11px] text-foreground transition-colors hover:bg-accent"
                      @click="emit('inspect-admin', adm)"
                    >
                      {{ adm.display_name || adm.username }}
                    </button>
                    <span
                      v-if="!adminsWithPermission(perm.key).length"
                      class="text-[11px] text-muted-foreground"
                    >
                      仅超级管理员
                    </span>
                  </div>
                </td>
              </tr>
            </template>
            <tr v-if="!filteredGroups.length">
              <td colspan="3" class="py-8 text-center text-xs text-muted-foreground">
                {{
                  props.loading
                    ? '权限矩阵加载中...'
                    : matrixQuery.trim()
                      ? '无匹配权限项'
                      : '暂无权限项定义'
                }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
