import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    guest?: boolean
    requiresAuth?: boolean
    requiresAdmin?: boolean
    requiredPermission?: string
    requiredGroup?: string
  }
}

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { guest: true },
    },
    {
      path: '/',
      component: () => import('@/components/layout/WorkspaceLayout.vue'),
      meta: { requiresAuth: true },
      children: [
        {
          path: '',
          name: 'chat',
          component: () => import('@/views/ChatView.vue'),
        },
        {
          path: 'chat',
          redirect: '/',
        },
        {
          path: 'prompts',
          name: 'prompts',
          component: () => import('@/views/PromptsHubView.vue'),
        },
        {
          path: 'prompts/:id',
          name: 'prompt-studio',
          component: () => import('@/views/PromptStudioView.vue'),
        },
        {
          path: 'agents',
          name: 'agents',
          component: () => import('@/views/AgentBuilderView.vue'),
          meta: { requiredPermission: 'agent.config' },
        },
        {
          path: 'storage',
          name: 'storage',
          component: () => import('@/views/DocumentsView.vue'),
          meta: { requiredGroup: 'knowledge' },
        },
        {
          path: 'mcp',
          name: 'mcp',
          component: () => import('@/views/AdminMcpView.vue'),
          meta: { requiredPermission: 'mcp.manage' },
        },
        {
          path: 'usage',
          name: 'usage',
          component: () => import('@/views/UsageAnalyticsView.vue'),
          meta: { requiredPermission: 'audit.view' },
        },
        {
          path: 'logs',
          name: 'logs',
          component: () => import('@/views/LogsTraceView.vue'),
          meta: { requiredPermission: 'audit.view' },
        },
        {
          path: 'api-keys',
          name: 'api-keys',
          component: () => import('@/views/ApiKeysView.vue'),
          meta: { requiredPermission: 'apikeys.manage' },
        },
        {
          path: 'batches',
          name: 'batches',
          component: () => import('@/views/BatchesView.vue'),
          meta: { requiredPermission: 'batches.view' },
        },
        {
          path: 'users',
          name: 'users',
          component: () => import('@/views/AdminUsers.vue'),
          meta: { requiredGroup: 'users' },
        },
        {
          path: 'evaluations',
          name: 'evaluations',
          component: () => import('@/views/EvaluationsView.vue'),
          meta: { requiredPermission: 'evals.manage' },
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('@/views/SettingsView.vue'),
        },
        {
          path: 'admin',
          redirect: '/',
        },
        {
          path: 'admin/documents',
          redirect: '/storage',
        },
        {
          path: 'admin/knowledge',
          redirect: '/storage',
        },
        {
          path: 'admin/users',
          redirect: '/users',
        },
        {
          path: 'admin/agent',
          redirect: '/agents',
        },
        {
          path: 'admin/mcp',
          redirect: '/mcp',
        },
        {
          path: 'admin/audit',
          redirect: (to) => (to.query.tab === 'usage' ? '/usage' : '/logs'),
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/',
    },
  ],
})

// Vue Router 5 return-value navigation guard (no deprecated next() calls)
router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.isLoggedIn && auth.token) {
    await auth.fetchMe()
  }

  if (to.meta.requiresAuth && !auth.isLoggedIn) {
    return '/login'
  }
  if (to.meta.guest && auth.isLoggedIn) {
    return '/'
  }
  if (to.meta.requiresAdmin && !auth.isAdmin) {
    return '/'
  }
  if (to.meta.requiredPermission && !auth.hasPermission(to.meta.requiredPermission)) {
    return '/'
  }
  if (to.meta.requiredGroup && !auth.hasGroupPermission(to.meta.requiredGroup)) {
    return '/'
  }
  return true
})

export default router
