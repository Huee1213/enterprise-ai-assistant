<script setup lang="ts">
import { computed } from 'vue'
import { Bot, Building2, Database, ShieldCheck } from '@lucide/vue'
import type { PublicLoginConfig } from '@/types'
import BrandIcon from '@/components/common/BrandIcon.vue'
import LoginServiceStatus from './LoginServiceStatus.vue'

const props = defineProps<{
  config: PublicLoginConfig | null
}>()

const appName = computed(() => props.config?.app_name || '企业 AI 知识助手')
const appVersion = computed(() => props.config?.app_version || '2.5.0')
const workspaceName = computed(() => props.config?.workspace_name || '默认企业空间')
const ssoEnabled = computed(() => props.config?.sso_conflict_enabled ?? true)

const capabilities = [
  {
    icon: Database,
    title: '私有知识库混合检索',
    description: '向量与全文 RRF 融合召回、行内引用溯源与部门级权限隔离。',
  },
  {
    icon: Bot,
    title: '可控智能体与 HITL 审批',
    description: 'LangGraph 状态编排与 MCP 连接器扩展，关键工具调用人工确认。',
  },
  {
    icon: ShieldCheck,
    title: '企业级安全与全链路审计',
    description: 'Argon2id 凭据保护、会话风控、四层配额治理与 Trace 观测追踪。',
  },
]

const securityPills = computed(() => [
  'Argon2id',
  'Refresh 轮换',
  'Fernet 密文',
  ssoEnabled.value ? '单点会话风控已启用' : '多端会话并行',
])
</script>

<template>
  <aside
    class="relative hidden flex-col justify-between overflow-hidden border-r border-border bg-sidebar p-10 lg:flex xl:p-12"
  >
    <!-- Subtle editorial dot-grid texture & radial wash -->
    <div aria-hidden="true" class="login-grid-bg pointer-events-none absolute inset-0" />
    <div
      aria-hidden="true"
      class="pointer-events-none absolute -top-24 -left-24 size-96 rounded-full bg-[radial-gradient(circle,rgba(20,20,19,0.06),transparent_70%)] dark:bg-[radial-gradient(circle,rgba(244,244,242,0.06),transparent_70%)]"
    />

    <!-- Top brand bar -->
    <div
      class="login-stagger relative z-10 flex items-center justify-between gap-4"
      style="--stagger-delay: 0ms"
    >
      <div class="flex items-center gap-3">
        <div
          class="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-xs"
        >
          <BrandIcon class="size-5" />
        </div>
        <div>
          <div class="flex items-center gap-2">
            <span class="text-sm font-semibold tracking-tight text-foreground">{{ appName }}</span>
            <span
              class="rounded-full border border-border bg-card/80 px-2 py-0.5 font-mono text-[10px] font-medium text-muted-foreground tabular-nums"
            >
              v{{ appVersion }}
            </span>
          </div>
          <p class="mt-0.5 flex items-center gap-1.5 text-[11.5px] text-muted-foreground">
            <Building2 class="size-3" />
            <span>{{ workspaceName }}</span>
          </p>
        </div>
      </div>
    </div>

    <!-- Center editorial showcase -->
    <div class="relative z-10 my-10 max-w-lg space-y-8">
      <div class="login-stagger space-y-3" style="--stagger-delay: 40ms">
        <p class="font-mono text-[11px] font-medium tracking-wider text-muted-foreground uppercase">
          Enterprise AI Workspace
        </p>
        <h2
          class="text-3xl leading-tight font-semibold tracking-tight text-balance text-foreground xl:text-[34px]"
        >
          面向企业的知识检索<br />与智能体工作台
        </h2>
        <p class="text-[13.5px] leading-relaxed text-muted-foreground">
          统一沉淀企业私有文档、编排可控 AI
          工作流与全链路观测审计，为每个团队提供可信、可溯源的智能生产力基础设施。
        </p>
      </div>

      <div class="space-y-3">
        <div
          v-for="(item, idx) in capabilities"
          :key="item.title"
          class="login-stagger flex items-start gap-3.5 rounded-2xl border border-border bg-card/80 p-4 backdrop-blur-[2px] transition-colors duration-150 hover:bg-card"
          :style="{ '--stagger-delay': `${80 + idx * 50}ms` }"
        >
          <div
            class="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-xl border border-border bg-surface-subtle text-foreground"
          >
            <component :is="item.icon" class="size-4" />
          </div>
          <div class="min-w-0 space-y-0.5">
            <p class="text-[13px] font-semibold text-foreground">{{ item.title }}</p>
            <p class="text-xs leading-relaxed text-muted-foreground">{{ item.description }}</p>
          </div>
        </div>
      </div>

      <div
        class="login-stagger flex flex-wrap items-center gap-2 pt-1"
        style="--stagger-delay: 220ms"
      >
        <span
          v-for="pill in securityPills"
          :key="pill"
          class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-subtle/90 px-2.5 py-1 text-[11px] font-medium text-muted-foreground"
        >
          <span
            class="size-1.5 rounded-full"
            :class="pill === '单点会话风控已启用' ? 'bg-emerald-500' : 'bg-muted-foreground/50'"
          />
          {{ pill }}
        </span>
      </div>
    </div>

    <!-- Bottom service readiness & footer -->
    <div
      class="relative z-10 flex items-center justify-between gap-4 border-t border-border/70 pt-5"
    >
      <LoginServiceStatus />
      <span class="text-[11.5px] text-muted-foreground">私有化部署 · 数据安全受控</span>
    </div>
  </aside>
</template>
