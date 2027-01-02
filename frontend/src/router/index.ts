import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { sanitizeRedirectPath } from '@/components/login/loginMeta'

declare module 'vue-router' {
  interface RouteMeta {
    guest?: boolean
    requiresAuth?: boolean
    requiresAdmin?: boolean
    requiredPermission?: string
    requiredGroup?: string
    requiredAnyGroup?: string[]
  }
}

const ROUTE_LOADERS: Record<string, () => Promise<unknown>> = {
  '/': () => import('@/views/ChatView.vue'),
  '/prompts': () => import('@/views/PromptsHubView.vue'),
  '/prompts/:id': () => import('@/views/PromptStudioView.vue'),
  '/agents': () => import('@/views/AgentBuilderView.vue'),
  '/storage': () => import('@/views/DocumentsView.vue'),
  '/mcp': () => import('@/views/AdminMcpView.vue'),
  '/usage': () => import('@/views/UsageAnalyticsView.vue'),
  '/logs': () => import('@/views/LogsTraceView.vue'),
  '/api-keys': () => import('@/views/ApiKeysView.vue'),
  '/batches': () => import('@/views/BatchesView.vue'),
  '/users': () => import('@/views/AdminUsers.vue'),
  '/evaluations': () => import('@/views/EvaluationsView.vue'),
  '/settings': () => import('@/views/SettingsView.vue'),
  '/profile': () => import('@/views/ProfileView.vue'),
}

const CHART_HEAVY_ROUTES = new Set(['/usage', '/evaluations', '/profile'])
const prefetchedPaths = new Set<string>()

export function prefetchRoute(path: string): void {
  const loader = ROUTE_LOADERS[path]
  if (!loader || prefetchedPaths.has(path)) return
  prefetchedPaths.add(path)
  void loader().catch(() => {
    prefetchedPaths.delete(path)
  })
}

export function prefetchWorkspaceRoutes(paths: string[]): () => void {
  let cancelled = false
  const timerIds: number[] = []
  const idleIds: number[] = []

  const unique = Array.from(new Set(paths)).filter(
    (p) => p in ROUTE_LOADERS && !prefetchedPaths.has(p),
  )
  const light = unique.filter((p) => !CHART_HEAVY_ROUTES.has(p))
  const heavy = unique.filter((p) => CHART_HEAVY_ROUTES.has(p))

  const scheduleIdle = (cb: () => void, fallbackMs = 250) => {
    if (cancelled) return
    if (typeof window !== 'undefined' && typeof window.requestIdleCallback === 'function') {
      const id = window.requestIdleCallback(() => {
        if (!cancelled) cb()
      })
      idleIds.push(id)
    } else {
      const id = window.setTimeout(() => {
        if (!cancelled) cb()
      }, fallbackMs)
      timerIds.push(id)
    }
  }

  const startTimer = window.setTimeout(() => {
    if (cancelled) return
    scheduleIdle(() => {
      for (const p of light) prefetchRoute(p)
      if (heavy.length > 0) {
        scheduleIdle(() => {
          for (const p of heavy) prefetchRoute(p)
        }, 400)
      }
    }, 250)
  }, 500)
  timerIds.push(startTimer)

  return () => {
    cancelled = true
    for (const id of timerIds) window.clearTimeout(id)
    if (typeof window !== 'undefined' && typeof window.cancelIdleCallback === 'function') {
      for (const id of idleIds) window.cancelIdleCallback(id)
    }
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
          component: ROUTE_LOADERS['/']!,
        },
        {
          path: 'chat',
          redirect: '/',
        },
        {
          path: 'prompts',
          name: 'prompts',
          component: ROUTE_LOADERS['/prompts']!,
        },
        {
          path: 'prompts/:id',
          name: 'prompt-studio',
          component: ROUTE_LOADERS['/prompts/:id']!,
        },
        {
          path: 'agents',
          name: 'agents',
          component: ROUTE_LOADERS['/agents']!,
          meta: { requiredPermission: 'agent.config' },
        },
        {
          path: 'storage',
          name: 'storage',
          component: ROUTE_LOADERS['/storage']!,
          meta: { requiredGroup: 'knowledge' },
        },
        {
          path: 'mcp',
          name: 'mcp',
          component: ROUTE_LOADERS['/mcp']!,
          meta: { requiredPermission: 'mcp.manage' },
        },
        {
          path: 'usage',
          name: 'usage',
          component: ROUTE_LOADERS['/usage']!,
          meta: { requiredPermission: 'audit.view' },
        },
        {
          path: 'logs',
          name: 'logs',
          component: ROUTE_LOADERS['/logs']!,
          meta: { requiredPermission: 'audit.view' },
        },
        {
          path: 'api-keys',
          name: 'api-keys',
          component: ROUTE_LOADERS['/api-keys']!,
          meta: { requiredPermission: 'apikeys.manage' },
        },
        {
          path: 'batches',
          name: 'batches',
          component: ROUTE_LOADERS['/batches']!,
          meta: { requiredPermission: 'batches.view' },
        },
        {
          path: 'users',
          name: 'users',
          component: ROUTE_LOADERS['/users']!,
          meta: { requiredAnyGroup: ['users', 'system.admins'] },
        },
        {
          path: 'evaluations',
          name: 'evaluations',
          component: ROUTE_LOADERS['/evaluations']!,
          meta: { requiredPermission: 'evals.manage' },
        },
        {
          path: 'settings',
          name: 'settings',
          component: ROUTE_LOADERS['/settings']!,
        },
        {
          path: 'profile',
          name: 'profile',
          component: ROUTE_LOADERS['/profile']!,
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
    const safeRedirect = sanitizeRedirectPath(to.fullPath)
    if (safeRedirect !== '/') {
      return { path: '/login', query: { redirect: safeRedirect } }
    }
    return '/login'
  }
  if (to.meta.guest && auth.isLoggedIn) {
    return sanitizeRedirectPath(to.query.redirect)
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
  if (
    to.meta.requiredAnyGroup &&
    !to.meta.requiredAnyGroup.some((group) => auth.hasGroupPermission(group))
  ) {
    return '/'
  }
  return true
})

export default router
