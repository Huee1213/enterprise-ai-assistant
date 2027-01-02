<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'
import {
  BarChart3,
  Camera,
  Download,
  KeyRound,
  Loader2,
  Settings,
  ShieldCheck,
  Sparkles,
  User as UserIcon,
} from '@lucide/vue'
import { exportPersonalDataApi } from '@/api/profile'
import { useInvalidateProfile, useProfileOverviewQuery } from '@/queries/profile'
import { useAuthStore } from '@/stores/auth'
import AvatarCropDialog from '@/components/profile/AvatarCropDialog.vue'
import ProfileAiMemoryTab from '@/components/profile/ProfileAiMemoryTab.vue'
import ProfileBasicTab from '@/components/profile/ProfileBasicTab.vue'
import ProfileSecurityTab from '@/components/profile/ProfileSecurityTab.vue'
import ProfileUsageAssetsTab from '@/components/profile/ProfileUsageAssetsTab.vue'
import PersonalApiKeysTab from '@/components/settings/PersonalApiKeysTab.vue'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

type ProfileTabKey = 'basic' | 'security' | 'ai' | 'usage' | 'api-keys'

interface NavItem {
  key: ProfileTabKey
  label: string
  icon: typeof UserIcon
}

const NAV_ITEMS: NavItem[] = [
  { key: 'basic', label: '基本资料', icon: UserIcon },
  { key: 'security', label: '账号与安全', icon: ShieldCheck },
  { key: 'ai', label: 'AI 偏好与记忆', icon: Sparkles },
  { key: 'usage', label: '用量与权限资产', icon: BarChart3 },
  { key: 'api-keys', label: '我的 API 密钥', icon: KeyRound },
]

const ALLOWED_TABS = new Set<ProfileTabKey>(NAV_ITEMS.map((i) => i.key))

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const overviewQuery = useProfileOverviewQuery(computed(() => auth.isLoggedIn))
const invalidateProfile = useInvalidateProfile()

const activeTab = ref<ProfileTabKey>('basic')
const avatarDialogOpen = ref(false)
const exporting = ref(false)

function resolveTab(raw: unknown): ProfileTabKey {
  const s = typeof raw === 'string' ? raw : ''
  return ALLOWED_TABS.has(s as ProfileTabKey) ? (s as ProfileTabKey) : 'basic'
}

watch(
  () => route.query.tab,
  (tabQuery) => {
    activeTab.value = resolveTab(tabQuery)
  },
  { immediate: true },
)

const overview = computed(() => overviewQuery.data.value ?? null)
const user = computed(() => auth.user ?? overview.value?.user ?? null)
const maxAvatarSizeMb = computed(() => overview.value?.runtime_limits?.max_avatar_size_mb ?? 5)

const roleLabel = computed(() => {
  const u = user.value
  if (!u) return '成员'
  if (u.is_super_admin || u.role === 'super_admin') return '超级管理员'
  if (u.role === 'admin') return '管理员'
  return '普通成员'
})

const userInitial = computed(() => {
  const name = user.value?.display_name || user.value?.username || 'A'
  return name.trim().slice(0, 1).toUpperCase()
})

const securityScore = computed(() => overview.value?.security?.security_score ?? null)
const securityBadgeClass = computed(() => {
  if (securityScore.value === null) return 'bg-muted text-muted-foreground'
  if (securityScore.value >= 80) return 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
  if (securityScore.value >= 55) return 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
  return 'bg-destructive/10 text-destructive'
})

function selectTab(key: ProfileTabKey) {
  activeTab.value = key
  void router.replace({ query: { ...route.query, tab: key } })
}

function openAvatarDialog() {
  avatarDialogOpen.value = true
}

function goSettings() {
  void router.push('/settings')
}

async function handleProfileUpdated() {
  await invalidateProfile()
}

async function handleExportData() {
  if (exporting.value) return
  exporting.value = true
  try {
    const blob = await exportPersonalDataApi()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'personal-data-export.json'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
    toast.success('个人数据已导出为 JSON 文件')
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '导出个人数据失败')
  } finally {
    exporting.value = false
  }
}
</script>

<template>
  <div class="h-full overflow-y-auto bg-background px-6 py-6 sm:px-10">
    <div class="mx-auto max-w-5xl space-y-6">
      <!-- Identity Hero Card -->
      <div class="rounded-2xl border border-border bg-surface-subtle p-5 sm:p-6">
        <div class="flex flex-wrap items-center justify-between gap-4">
          <div class="flex min-w-0 items-center gap-4">
            <button
              type="button"
              class="group relative shrink-0 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              aria-label="更换头像"
              @click="openAvatarDialog"
            >
              <Avatar
                class="size-16 border border-border transition-transform duration-150 group-hover:scale-[1.02]"
              >
                <AvatarImage
                  v-if="user?.avatar_url"
                  :src="user.avatar_url"
                  :alt="user.display_name || user.username"
                />
                <AvatarFallback class="bg-surface-pill text-xl font-semibold text-foreground">
                  {{ userInitial }}
                </AvatarFallback>
              </Avatar>
              <span
                class="absolute inset-0 flex items-center justify-center rounded-full bg-black/45 text-white opacity-0 transition-opacity duration-150 group-hover:opacity-100"
              >
                <Camera class="size-5" />
              </span>
              <span
                class="absolute bottom-0.5 right-0.5 size-3 rounded-full border-2 border-surface-subtle bg-emerald-500"
                title="当前在线"
              />
            </button>

            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <h1 class="truncate text-xl font-semibold tracking-tight">
                  {{ user?.display_name || user?.username || '个人中心' }}
                </h1>
                <Badge variant="secondary" class="rounded-full text-[10.5px]">
                  {{ roleLabel }}
                </Badge>
                <span
                  v-if="securityScore !== null"
                  class="rounded-full px-2.5 py-0.5 text-[10.5px] font-medium tabular-nums"
                  :class="securityBadgeClass"
                >
                  安全评分 {{ securityScore }}
                </span>
              </div>

              <p class="mt-1 truncate text-xs text-muted-foreground">
                <span class="font-mono">@{{ user?.username }}</span>
                <span v-if="user?.employee_id" class="font-mono"> · {{ user.employee_id }}</span>
                <span v-if="user?.department"> · {{ user.department }}</span>
                <span v-if="user?.title"> · {{ user.title }}</span>
              </p>

              <p v-if="user?.bio" class="mt-1.5 line-clamp-2 max-w-xl text-xs text-foreground/80">
                {{ user.bio }}
              </p>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              class="rounded-full text-xs"
              @click="openAvatarDialog"
            >
              <Camera class="size-3.5" />
              更换头像
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              class="rounded-full text-xs"
              :disabled="exporting"
              @click="handleExportData"
            >
              <Loader2 v-if="exporting" class="size-3.5 animate-spin" />
              <Download v-else class="size-3.5" />
              导出数据
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              class="rounded-full text-xs"
              @click="goSettings"
            >
              <Settings class="size-3.5" />
              系统设置
            </Button>
          </div>
        </div>
      </div>

      <!-- Mobile Tabs -->
      <div class="flex gap-1.5 overflow-x-auto pb-1 lg:hidden">
        <button
          v-for="item in NAV_ITEMS"
          :key="item.key"
          type="button"
          class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-all"
          :class="
            activeTab === item.key
              ? 'border-foreground bg-foreground text-background'
              : 'border-border bg-card text-muted-foreground hover:text-foreground'
          "
          @click="selectTab(item.key)"
        >
          <component :is="item.icon" class="size-3.5" />
          {{ item.label }}
        </button>
      </div>

      <!-- Desktop Split Layout -->
      <div class="grid gap-6 lg:grid-cols-12">
        <aside class="hidden lg:col-span-3 lg:block">
          <nav class="sticky top-0 space-y-1">
            <p class="px-2.5 pb-1.5 text-[11px] font-medium text-muted-foreground">个人中心</p>
            <button
              v-for="item in NAV_ITEMS"
              :key="item.key"
              type="button"
              class="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[13px] transition-all duration-150 active:scale-[0.98]"
              :class="
                activeTab === item.key
                  ? 'bg-accent font-medium text-foreground'
                  : 'text-foreground/80 hover:bg-accent/60 hover:text-foreground'
              "
              @click="selectTab(item.key)"
            >
              <component
                :is="item.icon"
                class="size-4 shrink-0"
                :class="activeTab === item.key ? 'text-foreground' : 'text-muted-foreground'"
              />
              <span class="truncate">{{ item.label }}</span>
            </button>
          </nav>
        </aside>

        <section class="min-w-0 lg:col-span-9">
          <Transition name="panel-fade" mode="out-in">
            <ProfileBasicTab
              v-if="activeTab === 'basic'"
              key="basic"
              @saved="handleProfileUpdated"
            />
            <ProfileSecurityTab
              v-else-if="activeTab === 'security'"
              key="security"
              :overview="overview"
              @updated="handleProfileUpdated"
            />
            <ProfileAiMemoryTab
              v-else-if="activeTab === 'ai'"
              key="ai"
              :overview="overview"
              :exporting="exporting"
              @export="handleExportData"
              @updated="handleProfileUpdated"
            />
            <ProfileUsageAssetsTab
              v-else-if="activeTab === 'usage'"
              key="usage"
              :overview="overview"
            />
            <PersonalApiKeysTab v-else key="api-keys" />
          </Transition>
        </section>
      </div>
    </div>

    <AvatarCropDialog
      v-model:open="avatarDialogOpen"
      :max-avatar-size-mb="maxAvatarSizeMb"
      @updated="handleProfileUpdated"
    />
  </div>
</template>
